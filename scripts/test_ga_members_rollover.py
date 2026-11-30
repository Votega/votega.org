#!/usr/bin/env python3
"""Assert the GA roster producer treats a biennium rollover as an event, not a daily run.

The failure this pins: at the 2027-28 changeover `regular_session()` advances, the new
listing holds only the ~236 incoming members, and the preserve-verbatim rule republishes
EVERY committed member the listing lacks as sitting. The file then claims ~290 House
seats, validate_ga_members.py tier 1 exits 1, nothing is committed, and the daily job
errors every morning until a human intervenes. Safe, but a deadlock — so the producer
now detects the changeover, refuses to write without `--new-biennium`, and in that mode
drops the outgoing class.

Everything is a synthetic outgoing and incoming roster behind a fake SOAP client: no
network, no pip packages.

Usage:
  python scripts/test_ga_members_rollover.py

Exits 0 on success, 1 on any failure.
"""
import copy
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate_ga_members_soap as G  # noqa: E402
import validate_ga_members as V  # noqa: E402
from lib import ga_roster as R  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


OLD_TAG, OLD_SID, OLD_DESC = "2025_26", 1033, "2025-2026 Regular Session"
NEW_TAG, NEW_SID, NEW_DESC = "2027_28", 1035, "2027-2028 Regular Session"
CHAMBERS = (("Senate", "Senate", 56, 1000), ("House of Representatives", "House", 180, 2000))
LTGOV = 805


def committed_roster():
    """A full-strength 2025-26 roster: 56 + 180, the Lt. Governor, two Resigned injects."""
    members = []
    for chamber, _, n, base in CHAMBERS:
        for d in range(1, n + 1):
            members.append({
                "id": f"ocd-person/{base + d:08d}", "name": f"{chamber.split()[0]} Member {d}",
                "firstName": "M", "lastName": str(d), "party": "Republican", "chamber": chamber,
                "district": d, "title": "Senator" if chamber == "Senate" else "Representative",
                "birthDate": "1970-01-01", "birthYear": 1970, "termStart": "2019-01-14",
                "termStartYear": 2019, "legisGaGovId": base + d, "status": None})
    members.append({"id": "ocd-person/00000805", "name": "Lt Governor", "chamber": "executive",
                    "district": None, "legisGaGovId": LTGOV, "title": "Lt_Governor",
                    "status": None})
    return members


def listing_row(m):
    return {"id": m["legisGaGovId"], "first": "M", "last": m["name"], "party": "Republican",
            "chamber": "Senate" if m["chamber"] == "Senate" else "House",
            "district": m["district"], "dateVacated": None}


def incoming_listing(committed, retire_senate=(1, 2, 3), retire_house=range(1, 31)):
    """Returning members plus first-termers in the seats that changed hands."""
    rows, newcomers = [], []
    for m in committed:
        if m["chamber"] == "executive":
            continue
        gone = m["district"] in (retire_senate if m["chamber"] == "Senate" else retire_house)
        if not gone:
            rows.append(listing_row(m))
    for chamber, short, _, base in CHAMBERS:
        seats = retire_senate if chamber == "Senate" else retire_house
        for d in seats:
            gid = 9000 + base + d
            row = {"id": gid, "first": "New", "last": f"{short}{d}", "party": "Democrat",
                   "chamber": short, "district": d, "dateVacated": None}
            rows.append(row)
            newcomers.append(gid)
    return rows, newcomers


def detail_for(gid, first_term_ids, special_ids=()):
    if gid in special_ids:
        sessions = [{"sessionId": 1034, "description": "2028 Special Session",
                     "committees": [], "title": None}]
    else:
        sessions = [{"sessionId": NEW_SID, "description": NEW_DESC, "committees": [],
                     "title": None}]
    if gid not in first_term_ids and gid not in special_ids:
        sessions.append({"sessionId": OLD_SID, "description": OLD_DESC,
                         "committees": [], "title": None})
    return {"id": gid, "phone": "4045550100", "email": f"{gid}@x.gov", "address1": "CLOB",
            "city": "Atlanta", "state": "GA", "zip": "30334", "birthday": "July 12",
            "portraits": {}, "sessions": sessions}


