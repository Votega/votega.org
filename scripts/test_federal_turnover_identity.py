#!/usr/bin/env python3
"""Nobody changes vgId when a new Congress is seated.

On 3 January current-members.json drops the members who left and gains the new ones, days
before their FEC ids are published and while a state legislator among them is still on
ga-members.json. build_id_crosswalk.py must keep every published vgId through that:

  * a departed member becomes a `former` record, read from the frozen delegation
    (assets/data/federal-congresses/<slug>/), and keeps their candidacies;
  * a newcomer takes the vgId their winning candidacy published (races.json `winner`);
  * a state legislator who moves to Congress is one record, not two.

End to end through build_id_crosswalk.main() and the validator's identity checks. No
network, temp dirs.

Run: python scripts/test_federal_turnover_identity.py
"""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import validate_id_crosswalk as V  # noqa: E402
from lib.ga_identity import apply_identity_slots  # noqa: E402

failures = []
H = "House of Representatives"
CLARK_OCD = "ocd-person/00000000-0000-4000-8000-000000000070"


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


def fed(bio, last, district, first="Pat"):
    return {"bioguideId": bio, "state": "Georgia", "name": f"{last}, {first}", "firstName": first,
            "lastName": last, "district": district, "partyName": "Republican",
            "terms": {"item": [{"chamber": H, "startYear": 2025}]}}


# the 119th delegation: one runs for the Senate, one just leaves, one ran again and lost
COLLIE = fed("C000001", "Collie", 10)
LOUD = fed("L000001", "Loud", 11)
BLAIR = fed("B000001", "Blair", 13)
OLD = [COLLIE, LOUD, BLAIR]
# the 120th: a first-time candidate and a state representative
KING = fed("K000001", "King", 1, "Jim")
CLARK = fed("C000002", "Clark", 13, "Jasmine")
NEW = [KING, CLARK]


def state_rep():
    m = {"id": CLARK_OCD, "legisGaGovId": 70, "name": "Jasmine Clark", "firstName": "Jasmine",
         "lastName": "Clark", "chamber": H, "district": 108}
    apply_identity_slots([m], {})
    return m


def race(rid, chamber, district, cands, winner=None):
    r = {"id": rid, "level": "federal", "chamber": chamber, "district": district, "cycle": 2026,
         "phases": {"general": {"ballots": {"all": cands}}}}
    if winner:
        r["winner"] = {"candidateId": winner,
                       "name": next(c["name"] for c in cands if c["id"] == winner)}
    return r


RACES = [
    race("senate-2026", "U.S. Senate", None, [
        {"id": "sen-collie", "name": "Pat Collie", "existingMemberId": "C000001",
         "fecCandidateId": "S1"}]),
    race("ga-01-2026", "U.S. House", 1,
         [{"id": "ga1-king", "name": 'James "Jim" King', "fecCandidateId": "H4"}], "ga1-king"),
    race("ga-13-special-2026", "U.S. House", 13,
         [{"id": "ga13-blair", "name": "Dr. Pat Blair", "fecCandidateId": "H3"}], "ga13-blair"),
    race("ga-13-2026", "U.S. House", 13,
         [{"id": "ga13-clark", "name": "Jasmine Clark", "existingMemberId": CLARK_OCD,
           "fecCandidateId": "H7"}], "ga13-clark"),
]
FEC_BEFORE = {"C000001": ["H1", "S1"], "L000001": ["H2"]}
SESSIONS = {"metadata": {"sessions": [{"id": 1033, "description": "2025-2026 Regular Session",
                                       "library": "20252026"}]},
            "sessions": {"1033": [{"id": 70, "first": "Jasmine", "last": "Clark",
                                   "chamber": "House", "district": 108}]}}
# an earlier build left Blair's filing on a second vgId
STALE = {"nextSeq": 2, "assign": {"fec:H3": "vg-ga-p-000001"}}
XOV = {"fec:H3": {"sameAs": "B000001", "_note": "checked"}}


