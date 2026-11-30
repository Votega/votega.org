#!/usr/bin/env python3
"""Every published GA roll-call result, checked against the official status history
already committed in ga-bills.json. Offline: no legis.ga.gov call.

check_ga_vote_status.py does this against the live service, for close votes only, as a
warning in the daily data runs. This runs the same matcher (check_ga_vote_status.check)
over EVERY roll call, using each bill's `statusHistory` from ga-bills.json, and fails on
a disagreement. Three sets are checked:
  * the published results in ga-member-votes.json (bad data committed in a PR);
  * the Key Votes in curated-ga-bill-votes.json, whose result GA legislator pages show
    as "Passed" / "Failed";
  * ga-bills.json's passage votes re-derived by the CURRENT lib/ga_vote_rules.py, so a
    rule change that flips a result the legislature recorded the other way fails its
    PR before any data is regenerated.
(yea > nay once published 313 lost votes as Pass; nothing compared the output with the
record.)

ga-bills.json keeps status codes, not descriptions, so the outcome codes are mapped back
to the description wording check_ga_vote_status.outcome_of() reads. Codes not listed
(committee reports, readings, "Disagreed", tabling) carry no outcome and are ignored.

What a disagreement is: a roll call paired with an official outcome on the same bill,
chamber and day that says the opposite (pairing as in check_ga_vote_status.pair_outcomes,
which handles a lost vote retaken the same day). A roll call with no outcome that day is
UNVERIFIED, not wrong: a lost concurrence vote is often not logged, and votes taken
after midnight on the last night carry the previous day's status stamp.

Also proves the check bites: one agreeing result is flipped and must be reported.

Exit 77 (skipped) if either data file is missing.

Usage:
  python scripts/test_ga_vote_status_offline.py
"""

import copy
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import check_ga_vote_status as chk  # noqa: E402
from lib.ga_vote_results import rederive_bill_passage_votes  # noqa: E402

DATA = os.path.join(HERE, "..", "assets", "data")
BILLS = os.path.join(DATA, "ga-bills.json")
VOTES = os.path.join(DATA, "ga-member-votes.json")
CURATED = os.path.join(DATA, "curated-ga-bill-votes.json")

#: Status code -> description in legis.ga.gov's wording (docs/ga-soap-data-dictionary.md
#: 2.4). Only codes that record a chamber's outcome are listed.
OUTCOME_DESCRIPTIONS = {
    "HPA": "House Passed/Adopted",
    "SPA": "Senate Passed/Adopted",
    "HRA": "House Read and Adopted",
    "SRA": "Senate Read and Adopted",
    "HASAS": "House Agreed Senate Amend or Sub",
    "SAHAS": "Senate Agreed House Amend or Sub",
    "SRECP": "Senate Reconsidered Passed/Adopted",
    "HCA": "House Conference Committee Report Adopted",
    "SCRA": "Senate Conference Committee Report Adopted",
    "HTRL": "House Third Reading Lost",
    "S3RLT": "Senate Lost",
    "SLL": "Senate Local Lost",
    "HRECL": "House Lost Reconsidered Bill/Resolution",
    "SRECL": "Senate Reconsidered Lost",
}


def status_records(bills_doc):
    """{legislationId: {"statusHistory": [{date, description}]}} from ga-bills.json."""
    out = {}
    for b in bills_doc.get("bills") or []:
        lid = b.get("legislationId")
        if lid is None:
            continue
        rows = [{"date": row[0], "description": OUTCOME_DESCRIPTIONS[row[1]]}
                for row in b.get("statusHistory") or []
                if len(row) >= 2 and row[1] in OUTCOME_DESCRIPTIONS]
        out[int(lid)] = {"statusHistory": rows}
    return out


