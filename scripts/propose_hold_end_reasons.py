#!/usr/bin/env python3
"""Suggest why each departing legislator's seat hold ends, from races.json, for the
January General Assembly rollover (docs/seat-history-design.md, Phase 3 follow-up).

Read-only and offline: reads races.json, ga-members.json, id-crosswalk.json and
seat-holds.json, rebuilds the members-elect rows in memory (lib/ga_members_elect), and
prints one line per outgoing member (lib/hold_end_reasons explains the rules). Writes
nothing to the repo.

Usage:
  python scripts/propose_hold_end_reasons.py [--year 2027] [--json PATH]

--json writes the draft seat-hold-overrides.json entries to PATH (use the scratchpad,
not the repo). Each draft carries `_suggested: true`; build_seat_holds.py refuses an
entry with that mark, so confirm each one against the source, delete the mark and copy
it into assets/data/seat-hold-overrides.json "holds" before running the rollover build.

Exit status: 0 always for suggestions; 2 if any member needs review or a hold is
unaccounted for (so a wrapper can notice).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import ga_members_elect as elect  # noqa: E402
from lib.hold_end_reasons import CHAMBER_BODY, propose  # noqa: E402

DATA = os.path.join(elect.REPO_ROOT, "assets", "data")


def _read(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


def gather(year):
    races_doc = _read("races.json")
    races = races_doc.get("races", races_doc) if isinstance(races_doc, dict) else races_doc
    members = _read("ga-members.json")["members"]
    crosswalk = _read("id-crosswalk.json")
    seats = elect.build(races, members, crosswalk, year)["seats"]
    prefixes = tuple(body + "-" for body in CHAMBER_BODY.values())
    open_holds = [h for h in _read("seat-holds.json")["holds"]
                  if h.get("end") is None and h["seatId"].startswith(prefixes)]
    return propose(seats, crosswalk.get("people") or [], members, open_holds, races, year - 1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--year", type=int, default=2027,
                    help="the year the new General Assembly convenes (default %(default)s)")
    ap.add_argument("--json", metavar="PATH", help="write the draft override entries here")
    args = ap.parse_args(argv)

    suggestions, unmatched = gather(args.year)
    counts = {}
    for s in suggestions:
        key = s["endedBy"] or s["status"]
        counts[key] = counts.get(key, 0) + 1
    print(f"{len(suggestions)} outgoing member(s) for the {args.year} rollover: {counts}\n")
    for s in suggestions:
        reason = s["endedBy"] or s["status"]
        print(f"  {s['seat']:<7} {s['name']:<28} {reason:<16} {s['basis']}")
        for r in s["review"]:
            print(f"  {'':<7} {'':<28} REVIEW: {r}")
    if unmatched:
        print(f"\n{len(unmatched)} open hold(s) no seat row accounts for (look at these):")
        for h in unmatched:
            print(f"  {h['seatId']} {h.get('vgId')} legisGaGovId {(h.get('ids') or {}).get('legisGaGovId')}")
    if args.json:
        drafts = [s["draft"] for s in suggestions if s.get("draft")]
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(drafts, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        print(f"\nWrote {len(drafts)} draft override(s) to {args.json}")
    needs_review = unmatched or any(s["review"] for s in suggestions)
    return 2 if needs_review else 0


if __name__ == "__main__":
    sys.exit(main())
