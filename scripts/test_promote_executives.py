#!/usr/bin/env python3
"""promote_executives.py hands an office over without losing anyone's history or id.

Fixture cases, then a rehearsal of every handover still staged in the committed data, run
through the real crosswalk builder into a temp dir. Once nothing is staged the rehearsal has
nothing to do and says so. Stdlib only, no network.

Run: python scripts/test_promote_executives.py
"""
import copy
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(os.path.dirname(HERE))

import build_id_crosswalk as B  # noqa: E402
import promote_executives as P  # noqa: E402
import validate_id_crosswalk as V  # noqa: E402
from lib.ga_governors import timeline  # noqa: E402
from lib.ga_identity import executive_keys, executives_on_file  # noqa: E402
from lib.seat_holds import derive_executive_holds, holds_errors  # noqa: E402

failures = []
OVER = date(2027, 1, 11)


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def refused(*a, **k):
    try:
        P.promote(*a, **k)
    except P.PromoteError as e:
        return str(e)
    return None


def fixture():
    people = {"metadata": {"updatedAt": "2026-12-20", "termCycle": "2023–2027"},
              "officials": [{"id": "exec:old", "officeId": "ga-governor", "name": "Old Gov", "phone": "1",
                             "email": "x", "termStartYear": 2019},
                            {"id": "exec:stay", "officeId": "ga-psc-1", "name": "Stays"}],
              "incoming": [{"id": "exec:new", "officeId": "ga-governor", "name": "New Gov",
                            "electTitle": "Governor-elect", "phone": "1", "termStartYear": 2027}],
              "former": []}
    seats = {"seats": [
        {"id": "ga-governor", "title": "Governor", "holders": [
            {"execId": "exec:new", "name": "New Gov", "party": "D", "start": "2027-01-11",
             "startBasis": "term-rule", "end": None, "endedBy": None, "provisional": True,
             "note": "Won. Staged until the swearing-in; x.", "source": "s"},
            {"execId": "exec:old", "start": None, "end": "2027-01-11", "endedBy": "term-limited",
             "endBasis": "term-rule", "source": "s"}]},
        {"id": "ga-psc-1", "title": "PSC", "holders": [
            {"execId": "exec:stay", "start": None, "end": None, "endedBy": None}]}]}
    return people, seats


def fixture_cases():
    print("one handover")
    people, seats = fixture()
    before = copy.deepcopy((people, seats))
    p, s = P.promote(people, seats, ["ga-governor"], OVER)
    check("inputs are not changed", (people, seats) == before, True)
    check("the winner takes the same place in the list", [o["id"] for o in p["officials"]],
          ["exec:new", "exec:stay"])
    check("the '-elect' title is dropped", "electTitle" in p["officials"][0], False)
    check("nobody is left incoming", p["incoming"], [])
    check("the outgoing official is kept, without contact details", p["former"],
          [{"id": "exec:old", "officeId": "ga-governor", "name": "Old Gov", "termStartYear": 2019,
            "leftOffice": "2027-01-11"}])
    new, old = s["seats"][0]["holders"]
    check("the stub fields are dropped", [k for k in ("provisional", "name", "party") if k in new], [])
    check("start equals the predecessor's end", (new["start"], old["end"]), ("2027-01-11",) * 2)
    check("a new Governor starts a new term cycle", p["metadata"]["termCycle"], "2027–2031")

    p, s = P.promote(people, seats, ["ga-governor"], date(2027, 1, 13), "2027-01-12", "https://x")
    new, old = s["seats"][0]["holders"]
    check("an oath on another day moves both sides",
          (new["start"], old["end"], new["startBasis"], old["endBasis"], p["former"][0]["leftOffice"]),
          ("2027-01-12", "2027-01-12", "reported", "reported", "2027-01-12"))

    print("refusals")
    check("before the start date", "does not take office until" in
          (refused(people, seats, ["ga-governor"], date(2027, 1, 10)) or ""), True)
    check("an office with nobody staged", "no incoming" in
          (refused(people, seats, ["ga-psc-1"], OVER) or ""), True)
    check("an unknown office", "not a statewide seat" in (refused(people, seats, ["ga-x"], OVER) or ""), True)
    check("a second run", "no incoming" in (refused(p, s, ["ga-governor"], OVER) or ""), True)