class Env:
    """One temp dir with a committed roster, an overrides file and a patched producer."""

    def __init__(self, session=(NEW_TAG, NEW_SID), overrides=None, archived=True,
                 listing=None, first_term_ids=(), special_ids=(), labels=True, elect=None):
        self.d = tempfile.TemporaryDirectory()
        self.committed = committed_roster()
        self.members_path = os.path.join(self.d.name, "ga-members.json")
        self.overrides_path = os.path.join(self.d.name, "overrides.json")
        with open(self.members_path, "w", encoding="utf-8") as f:
            json.dump({"metadata": {"session": OLD_TAG, "legisSessionId": OLD_SID},
                       "members": self.committed}, f)
        with open(self.overrides_path, "w", encoding="utf-8") as f:
            json.dump(overrides if overrides is not None else {}, f)
        rows, self.newcomers = incoming_listing(self.committed)
        self.rows = listing if listing is not None else rows
        self.first_term_ids, self.special_ids = set(first_term_ids), set(special_ids)
        self.before = open(self.members_path, "rb").read()
        self.saved = {k: getattr(G, k) for k in (
            "MEMBERS_FILE", "OVERRIDES_FILE", "DEPARTURE_LABELS_FILE", "IDENTITY_SIDECAR", "DELAY", "regular_session",
            "get_members_by_session", "get_member", "get_committees_by_session",
            "load_pin_overrides", "fetch_archived_roster")}
        G.MEMBERS_FILE, G.OVERRIDES_FILE = self.members_path, self.overrides_path
        # Never the repo's real assets/data/ga-members-elect.json (it is for 2027_28 too).
        self._elect_load = G.members_elect.load
        G.members_elect.load = lambda: elect
        # The approved departure labels: True = one for everybody leaving, False = no file, a
        # callable = a doctored copy.
        G.DEPARTURE_LABELS_FILE = os.path.join(self.d.name, "labels.json")
        listed = {r["id"] for r in self.rows}
        doc = {"metadata": {"session": OLD_TAG},
               "labels": {str(m["legisGaGovId"]): {"name": m["name"], "label": "Did not run."}
                          for m in self.committed
                          if m["chamber"] != "executive" and m["legisGaGovId"] not in listed}}
        if callable(labels):
            doc = labels(doc)
        if labels:
            with open(G.DEPARTURE_LABELS_FILE, "w", encoding="utf-8") as f:
                json.dump(doc, f)
        G.IDENTITY_SIDECAR = os.path.join(self.d.name, "none.json")
        G.DELAY = 0
        G.regular_session = lambda: session
        G.get_members_by_session = lambda sid: self.rows
        G.get_member = lambda gid: detail_for(gid, self.first_term_ids | set(self.newcomers),
                                              self.special_ids)
        G.get_committees_by_session = lambda sid: []
        G.load_pin_overrides = lambda: {}
        # What freeze-ga-roster would have published: True = an exact copy of the committed
        # roster, False = nothing published, a callable = a doctored copy (a stale freeze).
        with open(self.members_path, encoding="utf-8") as f:
            frozen = json.load(f)
        if callable(archived):
            frozen = archived(frozen)
        G.fetch_archived_roster = lambda slug: frozen if archived else None

    def run(self, *flags):
        # The producer prints a lot; the assertions below are what matter.
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return G.main(list(flags))

    def out(self):
        with open(self.members_path, encoding="utf-8") as f:
            return json.load(f)

    def untouched(self):
        return open(self.members_path, "rb").read() == self.before

    def close(self):
        for k, v in self.saved.items():
            setattr(G, k, v)
        G.members_elect.load = self._elect_load
        self.d.cleanup()


def tagged_overrides():
    return {"_inject": [
        {"_session": OLD_TAG, "id": "ocd-person/00001001", "name": "Senate Member 1",
         "chamber": "Senate", "district": 1, "status": "Resigned", "statusDate": "2026-03-13",
         "legisGaGovId": 1001}]}