def build(mod, d, federal, members=(), frozen=(), by_bio=None, races=RACES, pages=None, xov=XOV):
    fec = {"candidates": {f: {"office": f[0]} for f in ("H1", "H2", "H3", "H4", "H7", "S1")},
           "byBioguideIdAll": by_bio or {}}
    files = {
        "MEMBERS_FILE": {"members": list(members)},
        "FEDERAL_FILE": {"members": list(federal)},
        "EXECUTIVE_FILE": {"officials": []},
        "FINANCE_FILE": {"filers": {}, "bySeat": {}, "byOffice": {}},
        "FEC_FILE": fec,
        "RACES_FILE": {"races": races},
        "OVERRIDES_FILE": {},
        "XWALK_OVERRIDES_FILE": xov,
        "SESSIONS_SNAPSHOT_FILE": SESSIONS,
        "LEGISLATOR_PAGES_FILE": {"people": pages or {}},
    }
    for attr, obj in files.items():
        p = os.path.join(d, attr + ".json")
        with open(p, "w") as f:
            json.dump(obj, f)
        setattr(mod, attr, p)
    root = os.path.join(d, "frozen")
    if frozen:
        os.makedirs(os.path.join(root, "119th"), exist_ok=True)
        for name, obj in (("freeze.json", {"slug": "119th", "kind": "final"}),
                          ("current-members.json", {"members": list(frozen)})):
            with open(os.path.join(root, "119th", name), "w") as f:
                json.dump(obj, f)
    mod.FROZEN_FEDERAL_ROOT = root
    mod.LEDGER_FILE = os.path.join(d, "ledger.json")
    mod.OUTPUT_FILE = os.path.join(d, "out.json")
    mod.main()
    with open(mod.OUTPUT_FILE) as f:
        out = json.load(f)
    with open(mod.LEDGER_FILE) as f:
        led = json.load(f)
    return out, led


def holders(out, candidate_id):
    return [p for p in out["people"] if candidate_id in p["ids"]["votegaCandidateIds"]]


def person(out, bio):
    return [p for p in out["people"] if p["ids"]["bioguideId"] == bio]


def kept(before, after, led):
    merged = led.get("merged", {})
    live = {p["vgId"] for p in after["people"]}
    return sorted(p["vgId"] for p in before["people"]
                  if p["vgId"] and V.resolve(merged, p["vgId"]) not in live)


def identity_errors(out, led):
    merged = led.get("merged", {})
    return V.ledger_identity_errors(out["people"],
                                    {k: V.resolve(merged, v) for k, v in led["assign"].items()})


def turnover_cases():
    print("a new Congress keeps every published vgId")
    mod = load_builder()
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "ledger.json"), "w") as f:
            json.dump(STALE, f)
        before, _ = build(mod, d, OLD, [state_rep()], by_bio=FEC_BEFORE)
        cands = ("sen-collie", "ga1-king", "ga13-blair", "ga13-clark")
        vg0 = {c: holders(before, c)[0]["vgId"] for c in cands}
        vg_loud = person(before, "L000001")[0]["vgId"]

        # 3 January: new roster, no FEC mapping for anyone yet, the state seat not rolled over
        after, led = build(mod, d, NEW, [state_rep()], frozen=OLD)
        check("no published vgId is lost", kept(before, after, led), [])
        merged = led.get("merged", {})
        for c in cands:
            check(f"{c}: on one record, on its vgId",
                  [p["vgId"] for p in holders(after, c)], [V.resolve(merged, vg0[c])])
        check("the validator agrees on ledger identity", identity_errors(after, led), [])
        check("every input is accounted for",
              V.unaccounted_inputs(after["people"], [state_rep()], NEW, set(cands)), [])
        check("one vgId per record", len({p["vgId"] for p in after["people"]}), len(after["people"]))

        for bio, who in (("C000001", "running elsewhere"), ("L000001", "leaving"),
                         ("B000001", "joined by filing")):
            role = person(after, bio)[0]["role"] or {}
            check(f"departed, {who}: a former federal record",
                  (role.get("level"), role.get("status"), role.get("lastCongress")),
                  ("federal", "former", "119th"))
        check("departed with no candidacy keeps the officeholder vgId",
              person(after, "L000001")[0]["vgId"], vg_loud)
        check("departed candidate keeps the filing of the candidacy",
              person(after, "C000001")[0]["ids"]["fecCandidateIds"], ["S1"])

        king = person(after, "K000001")
        check("a newcomer takes the candidacy's vgId",
              [(p["vgId"], p["role"]["status"], p["ids"]["votegaCandidateIds"],
                p["ids"]["fecCandidateIds"]) for p in king],
              [(vg0["ga1-king"], None, ["ga1-king"], ["H4"])])
        check("and the ledger now knows the bioguide", led["assign"].get("K000001"), vg0["ga1-king"])

        clark = person(after, "C000002")
        check("a state legislator moving up is one record on their vgId",
              [(p["vgId"], p["role"]["level"], p["ids"]["rosterId"], p["ids"]["legisGaGovId"],
                p["ids"]["votegaCandidateIds"]) for p in clark],
              [(vg0["ga13-clark"], "federal", CLARK_OCD, 70, ["ga13-clark"])])

        again, led2 = build(mod, d, NEW, [state_rep()], frozen=OLD)
        check("a rebuild mints and merges nothing", (led2["assign"], led2.get("merged")),
              (led["assign"], led.get("merged")))
        # the FEC mapping is published a week or two later
        late, led3 = build(mod, d, NEW, [state_rep()], frozen=OLD,
                           by_bio={"K000001": ["H4"], "C000002": ["H7"]})
        check("the late FEC mapping moves nobody", kept(after, late, led3), [])
        check("and mints nothing", led3["assign"], led["assign"])

        # 11 January: the General Assembly rolls over too
        rolled, led4 = build(mod, d, NEW, [], frozen=OLD, pages={"70": {"rosterId": CLARK_OCD}})
        check("after the state rollover: still one federal record",
              [(p["vgId"], p["role"]["level"], p["role"]["status"], p["ids"]["rosterId"],
                p["ids"]["votegaCandidateIds"]) for p in person(rolled, "C000002")],
              [(vg0["ga13-clark"], "federal", None, CLARK_OCD, ["ga13-clark"])])
        check("and nothing lost", kept(after, rolled, led4), [])
        check("with the validator satisfied", identity_errors(rolled, led4), [])


