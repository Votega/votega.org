#!/usr/bin/env python3
"""Check _data/vote_quiz.yml against assets/data/vote-quiz-votes.json.

Run: python scripts/validate_vote_quiz.py [--require-reviewed]

--require-reviewed fails while any summary is still a draft; use it at launch.
"""
import os
import sys

import yaml

from build_vote_quiz import LIST_FILE, OUT_FILE, load_json

MAX_SUMMARY_WORDS = 60
# Seats per chamber: a roll call cannot have more yes and no votes than this.
SEATS = {"house": 180, "senate": 56}


def problems(bills, doc, require_reviewed=False):
    found = []
    ids = [b["id"] for b in bills]
    if len(ids) != len(set(ids)):
        found.append("duplicate bill id")
    built = {b["id"]: b for b in doc.get("bills", [])}
    if set(ids) != set(built):
        found.append("list and vote file hold different bills: rerun build_vote_quiz.py")
    for b in bills:
        name = b.get("identifier", b.get("id"))
        words = len(b.get("summary", "").split())
        if not b.get("title") or not words:
            found.append(f"{name}: missing title or summary")
        if words > MAX_SUMMARY_WORDS:
            found.append(f"{name}: summary is {words} words (max {MAX_SUMMARY_WORDS})")
        if require_reviewed and not b.get("alternate") and b.get("reviewed") is not True:
            found.append(f"{name}: summary not approved")
        votes = built.get(b["id"], {}).get("votes", {})
        for chamber, vote_id in b["roll_calls"].items():
            rc = votes.get(chamber)
            if rc is None or rc["voteId"] != vote_id:
                found.append(f"{name} {chamber}: vote file is out of date")
                continue
            cast = list(rc["members"].values())
            if (cast.count("yes"), cast.count("no")) != (rc["yea"], rc["nay"]):
                found.append(f"{name} {chamber}: member votes {cast.count('yes')}-{cast.count('no')} "
                             f"do not match the tally {rc['yea']}-{rc['nay']}")
            if rc["yea"] + rc["nay"] > SEATS[chamber]:
                found.append(f"{name} {chamber}: more votes than seats")
    return found


def main():
    with open(LIST_FILE, encoding="utf-8") as f:
        bills = yaml.safe_load(f)["bills"]
    found = problems(bills, load_json(OUT_FILE), "--require-reviewed" in sys.argv)
    for p in found:
        print(f"ERROR: {p}")
    if not found:
        drafts = sum(not b.get("reviewed") for b in bills)
        print(f"OK: {len(bills)} bills, {drafts} summaries still drafts")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
