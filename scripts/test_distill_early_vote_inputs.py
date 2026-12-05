#!/usr/bin/env python3
"""Tests for distill_early_vote_inputs.py's registration provenance sidecar.

    python scripts/test_distill_early_vote_inputs.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import distill_early_vote_inputs as d  # noqa: E402

with open(os.path.join(HERE, "data", "early-vote", "registration-2026-11-02.csv")) as _f:
    COUNTIES = [line.split(",")[0] for line in _f.read().splitlines()[1:]]


def table(folder, name, active=100):
    path = os.path.join(folder, name)
    with open(path, "w") as f:
        f.write("County,Total,Active\n")
        for c in COUNTIES:
            f.write(f"{c},{active + 10},{active}\n")
    return path


def run(src, out_dir, date):
    d.main(["registration", src, "--date", date, "--out", os.path.join(out_dir, f"registration-{date}.csv")])
    with open(os.path.join(out_dir, f"registration-{date}.source.json")) as f:
        return json.load(f)


def test_sidecar_records_the_download_without_its_local_path():
    with tempfile.TemporaryDirectory() as dl, tempfile.TemporaryDirectory() as out:
        side = run(table(dl, "activeInactiveTable_excel-1.csv"), out, "2026-10-23")
        assert side["source_file"] == "activeInactiveTable_excel-1.csv"
        assert dl not in json.dumps(side)
        assert len(side["source_sha256"]) == 64
        assert side["active_voters"] == 159 * 100 and side["total_voters"] == 159 * 110
        assert side["identical_to_previous"] is None


def test_a_repeat_of_the_previous_snapshot_is_flagged():
    with tempfile.TemporaryDirectory() as dl, tempfile.TemporaryDirectory() as out:
        src = table(dl, "a.csv")
        run(src, out, "2026-10-23")
        assert run(src, out, "2026-10-25")["identical_to_previous"] == "registration-2026-10-23.csv"


def test_a_changed_table_is_not_flagged():
    with tempfile.TemporaryDirectory() as dl, tempfile.TemporaryDirectory() as out:
        run(table(dl, "a.csv"), out, "2026-10-23")
        assert run(table(dl, "b.csv", active=101), out, "2026-10-25")["identical_to_previous"] is None


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ok    {name}")
            except Exception as e:  # noqa: BLE001 -- report every failure, not just the first
                failed += 1
                print(f"  FAIL  {name}: {type(e).__name__}: {e}")
    if failed:
        print(f"{failed} test(s) failed")
        sys.exit(1)
    print("All distill_early_vote_inputs tests passed.")