def guard_cases():
    print("no loose matching, no silent merge")
    mod = load_builder()
    with tempfile.TemporaryDirectory() as d:
        before, _ = build(mod, d, [], xov={})
        other = fed("Z000001", "Other", 1)
        after, led = build(mod, d, [other], xov={})
        check("a different surname in the won seat does not take the candidacy",
              [p["ids"]["bioguideId"] for p in holders(after, "ga1-king")], [None])
    with tempfile.TemporaryDirectory() as d:
        before, _ = build(mod, d, [], xov={})
        won = holders(before, "ga1-king")[0]["vgId"]
        with open(os.path.join(d, "ledger.json")) as f:
            led = json.load(f)
        led["assign"]["fec:H9"] = "vg-ga-p-000999"
        with open(os.path.join(d, "ledger.json"), "w") as f:
            json.dump(led, f)
        after, led = build(mod, d, [KING], by_bio={"K000001": ["H9"]}, xov={})
        p = person(after, "K000001")[0]
        check("two published vgIds: the winning candidacy's is used", p["vgId"], won)
        check("nothing is merged", led.get("merged", {}), {})
        check("and the other is flagged for a sameAs",
              ((p["provenance"].get("vgId") or {}).get("confidence"),
               (p["provenance"].get("vgId") or {}).get("candidates")),
              ("ambiguous", ["vg-ga-p-000999"]))


def seated_same_as_cases():
    print("a sameAs applies even when the ballot row already names the member")
    mod = load_builder()
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "ledger.json"), "w") as f:
            json.dump({"nextSeq": 3, "assign": {"fec:H3": "vg-ga-p-000001",
                                                "B000001": "vg-ga-p-000002"}}, f)
        out, led = build(mod, d, [BLAIR], by_bio={"B000001": ["H3"]})
        check("the stale id forwards to the member's", led.get("merged"),
              {"vg-ga-p-000001": "vg-ga-p-000002"})
        check("and the winning candidacy is on the member",
              [p["vgId"] for p in holders(out, "ga13-blair")], ["vg-ga-p-000002"])


def validator_cases():
    print("the validator knows a former member's bioguide id")
    frozen = {"119th": {"manifest": {}, "members": {"L000001": LOUD}}}
    check("live and frozen ids", V.known_bio_ids(NEW, frozen), {"K000001", "C000002", "L000001"})


if __name__ == "__main__":
    turnover_cases()
    guard_cases()
    seated_same_as_cases()
    validator_cases()
    if failures:
        print("\nFAILED: %d check(s)" % len(failures))
        sys.exit(1)
    print("\nAll federal turnover identity checks passed.")
