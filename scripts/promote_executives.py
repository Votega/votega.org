#!/usr/bin/env python3
"""Seat incoming statewide officials at their swearing-in.

Usage: python scripts/promote_executives.py <officeId> [<officeId> ...] | --all
           [--date YYYY-MM-DD] [--source TEXT] [--dry-run]

For each office, in assets/data/ga-executive.json and ga-executive-seats.json:
  * the winner's prepared record moves from `incoming` to `officials` (same place in the list);
  * the outgoing official moves to `former`, without contact details. Never delete one: seat
    history and the id crosswalk read that list;
  * the seat's provisional holder becomes the current holder.

Confirm the oath first. --date is the day it was taken when that differs from the staged
date; it moves the outgoing holder's end too. --source says where you confirmed it (a URL).
Refuses before the start date, and writes nothing unless every office can be promoted.

For a winner who is a sitting legislator, run the General Assembly roster rollover first.

Then run: build_id_crosswalk.py, build_seat_holds.py and the two matching validators
(docs/RECURRING-TASKS.md). Design: docs/superpowers/specs/2026-12-20-incoming-executives-design.md
"""
import argparse
import copy
import json
import os
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.atomic_io import write_json_atomic  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PEOPLE_FILE = os.path.join(ROOT, "assets", "data", "ga-executive.json")
SEATS_FILE = os.path.join(ROOT, "assets", "data", "ga-executive-seats.json")
ROSTER_FILE = os.path.join(ROOT, "assets", "data", "ga-members.json")
#: The office's, not the person's, once they leave.
CONTACT = ("phone", "email", "Constituent Services", "officialWebsiteUrl",
           "Reelection Campaign Website")


class PromoteError(Exception):
    pass


def promote(people, seats, offices, today, on=None, source=None):
    """New (people, seats) with each office handed over. Pure: the inputs are not changed."""
    people, seats = copy.deepcopy(people), copy.deepcopy(seats)
    by_seat = {s["id"]: s for s in seats["seats"]}
    for office in offices:
        seat = by_seat.get(office)
        if seat is None:
            raise PromoteError(f"{office} is not a statewide seat")
        new = seat["holders"][0]
        if not new.get("provisional"):
            raise PromoteError(f"{office} has no incoming official staged")
        old = seat["holders"][1]
        start = on or new["start"]
        if date.fromisoformat(start) > today:
            raise PromoteError(f"{office}: {new['name']} does not take office until {start}")
        rec = next((p for p in people.get("incoming") or [] if p["id"] == new["execId"]), None)
        if rec is None:
            raise PromoteError(f"{new['execId']} has no record in `incoming`")
        at = next((i for i, o in enumerate(people["officials"]) if o["id"] == old["execId"]), None)
        if at is None:
            raise PromoteError(f"{old['execId']} is not a current official")

        people["incoming"].remove(rec)
        out = people["officials"][at]
        people["officials"][at] = {**{k: v for k, v in rec.items() if k != "electTitle"},
                                   "termStartYear": int(start[:4])}
        people.setdefault("former", []).append(
            {**{k: v for k, v in out.items() if k not in CONTACT}, "leftOffice": start})

        for k in ("provisional", "name", "party"):
            new.pop(k, None)
        if start != new["start"] or source:
            new["startBasis"] = old["endBasis"] = "reported"
        new["start"] = old["end"] = start
        new["note"] = new["note"].split(" Staged until")[0] + f" Took office {start}."
        if source:
            new["source"] = source
        if office == "ga-governor":
            people["metadata"]["termCycle"] = f"{start[:4]}–{int(start[:4]) + 4}"
    people["metadata"]["updatedAt"] = today.isoformat()
    return people, seats


def staged_offices(seats):
    return [s["id"] for s in seats["seats"] if s["holders"][0].get("provisional")]


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None, today=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("offices", nargs="*", metavar="officeId")
    ap.add_argument("--all", action="store_true", help="every office still waiting")
    ap.add_argument("--date", help="the day the oath was taken, YYYY-MM-DD")
    ap.add_argument("--source", help="where the swearing-in was confirmed")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if bool(a.offices) == a.all:
        ap.error("name at least one office, or use --all")
    today = today or datetime.now(ZoneInfo("America/New_York")).date()
    people, seats = _load(PEOPLE_FILE), _load(SEATS_FILE)
    offices = a.offices or staged_offices(seats)
    if not offices:
        print("Nothing to do: no incoming officials are staged.")
        return 0
    try:
        if a.date:
            date.fromisoformat(a.date)
        new_people, new_seats = promote(people, seats, offices, today, a.date, a.source)
    except (PromoteError, ValueError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    names = {p["id"]: p["name"] for k in ("officials", "former") for p in new_people[k]}
    for s in new_seats["seats"]:
        if s["id"] in offices:
            new, old = s["holders"][:2]
            print(f"{s['title']}: {names[old['execId']]} -> {names[new['execId']]}, {new['start']}")
    sitting = {m.get("legisGaGovId") for m in _load(ROSTER_FILE)["members"]}
    for p in new_people["officials"]:
        if p["officeId"] in offices and p.get("legisGaGovId") in sitting:
            print(f"note: {p['name']} is still on the General Assembly roster. Run the roster "
                  "rollover before build_seat_holds.py, which refuses one person in two seats.")
    if a.dry_run:
        print("Dry run: nothing written.")
        return 0
    write_json_atomic(PEOPLE_FILE, new_people, indent=2, ensure_ascii=False)
    write_json_atomic(SEATS_FILE, new_seats, indent=2, ensure_ascii=False)
    print("Next: build_id_crosswalk.py, validate_id_crosswalk.py, build_seat_holds.py, "
          "validate_seat_holds.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
