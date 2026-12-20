#!/usr/bin/env python3
"""Mark the laws in presidential-laws.json that were enacted over a veto, not signed.

Congress.gov's law list gives every law the same action text ("Became Public Law No: ..."),
so a law Congress passed over the President's veto looked signed. The roll calls say which:
both chambers' override votes are in federal-member-votes.json. No network.

Run after generate_presidential_laws.py, which rewrites the file:
    python scripts/mark_veto_overrides.py [laws.json] [federal-member-votes.json]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.atomic_io import write_json_atomic  # noqa: E402
from lib.federal_vote_text import mark_laws  # noqa: E402


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    laws_path = argv[0] if argv else "assets/data/presidential-laws.json"
    votes_path = argv[1] if len(argv) > 1 else "assets/data/federal-member-votes.json"
    with open(laws_path, encoding="utf-8") as f:
        laws = json.load(f)
    with open(votes_path, encoding="utf-8") as f:
        votes = json.load(f)
    marked = mark_laws(laws, votes)
    write_json_atomic(laws_path, laws, indent=2)
    print(f"Enacted over a veto: {', '.join(marked) if marked else 'none'} "
          f"(of {len(laws.get('laws', []))} laws)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