def ids(doc):
    return {m["id"] for m in doc["members"]}


def helper_cases():
    print("lib.ga_roster helpers")
    import datetime
    check("2027 convenes the second Monday of January", R.convening_date(2027),
          datetime.date(2027, 1, 11))
    check("2025 convened January 13", R.convening_date(2025), datetime.date(2025, 1, 13))
    check("a Monday January 1 still makes the 8th the FIRST Monday's successor",
          R.convening_date(2024), datetime.date(2024, 1, 8))
    check("tag -> archive slug", R.biennium_slug("2025_26"), "2025-2026")
    meta = {"session": OLD_TAG, "legisSessionId": OLD_SID}
    check("same session is no rollover", R.detect_rollover(meta, OLD_TAG, OLD_SID), None)
    check("no committed metadata is a bootstrap, not a rollover",
          R.detect_rollover({}, NEW_TAG, NEW_SID), None)
    check("a different tag is a rollover",
          R.detect_rollover(meta, NEW_TAG, NEW_SID)["to"]["session"], NEW_TAG)
    check("a different legis id alone is a rollover",
          R.detect_rollover({"legisSessionId": OLD_SID}, OLD_TAG, NEW_SID) is not None, True)
    check("scoping: untagged applies everywhere", R.entry_in_scope({}, NEW_TAG), True)
    check("scoping: another biennium's entry is inert",
          R.entry_in_scope({"_session": OLD_TAG}, NEW_TAG), False)
    check("scoping: session=None applies everything (old callers)",
          R.entry_in_scope({"_session": OLD_TAG}, None), True)
    ov = {"_inject": [{"id": "a", "_session": OLD_TAG}, {"id": "b"}]}
    check("injects_for_session keeps untagged + matching",
          [e["id"] for e in R.injects_for_session(ov, OLD_TAG)], ["a", "b"])
    check("injects_for_session drops the other biennium's",
          [e["id"] for e in R.injects_for_session(ov, NEW_TAG)], ["b"])

    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "o.json")
        members = [{"id": "ocd-person/x", "name": "Pat Doe", "legisGaGovId": 1}]
        with open(p, "w") as f:
            json.dump({"Pat Doe": {"status": "Resigned", "statusDate": "2026-01-01",
                                   "_session": OLD_TAG}}, f)
        ms = copy.deepcopy(members)
        R.apply_member_overrides(ms, p, session=NEW_TAG)
        check("a name patch for another biennium does not apply", ms[0].get("status"), None)
        ms = copy.deepcopy(members)
        R.apply_member_overrides(ms, p, session=OLD_TAG)
        check("...and does apply to its own", ms[0].get("status"), "Resigned")
        ms = copy.deepcopy(members)
        R.apply_member_overrides(ms, p)
        check("_session never leaks into the published record", "_session" in ms[0], False)


def plain_run_cases():
    print("an ordinary daily run (same session) is unchanged")
    env = Env(session=(OLD_TAG, OLD_SID), listing=[listing_row(m) for m in committed_roster()
                                                   if m["chamber"] != "executive"])
    try:
        check("exits 0", env.run(), 0)
        out = env.out()
        check("the committed Lt. Governor row is dropped, not preserved",
              LTGOV in {m.get("legisGaGovId") for m in out["members"]}, False)
        check("no executive row remains in the roster",
              [m for m in out["members"] if m.get("chamber") == "executive"], [])
        check("no rollover marker in metadata", "rollover" in out["metadata"], False)
        check("no rollover queues in review",
              sorted(k for k in out["review"] if k in (
                  "incomingCohort", "departingCohort", "newMemberNameReview")), [])
    finally:
        env.close()
    env = Env(session=(OLD_TAG, OLD_SID), listing=[listing_row(m) for m in committed_roster()
                                                   if m["chamber"] != "executive"],
              first_term_ids=(), overrides={})
    try:
        env.rows.append({"id": 9999, "first": "Late", "last": "Entrant", "party": "Democrat",
                         "chamber": "House", "district": 181, "dateVacated": None})
        env.newcomers.append(9999)
        check("exits 0 with a mid-biennium entrant", env.run(), 0)
        late = [m for m in env.out()["members"] if m.get("legisGaGovId") == 9999][0]
        check("a mid-biennium entrant gets NO derived termStart (opening day would be wrong)",
              late["termStart"], None)
    finally:
        env.close()


