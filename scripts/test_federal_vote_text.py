#!/usr/bin/env python3
"""Veto overrides and generic Senate titles read correctly (lib/federal_vote_text.py).

A law passed over a veto was listed as signed, and the Senate's override of H.R. 185 was
titled "A bill to advance responsible policies." No network.

Run: python scripts/test_federal_vote_text.py
"""
import copy
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import validate_presidential_laws as V  # noqa: E402
from lib.federal_vote_text import OVERRIDE, mark_laws, override_result, polish  # noqa: E402

ROOT = os.path.dirname(HERE)
HOUSE_Q = "Passage, Objections of the President To The Contrary Notwithstanding"
SENATE_Q = "On Overriding the Veto"
failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


def vote(chamber, number, motion, text, title="Widget Act", btype="hr", result=None):
    return {"chamber": chamber, "billType": btype, "billNumber": number, "motionText": motion,
            "resultText": text, "result": result or "Pass", "title": title}


def laws(*numbers, congress=119):
    return {"metadata": {"congress": congress},
            "laws": [{"billLabel": f"H.R. {n}", "type": "hr", "number": n} for n in numbers]}


print("the override's outcome")
for text, want in (("Passed", "Pass"), ("Failed", "Fail"), ("Veto Overridden", "Pass"),
                   ("Veto Sustained", "Fail"), ("", None)):
    check(repr(text), override_result(text), want)

print("marking laws")
both = {"a": vote("House", "1", HOUSE_Q, "Passed"), "b": vote("Senate", "1", SENATE_Q, "Veto Overridden"),
        "c": vote("House", "2", HOUSE_Q, "Passed"), "d": vote("Senate", "2", SENATE_Q, "Veto Sustained"),
        "e": vote("House", "3", "On Passage", "Passed"), "f": vote("Senate", "3", "On Passage of the Bill", "Bill Passed")}
doc = laws("1", "2", "3")
check("only a law both chambers overrode for", mark_laws(doc, {"metadata": {"congress": 119}, "votes": both}), ["H.R. 1"])
check("every law says yes or no", [x["enactedOverVeto"] for x in doc["laws"]], [True, False, False])
check("the next Congress's H.R. 1 is not marked by this one's votes",
      mark_laws(laws("1", congress=120), {"metadata": {"congress": 119}, "votes": both}), [])

print("wording")
votes = {"h": vote("House", "1", "On Passage", "Passed", "Widget Act II"),
         "s": vote("Senate", "1", SENATE_Q, "Veto Overridden", "A bill to advance policies.", result="Veto Overridden"),
         "own": vote("Senate", "1", "On Passage of the Bill", "Bill Passed", "Widget Act (as amended)"),
         "h2": vote("House", "2", "On Passage", "Passed", "One Act"), "h3": vote("House", "2", "On Passage", "Passed", "Two Act"),
         "s2": vote("Senate", "2", "On Passage of the Bill", "Bill Passed", "A bill to do things."),
         "h4": vote("House", "4", "On Passage", "Passed", "Disapproving the rule relating to the Bank Merger Act", "sjres"),
         "s4": vote("Senate", "4", "On the Joint Resolution", "Passed", "A joint resolution disapproving a rule.", "sjres")}
polish(votes)
check("a generic Senate title takes the House's name", votes["s"]["title"], "Widget Act II")
check("...and the Senate's own is kept", votes["s"]["officialTitle"], "A bill to advance policies.")
check("'Veto Overridden' reads as a pass", votes["s"]["result"], "Pass")
check("a Senate title that is already a name is left alone", votes["own"]["title"], "Widget Act (as amended)")
check("two House names for one bill: left alone", votes["s2"]["title"], "A bill to do things.")
check("a House long form is no improvement: left alone", votes["s4"]["title"], "A joint resolution disapproving a rule.")
once = copy.deepcopy(votes)
check("a second run changes nothing", (polish(votes), votes == once), ((0, 0), True))

print("the laws validator")
old = {"metadata": {"congress": 119}, "laws": [{"type": "hr", "number": "1", "enactedOverVeto": True}]}
new = copy.deepcopy(old)
check("a marked law staying marked is fine", V.collapse(new, old), [])
new["laws"][0]["enactedOverVeto"] = False
check("a marked law turning into a signed one is refused", "veto" in " ".join(V.collapse(new, old)), True)

print("one rule on both sides")
with open(os.path.join(ROOT, "assets", "scripts", "votega-votes-table.js"), encoding="utf-8") as f:
    js = re.search(r"function isVetoOverride.*?return /(.+?)/i\.test", f.read(), re.S)
check("the page and the pipeline match the same wording", js and js.group(1), OVERRIDE.pattern)

print("the committed data")
with open(os.path.join(ROOT, "assets", "data", "presidential-laws.json"), encoding="utf-8") as f:
    committed = json.load(f)
if committed["metadata"]["congress"] == 119:
    check("H.R. 185 (2026-12-17) is the 119th's law enacted over a veto",
          "H.R. 185" in [x["billLabel"] for x in committed["laws"] if x.get("enactedOverVeto")], True)

if failures:
    print(f"\n{len(failures)} failure(s): {failures}")
    sys.exit(1)
print("\nAll federal vote wording checks passed.")
