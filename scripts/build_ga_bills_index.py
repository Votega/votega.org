#!/usr/bin/env python3
"""Split ga-bills.json into a list index + per-bill detail shards (issue #624).

ga-bills.html used to download all of assets/data/ga-bills.json (5,656 bills,
~10.8 MB raw / ~1.3 MB gzip) just to draw a paginated list. The list, the search box
and every filter touch a small part of each bill, so this writes:

  assets/data/ga-bills-index.json         {"metadata": {...}, "bills": [...]}: only the
                                          fields the list, search, filters, stats,
                                          classifyStatus and the party-line checks read.
  assets/data/ga-bill-details/<n>.json    {"shard": n, "bills": {"<legislationId>": {...}}}
                                          for the bill card that opens on demand.

Detail layout: SHARDS, keyed on legislationId // SHARD_SIZE. Not one file per bill
(5,656 files would bloat the repo and the Pages artifact, and the bot commits them
daily), not one file (that is the problem being fixed). legislationIds are issued in
filing order, so a shard holds bills filed around the same time; the bills that change
on a given day are mostly recent, so a daily run rewrites a few shards, not all of
them. ~100 bills is ~20 KB gzip to open one card. The page computes the shard from the
bill's legislationId, so no lookup table is shipped.

A detail record holds every key of the original bill that is NOT byte-identical in the
index (so it carries the full `stage`, `sponsors`, `passageVotes`, ... as well as
`billUrl`, `statusHistory`, ...). `{**index_bill, **detail}` therefore reproduces the
original bill exactly, which test_build_ga_bills_index.py asserts for every bill.

The frozen ga-bienniums/<tag>/ga-bills.json files and the ga-legislation sibling
publish read ga-bills.json and are untouched.

Run after every step that rewrites ga-bills.json (generation OR party-tally
enrichment):
    python3 scripts/build_ga_bills_index.py
"""
from __future__ import annotations

import json
import os
import sys

from lib.atomic_io import write_json_atomic

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "assets", "data")
BILLS_FILE = os.path.join(DATA_DIR, "ga-bills.json")
INDEX_OUT = os.path.join(DATA_DIR, "ga-bills-index.json")
DETAILS_DIR = os.path.join(DATA_DIR, "ga-bill-details")

SHARD_SIZE = 100

# Top-level scalar/list fields copied into the index unchanged. `legislationId` is the
# key a ?legislationId= link resolves on and the detail shard is computed from. The
# bill's `id` ("gga-bill/<legislationId>") is redundant with it and lives in the detail.
PLAIN_FIELDS = (
    "legislationId", "identifier", "title", "abstract", "chamber", "billType",
    "session", "status", "statusDate", "governorAction", "subjects",
)

# metadata keys the page never reads, and that change every run without any bill
# changing (partyTallyEnrichedAt): copying them would rewrite the index on every
# vote-enrichment run.
DROP_METADATA = ("partyTallyEnrichedAt",)


def project_stage(stage):
    """kind/label/path for classifyStatus + badge, and the step STATES only: the
    collapsed card's progress bar reads steps[i][0]; the headline/detail text of each
    step (the bulk of `stage`) is only shown in the opened card."""
    if not isinstance(stage, dict):
        return stage
    out = {k: stage[k] for k in ("kind", "label", "path") if k in stage}
    if "steps" in stage:
        out["steps"] = [[s[0]] for s in (stage["steps"] or [])]
    return out


def project_committees(committees):
    """The committee filter keys on chamber:id and labels with name (code as fallback)."""
    if not isinstance(committees, list):
        return committees
    return [{k: c[k] for k in ("chamber", "id", "code", "name") if k in c} for c in committees]


def project_sponsors(sponsors):
    """Lead-sponsor line and the search box read names only."""
    if not isinstance(sponsors, list):
        return sponsors
    return [{"name": s.get("name")} for s in sponsors]


def project_second_sponsor(sp):
    return {"name": sp.get("name")} if isinstance(sp, dict) else sp


def project_party_tally(tally):
    """computePartyLineInfo / partyLineIsSound read each party's yea and nay only."""
    if not isinstance(tally, dict):
        return tally
    return {party: {"yea": c.get("yea"), "nay": c.get("nay")} if isinstance(c, dict) else c
            for party, c in tally.items()}