def refusal_cases():
    print("a rollover without --new-biennium is refused")
    env = Env()
    try:
        check("exits 1", env.run(), 1)
        check("and writes nothing", env.untouched(), True)
    finally:
        env.close()

    print("--new-biennium against an unchanged session is refused")
    env = Env(session=(OLD_TAG, OLD_SID))
    try:
        check("exits 1", env.run("--new-biennium"), 1)
        check("and writes nothing", env.untouched(), True)
    finally:
        env.close()

    print("the outgoing roster must be archived first")
    env = Env(archived=False, overrides=tagged_overrides())
    try:
        check("not archived -> exits 1", env.run("--new-biennium"), 1)
        check("and writes nothing", env.untouched(), True)
        check("--archive-confirmed lets it through", env.run("--new-biennium",
                                                             "--archive-confirmed"), 0)
    finally:
        env.close()

    print("a published but stale freeze is refused")

    def status_changed(doc):
        m = next(m for m in doc["members"] if m["chamber"] == "House of Representatives")
        m["status"], m["statusDate"] = "Resigned", "2026-10-01"
        return doc

    def member_missing(doc):
        doc["members"] = doc["members"][1:]
        return doc

    def other_session(doc):
        doc["metadata"]["session"] = "2023_24"
        return doc

    for label, doctor in (("a status differs", status_changed),
                          ("a member is missing", member_missing),
                          ("the session differs", other_session)):
        env = Env(archived=doctor, overrides=tagged_overrides())
        try:
            check(f"{label} -> exits 1", env.run("--new-biennium"), 1)
            check(f"{label} -> writes nothing", env.untouched(), True)
        finally:
            env.close()
    env = Env(archived=status_changed, overrides=tagged_overrides())
    try:
        check("--archive-confirmed still overrides a stale freeze",
              env.run("--new-biennium", "--archive-confirmed"), 0)
    finally:
        env.close()

    print("frozen_roster_differences names each difference")
    base = {"metadata": {"session": "2025_26"},
            "members": [{"id": "a", "name": "A", "status": None, "statusDate": None},
                        {"id": "b", "name": "B", "status": None, "statusDate": None}]}
    check("an exact copy has none", G.frozen_roster_differences(base, json.loads(json.dumps(base))), [])
    changed = json.loads(json.dumps(base))
    changed["members"][1].update(status="Deceased", statusDate="2026-10-12")
    changed["members"].append({"id": "c", "name": "C", "status": None, "statusDate": None})
    diffs = G.frozen_roster_differences(base, changed)
    check("reports the member missing from the freeze", any("missing from the freeze: C" in d for d in diffs), True)
    check("reports the status change", any("status of B" in d for d in diffs), True)
    check("and nothing else", len(diffs), 2)

    print("an untagged departure is a decision a human has to make")
    env = Env(overrides={"_inject": [{k: v for k, v in tagged_overrides()["_inject"][0].items()
                                      if k != "_session"}]})
    try:
        check("exits 1", env.run("--new-biennium"), 1)
        check("and writes nothing", env.untouched(), True)
    finally:
        env.close()


