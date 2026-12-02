#!/usr/bin/env python3
"""Record when legis.ga.gov's SOAP service first publishes a new General Assembly.

SOAP carries no timestamps, so the only way to learn how long the service lags a new
biennium is to look every day and write down what changed. This checks GetSessions for
regular sessions newer than the one in assets/data/ga-legis-sessions.json, and for each,
whether it is IsDefault and how many members GetMembersBySession returns. A change from
the last recorded state is appended, with today's date, to docs/ga-soap-rollover-watch.json.

Run daily during a rollover window:
    python scripts/watch_ga_soap_rollover.py
Prints one line per watched session and "CHANGED" when it wrote an event. Exits 0 even
when nothing is new; exits 1 only when GetSessions returns nothing.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.ga_soap import get_members_by_session, get_sessions  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SESSIONS_FILE = ROOT / "assets/data/ga-legis-sessions.json"
LOG_FILE = ROOT / "docs/ga-soap-rollover-watch.json"


def baseline_id() -> int:
    data = json.loads(SESSIONS_FILE.read_text())
    return data["metadata"]["defaultSessionId"]


def main() -> int:
    sessions = get_sessions()
    if not sessions:
        print("ERROR: GetSessions returned nothing", file=sys.stderr)
        return 1
    base = baseline_id()
    log = json.loads(LOG_FILE.read_text()) if LOG_FILE.exists() else {
        "about": "Daily observations of legis.ga.gov SOAP during a biennium rollover. "
                 "Each event is the first day a state was seen. Written by "
                 "scripts/watch_ga_soap_rollover.py.",
        "baselineSessionId": base,
        "watchStarted": None,
        "events": [],
    }
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    last = {}
    for ev in log["events"]:
        last[ev["sessionId"]] = ev
    changed = False
    # The log's baseline, not the committed table's: the table moves at the rollover.
    base = log["baselineSessionId"]
    newer = [s for s in sessions if s["id"] > base and "Regular" in (s.get("description") or "")]
    for s in sorted(newer, key=lambda s: s["id"]):
        members = get_members_by_session(s["id"])
        sitting = [m for m in members if not m.get("dateVacated")]
        state = {"isDefault": bool(s.get("isDefault")), "members": len(members),
                 "sitting": len(sitting)}
        prev = last.get(s["id"])
        prev_state = {k: prev[k] for k in state} if prev else None
        line = f"{s['id']} {s['description']}: default={state['isDefault']} members={state['members']}"
        if state != prev_state:
            log["events"].append({"date": today, "observedAt": now.isoformat(),
                                  "sessionId": s["id"], "description": s["description"],
                                  **state})
            changed = True
            line += "  CHANGED"
        print(line)
    if not newer:
        print(f"no regular session newer than {base}")
    # Write only on a change, so a quiet day leaves no diff to commit.
    if changed or not LOG_FILE.exists():
        log["watchStarted"] = log["watchStarted"] or today
        LOG_FILE.write_text(json.dumps(log, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
