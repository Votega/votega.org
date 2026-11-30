#!/usr/bin/env python3
"""Offline checks for lib/hold_end_reasons.propose (the rollover end-reason helper).

A toy House of six seats covers each case: re-elected (no suggestion), lost the primary,
lost the general, retired, withdrew, moved chambers without a crosswalk candidacy, and a
pending runoff. Then the real data must produce a suggestion for every outgoing member,
and a draft still marked _suggested must be refused by the overrides check.
Stdlib only, no network.

Usage: python scripts/test_hold_end_reasons.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.hold_end_reasons import propose  # noqa: E402
from lib.seat_holds import overrides_errors  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


H = "House of Representatives"
MEMBERS = [{"id": f"m{g}", "legisGaGovId": g, "name": f"Member {g}", "chamber": H, "district": g}
           for g in range(1, 8)]
HOLDS = [{"seatId": f"ga-house-{g}@2021", "ids": {"legisGaGovId": g}, "end": None} for g in range(1, 8)]


def race(d, winner=None, runoff=False):
    r = {"id": f"ga-house-{d}-2026", "chamber": "Georgia House of Representatives", "district": d,
         "cycle": 2026, "phases": {"primary": {}, "general": {}}}
    if runoff:
        r["phases"]["runoff"] = {"electionDate": "2026-12-01"}
    if winner:
        r["winner"] = {"name": winner, "candidateId": f"ga-house-{d}-2026-w"}
    return r


def cand(d, phases, party="Republican", **kw):
    return {"raceId": f"ga-house-{d}-2026", "candidateId": f"ga-house-{d}-2026-x", "cycle": 2026,
            "party": party, "phases": phases, "withdrawn": False, "disqualified": False, **kw}


def succ(g):
    return {"name": f"Member {g}", "memberId": f"m{g}"}


RACES = [race(1, "Member 1"), race(2, "New A"), race(3, "New B"), race(4, "New C"),
         race(5, "New D"), race(6, "Member 7"), race(7, "New E"), race(8, runoff=True)]
RACES[0]["winner"]["candidateId"] = "ga-house-1-2026-x"
MEMBERS.append({"id": "m8", "legisGaGovId": 8, "name": "Member 8", "chamber": H, "district": 8})
HOLDS.append({"seatId": "ga-house-8@2021", "ids": {"legisGaGovId": 8}, "end": None})
PEOPLE = [
    {"vgId": "v1", "ids": {"legisGaGovId": 1}, "candidacies": [cand(1, ["primary", "general"])]},
    {"vgId": "v2", "ids": {"legisGaGovId": 2, "ballotpediaId": "Member_2"},
     "candidacies": [cand(2, ["primary"], party="Democrat")]},
    {"vgId": "v3", "ids": {"legisGaGovId": 3}, "candidacies": [cand(3, ["primary", "general"])]},
    {"vgId": "v4", "ids": {"legisGaGovId": 4}, "candidacies": []},
    {"vgId": "v5", "ids": {"legisGaGovId": 5}, "candidacies": [cand(5, ["primary"], withdrawn=True)]},
    {"vgId": "v6", "ids": {"legisGaGovId": 6}, "candidacies": []},
    {"vgId": "v7", "ids": {"legisGaGovId": 7}, "candidacies": []},   # moved from HD 7 to HD 6
    {"vgId": "v8", "ids": {"legisGaGovId": 8}, "candidacies": [cand(8, ["primary", "general", "runoff"])]},
]
SEATS = [
    {"chamber": H, "district": 1, "raceId": "ga-house-1-2026", "kind": "returning", "legisGaGovId": 1},
    {"chamber": H, "district": 2, "raceId": "ga-house-2-2026", "kind": "new", "succeeds": succ(2)},
    {"chamber": H, "district": 3, "raceId": "ga-house-3-2026", "kind": "new", "succeeds": succ(3)},
    {"chamber": H, "district": 4, "raceId": "ga-house-4-2026", "kind": "new", "succeeds": succ(4)},
    {"chamber": H, "district": 5, "raceId": "ga-house-5-2026", "kind": "new", "succeeds": succ(5)},
    {"chamber": H, "district": 6, "raceId": "ga-house-6-2026", "kind": "moving", "legisGaGovId": 7,
     "from": {"chamber": H, "district": 7}, "succeeds": succ(6)},
    {"chamber": H, "district": 7, "raceId": "ga-house-7-2026", "kind": "new", "succeeds": succ(7)},
    {"chamber": H, "district": 8, "raceId": "ga-house-8-2026", "kind": "pending", "succeeds": succ(8)},
]

print("toy House")
got, unmatched = propose(SEATS, PEOPLE, MEMBERS, HOLDS, RACES, 2026)
by = {s["legisGaGovId"]: s for s in got}
check("re-elected member gets no suggestion", 1 in by, False)
check("every open hold accounted for", unmatched, [])
check("lost primary", (by[2]["endedBy"], by[2]["phase"]), ("lost", "primary"))
check("primary wording names the party", "Democratic primary" in by[2]["basis"], True)
check("lost primary cites the primary page and Ballotpedia", by[2]["draft"]["_sources"],
      ["https://votega.org/ga-primary-results/", "https://ballotpedia.org/Member_2"])
check("lost general", (by[3]["endedBy"], by[3]["phase"]), ("lost", "general"))
check("retired", by[4]["endedBy"], "did-not-run")
check("withdrew is did-not-run, flagged", (by[5]["endedBy"], bool(by[5]["review"])), ("did-not-run", True))
check("seat lost to a mover: the outgoing member did not run", by[6]["endedBy"], "did-not-run")
check("mover's old seat: did-not-run, destination shown",
      (by[7]["endedBy"], [e["race"] for e in by[7]["elsewhere"]]), ("did-not-run", ["HD 6"]))
check("runoff pending: no reason, no draft", (by[8]["endedBy"], by[8]["status"], "draft" in by[8]),
      (None, "awaiting-runoff", False))
check("draft carries the seat and the mark", (by[3]["draft"]["seatId"], by[3]["draft"]["_suggested"]),
      ("ga-house-3@2021", True))
check("a hold with no seat row is reported",
      [h["seatId"] for h in propose(SEATS[:1], PEOPLE, MEMBERS[:2], HOLDS[:2], RACES, 2026)[1]],
      ["ga-house-2@2021"])

print("overrides check")
errs = overrides_errors([by[3]["draft"]])
check("a _suggested draft is refused", any("_suggested" in e for e in errs), True)
clean = {k: v for k, v in by[3]["draft"].items() if k != "_suggested"}
check("the same entry without the mark passes", overrides_errors([clean]), [])

print("committed data")
import propose_hold_end_reasons as P  # noqa: E402
real, real_unmatched = P.gather(2027)
check("no open hold unaccounted for", real_unmatched, [])
check("every suggestion is from the list or awaiting a runoff",
      all(s["endedBy"] in ("lost", "did-not-run") or s["status"] == "awaiting-runoff" for s in real), True)
check("no suggestion is term-limited (no GA term limits)",
      any(s["endedBy"] == "term-limited" for s in real), False)

if failures:
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1)
print("\nall passed")