def departure_gate_cases():
    print("the rollover refuses while a departing member has no approved label")

    def drop_one(doc):
        del doc["labels"]["1001"]
        return doc

    def blank_one(doc):
        doc["labels"]["1001"]["label"] = "  "
        return doc

    def wrong_session(doc):
        doc["metadata"]["session"] = "2023_24"
        return doc

    for label, doctor in (("one label missing", drop_one), ("one label blank", blank_one),
                          ("labels are for another biennium", wrong_session),
                          ("no labels file", False)):
        env = Env(labels=doctor, overrides=tagged_overrides())
        try:
            check(f"{label} -> exits 1", env.run("--new-biennium"), 1)
            check(f"{label} -> writes nothing", env.untouched(), True)
            check(f"{label} -> --archive-confirmed does not skip it",
                  env.run("--new-biennium", "--archive-confirmed"), 1)
        finally:
            env.close()

    print("unresolved_departures names who and why")
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "labels.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"metadata": {"session": OLD_TAG}, "labels": {"1": {"label": "Died."}}}, f)
        person = {"name": "A", "chamber": "Senate", "district": 1, "legisGaGovId": 1}
        check("a labelled member is resolved", R.unresolved_departures([person], path, OLD_TAG), [])
        got = R.unresolved_departures([dict(person, name="B", legisGaGovId=2)], path, OLD_TAG)
        check("an unlabelled one is named with their seat and id",
              got, ["B (Senate 1, legisGaGovId 2): no approved label"])
        got = R.unresolved_departures([dict(person, name="C", legisGaGovId=None)], path, OLD_TAG)
        check("so is one no label can be keyed to", len(got) == 1 and "no legisGaGovId" in got[0], True)
        check("a Vacant placeholder is a seat, not a person",
              R.unresolved_departures([dict(person, status="Vacant", legisGaGovId=None)], path, OLD_TAG), [])
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json")
        check("an unreadable file refuses", len(R.unresolved_departures([person], path, OLD_TAG)), 1)

    print("an ordinary daily run never reads the labels")
    env = Env(session=(OLD_TAG, OLD_SID), labels=False)
    try:
        env.rows = [listing_row(m) for m in env.committed if m["chamber"] != "executive"]
        check("exits 0 with no labels file", env.run(), 0)
    finally:
        env.close()


def members_elect_cases():
    print("--new-biennium applies approved members-elect names and checks the cohort")
    def seat(chamber, d, name, last, approved=True, kind="new"):
        return {"chamber": chamber, "district": d, "kind": kind, "name": name,
                "firstName": name.split()[0], "lastName": last, "ballotName": name,
                "nameApproved": approved, "candidateId": f"c-{chamber[0]}{d}"}
    doc = {"metadata": {"biennium": NEW_TAG, "takesOffice": "2027-01-11"}, "seats": [
        seat("Senate", 1, "Jane Senate1", "Senate1"),                       # applied
        seat("Senate", 2, "Jo Senate2", "Senate2", approved=False),         # awaiting approval
        seat("Senate", 3, "Pat Zed", "Zed"),                      # wrong person: not applied
        seat("House of Representatives", 31, "Lee House31", "House31"),  # nobody new comes
    ]}
    env = Env(overrides=tagged_overrides(), elect=doc)
    try:
        check("exits 0", env.run("--new-biennium"), 0)
        out = env.out()
        by_seat = {(m["chamber"], m["district"]): m for m in out["members"]}
        s1 = by_seat[("Senate", 1)]
        check("approved staged name applied", (s1["name"], s1["firstName"], s1["lastName"]),
              ("Jane Senate1", "Jane", "Senate1"))
        check("the URL is slugged on the staged name",
              s1["votegaUrl"].endswith("/ga-legislators/jane-senate1-senate-1/"), True)
        check("an unapproved name is left alone", by_seat[("Senate", 2)]["name"], "New Senate2")
        check("a last-name mismatch is left alone", by_seat[("Senate", 3)]["name"], "New Senate3")
        r = out["review"]
        check("applied is reported", r["membersElectNamesApplied"],
              ["New Senate1 -> Jane Senate1 (Senate district 1)"])
        check("every other newcomer is reported as not applied",
              len(r["membersElectNamesNotApplied"]), 32)
        check("not-approved and mismatch reasons are given",
              [x for x in r["membersElectNamesNotApplied"] if "Senate2 " in x or "Senate3 " in x],
              ["New Senate2 (Senate district 2): staged name 'Jo Senate2' is not approved",
               "New Senate3 (Senate district 3): last name does not match the staged winner 'Pat Zed'"])
        check("cohort: expected new seat with no newcomer, and newcomers nobody expected",
              [x for x in r["membersElectCohortDifferences"] if "district 31" in x
               or "district 1:" in x],
              ["House of Representatives district 31: expected new member 'Lee House31', "
               "the listing has none",
               "House of Representatives district 1: newcomer 'New House1' where no new member "
               "was expected"])
    finally:
        env.close()

    env = Env(overrides=tagged_overrides())
    try:
        check("no staged file: exits 0", env.run("--new-biennium"), 0)
        check("no staged file: no members-elect review keys",
              [k for k in env.out()["review"] if k.startswith("membersElect")], [])
    finally:
        env.close()


