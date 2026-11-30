#!/usr/bin/env python3
"""Write assets/data/ga-members-elect.json: the incoming General Assembly, seat by seat,
from the certified general election (see lib/ga_members_elect.py for what each row means
and who reads the file).

Run by hand after results are certified, and again after a runoff. Offline: reads
races.json, ga-members.json and id-crosswalk.json. A new member's page name is their
ballot name; a name edited by hand in the file and each row's hand-added `incoming`
profile data (birth date, Ballotpedia page, each with its source) are kept across re-runs,
everything else is rebuilt. Malformed `incoming` data stops the run.

Usage:
  python scripts/build_ga_members_elect.py [--year 2027] [--check]

--check exits 1 if the committed file differs from a fresh build (ignoring generatedAt),
so a stale file is visible; it writes nothing.
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib.atomic_io import write_json_atomic  # noqa: E402
from lib import ga_members_elect as elect  # noqa: E402

DATA = os.path.join(elect.REPO_ROOT, "assets", "data")


def _read(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


def fresh(year, previous):
    races = _read("races.json")
    races = races.get("races", races) if isinstance(races, dict) else races
    return elect.build(races, _read("ga-members.json")["members"], _read("id-crosswalk.json"),
                       year, previous=previous,
                       generated_at=datetime.datetime.now(datetime.timezone.utc)
                       .isoformat(timespec="seconds"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--year", type=int, default=2027,
                    help="the year the new General Assembly convenes (default %(default)s)")
    ap.add_argument("--check", action="store_true",
                    help="compare with the committed file; write nothing")
    args = ap.parse_args(argv)

    previous = elect.load()
    doc = fresh(args.year, previous)
    errors = elect.incoming_errors(doc)
    if errors:
        print("incoming profile data needs fixing; nothing written:")
        for line in errors:
            print(f"  {line}")
        return 1
    if args.check:
        strip = lambda d: {**d, "metadata": {k: v for k, v in (d or {}).get("metadata", {}).items()  # noqa: E731
                                              if k != "generatedAt"}}
        if previous is None or strip(previous) != strip(doc):
            print("ga-members-elect.json is missing or stale: run "
                  "python scripts/build_ga_members_elect.py")
            return 1
        print("ga-members-elect.json is current")
        return 0

    write_json_atomic(elect.ELECT_PATH, doc, indent=2)
    meta = doc["metadata"]
    print(f"Wrote {meta['seats']} seats for {meta['biennium']} "
          f"(takes office {meta['takesOffice']}): {meta['counts']}")
    new = [s for s in doc["seats"] if s["kind"] == "new"]
    print(f"\n{len(new)} new member page(s), named as on the ballot:")
    for s in new:
        held = "" if s["nameApproved"] else "  [held back: nameApproved is false]"
        print(f"  {s['chamber']} {s['district']}: {s['name']!r} -> {s['expectedUrl']}{held}")
    for label, keys in (("birth date or year", ("birthDate", "birthYear")),
                        ("Ballotpedia id", ("ballotpediaId",))):
        have = sum(1 for s in new if any(k in s["incoming"] for k in keys))
        print(f"{label} staged: {have} of {len(new)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
