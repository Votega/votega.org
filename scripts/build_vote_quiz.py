#!/usr/bin/env python3
"""Write assets/data/vote-quiz-votes.json from _data/vote_quiz.yml.

The quiz compares a visitor's answers with how members voted on a fixed list of
bills. Their member votes are copied out of ga-member-votes.json into a small file
of their own, because that source only holds the current biennium: after the
rollover the 2025-26 roll calls are no longer in it. A roll call already in the
output is carried forward when the source has dropped it; one found in neither
stops the build, so the file is never rewritten with votes missing.

Summaries stay in the YAML: this file holds vote data only.

Run: python scripts/build_vote_quiz.py
"""
import json
import os
import sys

import yaml

from lib.atomic_io import write_json_atomic

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIST_FILE = os.path.join(ROOT, "_data", "vote_quiz.yml")
VOTES_FILE = os.path.join(ROOT, "assets", "data", "ga-member-votes.json")
OUT_FILE = os.path.join(ROOT, "assets", "data", "vote-quiz-votes.json")

# Only a yes or a no is comparable; not voting and excused are left out.
CAST = {"Y": "yes", "N": "no"}


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def roll_call(source, vote_id, bill):
    """One roll call from ga-member-votes.json, or None if it is not there."""
    meta = source["votes"].get(vote_id)
    if meta is None:
        return None
    if (meta["bill"], meta["session"]) != (bill["identifier"], bill["session"]):
        raise ValueError(f"{vote_id} is {meta['bill']} {meta['session']}, "
                         f"not {bill['identifier']} {bill['session']}")
    index = str(source["voteIds"].index(vote_id))
    members = {pid: CAST[v[index]] for pid, v in source["memberVotes"].items()
               if v.get(index) in CAST}
    return {"voteId": vote_id, "date": meta["date"], "motion": meta["motionText"],
            "yea": meta["yea"], "nay": meta["nay"], "members": dict(sorted(members.items()))}


def build(bills, source, previous):
    """The output document. `previous` is the committed one, or {}."""
    kept = {rc["voteId"]: rc for b in previous.get("bills", []) for rc in b["votes"].values()}
    out = []
    for bill in bills:
        votes = {}
        for chamber, vote_id in bill["roll_calls"].items():
            rc = roll_call(source, vote_id, bill) or kept.get(vote_id)
            if rc is None:
                raise ValueError(f"{bill['identifier']} {chamber}: roll call {vote_id} "
                                 "is in neither the source nor the current output")
            votes[chamber] = rc
        out.append({"id": bill["id"], "session": bill["session"],
                    "identifier": bill["identifier"], "votes": votes})
    return {"bills": out}


def main():
    with open(LIST_FILE, encoding="utf-8") as f:
        bills = yaml.safe_load(f)["bills"]
    previous = load_json(OUT_FILE) if os.path.exists(OUT_FILE) else {}
    try:
        doc = build(bills, load_json(VOTES_FILE), previous)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    write_json_atomic(OUT_FILE, doc, separators=(",", ":"))
    print(f"Wrote {len(doc['bills'])} bills to {os.path.relpath(OUT_FILE, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