def members_elect_profile_cases():
    print("--new-biennium applies staged profile data and links the candidacy")
    src = "https://example.org/bio"

    def seat(chamber, d, last, incoming, approved=True):
        return {"chamber": chamber, "district": d, "kind": "new", "name": f"Jane {last}",
                "firstName": "Jane", "lastName": last, "ballotName": f"Jane {last}",
                "nameApproved": approved, "candidateId": f"c-{chamber[0]}{d}",
                "incoming": incoming}

    def full(date, title):
        return {"birthDate": date, "birthDateSource": src,
                "ballotpediaId": title, "ballotpediaIdSource": src}

    H = "House of Representatives"
    doc = {"metadata": {"biennium": NEW_TAG, "takesOffice": "2027-01-11"}, "seats": [
        # detail_for() gives every member the legis.ga.gov birthday "July 12"
        seat("Senate", 1, "Senate1", full("1980-07-12", "Jane_Senate1")),     # applied
        seat("Senate", 2, "Senate2", full("1981-03-04", "Jane_Senate2")),     # birthday disagrees
        seat("Senate", 3, "Zed", full("1982-07-12", "Pat_Zed")),              # surname mismatch
        seat(H, 1, "House1", {"birthYear": 1975, "birthYearSource": src}, approved=False),
        seat(H, 2, "House2", {}),                                             # nothing staged
        seat(H, 3, "House3", full("1990-07-12", "Jane_House3")),              # source has values
    ]}
    house3 = 9000 + 2000 + 3
    sidecar = {"people": {str(house3): {"ballotpediaId": "Source_Page", "provenance": {
        "ballotpediaId": {"method": "authoritative", "source": "openstates/people (CC0 1.0)"}}}}}
    overrides = tagged_overrides()
    overrides["new house3"] = {"_session": NEW_TAG, "birthDate": "1991-07-12", "birthYear": 1991}
    env = Env(overrides=overrides, elect=doc)
    try:
        with open(G.IDENTITY_SIDECAR, "w", encoding="utf-8") as f:
            json.dump(sidecar, f)
        check("exits 0", env.run("--new-biennium"), 0)
        out = env.out()
        by = {(m["chamber"], m["district"]): m for m in out["members"]}
        s1, s2, s3 = by[("Senate", 1)], by[("Senate", 2)], by[("Senate", 3)]
        h1, h2, h3 = by[(H, 1)], by[(H, 2)], by[(H, 3)]
        check("birth date and year applied", (s1["birthDate"], s1["birthYear"]), ("1980-07-12", 1980))
        check("the candidacy is linked", s1.get("electedCandidateId"), "c-S1")
        check("Ballotpedia id lands in its slot as a reviewed value",
              (s1["ballotpediaId"], s1["idProvenance"]["ballotpediaId"]["method"],
               s1["idProvenance"]["ballotpediaId"].get("source")),
              ("Jane_Senate1", "reviewed", "assets/data/ga-members-elect.json"))
        check("the provenance records the source URL",
              src in s1["idProvenance"]["ballotpediaId"].get("note", ""), True)
        check("a birth date legis.ga.gov's birthday contradicts is not applied",
              (s2["birthDate"], s2["ballotpediaId"], s2.get("electedCandidateId")),
              (None, "Jane_Senate2", "c-S2"))
        check("a surname mismatch gets nothing at all",
              (s3["birthDate"], s3["ballotpediaId"], "electedCandidateId" in s3),
              (None, None, False))
        check("a year alone applies, even when the staged name is held back",
              (h1["name"], h1["birthDate"], h1["birthYear"], h1.get("electedCandidateId")),
              ("New House1", None, 1975, "c-H1"))
        check("nothing staged still links the candidacy",
              (h2["birthDate"], h2["ballotpediaId"], h2.get("electedCandidateId")),
              (None, None, "c-H2"))
        check("a value the source already has is never overwritten",
              (h3["birthDate"], h3["ballotpediaId"]), ("1991-07-12", "Source_Page"))
        check("a returning member is never linked",
              [m for m in out["members"] if m.get("legisGaGovId") not in env.newcomers
               and "electedCandidateId" in m], [])
        r = out["review"]
        applied = r.get("membersElectProfilesApplied", [])
        skipped = r.get("membersElectProfilesNotApplied", [])
        check("applied lines", sorted(x for x in applied if "district 1)" in x),
              ["Jane Senate1 (Senate district 1): candidate c-S1 linked; applied birthDate, "
               "ballotpediaId",
               "New House1 (House of Representatives district 1): candidate c-H1 linked; applied "
               "birthYear"])
        check("every linked newcomer has one applied line", len(applied), 5)

        def about(text):
            return [x.split("): ", 1)[1] for x in skipped if text in x]

        check("the contradiction is explained", about("(Senate district 2)"),
              ["staged birth date 1981-03-04 disagrees with legis.ga.gov's birthday 'July 12'"])
        check("the mismatch is explained", about("(Senate district 3)"),
              ["not linked: last name does not match the staged winner 'Jane Zed'"])
        check("gaps are listed", about("Representatives district 2)"),
              ["no birth date staged", "no Ballotpedia id staged"])
        check("source values are listed", about("Representatives district 3)"),
              ["already has birthDate 1991-07-12",
               "the source already has ballotpediaId 'Source_Page'"])
        check("the roster passes tier 1",
              V.tier1(out, overrides, {"metadata": {"session": OLD_TAG}}), [])

        print("the next daily run carries what the rollover applied")
        G.regular_session = lambda: (NEW_TAG, NEW_SID)
        G.members_elect.load = lambda: None          # rebuilt for the next cycle, or gone
        check("daily run exits 0", env.run(), 0)
        a = {(m["chamber"], m["district"]): m for m in env.out()["members"]}
        for key in (("Senate", 1), ("Senate", 2), (H, 1), (H, 2), (H, 3)):
            check(f"unchanged and in the same key order: {key[0]} {key[1]}",
                  list(a[key].items()), list(by[key].items()))
        check("no key appears on unlinked members",
              "electedCandidateId" in a[("Senate", 3)], False)
    finally:
        env.close()


