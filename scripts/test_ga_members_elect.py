#!/usr/bin/env python3
"""Offline tests for lib/ga_members_elect.py and the committed ga-members-elect.json.

The rollover side (apply_staged_names / cohort_check inside --new-biennium) is tested
end to end in test_ga_members_rollover.py.

Usage:
  python scripts/test_ga_members_elect.py
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import ga_members_elect as E  # noqa: E402

failures = []


def check(name, got, want):
    if got != want:
        failures.append("%s: got %r, want %r" % (name, got, want))


# --- proposed_name: the roster's "First Last" style -------------------------------------
for ballot, want in [
    ("Chris Dockery", ("Chris Dockery", "Chris", "Dockery")),
    ('Gary "Ward" Black Jr.', ("Ward Black", "Ward", "Black")),
    ('Mack "Dutch" Guest IV', ("Dutch Guest", "Dutch", "Guest")),
    ("Renita A Duncan", ("Renita Duncan", "Renita", "Duncan")),
    ("Bradley B. Anderson", ("Bradley Anderson", "Bradley", "Anderson")),
    ("Eric W. Lee, Sr.", ("Eric Lee", "Eric", "Lee")),
    ("Cynthia Starke-Jones", ("Cynthia Starke-Jones", "Cynthia", "Starke-Jones")),
    ("Elsie Cason Napier", ("Elsie Cason Napier", "Elsie", "Cason Napier")),
    ("Tremaine “Teddy” Reese", ("Teddy Reese", "Teddy", "Reese")),
]:
    check("proposed_name(%r)" % ballot, E.proposed_name(ballot), want)

# --- ballot_page_name: the page name is the ballot name ----------------------------------
for ballot, want in [
    ("Chris Dockery", ("Chris Dockery", "Chris", "Dockery")),
    ('Gary "Ward" Black Jr.', ('Gary "Ward" Black Jr.', "Gary", "Black")),
    ("Eric W. Lee, Sr.", ("Eric W. Lee, Sr.", "Eric", "Lee")),
    ("Elsie  Cason Napier ", ("Elsie Cason Napier", "Elsie", "Cason Napier")),
]:
    check("ballot_page_name(%r)" % ballot, E.ballot_page_name(ballot), want)

# --- build: classification ----------------------------------------------------------------
H, S = "House of Representatives", "Senate"


def member(gid, name, chamber, district, status=None):
    first, last = name.split(" ", 1)
    return {"id": "ocd-person/%d" % gid, "legisGaGovId": gid, "name": name,
            "firstName": first, "lastName": last, "chamber": chamber,
            "district": district, "status": status,
            "votegaUrl": "https://www.votega.org/ga-legislators/x-%d/" % gid}


def race(rid, chamber, district, winner=None, cycle=2026, runoff=None):
    r = {"id": rid, "chamber": chamber, "district": district, "cycle": cycle,
         "phases": {"general": {"electionDate": "2026-11-03"}}}
    if runoff:
        r["phases"]["runoff"] = {"electionDate": runoff}
    if winner:
        r["winner"] = {"name": winner[0], "candidateId": winner[1], "party": winner[2]}
    return r


MEMBERS = [member(1, "Ann Keep", H, 1), member(2, "Bo Mover", H, 2),
           member(3, "Cy Gone", S, 5), member(4, "Di Leaving", H, 3),
           member(5, "Ed Runoff", H, 4), member(6, "Flo Byname", H, 6),
           member(7, "Gus Resigned", H, 7, status="Resigned")]
RACES = [
    race("ga-house-1-2026", "Georgia House of Representatives", 1, ("Ann Keep", "c1", "Republican")),
    race("ga-senate-5-2026", "Georgia State Senate", 5, ("Bo Mover", "c2", "Democrat")),
    race("ga-house-2-2026", "Georgia House of Representatives", 2, ('Jo "Jojo" New', "c3", "Democrat")),
    race("ga-house-3-2026", "Georgia House of Representatives", 3, ("Kim Fresh", "c4", "Republican")),
    race("ga-house-4-2026", "Georgia House of Representatives", 4, runoff="2026-12-01"),
    race("ga-senate-9-2026", "Georgia State Senate", 9, ("Flo Byname", "c5", "Republican")),
    race("ga-house-7-2026", "Georgia House of Representatives", 7, ("Hal Next", "c6", "Republican")),
    race("ga-house-8-special-2026", "Georgia House of Representatives", 8, ("Ivy Special", "c7", "Democrat")),
    race("us-house-1-2026", "U.S. House", 1, ("Jay Fed", "c8", "Republican")),
    race("ga-house-1-2024", "Georgia House of Representatives", 1, ("Old Win", "c9", "Republican"), cycle=2024),
]
CROSSWALK = {"people": [
    {"ids": {"legisGaGovId": 1, "votegaCandidateIds": ["c1"]}},
    {"ids": {"legisGaGovId": 2, "votegaCandidateIds": ["c2"]}},
]}
doc = E.build(RACES, MEMBERS, CROSSWALK, 2027, generated_at="t")
seats = {(s["chamber"], s["district"]): s for s in doc["seats"]}
check("only 2026 GA general seats (no special, federal or old cycle)", len(doc["seats"]), 7)
check("metadata", (doc["metadata"]["biennium"], doc["metadata"]["takesOffice"]),
      ("2027_28", "2027-01-11"))
check("returning", seats[(H, 1)]["kind"], "returning")
check("returning has no expectedUrl (the URL is unchanged)", "expectedUrl" in seats[(H, 1)], False)
check("moving via the crosswalk", (seats[(S, 5)]["kind"], seats[(S, 5)]["from"]["district"]),
      ("moving", 2))
check("moving member's new URL", seats[(S, 5)]["expectedUrl"], "/ga-legislators/bo-mover-senate-5/")
check("moving succeeds the outgoing member", seats[(S, 5)]["succeeds"]["name"], "Cy Gone")
check("moving via a unique name match is marked",
      (seats[(S, 9)]["kind"], seats[(S, 9)].get("matchedBy")), ("moving", "name"))
new = seats[(H, 2)]
check("new member is named as on the ballot, approved",
      (new["kind"], new["name"], new["lastName"], new["nameApproved"]),
      ("new", 'Jo "Jojo" New', "New", True))
check("new member's URL", new["expectedUrl"], "/ga-legislators/jo-jojo-new-house-2/")
check("party normalized", new["party"], "Democratic")
check("new member succeeds whoever holds the seat", new["succeeds"]["name"], "Bo Mover")
check("pending runoff", (seats[(H, 4)]["kind"], seats[(H, 4)]["runoffDate"]), ("pending", "2026-12-01"))
check("a departed member is not the seat's holder", "succeeds" in seats[(H, 7)], False)
check("counts", doc["metadata"]["counts"],
      {"returning": 1, "moving": 2, "new": 3, "pending": 1})
check("no names await approval", doc["metadata"]["namesAwaitingApproval"], 0)

# A hand-edited name survives a rebuild; an unedited one follows the ballot.
prev = {"seats": [dict(new, name="Jo New", firstName="Jo", lastName="New"),
                  dict(seats[(H, 3)])]}
again = {(s["chamber"], s["district"]): s for s in E.build(RACES, MEMBERS, CROSSWALK, 2027,
                                                          previous=prev)["seats"]}
check("a hand-edited name is kept on rebuild",
      (again[(H, 2)]["name"], again[(H, 2)]["expectedUrl"]),
      ("Jo New", "/ga-legislators/jo-new-house-2/"))
check("an unedited name follows the ballot", again[(H, 3)]["name"], "Kim Fresh")

# --- incoming: the staged profile data a rebuild must never overwrite -------------------------
check("every new row has an incoming object",
      [s.get("incoming") for s in doc["seats"] if s["kind"] == "new"], [{}, {}, {}])
check("other rows have none",
      [s for s in doc["seats"] if s["kind"] != "new" and "incoming" in s], [])
INC = {"birthDate": "1980-05-02", "birthDateSource": "https://ballotpedia.org/Jo_New",
       "ballotpediaId": "Jo_New", "ballotpediaIdSource": "https://ballotpedia.org/Jo_New"}
staged = {"seats": [dict(new, incoming=INC)]}
rebuilt = {(s["chamber"], s["district"]): s
           for s in E.build(RACES, MEMBERS, CROSSWALK, 2027, previous=staged)["seats"]}
check("incoming survives a rebuild", rebuilt[(H, 2)].get("incoming"), INC)
check("incoming follows the candidate, not the seat", rebuilt[(H, 3)].get("incoming"), {})
linked = {"people": CROSSWALK["people"]
          + [{"ids": {"legisGaGovId": 4, "votegaCandidateIds": ["c3"]}}]}
flipped = {(s["chamber"], s["district"]): s
           for s in E.build(RACES, MEMBERS, linked, 2027, previous=staged)["seats"]}
check("incoming is kept when the row stops being new",
      (flipped[(H, 2)]["kind"], flipped[(H, 2)].get("incoming")), ("moving", INC))


def bad(incoming, chamber=H):
    row = {"chamber": chamber, "district": 2, "kind": "new", "candidateId": "c3",
           "incoming": incoming}
    return E.incoming_errors({"metadata": {"takesOffice": "2027-01-11"}, "seats": [row]})


SRC = "https://example.org/bio"
check("a sourced birth date and Ballotpedia id pass", bad(INC), [])
check("a sourced birth year passes", bad({"birthYear": 1980, "birthYearSource": SRC}), [])
check("an empty object passes", bad({}), [])
for label, inc, chamber in [
    ("a birth date with no source", {"birthDate": "1980-05-02"}, H),
    ("a birth year with no source", {"birthYear": 1980}, H),
    ("a Ballotpedia id with no source", {"ballotpediaId": "Jo_New"}, H),
    ("a source with no value", {"birthDateSource": SRC}, H),
    ("a source that is not a URL", {"birthYear": 1980, "birthYearSource": "a flyer"}, H),
    ("a non-ISO date", {"birthDate": "5/2/1980", "birthDateSource": SRC}, H),
    ("an impossible date", {"birthDate": "1980-02-30", "birthDateSource": SRC}, H),
    ("a year as text", {"birthYear": "1980", "birthYearSource": SRC}, H),
    ("both a date and a year", {"birthDate": "1980-05-02", "birthDateSource": SRC,
                                "birthYear": 1980, "birthYearSource": SRC}, H),
    ("too young for the House (21)", {"birthDate": "2010-01-01", "birthDateSource": SRC}, H),
    ("too young for the Senate (25)", {"birthYear": 2004, "birthYearSource": SRC}, S),
    ("an implausibly old year", {"birthYear": 1890, "birthYearSource": SRC}, H),
    ("a Ballotpedia URL instead of the page title",
     {"ballotpediaId": SRC, "ballotpediaIdSource": SRC}, H),
    ("a field legis.ga.gov supplies", {"phone": "404-555-0100"}, H),
]:
    check("rejected: " + label, len(bad(inc, chamber)) > 0, True)
twice = {"metadata": {"takesOffice": "2027-01-11"}, "seats": [
    {"chamber": H, "district": d, "kind": "new", "candidateId": "c%d" % d,
     "incoming": {"ballotpediaId": "Same", "ballotpediaIdSource": SRC}} for d in (1, 2)]}
check("one Ballotpedia page cannot be two people", len(E.incoming_errors(twice)) > 0, True)

# --- dates and page views -----------------------------------------------------------------
before, on = datetime.date(2027, 1, 10), datetime.date(2027, 1, 11)
check("in effect before the convening date", E.in_effect(doc, before), True)
check("not in effect on it", E.in_effect(doc, on), False)
check("not in effect without a file", E.in_effect(None, before), False)
check("takes-office line for a new member",
      E.candidate_takes_office(doc, "c3", before),
      {"date": "2027-01-11", "dateLabel": "January 11, 2027",
       "office": "State Representative for House District 2"})
check("no takes-office line for a moving member (their page redirects)",
      E.candidate_takes_office(doc, "c2", before), None)
check("no takes-office line once in office", E.candidate_takes_office(doc, "c3", on), None)
view = E.page_view(doc, {"candidate": {"c3": "/candidates/jojo-new/"},
                         "ga-legislator": {"ocd-person/2": "/ga-legislators/bo-mover-house-2/"}},
                   before)
rows = {(g["chamber"], r["district"]): r for g in view["groups"] for r in g["rows"]}
check("view lists only seats that change", view["changing"], 6)
check("Senate first", [g["chamber"] for g in view["groups"]], [S, H])
check("new member links to the candidate page",
      (rows[(H, 2)]["url"], rows[(H, 2)]["note"]),
      ("/candidates/jojo-new/", "New member · succeeds Bo Mover"))
check("moving member links to their legislator page",
      (rows[(S, 5)]["url"], rows[(S, 5)]["note"]),
      ("/ga-legislators/bo-mover-house-2/", "Moves from House District 2 · succeeds Cy Gone"))
check("pending seat", (rows[(H, 4)]["name"], rows[(H, 4)]["note"]),
      ("To be decided", "Runoff December 1, 2026 · now held by Ed Runoff"))
check("view is empty once in office", E.page_view(doc, {}, on), {})

# --- the committed file -------------------------------------------------------------------
committed = E.load()
if committed is not None:
    cs = committed.get("seats") or []
    keys = [(s["chamber"], s["district"]) for s in cs]
    check("committed: one row per seat", len(keys), len(set(keys)))
    check("committed: 56 Senate + 180 House seats",
          (sum(1 for k in keys if k[0] == S), sum(1 for k in keys if k[0] == H)), (56, 180))
    check("committed: known kinds", {s["kind"] for s in cs} <= {"returning", "moving", "new", "pending"},
          True)
    check("committed: every new member has a name and URL",
          [s["district"] for s in cs if s["kind"] == "new"
           and not (s.get("name") and s.get("lastName") and s.get("expectedUrl"))], [])
    check("committed: every new row has an incoming object",
          [s["district"] for s in cs if s["kind"] == "new"
           and not isinstance(s.get("incoming"), dict)], [])
    check("committed: staged profile data is well formed and sourced",
          E.incoming_errors(committed), [])
    check("committed: approved names are flagged booleans",
          {type(s.get("nameApproved")) for s in cs if s["kind"] == "new"} <= {bool}, True)

for staged, last, full in [("Lee", "Lee, Sr.", "Eric W. Lee, Sr."), ("Black", "Black, Jr.", "Gary Black, Jr."),
                           ("Guest", "Guest IV", "Mack Guest IV"), ("Jones", "Jones II", "Harold Jones II")]:
    check("suffix in legis lastName: %s" % last, E._same_surname(staged, last, full), True)
check("suffix does not excuse another surname", E._same_surname("Lee", "Ashlee, Sr.", "Jo Ashlee, Sr."), False)

if failures:
    print("FAIL (%d):" % len(failures))
    for f in failures:
        print("  " + f)
    sys.exit(1)
print("ok")