VOTE_FIELDS = ("chamber", "date", "time", "result", "yea", "nay", "other",
               "partyTallyCoverage", "partyTallyTallied", "partyTallyOfficial")


def project_vote(v):
    out = {k: v[k] for k in VOTE_FIELDS if k in v}
    if "partyTally" in v:
        out["partyTally"] = project_party_tally(v["partyTally"])
    return out


def project_bill(bill):
    """The index record for one bill. Absent keys stay absent."""
    out = {k: bill[k] for k in PLAIN_FIELDS if k in bill}
    if "stage" in bill:
        out["stage"] = project_stage(bill["stage"])
    if "committees" in bill:
        out["committees"] = project_committees(bill["committees"])
    if "sponsors" in bill:
        out["sponsors"] = project_sponsors(bill["sponsors"])
    if "secondChamberSponsor" in bill:
        out["secondChamberSponsor"] = project_second_sponsor(bill["secondChamberSponsor"])
    if "passageVotes" in bill:
        out["passageVotes"] = [project_vote(v) for v in (bill["passageVotes"] or [])]
    return out


def detail_record(bill, index_bill):
    """Every key of `bill` the index does not already carry verbatim."""
    return {k: v for k, v in bill.items() if k not in index_bill or index_bill[k] != v}


def shard_of(legislation_id, size=SHARD_SIZE):
    return int(legislation_id) // size


def build(data):
    """-> (index dict, {shard number: shard dict}). Pure: no I/O."""
    meta = data.get("metadata") or {}
    index_meta = {k: v for k, v in meta.items() if k not in DROP_METADATA}
    index_meta["detailShardSize"] = SHARD_SIZE
    bills = data.get("bills") or []
    index_bills = []
    shards: dict[int, dict] = {}
    for bill in bills:
        ib = project_bill(bill)
        index_bills.append(ib)
        n = shard_of(bill["legislationId"])
        shards.setdefault(n, {"shard": n, "bills": {}})["bills"][str(bill["legislationId"])] = \
            detail_record(bill, ib)
    return {"metadata": index_meta, "bills": index_bills}, shards


def main() -> int:
    if not os.path.exists(BILLS_FILE):
        print(f"build_ga_bills_index: {BILLS_FILE} not found - skipping.")
        return 0
    with open(BILLS_FILE, encoding="utf-8") as fh:
        data = json.load(fh)

    bills = data.get("bills")
    meta = data.get("metadata") or {}
    # An EMPTY file is real in exactly one case: the first run of a new General Assembly,
    # which the bills producer stamps with metadata.rollover. Anything else is a broken
    # file, and an empty index would read as "no bills".
    rollover_empty = (isinstance(bills, list) and not bills
                      and isinstance(meta.get("rollover"), dict)
                      and meta["rollover"].get("to") == meta.get("biennium"))
    if not isinstance(bills, list) or (not bills and not rollover_empty):
        print("build_ga_bills_index: ga-bills.json carries no bills[] - refusing to "
              "build an empty index.")
        return 1
    ids = [b.get("legislationId") for b in bills]
    if any(not isinstance(i, int) for i in ids) or len(set(ids)) != len(ids):
        print("build_ga_bills_index: every bill needs a unique integer legislationId "
              "(it keys the detail shards).")
        return 1

    index, shards = build(data)

    os.makedirs(DETAILS_DIR, exist_ok=True)
    keep = {f"{n}.json" for n in shards}
    for name in os.listdir(DETAILS_DIR):
        if name.endswith(".json") and name not in keep:
            os.remove(os.path.join(DETAILS_DIR, name))
    for n, shard in shards.items():
        write_json_atomic(os.path.join(DETAILS_DIR, f"{n}.json"), shard, separators=(",", ":"))
    write_json_atomic(INDEX_OUT, index, separators=(",", ":"))

    sizes = sorted(os.path.getsize(os.path.join(DETAILS_DIR, f"{n}.json")) for n in shards)
    print(f"build_ga_bills_index: index {os.path.getsize(INDEX_OUT) / 1e6:.2f}MB "
          f"({len(index['bills'])} bills); {len(shards)} detail shards "
          f"(median {sizes[len(sizes) // 2] / 1024:.0f}KB, max {sizes[-1] / 1024:.0f}KB)."
          if sizes else "build_ga_bills_index: empty index written (rollover).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