def rederived_bill_votes(bills_doc):
    """ga-bills.json's passageVotes with `result` re-derived by the CURRENT rule, in the
    votes-map shape check() reads (12-hour `time`, so same-day roll calls pair by time).
    This is what catches a rule change before the data is regenerated."""
    out = {}
    for b in copy.deepcopy(bills_doc.get("bills") or []):
        rederive_bill_passage_votes(b)
        for i, pv in enumerate(b.get("passageVotes") or []):
            t = pv.get("time")
            out["%s#%d" % (b.get("legislationId"), i)] = {
                "bill": b.get("identifier"), "billUrl": b.get("billUrl"),
                "session": b.get("session"), "chamber": pv.get("chamber"),
                "date": pv.get("date"), "motionText": pv.get("motionText"),
                "time": datetime.strptime(t, "%H:%M").strftime("%I:%M %p") if t else None,
                "yea": pv.get("yea"), "nay": pv.get("nay"),
                "result": (pv.get("result") or "").capitalize()}
    return out


def curated_votes(curated_doc):
    """The Key Votes file's chamber votes, in the shape check() reads. Their `result`
    is shown as "Passed"/"Failed" on GA legislator pages."""
    out = {}
    for b in curated_doc.get("bills") or []:
        for chamber, v in (b.get("votes") or {}).items():
            out["%s#%s" % (b.get("legislationId"), chamber)] = {
                "bill": b.get("identifier"), "billUrl": b.get("billUrl"),
                "session": b.get("session"),
                "chamber": "lower" if chamber == "house" else "upper",
                "date": v.get("date"), "motionText": v.get("motionText"),
                "result": (v.get("result") or "").capitalize()}
    return out


def check_set(label, votes, records, failures):
    print("%s:" % label)
    report = chk.check(votes, records.get, check_all=True, log=lambda m: print("  " + m))
    if report["disagree"]:
        failures.append(
            "%s: %d result(s) contradict the official status history (listed above). Fix "
            "the rule in scripts/lib/ga_vote_rules.py, or pin the roll call in "
            "OFFICIAL_PASSED / OFFICIAL_LOST." % (label, len(report["disagree"])))
    # Guard against the check quietly matching nothing (a renamed field, a format change):
    # nearly every roll call has a same-day outcome in the record.
    # A bill from a session ga-bills.json does not hold (a Key Vote from 2023-24) has no
    # status history here: listed as not covered, and left out of the pairing guard.
    missing = set(report["fetchFailed"])
    if missing:
        print("  not covered (no status history on file): %s" % ", ".join(sorted(
            {"%s %s" % (v.get("session"), v.get("bill")) for v in votes.values()
             if chk.legislation_id(v) in missing})))
    covered = sum(1 for v in votes.values() if chk.legislation_id(v) not in missing)
    paired = report["agree"] + len(report["disagree"])
    if paired < 0.9 * covered:
        failures.append("%s: only %d of %d roll calls matched an official outcome; the "
                        "check is no longer pairing them" % (label, paired, covered))
    return report


def main():
    if not (os.path.exists(BILLS) and os.path.exists(VOTES)):
        print("SKIP: ga-bills.json or ga-member-votes.json not present")
        return 77
    with open(BILLS, encoding="utf-8") as fh:
        bills_doc = json.load(fh)
    records = status_records(bills_doc)
    with open(VOTES, encoding="utf-8") as fh:
        votes = chk.load_votes(json.load(fh))

    quiet = lambda *_a, **_k: None  # noqa: E731
    failures = []
    report = check_set("published results (ga-member-votes.json)", votes, records, failures)
    check_set("current rule (ga-bills.json re-derived)", rederived_bill_votes(bills_doc),
              records, failures)
    if os.path.exists(CURATED):
        with open(CURATED, encoding="utf-8") as fh:
            curated = curated_votes(json.load(fh))
        if curated:
            check_set("Key Votes shown on GA pages (curated-ga-bill-votes.json)", curated,
                      records, failures)

    # The check must catch a flipped result.
    agreeing = [vid for vid in votes
                if vid not in {r["voteId"] for r in report["disagree"] + report["unverified"]
                               + report["ambiguous"]}]
    if agreeing:
        vid = agreeing[0]
        flipped = copy.deepcopy(votes)
        flipped[vid]["result"] = "Fail" if flipped[vid]["result"] == "Pass" else "Pass"
        caught = chk.check(flipped, records.get, check_all=True, log=quiet)
        if vid not in {r["voteId"] for r in caught["disagree"]}:
            failures.append("a flipped result (%s) was not reported" % vid)

    if failures:
        print("FAIL (%d):" % len(failures))
        for f in failures:
            print("  " + f)
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
