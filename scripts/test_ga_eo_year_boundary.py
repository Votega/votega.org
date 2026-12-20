#!/usr/bin/env python3
"""Late-December executive orders posted in January must not be missed.

Orders live in one file per year, and the twice-daily job used to handle only the current
one: an order signed on 30 December and posted on 4 January was never fetched. Through
January the job now covers both years, at every step (fetch, enrich, validate, commit).

No network: scraping is stubbed. Run: python scripts/test_ga_eo_year_boundary.py
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import enrich_ga_executive_orders as E  # noqa: E402
import fetch_ga_executive_orders as F  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


def order(number, day):
    return {"number": number, "title": f"An order with a long enough title {number}", "date": day,
            "category": "Other", "url": f"https://gov.georgia.gov/{number}"}


def put(d, year, orders):
    with open(os.path.join(d, f"ga-executive-orders-{year}.json"), "w", encoding="utf-8") as f:
        json.dump({"metadata": {"year": year, "count": len(orders), "updatedAt": "2027-01-04"},
                   "orders": orders}, f)


def numbers(d, year):
    p = os.path.join(d, f"ga-executive-orders-{year}.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return [o["number"] for o in json.load(f)["orders"]]


def rule_cases():
    print("which years the scheduled job covers")
    for day, want in ((date(2026, 12, 31), [2026]), (date(2027, 1, 1), [2026, 2027]),
                      (date(2027, 1, 31), [2026, 2027]), (date(2027, 2, 1), [2027])):
        check(f"{day}", F.active_years(day), want)
    check("an explicit year is taken as given", F.parse_years(["2026"], date(2027, 1, 5)), [2026])
    check("the enricher follows the same rule", E.parse_years([], date(2027, 1, 5)), [2026, 2027])


def job(d, site, today=date(2027, 1, 4)):
    """The argument-less fetch, as the workflow runs it. `site` is {year: scrape result}.
    Returns the exit code."""
    saved = F.OUTPUT_DIR, F.scrape_all_pages, F.scheme_alive
    F.OUTPUT_DIR = d
    F.scrape_all_pages = site.get
    F.scheme_alive = lambda year, fetch=None: bool(site.get(year))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            F.main([], today=today)
        return 0
    except SystemExit as e:
        return e.code
    finally:
        F.OUTPUT_DIR, F.scrape_all_pages, F.scheme_alive = saved


def fetch_cases():
    print("the scheduled fetch in January")
    old, late = order("12.01.26.01", "2026-12-01"), order("12.30.26.01", "2026-12-30")
    both = {o["number"]: o for o in (old, late)}
    with tempfile.TemporaryDirectory() as d:
        put(d, 2026, [old])
        check("a late December order is added while the new year is still empty",
              (job(d, {2026: both}), numbers(d, 2026), numbers(d, 2027)),
              (0, ["12.30.26.01", "12.01.26.01"], []))
        new = order("01.04.27.01", "2027-01-04")
        check("both years are kept, each in its own file",
              (job(d, {2026: both, 2027: {new["number"]: new}}), numbers(d, 2026), numbers(d, 2027)),
              (0, ["12.30.26.01", "12.01.26.01"], ["01.04.27.01"]))
    with tempfile.TemporaryDirectory() as d:
        put(d, 2026, [old])
        check("a broken scraper still fails, and last year's orders are untouched",
              (job(d, {}), numbers(d, 2026)), (1, ["12.01.26.01"]))
        check("in February last year is left alone",
              (job(d, {2026: both, 2027: both}, date(2027, 2, 1)), numbers(d, 2026)),
              (0, ["12.01.26.01"]))


def validate(d, *years):
    report = os.path.join(d, "report.md")
    paths = [os.path.join(d, f"ga-executive-orders-{y}.json") for y in years]
    r = subprocess.run([sys.executable, os.path.join(HERE, "validate_ga_executive_orders.py"), *paths,
                        "--today", "2027-01-04", "--report-out", report],
                       capture_output=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    text = ""
    if os.path.exists(report):
        with open(report, encoding="utf-8") as f:
            text = f.read()
        os.remove(report)
    return r.returncode, text


def validate_cases():
    print("one validation of both years")
    quiet = ("No material change this run", "No action needed")   # what the workflow greps for
    hashed = {**order("12.30.26.01", "2026-12-30"), "sha256": "a" * 64,
              "bytes": 1, "fetchedAt": "2027-01-04"}
    with tempfile.TemporaryDirectory() as d:
        put(d, 2026, [hashed])
        put(d, 2027, [])
        _, alone = validate(d, 2026)
        code, text = validate(d, 2026, 2027)
        check("both files are validated", code, 0)
        check("a quiet year never hides one that needs a look",
              (any(q in alone for q in quiet), any(q in text for q in quiet)), (False, False))
        check("only the year needing a look is reported", ("-2026.json" in text, "-2027.json" in text),
              (True, False))
        _, text = validate(d, 2027)
        check("an expected empty new year on its own stays quiet", any(q in text for q in quiet), True)
        put(d, 2026, [hashed, hashed])
        check("a broken previous-year file fails the run", validate(d, 2026, 2027)[0], 1)
        put(d, 2026, [hashed])
        put(d, 2027, [hashed])
        check("...and so does a broken current-year file", validate(d, 2026, 2027)[0], 1)


def workflow_cases():
    print("the workflow")
    with open(os.path.join(os.path.dirname(HERE), ".github", "workflows",
                           "update-ga-executive-orders.yml"), encoding="utf-8") as f:
        text = f.read()
    check("no step picks the year on its own", "date +%Y" in text, False)
    check("the years come from the shared rule", "fetch_ga_executive_orders.py --years" in text, True)


rule_cases()
fetch_cases()
validate_cases()
workflow_cases()
if failures:
    print(f"\n{len(failures)} failure(s): {failures}")
    sys.exit(1)
print("\nAll year-boundary checks passed.")
