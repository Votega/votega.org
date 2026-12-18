#!/usr/bin/env python3
"""Fail when legis.ga.gov has published a regular session newer than our configuration.

ACTIVE_SESSION and SESSION_NAMES in scripts/lib/ga_sessions.py are set by hand, and
the daily bills job fetches only ACTIVE_SESSION. When the legislature publishes a new
biennium (the 2027-2028 Regular Session convenes in January 2027), nothing else
notices: the job keeps re-fetching the closed session, carries the old bills forward,
passes validation and stays green while no new bills are published. Finding 1 in
docs/audits/2026-12-code-review-data-pipelines.md.

This check reads the committed session table (assets/data/ga-legis-sessions.json,
refreshed weekly from Session/GetSessions) and exits 1 when its newest regular
session starts in a later year than every session in SESSION_NAMES. It makes no
network call.

The fix it asks for is the biennium rollover, not a one-line edit: freeze the
outgoing biennium's on-site copies first, then change SESSION_NAMES, ACTIVE_SESSION
and BIENNIUM together. See docs/ga-biennium-rollover-decisions.md.

Usage:
    python scripts/check_active_session.py [assets/data/ga-legis-sessions.json]

Exit codes:
    0  the configuration covers the newest published regular session
    1  a newer regular session is published (or the table cannot be read)
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.ga_sessions import ACTIVE_SESSION, SESSION_NAMES  # noqa: E402

REGULAR = re.compile(r"(\d{4})-(\d{4}) Regular Session")
DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                            "assets", "data", "ga-legis-sessions.json")


def start_year(tag):
    """First year of a session tag: '2025_26' -> 2025, '2026_ss' -> 2026."""
    m = re.match(r"(\d{4})", tag or "")
    return int(m.group(1)) if m else None


def newer_regular_session(table, session_names):
    """The newest published regular session if it is newer than every configured one.

    Returns (tag, description, legis id) or None. Only regular sessions count: a
    special session can be called inside the current biennium without a rollover."""
    configured = [y for y in (start_year(t) for t in session_names) if y is not None]
    if not configured:
        return None
    newest = None
    for row in table.get("sessions") or []:
        m = REGULAR.fullmatch(row.get("description") or "")
        if not m:
            continue
        first = int(m.group(1))
        if newest is None or first > newest[0]:
            newest = (first, f"{m.group(1)}_{m.group(2)[2:]}", row["description"], row.get("id"))
    if newest and newest[0] > max(configured):
        return newest[1:]
    return None


def main(argv):
    path = argv[1] if len(argv) > 1 else DEFAULT_PATH
    try:
        with open(path, encoding="utf-8") as f:
            table = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL: cannot read the session table {path}: {exc}", file=sys.stderr)
        return 1

    found = newer_regular_session(table, SESSION_NAMES)
    if not found:
        print(f"OK: ACTIVE_SESSION={ACTIVE_SESSION!r}; no regular session newer than "
              f"{sorted(SESSION_NAMES)} is published.")
        return 0
    tag, description, legis_id = found
    msg = (f"legis.ga.gov publishes the {description} (id {legis_id}), but "
           f"scripts/lib/ga_sessions.py still configures {sorted(SESSION_NAMES)} with "
           f"ACTIVE_SESSION={ACTIVE_SESSION!r}. The bills and votes jobs will not fetch "
           f"{tag}. Run the biennium rollover: freeze the outgoing biennium's on-site "
           f"copies, then set SESSION_NAMES, ACTIVE_SESSION and BIENNIUM together "
           f"(docs/ga-biennium-rollover-decisions.md).")
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::error title=GA session rollover needed::{msg}")
    print(f"FAIL: {msg}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
