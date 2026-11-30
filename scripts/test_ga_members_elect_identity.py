#!/usr/bin/env python3
"""A new legislator stays the same crosswalk person as their candidate record.

The rollover stamps `electedCandidateId` on each newcomer it matched to a members-elect
seat (lib/ga_members_elect.apply_staged_profiles). build_id_crosswalk.py must then give
that member the vgId the candidacy already published, attach the candidacy and its filing,
and so let finance, news and the candidate-page redirect follow them -- including a
candidate with no filing, and a filing whose surname differs from the ballot's.

End to end through build_id_crosswalk.main(), the validator's ledger check and
candidate_standing.officeholder_target. No network, temp dirs.

Run: python scripts/test_ga_members_elect_identity.py
"""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import validate_id_crosswalk as V  # noqa: E402
from lib.candidate_standing import officeholder_target  # noqa: E402
from lib.ga_identity import apply_identity_slots  # noqa: E402

failures = []
H = "House of Representatives"


def check(label, got, want):
    if got == want:
        print("  ok   %s" % label)
    else:
        print("  FAIL %s: got %r, want %r" % (label, got, want))
        failures.append(label)


def load_builder():
    path = os.path.join(HERE, "build_id_crosswalk.py")
    saved = sys.argv
    sys.argv = [path]
    try:
        spec = importlib.util.spec_from_file_location("builder_under_test", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


#: district -> (candidate name, filer id or None, filing last name)
SEATS = {
    1: ("Ann Plain", "901", "Plain"),          # the matcher joins this one
    2: ("Bea Ballot", "902", "Maiden"),        # filing surname differs: pinned by candidate id
    3: ("Cal Nofiling", None, None),           # no filing at all
    4: ('Gary "Ward" Nick Jr.', "904", "Nick"),
}


def cid(d):
    return "ga-house-%d-2026-r-1" % d


def world(members, overrides=None, xov=None, races=None):
    filers = {f: {"filerEntityId": f, "firstName": n.split()[0], "lastName": last,
                  "office": "State Representative", "district": str(dist)}
              for dist, (n, f, last) in SEATS.items() if f}
    by_seat = {"%s-%d" % (H, dist): [f] for dist, (n, f, last) in SEATS.items() if f}
    if races is None:
        races = [{"id": "ga-house-%d-2026" % dist, "level": "state",
                  "chamber": "Georgia House of Representatives", "district": dist, "cycle": 2026,
                  "phases": {"general": {"ballots": {"all": [
                      {"id": cid(dist), "name": n, "party": "Republican"}]}}}}
                 for dist, (n, f, last) in SEATS.items()]
    return {
        "MEMBERS_FILE": ("members.json", {"members": members}),
        "FEDERAL_FILE": ("fed.json", {"members": []}),
        "EXECUTIVE_FILE": ("exec.json", {"officials": []}),
        "FINANCE_FILE": ("fin.json", {"filers": filers, "bySeat": by_seat, "byOffice": {}}),
        "FEC_FILE": ("fec.json", {"candidates": {}}),
        "RACES_FILE": ("races.json", {"races": races}),
        "OVERRIDES_FILE": ("ov.json", overrides if overrides is not None
                           else {cid(2): {"filerEntityId": "902"}}),
        "XWALK_OVERRIDES_FILE": ("xov.json", xov or {}),
        "SESSIONS_SNAPSHOT_FILE": ("sessions.json", {}),
    }


def build(mod, d, members, pages=None, sessions=None, **kw):
    files = world(members, **kw)
    files["LEGISLATOR_PAGES_FILE"] = ("pages.json", {"people": pages or {}})
    if sessions is not None:
        files["SESSIONS_SNAPSHOT_FILE"] = ("sessions.json", sessions)
    for attr, (name, obj) in files.items():
        p = os.path.join(d, name)
        with open(p, "w") as f:
            json.dump(obj, f)
        setattr(mod, attr, p)
    mod.LEDGER_FILE = os.path.join(d, "ledger.json")
    mod.FROZEN_FEDERAL_ROOT = os.path.join(d, "frozen")
    mod.OUTPUT_FILE = os.path.join(d, "out.json")
    mod.main()
    with open(mod.OUTPUT_FILE) as f:
        out = json.load(f)
    with open(mod.LEDGER_FILE) as f:
        led = json.load(f)
    return out, led


def newcomer(district, gid, linked=True):
    name = SEATS[district][0]
    m = {"id": "legis-%d" % gid, "legisGaGovId": gid, "name": name,
         "lastName": name.replace(" Jr.", "").split()[-1], "chamber": H, "district": district}
    if linked:
        m["electedCandidateId"] = cid(district)
    apply_identity_slots([m], {})
    return m


def holders(out, candidate_id):
    return [p for p in out["people"] if candidate_id in p["ids"]["votegaCandidateIds"]]


def link_cases():
    print("the rollover keeps one person, one vgId")
    mod = load_builder()
    with tempfile.TemporaryDirectory() as d:
        before, _ = build(mod, d, [])
        vg0 = {dist: holders(before, cid(dist))[0]["vgId"] for dist in SEATS}
        check("before: filed candidates have a vgId, the unfiled one none",
              [bool(vg0[x]) for x in (1, 2, 3, 4)], [True, True, False, True])

        members = [newcomer(x, 7000 + x) for x in SEATS]
        after, led = build(mod, d, members)
        urls = {"ga-legislator": {m["id"]: "/ga-legislators/%s/" % m["id"] for m in members}}
        for dist in SEATS:
            gid = 7000 + dist
            got = holders(after, cid(dist))
            check("seat %d: exactly one record holds the candidate id, and it is the member" % dist,
                  [(p["ids"]["rosterId"], p["ids"]["legisGaGovId"]) for p in got],
                  [("legis-%d" % gid, gid)])
            p = got[0]
            if vg0[dist]:
                check("seat %d: keeps the candidate's vgId" % dist, p["vgId"], vg0[dist])
            check("seat %d: the legislator key now maps to that vgId" % dist,
                  led["assign"].get("legis:%d" % gid), p["vgId"])
            check("seat %d: the filing follows" % dist, p["ids"]["peachfileFilerEntityIds"],
                  [SEATS[dist][1]] if SEATS[dist][1] else [])
            check("seat %d: the candidacy is on the record" % dist,
                  [c["candidateId"] for c in p["candidacies"]], [cid(dist)])
            check("seat %d: the candidate page redirects to the legislator page" % dist,
                  officeholder_target(cid(dist), after["people"], urls),
                  "/ga-legislators/legis-%d/" % gid)
        check("every published vgId is still on a record",
              {p["vgId"] for p in before["people"] if p["vgId"]}
              - {p["vgId"] for p in after["people"]}, set())
        check("the validator agrees on ledger identity",
              V.ledger_identity_errors(after["people"], led["assign"]), [])
        check("the link is recorded in provenance",
              holders(after, cid(3))[0]["provenance"]["votegaCandidateIds"]["candidateId"], cid(3))
        _, led2 = build(mod, d, members)
        check("a rebuild mints nothing", led2["assign"], led["assign"])

        # later: races.json has moved on to the next cycle
        gone, _ = build(mod, d, members, races=[])
        check("with the 2026 races gone the member keeps the vgId",
              [p["vgId"] for p in gone["people"] if p["ids"]["legisGaGovId"] == 7001], [vg0[1]])


def guard_cases():
    print("no loose matching")
    mod = load_builder()
    with tempfile.TemporaryDirectory() as d:
        build(mod, d, [])
        after, _ = build(mod, d, [newcomer(3, 7003, linked=False)])
        check("an unlinked member with the same name does not take the candidacy",
              [p["ids"]["rosterId"] for p in holders(after, cid(3))], [None])
    with tempfile.TemporaryDirectory() as d:
        build(mod, d, [])
        wrong = newcomer(1, 7001)
        wrong.update({"name": "Zed Other", "lastName": "Other"})
        after, _ = build(mod, d, [wrong])
        check("a candidate id that now names someone else (positional ids moved) is not linked",
              [p["ids"]["rosterId"] for p in holders(after, cid(1))], [None])


def conflict_cases():
    print("two already-published vgIds are never merged without sameAs")
    mod = load_builder()
    with tempfile.TemporaryDirectory() as d:
        before, led = build(mod, d, [])
        cand_vg = holders(before, cid(1))[0]["vgId"]
        led["assign"]["legis:7001"] = "vg-ga-p-000999"
        with open(os.path.join(d, "ledger.json"), "w") as f:
            json.dump(led, f)
        after, led = build(mod, d, [newcomer(1, 7001)])
        p = holders(after, cid(1))[0]
        check("the legislator id wins and the candidacy still follows",
              (p["vgId"], p["ids"]["rosterId"]), ("vg-ga-p-000999", "legis-7001"))
        check("the ledger is not rewritten", led["assign"]["peachfile:901"], cand_vg)
        check("no silent merge", led.get("merged", {}), {})
        check("the conflict is published for review",
              (p["provenance"]["vgId"]["confidence"], p["provenance"]["vgId"]["candidates"]),
              ("ambiguous", [cand_vg]))
        joined, led = build(mod, d, [newcomer(1, 7001)], xov={
            "peachfile:901": {"sameAs": "legis:7001", "_note": "checked"}})
        check("sameAs retires the candidate id onto the legislator's",
              led["merged"], {cand_vg: "vg-ga-p-000999"})
        check("and clears the flag",
              "vgId" in holders(joined, cid(1))[0]["provenance"], False)


def departed_cases():
    print("the rollover also drops members: their vgId and candidacies must survive it")
    mod = load_builder()
    old = "ocd-person/00000000-0000-4000-8000-000000000050"
    leaving = {"id": old, "legisGaGovId": 50, "name": "Dee Parting", "lastName": "Parting",
               "chamber": H, "district": 50}
    apply_identity_slots([leaving], {})
    # running for another office, so the ballot row carries their member id
    race = {"id": "ga-ltgov-2026", "level": "state-executive", "chamber": "Lieutenant Governor",
            "district": None, "cycle": 2026, "phases": {"primary": {"ballots": {"all": [
                {"id": "ltgov-dee", "name": "Dee Parting", "existingMemberId": old}]}}}}
    sessions = {"metadata": {"sessions": [{"id": 1033, "description": "2025-2026 Regular Session",
                                           "library": "20252026"}]},
                "sessions": {"1033": [{"id": 50, "first": "Dee", "last": "Parting",
                                       "chamber": "House", "district": 50}]}}
    pages = {"50": {"rosterId": old}}
    with tempfile.TemporaryDirectory() as d:
        before, _ = build(mod, d, [leaving], races=[race], sessions=sessions)
        vg = holders(before, "ltgov-dee")[0]["vgId"]
        after, led = build(mod, d, [], pages=pages, races=[race], sessions=sessions)
        got = holders(after, "ltgov-dee")
        check("a departed member keeps their vgId", [p["vgId"] for p in got], [vg])
        p = got[0]
        check("and is one former record, still joined on the roster id",
              (p["role"]["status"], p["ids"]["rosterId"], p["ids"]["legisGaGovId"]),
              ("former", old, 50))
        check("the candidacy stays on it", [c["candidateId"] for c in p["candidacies"]],
              ["ltgov-dee"])
        check("the legislator key is added to the ledger", led["assign"].get("legis:50"), vg)
        check("no second vgId was minted",
              sorted(set(led["assign"].values())), [vg])
        check("their page is still found for a redirect",
              officeholder_target("ltgov-dee", after["people"],
                                  {"ga-legislator": {old: "/ga-legislators/dee/"}}),
              "/ga-legislators/dee/")
        check("the validator agrees on ledger identity",
              V.ledger_identity_errors(after["people"], led["assign"]), [])
        _, led2 = build(mod, d, [], pages=pages, races=[race], sessions=sessions)
        check("a rebuild mints nothing", led2["assign"], led["assign"])


def departed_filing_cases():
    print("a departed member whose candidacy is joined only by their filing")
    mod = load_builder()
    old = "ocd-person/00000000-0000-4000-8000-000000000060"
    leaving = {"id": old, "legisGaGovId": 60, "name": "Fay Filer", "lastName": "Filer",
               "chamber": H, "district": 60}
    apply_identity_slots([leaving], {})
    # no existingMemberId: the reviewed filing is the only join while they are seated
    race = {"id": "ga-governor-2026", "level": "state-executive", "chamber": "Governor",
            "district": None, "cycle": 2026, "phases": {"primary": {"ballots": {"all": [
                {"id": "gov-fay", "name": "Fay Q. Filer"}]}}}}
    sessions = {"metadata": {"sessions": [{"id": 1033, "description": "2025-2026 Regular Session",
                                           "library": "20252026"}]},
                "sessions": {"1033": [{"id": 60, "first": "Fay", "last": "Filer",
                                       "chamber": "House", "district": 60}]}}
    pages = {"60": {"rosterId": old}}
    kw = {"races": [race], "sessions": sessions,
          "overrides": {"gov-fay": {"filerEntityId": "950"}},
          "xov": {old: {"peachfileFilerEntityId": "950"},
                  "peachfile:950": {"sameAs": old, "_note": "checked"}}}
    with tempfile.TemporaryDirectory() as d:
        # an earlier build left the filing on a second vgId
        with open(os.path.join(d, "ledger.json"), "w") as f:
            json.dump({"nextSeq": 3, "assign": {old: "vg-ga-p-000001",
                                                "peachfile:950": "vg-ga-p-000002"}}, f)
        before, _ = build(mod, d, [leaving], **kw)
        check("seated: the candidacy is on the member's vgId",
              [p["vgId"] for p in holders(before, "gov-fay")], ["vg-ga-p-000001"])
        after, led = build(mod, d, [], pages=pages, **kw)
        got = holders(after, "gov-fay")
        check("departed: it stays on that vgId", [p["vgId"] for p in got], ["vg-ga-p-000001"])
        check("the stale second id forwards to it",
              led.get("merged"), {"vg-ga-p-000002": "vg-ga-p-000001"})
        p = got[0]
        check("and the record is a former legislator, not a bare candidate",
              ((p["role"] or {}).get("status"), (p["role"] or {}).get("lastSession"),
               p["ids"]["rosterId"], p["ids"]["legisGaGovId"]),
              ("former", "2025-2026 Regular Session", old, 60))
        check("with the filing and candidacy",
              (p["ids"]["peachfileFilerEntityIds"], [c["candidateId"] for c in p["candidacies"]]),
              (["950"], ["gov-fay"]))
        check("the validator agrees on ledger identity",
              V.ledger_identity_errors(after["people"],
                                       {k: V.resolve(led["merged"], v)
                                        for k, v in led["assign"].items()}), [])


if __name__ == "__main__":
    link_cases()
    guard_cases()
    conflict_cases()
    departed_cases()
    departed_filing_cases()
    if failures:
        print("\nFAILED: %d check(s)" % len(failures))
        sys.exit(1)
    print("\nAll members-elect identity checks passed.")
