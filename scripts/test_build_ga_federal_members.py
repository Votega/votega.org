#!/usr/bin/env python3
"""Assert build_ga_federal_members.py keeps exactly Georgia's members, fields intact.

Usage:
  python scripts/test_build_ga_federal_members.py

Exits 0 on success, 1 on any failure.
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_ga_federal_members as B  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


DOC = {"metadata": {"count": 3, "generatedAt": "x"}, "members": [
    {"bioguideId": "A1", "state": "Georgia", "name": "A", "sponsorship": {"sponsored": 2}},
    {"bioguideId": "B2", "state": "Texas", "name": "B"},
    {"bioguideId": "C3", "state": "GA", "name": "C"},
]}

out = B.georgia_only(DOC)
check("keeps only Georgia", [m["bioguideId"] for m in out["members"]], ["A1", "C3"])
check("fields unchanged", out["members"][0], DOC["members"][0])
check("count follows the subset", out["metadata"]["count"], 2)
check("other metadata kept", out["metadata"]["generatedAt"], "x")
check("source untouched", len(DOC["members"]), 3)

with tempfile.TemporaryDirectory() as d:
    src, dst = os.path.join(d, "in.json"), os.path.join(d, "out.json")
    with open(src, "w") as f:
        json.dump({"members": [{"state": "Texas"}]}, f)
    check("no Georgia members fails", B.main(["x", src, dst]), 1)
    check("and writes nothing", os.path.exists(dst), False)

    with open(src, "w") as f:
        json.dump(DOC, f)
    check("writes the subset", B.main(["x", src, dst]), 0)
    with open(dst) as f:
        check("written file has 2 members", len(json.load(f)["members"]), 2)

# The committed file must give Georgia's delegation (14 House + 2 Senate, less vacancies).
with open(B.SOURCE, encoding="utf-8") as f:
    n = len(B.georgia_only(json.load(f))["members"])
check("committed data has a plausible GA delegation", 10 <= n <= 16, True)

if failures:
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1)
print("\nall passed")
