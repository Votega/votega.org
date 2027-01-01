#!/usr/bin/env python3
"""Tests for build_vote_quiz.py and validate_vote_quiz.py, plus the committed files."""
import os
import sys


import build_vote_quiz as bq
from validate_vote_quiz import problems

BILL = {"id": "hb1", "session": "2025_26", "identifier": "HB 1", "title": "T",
        "summary": "S", "reviewed": False, "roll_calls": {"house": "v1"}}
SOURCE = {"voteIds": ["v1"],
          "votes": {"v1": {"bill": "HB 1", "session": "2025_26", "date": "2025-01-01",
                           "motionText": "PASSAGE", "yea": 1, "nay": 1}},
          "memberVotes": {"a": {"0": "Y"}, "b": {"0": "N"}, "c": {"0": "E"}}}
failures = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


def raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


doc = bq.build([BILL], SOURCE, {})
check("only yes and no votes are kept",
      doc["bills"][0]["votes"]["house"]["members"] == {"a": "yes", "b": "no"})
split = bq.build([BILL], SOURCE, {}, {"a": "D", "b": "R"})
check("the party split is counted",
      split["bills"][0]["votes"]["house"]["party"] == {"D": [1, 0], "R": [0, 1]})
check("a party split survives a member leaving the rosters",
      bq.build([BILL], SOURCE, split, {"a": "D"}) == split)
rolled = {"voteIds": [], "votes": {}, "memberVotes": {}}
check("a roll call gone after the rollover is carried forward",
      bq.build([BILL], rolled, doc) == doc)
check("a roll call found nowhere stops the build", raises(lambda: bq.build([BILL], rolled, {})))
check("a roll call for another bill is refused",
      raises(lambda: bq.build([{**BILL, "identifier": "HB 2"}], SOURCE, {})))
check("a good pair validates", problems([BILL], doc) == [])
check("a draft summary blocks launch",
      any("not approved" in p for p in problems([BILL], doc, require_reviewed=True)))

bills = bq.load_json(bq.LIST_FILE)["bills"]
found = problems(bills, bq.load_json(bq.OUT_FILE))
check("committed list and vote file agree " + "; ".join(found), not found)

check("every bill shown on the page is approved",
      not problems(bills, bq.load_json(bq.OUT_FILE), require_reviewed=True))

sys.exit(1 if failures else 0)
