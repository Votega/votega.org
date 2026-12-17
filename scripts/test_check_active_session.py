#!/usr/bin/env python3
"""Assert check_active_session.py flags a published regular session newer than the config.

Usage:
  python scripts/test_check_active_session.py

Exits 0 on success, 1 on any failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_active_session as C  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


def table(*rows):
    return {"sessions": [{"id": i, "description": d} for i, d in rows]}


CONFIG = {"2025_26": "2025-2026 Regular Session", "2026_ss": "2026 Special Session"}
TODAY = table((1034, "2026 Special Session"), (1033, "2025-2026 Regular Session"),
              (1031, "2023-2024 Regular Session"))

check("the current table passes", C.newer_regular_session(TODAY, CONFIG), None)

NEXT = {"sessions": [{"id": 1035, "description": "2027-2028 Regular Session"}] + TODAY["sessions"]}
check("a new biennium is flagged", C.newer_regular_session(NEXT, CONFIG),
      ("2027_28", "2027-2028 Regular Session", 1035))

SPECIAL = {"sessions": [{"id": 1035, "description": "2027 Special Session"}] + TODAY["sessions"]}
check("a new special session alone is not flagged", C.newer_regular_session(SPECIAL, CONFIG), None)

check("after the rollover the new biennium passes",
      C.newer_regular_session(NEXT, {"2027_28": "2027-2028 Regular Session"}), None)
check("an empty table passes (validate_legis_sessions gates that)",
      C.newer_regular_session({"sessions": []}, CONFIG), None)
check("start_year reads special tags", C.start_year("2026_ss"), 2026)

# The live configuration against the committed table must pass today.
check("committed table vs live config", C.main(["x"]), 0)

if failures:
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1)
print("\nall passed")