def rollover_cases():
    print("--new-biennium builds the new class and drops the outgoing one")
    env = Env(overrides=tagged_overrides())
    try:
        check("exits 0", env.run("--new-biennium"), 0)
        out = env.out()
        members = out["members"]
        voting = [m for m in members if m["chamber"] in V.CHAMBER_MAX]
        check("236 voting members", len(voting), 236)
        check("the roster is the 236 voting members and nothing else",
              len(members), 236)
        check("the Lt. Governor is not republished (ga-executive.json owns him)",
              LTGOV in {m.get("legisGaGovId") for m in members}, False)
        gone = {m["id"] for m in env.committed if m["chamber"] != "executive"
                and m["district"] in ((1, 2, 3) if m["chamber"] == "Senate" else range(1, 31))}
        check("no departed member is republished as sitting", gone & ids(out), set())
        returning = {m["id"] for m in env.committed
                     if m["chamber"] != "executive" and m["id"] not in gone}
        check("every returning incumbent keeps their id (never-re-key)",
              returning <= ids(out), True)
        newcomers = [m for m in members if m.get("legisGaGovId") in env.newcomers]
        check("newcomers get the deterministic legis- key",
              all(m["id"] == f"legis-{m['legisGaGovId']}" for m in newcomers), True)
        check("the tagged 2025-26 Resigned inject is inert, not re-seated",
              "ocd-person/00001001" in ids(out), False)
        check("metadata.rollover stamped", out["metadata"]["rollover"]["incoming"], 33)
        check("departing count", out["metadata"]["rollover"]["departing"], 33)
        check("incoming cohort queue", len(out["review"]["incomingCohort"]), 33)
        check("departing cohort queue", len(out["review"]["departingCohort"]), 33)
        check("name review queue names the entity URL a new member will get",
              out["review"]["newMemberNameReview"][0].split(" -> ")[1].split(" ")[0].startswith(
                  "/ga-legislators/"), True)
        check("no executive is queued for a human to verify (ga-executive.json owns them)",
              out["review"]["rolloverPreservedNonMembers"], [])
        check("out-of-scope overrides are reported",
              out["review"]["overridesOutOfScope"], ["_inject: Senate Member 1"])
        check("the file passes tier 1 against the tagged overrides",
              V.tier1(out, tagged_overrides(), {"metadata": {"session": OLD_TAG}}), [])
        check("derived termStart for a first-term member is the convening date",
              {m["termStart"] for m in newcomers}, {"2027-01-11"})
        check("a returning member keeps their carried termStart",
              [m for m in members if m["id"] == "ocd-person/00001010"][0]["termStart"],
              "2019-01-14")
        check("birthDate stays null for a first-termer (month+day cannot yield an age)",
              {m["birthDate"] for m in newcomers}, {None})
        check("termStartYear still comes from the earliest session",
              {m["termStartYear"] for m in newcomers}, {2027})
    finally:
        env.close()

    print("a special-session entrant is not dated to the opening day")
    env = Env(overrides=tagged_overrides())
    try:
        special = env.newcomers[0]
        env.special_ids = {special}
        check("exits 0", env.run("--new-biennium"), 0)
        rec = [m for m in env.out()["members"] if m.get("legisGaGovId") == special][0]
        check("termStart stays null", rec["termStart"], None)
    finally:
        env.close()


