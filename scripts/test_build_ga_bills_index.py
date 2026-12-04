#!/usr/bin/env python3
"""Parity test for build_ga_bills_index.py (issue #624).

Offline. Checks, on synthetic bills AND on the committed assets/data files when
present, that:
  * every index field equals the same projection of ga-bills.json, bill for bill;
  * index + detail shard reproduces each original bill exactly (round trip);
  * every field the page's list/search/filters read is in the index;
  * the committed index/shards are not stale against ga-bills.json.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_ga_bills_index as B  # noqa: E402

ROOT = B.ROOT

# What ga-bills.html's list, search, filters, stats, progress bar, classifyStatus and
# party-line checks read off a bill (kept in step with the page by hand: a field the
# page starts reading must be added here AND to the builder).
PAGE_LIST_FIELDS = {
    "legislationId", "identifier", "title", "abstract", "chamber", "billType", "session",
    "status", "statusDate", "governorAction", "stage", "subjects", "sponsors",
    "secondChamberSponsor", "committees", "passageVotes",
}


def fake_bill(i, **over):
    b = {
        "id": f"gga-bill/{i}", "legislationId": i, "identifier": f"HB {i % 1000}",
        "session": "2025_26", "billType": "bill", "legislationType": "GEN", "chamber": "lower",
        "title": "T", "abstract": "A BILL to be entitled", "status": "House Read and Referred",
        "statusDate": "2026-01-01T00:00:00", "subjects": ["TAXES"],
        "sponsors": [{"name": "A B", "primary": True, "legisGaGovId": 1}],
        "secondChamberSponsor": {"name": "C D", "legisGaGovId": 2, "chamber": "upper"},
        "committees": [{"chamber": "lower", "id": 5, "code": "W&M", "name": "Ways",
                        "chair": {"name": "X", "legisGaGovId": 9, "party": "Republican"}}],
        "billUrl": "https://example/1", "textUrl": "https://example/2",
        "passageVotes": [{"chamber": "lower", "date": "2026-02-01", "time": "10:00", "result": "pass",
                          "motionText": "PASSAGE", "yea": 100, "nay": 70, "other": 10,
                          "partyTally": {"Republican": {"yea": 100, "nay": 0, "other": 1},
                                         "Democratic": {"yea": 0, "nay": 70, "other": 2}},
                          "partyTallyCoverage": 1.0, "partyTallyTallied": 173, "partyTallyOfficial": 173}],
        "governorAction": None,
        "statusHistory": [["2026-01-01T00:00:00", "HH"]], "footnotes": ["f"], "committeeHistory": [],
        "stage": {"kind": "floor", "label": "House floor", "path": "full",
                  "steps": [["done", "Ways", "Reported"], ["current", "Floor", ""]]},
    }
    b.update(over)
    return b


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def merged(index_bill, shards):
    d = shards[B.shard_of(index_bill["legislationId"])]["bills"][str(index_bill["legislationId"])]
    out = dict(index_bill)
    out.update(d)
    return out


def verify(data, label):
    index, shards = B.build(data)
    bills = data["bills"]
    check(len(index["bills"]) == len(bills), f"{label}: bill count")
    check("partyTallyEnrichedAt" not in index["metadata"], f"{label}: volatile metadata leaked")
    for src, ix in zip(bills, index["bills"]):
        lid = src["legislationId"]
        # field by field: plain fields identical
        for k in B.PLAIN_FIELDS:
            check(ix.get(k) == src.get(k) and (k in ix) == (k in src), f"{label}: {lid} {k}")
        check([c.get("id") for c in ix["committees"]] == [c.get("id") for c in src["committees"]]
              and [c.get("chamber") for c in ix["committees"]] == [c.get("chamber") for c in src["committees"]]
              and [c.get("name") for c in ix["committees"]] == [c.get("name") for c in src["committees"]],
              f"{label}: {lid} committees")
        check([s["name"] for s in ix["sponsors"]] == [s["name"] for s in src["sponsors"]], f"{label}: {lid} sponsors")
        sc, ss = ix.get("secondChamberSponsor"), src.get("secondChamberSponsor")
        check((sc or {}).get("name") == (ss or {}).get("name") and (sc is None) == (ss is None),
              f"{label}: {lid} secondChamberSponsor")
        check(ix["stage"]["kind"] == src["stage"]["kind"] and ix["stage"]["label"] == src["stage"]["label"]
              and ix["stage"].get("path") == src["stage"].get("path")
              and [s[0] for s in ix["stage"]["steps"]] == [s[0] for s in src["stage"]["steps"]],
              f"{label}: {lid} stage")
        check(len(ix["passageVotes"]) == len(src["passageVotes"]), f"{label}: {lid} vote count")
        for iv, sv in zip(ix["passageVotes"], src["passageVotes"]):
            for k in ("chamber", "date", "time", "result", "yea", "nay", "other",
                      "partyTallyCoverage", "partyTallyTallied", "partyTallyOfficial"):
                check(iv.get(k) == sv.get(k) and (k in iv) == (k in sv), f"{label}: {lid} vote {k}")
            st, it = sv.get("partyTally"), iv.get("partyTally")
            check((st is None) == (it is None), f"{label}: {lid} partyTally presence")
            if st:
                check({p: (c["yea"], c["nay"]) for p, c in st.items()}
                      == {p: (c["yea"], c["nay"]) for p, c in it.items()}, f"{label}: {lid} partyTally")
        # round trip: index + details == original
        check(merged(ix, shards) == src, f"{label}: {lid} round trip")
        check(set(ix) <= PAGE_LIST_FIELDS, f"{label}: {lid} index carries unused field(s) {set(ix) - PAGE_LIST_FIELDS}")
    check(PAGE_LIST_FIELDS - {"governorAction"} <= set().union(*[set(b) for b in index["bills"]]) or not bills,
          f"{label}: a list field is missing from the index")
    # every shard key matches its file number
    for n, sh in shards.items():
        check(all(B.shard_of(k) == n for k in sh["bills"]), f"{label}: shard {n} holds a foreign bill")


def main():
    # synthetic, incl. optional fields absent / null
    bills = [fake_bill(100), fake_bill(101, governorAction={"status": "Signed", "sentDate": "2026-03-01",
                                                          "decisionDate": "2026-03-02", "actNumber": 7}),
             fake_bill(250, secondChamberSponsor=None, passageVotes=[], committees=[]),
             fake_bill(399, subjects=[], governorStatements=[{"kind": "veto", "text": "x"}])]
    del bills[2]["abstract"]
    data = {"metadata": {"generatedAt": "t", "biennium": "2025-2026", "partyTallyEnrichedAt": "x"}, "bills": bills}
    verify(data, "synthetic")
    index, shards = B.build(data)
    check(sorted(shards) == [1, 2, 3], "synthetic shard layout")
    check(index["metadata"]["detailShardSize"] == B.SHARD_SIZE, "shard size advertised")

    # committed data
    bf, xf = os.path.join(B.DATA_DIR, "ga-bills.json"), os.path.join(B.DATA_DIR, "ga-bills-index.json")
    if os.path.exists(bf) and os.path.exists(xf):
        with open(bf, encoding="utf-8") as fh:
            real = json.load(fh)
        verify(real, "ga-bills.json")
        index, shards = B.build(real)
        with open(xf, encoding="utf-8") as fh:
            check(json.load(fh) == index, "committed ga-bills-index.json is stale: run scripts/build_ga_bills_index.py")
        files = {f for f in os.listdir(B.DETAILS_DIR) if f.endswith(".json")}
        check(files == {f"{n}.json" for n in shards}, "committed detail shards are stale (file set)")
        for n, sh in shards.items():
            with open(os.path.join(B.DETAILS_DIR, f"{n}.json"), encoding="utf-8") as fh:
                check(json.load(fh) == sh, f"committed shard {n} is stale")
    print("OK: ga-bills index/detail parity")


if __name__ == "__main__":
    main()
