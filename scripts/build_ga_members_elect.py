#!/usr/bin/env python3
"""Write assets/data/ga-members-elect.json: the incoming General Assembly, seat by seat,
from the certified general election (see lib/ga_members_elect.py for what each row means
and who reads the file).

Run by hand after results are certified, and again after a runoff. Offline: reads
races.json, ga-members.json and id-crosswalk.json. Approved names (`nameApproved: true`,
set by hand in the file) are kept across re-runs; everything else is rebuilt.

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
    waiting = [s for s in doc["seats"] if s["kind"] == "new" and not s["nameApproved"]]
    if waiting:
        print(f"\n{len(waiting)} new member name(s) await approval. Set nameApproved: true "
              f"(editing name/firstName/lastName first if needed):")
        for s in waiting:
            print(f"  {s['chamber']} {s['district']}: {s['ballotName']!r} -> {s['name']!r} "
                  f"-> {s['expectedUrl']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
