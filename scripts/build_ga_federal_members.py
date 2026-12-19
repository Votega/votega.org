#!/usr/bin/env python3
"""Write assets/data/ga-federal-members.json: Georgia's members of Congress only.

Find My Reps and the Sample Ballot show Georgia's 16 members of Congress but used to
download current-members.json, all 538 members with their sponsored legislation
(about 1.5 MB). This writes the Georgia rows, every field unchanged, in the same
{metadata, members} shape, so both pages read it with the code they already have.

Built at deploy time (deploy-pages.yml) from the committed current-members.json, so
it can never be older than that file. The output is gitignored. Both pages fall back
to current-members.json when this file is missing, so a failure here only costs speed.

Usage:
    python3 scripts/build_ga_federal_members.py [source] [output]
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.atomic_io import write_json_atomic  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SOURCE = os.path.join(ROOT, "assets", "data", "current-members.json")
OUTPUT = os.path.join(ROOT, "assets", "data", "ga-federal-members.json")
GEORGIA = {"Georgia", "GA"}


def georgia_only(doc):
    """The same document with only Georgia's members, and metadata saying so."""
    members = [m for m in doc.get("members") or [] if m.get("state") in GEORGIA]
    meta = dict(doc.get("metadata") or {})
    meta["subset"] = "Georgia members only, every field as in current-members.json"
    meta["source"] = "assets/data/current-members.json"
    for key in ("count", "totalMembers", "memberCount"):
        if key in meta:
            meta[key] = len(members)
    return {"metadata": meta, "members": members}


def main(argv):
    src = argv[1] if len(argv) > 1 else SOURCE
    out = argv[2] if len(argv) > 2 else OUTPUT
    with open(src, encoding="utf-8") as f:
        doc = json.load(f)
    result = georgia_only(doc)
    n = len(result["members"])
    # Georgia sends 14 representatives and 2 senators. Vacancies make it fewer, but
    # none at all means the state field changed shape: write nothing, so the pages
    # keep using the full file instead of showing no members.
    if n == 0:
        print("FAIL: no Georgia members found; not writing " + out, file=sys.stderr)
        return 1
    write_json_atomic(out, result, separators=(",", ":"))
    print(f"Wrote {n} Georgia members of {len(doc.get('members') or [])} to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