def crosswalk(people, d):
    """(people by vgId, ledger) from the real builder, writing only to `d`."""
    exec_file = os.path.join(d, "exec.json")
    with open(exec_file, "w", encoding="utf-8") as f:
        json.dump(people, f)
    saved = B.EXECUTIVE_FILE, B.LEDGER_FILE, B.OUTPUT_FILE
    ledger = os.path.join(d, "ledger.json")
    with open(ledger, "w", encoding="utf-8") as f:
        json.dump(load(saved[1]), f)
    B.EXECUTIVE_FILE, B.LEDGER_FILE, B.OUTPUT_FILE = exec_file, ledger, os.path.join(d, "out.json")
    try:
        with redirect_stdout(io.StringIO()):
            B.main()
        return load(B.OUTPUT_FILE)["people"], load(ledger)
    finally:
        B.EXECUTIVE_FILE, B.LEDGER_FILE, B.OUTPUT_FILE = saved


def rehearsal():
    people, seats = load(P.PEOPLE_FILE), load(P.SEATS_FILE)
    staged = P.staged_offices(seats)
    check("every staged seat has a prepared record, and no others",
          sorted(r["officeId"] for r in people.get("incoming") or []), sorted(staged))
    if not staged:
        print("  (no handover is staged; nothing to rehearse)")
        return
    print(f"rehearsal: {len(staged)} staged handover(s)")
    stubs = {s["id"]: s["holders"][0] for s in seats["seats"] if s["id"] in staged}
    for r in people["incoming"]:
        h = stubs[r["officeId"]]
        check(f"{r['name']}: record and seat agree",
              (r["id"], r["name"], r["electedCandidateId"], r.get("legacyRosterId"), r["party"][0]),
              (h["execId"], h["name"], h["candidateId"], h.get("legacyRosterId"), h["party"]))
    today = date.fromisoformat(max(h["start"] for h in stubs.values()))
    new_people, new_seats = P.promote(people, seats, staged, today)
    check("still one official per seat", sorted(o["officeId"] for o in new_people["officials"]),
          sorted(s["id"] for s in seats["seats"]))

    with tempfile.TemporaryDirectory() as d0, tempfile.TemporaryDirectory() as d1:
        was, led0 = crosswalk(people, d0)
        now, led = crosswalk(new_people, d1)
    vg_was = {p["ids"]["executiveId"]: p["vgId"] for p in was if p["ids"].get("executiveId")}
    by_exec = {p["ids"]["executiveId"]: p for p in now if p["ids"].get("executiveId")}
    for h in stubs.values():
        p = by_exec[h["execId"]]
        check(f"{h['name']} keeps the candidate vgId and candidacy",
              (p["vgId"], h["candidateId"] in p["ids"]["votegaCandidateIds"], bool(p["candidacies"])),
              (h["vgId"], True, True))
        check(f"{h['name']} is one person",
              sum(1 for q in now if h["candidateId"] in q["ids"]["votegaCandidateIds"]), 1)
    gone = [o["id"] for o in new_people["former"]]
    check("every past official keeps a record marked former, under the same vgId",
          [(by_exec[g]["vgId"], by_exec[g]["role"]["status"]) for g in gone],
          [(vg_was[g], "former") for g in gone])
    check("sitting officials are not marked former",
          {by_exec[o["id"]]["role"]["status"] for o in new_people["officials"]}, {None})
    check("no vgId is minted", led["nextSeq"] if "nextSeq" in led else len(set(led["assign"].values())),
          led0["nextSeq"] if "nextSeq" in led0 else len(set(led0["assign"].values())))
    check("no published vgId disappears", {p["vgId"] for p in was} - {p["vgId"] for p in now}, set())
    check("the crosswalk validator agrees", V.ledger_identity_errors(now, led["assign"]), [])

    def vgid(o):
        return next((led["assign"][k] for k in executive_keys(
            o.get("legacyRosterId"), o.get("legisGaGovId"), o["id"]) if k in led["assign"]), None)

    def doc(ppl, sts):
        hs = derive_executive_holds(sts, executives_on_file(ppl), vgid)
        return {"metadata": {"count": len(hs)}, "holds": hs}
    registry = load("assets/data/seats.json")
    before, after = doc(people, seats), doc(new_people, new_seats)
    check("seat history builds, keeps every hold and passes its checks",
          (len(after["holds"]), any(h.get("provisional") for h in after["holds"]),
           holds_errors(after, registry, previous=before)), (len(before["holds"]), False, []))
    moved = doc(*P.promote(people, seats, staged, date(2027, 2, 1), "2027-01-13"))
    check("a corrected oath date is accepted while the handover is staged",
          holds_errors(moved, registry, previous=before), [])
    check("...but not once it has happened", bool(holds_errors(moved, registry, previous=after)), True)
    if "ga-governor" in staged:
        check("executive orders see both governors", [t["name"] for t in timeline(new_seats, new_people)][-2:],
              ["Brian P. Kemp", "Keisha Lance Bottoms"])


fixture_cases()
rehearsal()
if failures:
    print(f"\n{len(failures)} failure(s): {failures}")
    sys.exit(1)
print("\nAll promotion checks passed.")