def validator_cases():
    print("validate_ga_members: rollover tiering")
    seated = lambda ch, n: [{"id": f"{ch}{i}", "name": f"{ch}{i}", "chamber": ch,  # noqa: E731
                             "district": i, "status": None} for i in range(1, n + 1)]
    members = seated("Senate", 56) + seated("House of Representatives", 180)
    new = {"metadata": {"count": 236, "session": NEW_TAG}, "members": members}
    old = {"metadata": {"session": OLD_TAG}}
    errs = V.tier1(new, None, old)
    check("a different biennium with no rollover stamp is tier 1", len(errs), 1)
    check("...and names the cause", "metadata.rollover" in errs[0], True)
    new["metadata"]["rollover"] = {"from": {"session": OLD_TAG}, "to": {"session": NEW_TAG},
                                   "incoming": 1, "departing": 1}
    check("an acknowledged rollover passes", V.tier1(new, None, old), [])
    check("the same biennium needs no stamp",
          V.tier1({"metadata": {"count": 236, "session": OLD_TAG}, "members": members},
                  None, old), [])
    check("a rollover is REPORTED (tier 2), never gated",
          [h for h, _ in V.tier2(new, old) if h == "Biennium rollover"], ["Biennium rollover"])

    ov = {"_inject": [{"id": "x", "_session": OLD_TAG}, {"id": "y"}]}
    got = V.tier1({"metadata": {"count": 236, "session": NEW_TAG, "rollover": {}},
                   "members": members}, ov, None)
    check("an _inject for another biennium is not an orphan; an untagged one still is",
          ("['y']" in got[0]) and ("'x'" not in got[0]), True)


helper_cases()
plain_run_cases()
refusal_cases()
departure_gate_cases()
rollover_cases()
members_elect_cases()
members_elect_profile_cases()
validator_cases()

if failures:
    print(f"\n{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("\nAll cases passed.")
