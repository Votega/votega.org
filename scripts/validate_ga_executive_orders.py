#!/usr/bin/env python3
"""Validate ga-executive-orders-{year}.json: gate on self-consistency, report on change.

Same two-tier split as validate_fec_data.py (read its header for the reasoning).
It replaces an inline heredoc in update-ga-executive-orders.yml whose gates were
facts the world controls, not contradictions in the file:

  * `if not orders: sys.exit(...)` -- the file is PER CALENDAR YEAR. On 1 January
    the new year's file legitimately holds nothing until the Governor signs the
    year's first order, so this gate failed every one of the twice-daily runs
    until then. A dated time bomb.
  * `len(orders) < prev_n` -- a comparison against LAST RUN'S file, not the file
    against itself. The fetch merges additively so a drop is suspicious, but a
    withdrawn or renumbered order is the Governor's office's business, and the
    gate threw away the whole run (every new order and every enriched hash with
    it) rather than saying which order went missing.

Each time one fired it aborted the job before the commit step and the data died
with the runner. See docs/audits/2026-10-13-data-pipeline-audit.md 2.6.

  Tier 1 - the file contradicts itself. A metadata.count that does not match the
  orders, a missing number/title, a malformed or duplicate order number, a date
  that disagrees with the date encoded in the number, an order from another year
  than the file it sits in, a hash that is not a hash. No fact about Georgia makes
  any of these true, so they mean a producer broke. These exit 1.

  Tier 2 - the file differs from the committed one, or is in a state the calendar
  explains. New orders (named, with dates), a writ of election (the orders that
  corroborate every legislative vacancy date), an order that disappeared or was
  renumbered, a retitled order, an empty year file, orders still waiting on their
  PDF hash. All of these are things the Governor's office or the calendar can do,
  so they are reported and never gate the commit.

  Held for a person - an order signed on a day one Governor's term ends and the next
  begins, with no hand-verified issuer in assets/data/ga-eo-issuers.json. Nothing in
  the record says which Governor signed it, so this is never guessed: the run exits 1
  (nothing is committed, the generated file is kept as a workflow artifact) until an
  entry is added. Decided by the site owner 2026-11-25. See lib/ga_governors.py.

Usage:
    python scripts/validate_ga_executive_orders.py \
        assets/data/ga-executive-orders-2026.json --baseline-ref HEAD --report-out report.md

Exit codes: 0 self-consistent (a report may still have been written); 1 tier 1 failed.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import ga_governors  # noqa: E402

#: "I, Brian P. Kemp, Governor of the State of Georgia" - the only place a few orders
#: name the Governor. Used only to cross-check the date-based issuer.
SELF_NAMED = re.compile(r"\bI,?\s+([A-Z][A-Za-z.'\- ]{2,40}?),?\s+Governor\s+of\s+the\s+State\s+of\s+Georgia")
TEXT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "assets", "data", "eo-text")

NUMBER = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2})\.\d{2,}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
FILE_YEAR = re.compile(r"ga-executive-orders-(\d{4})\.json$")

# An empty file is the EXPECTED state only early in the year. By March the
# Governor has signed orders (2020-2026 all start in the first weeks), so an
# empty current-year file then is worth a human's look.
JANUARY_GRACE_MONTHS = 2

# Sections that are routine -- reported in the run summary but not worth a
# tracking-issue notification on their own.
INFORMATIONAL = ("New executive orders", "Year file is empty", "Orders awaiting their PDF hash")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def baseline(path, ref):
    """The committed version of the file, or None when there isn't one."""
    try:
        blob = subprocess.run(["git", "show", f"{ref}:{path}"],
                              capture_output=True, text=True, encoding="utf-8",
                              check=True).stdout
        return json.loads(blob)
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        return None


def _parse_date(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def file_year(path):
    m = FILE_YEAR.search(path or "")
    return int(m.group(1)) if m else None


# ── tier 1: the file against itself ────────────────────────────────────────────

def tier1(d, year=None):
    """`year` is the calendar year the file's NAME claims; None skips that check."""
    errors = []
    meta = d.get("metadata")
    orders = d.get("orders")
    if not isinstance(meta, dict):
        return ["metadata is missing or not an object"]
    if not isinstance(orders, list):
        return ["orders is missing or not a list"]

    if meta.get("count") != len(orders):
        errors.append(f"metadata.count ({meta.get('count')!r}) != {len(orders)} orders")

    meta_year = meta.get("year")
    if not isinstance(meta_year, int):
        errors.append(f"metadata.year {meta_year!r} is not an integer")
    elif year is not None and meta_year != year:
        errors.append(f"metadata.year {meta_year} disagrees with the file name's year {year}")
    want_year = year if year is not None else (meta_year if isinstance(meta_year, int) else None)

    # updatedAt is stamped by every save of a non-empty year, so an empty file
    # (a January seed) is not required to carry one.
    if orders and _parse_date(meta.get("updatedAt")) is None:
        errors.append(f"metadata.updatedAt {meta.get('updatedAt')!r} is not an ISO date")

    seen = {}
    for i, o in enumerate(orders):
        num = o.get("number")
        label = f"orders[{i}] ({num or (o.get('title') or '?')[:40]})"
        if not num:
            errors.append(f"{label}: no number")
        if not o.get("title"):
            errors.append(f"{label}: no title")
        if not o.get("url"):
            errors.append(f"{label}: no url")
        if not o.get("category"):
            errors.append(f"{label}: no category")

        m = NUMBER.match(num) if isinstance(num, str) else None
        if num and not m:
            errors.append(f"{label}: malformed number {num!r} (want MM.DD.YY.NN)")
        if num:
            if num in seen:
                errors.append(f"duplicate number {num}: orders[{seen[num]}] and orders[{i}]")
            seen[num] = i

        signed = _parse_date(o.get("date"))
        if signed is None:
            errors.append(f"{label}: date {o.get('date')!r} is not an ISO date")
        else:
            if m and (f"{signed.month:02d}", f"{signed.day:02d}", f"{signed.year % 100:02d}") != m.groups():
                errors.append(f"{label}: date {signed} disagrees with the date encoded in its number")
            if want_year is not None and signed.year != want_year:
                errors.append(f"{label}: dated {signed}, but this is the {want_year} file")

        who = o.get("issuedBy")
        if who is not None and not (isinstance(who, dict) and who.get("name")
                                    and who.get("basis") in ("date", "verified")):
            errors.append(f"{label}: issuedBy {who!r} is not {{name, execId, basis}}")

        # Enrichment is best-effort and an order may legitimately lack all of it
        # (tier 2). What cannot be true is a PARTIAL or malformed record: the
        # enricher writes sha256/bytes/fetchedAt together and carry-forward keeps
        # them together.
        sha = o.get("sha256")
        if sha is not None:
            if not isinstance(sha, str) or not SHA256.match(sha):
                errors.append(f"{label}: sha256 {sha!r} is not a SHA-256 hex digest")
            b = o.get("bytes")
            if not isinstance(b, int) or isinstance(b, bool) or b <= 0:
                errors.append(f"{label}: has a sha256 but bytes is {b!r}")
            if not o.get("fetchedAt"):
                errors.append(f"{label}: has a sha256 but no fetchedAt")
    return errors


# ── held for a person: an inauguration-day order nobody has verified ──────────

def held_for_person(d, tl=None, overrides=None):
    """Orders signed on a handover day with no verified issuer. Each one stops the run."""
    tl = ga_governors.timeline() if tl is None else tl
    overrides = ga_governors.load_overrides() if overrides is None else overrides
    days = {str(x) for x in ga_governors.handover_days(tl)}
    return [o for o in d.get("orders") or []
            if o.get("date") in days and not overrides.get(o.get("number"))]


def _self_named(year, number, text_dir=TEXT_DIR):
    try:
        with open(os.path.join(text_dir, str(year), f"{number}.txt"), encoding="utf-8") as fh:
            m = SELF_NAMED.search(fh.read())
    except OSError:
        return None
    return m.group(1).strip() if m else None


def issuer_sections(d, year=None, text_dir=TEXT_DIR):
    """Tier 2: orders with no issuer yet, and text that names a different Governor."""
    sections = []
    orders = d.get("orders") or []
    unknown = [o for o in orders if o.get("issuedBy") is None]
    if unknown:
        sections.append((
            "Orders with no confirmed Governor",
            [f"- {_label(o)}" for o in unknown[:10]]
            + ([f"- ... and {len(unknown) - 10} more"] if len(unknown) > 10 else [])
            + ["", "Each is dated after the last sworn-in Governor's term in "
                   "ga-executive-seats.json. Promote the incoming Governor (drop `provisional`, "
                   "add the person to ga-executive.json); the next run fills these in."]))
    mismatched = []
    for o in orders:
        who = o.get("issuedBy") or {}
        named = _self_named(year or (o.get("date") or "")[:4], o.get("number"), text_dir)
        if named and who.get("name"):
            if named.split()[-1].lower() != who["name"].split()[-1].lower():
                mismatched.append(f"- {_label(o)}: the text says **{named}**, "
                                  f"the date says **{who['name']}**")
    if mismatched:
        sections.append((
            "Order text names a different Governor than its date",
            mismatched + ["", "Check the order. If the text is right, add it to "
                              "assets/data/ga-eo-issuers.json with a `_note`."]))
    return sections


# ── tier 2: the file against the committed one, and against the calendar ───────

def _label(o):
    return f"**{o.get('number')}** ({o.get('date')}, {o.get('category')}): {o.get('title')}"


def tier2(new, old, today=None, year=None):
    sections = []
    today = today or datetime.now(timezone.utc).date()
    new_orders = new.get("orders") or []
    old_orders = (old or {}).get("orders") or []

    if not new_orders:
        yr = year or (new.get("metadata") or {}).get("year") or today.year
        if yr > today.year or (yr == today.year and today.month <= JANUARY_GRACE_MONTHS):
            sections.append((
                "Year file is empty",
                [f"- The {yr} file holds no orders. **Expected**: a new calendar year has none until the "
                 "Governor signs the first. Nothing to do; this clears itself on the first order."]))
        else:
            sections.append((
                "Year file is unexpectedly empty",
                [f"- The {yr} file holds no orders, which is **not** expected this late in the year "
                 "(every year since 2020 has orders by mid-January). Check that the listing page at "
                 "gov.georgia.gov still parses."]))

    by_new = {o["number"]: o for o in new_orders if o.get("number")}
    by_old = {o["number"]: o for o in old_orders if o.get("number")}

    added = [o for n, o in by_new.items() if n not in by_old]
    if added and old is not None:
        added.sort(key=lambda o: o["number"])
        sections.append(("New executive orders", [f"- {_label(o)}" for o in added]))
        writs = [o for o in added if o.get("category") == "Writ of Election"]
        if writs:
            sections.append((
                "Writ of election - a legislative vacancy date to corroborate",
                [f"- {_label(o)}: the Governor's writ is the authority for a seat's vacancy date; "
                 "check it against ga-members-overrides.json." for o in writs]))

    dropped = [o for n, o in by_old.items() if n not in by_new]
    if dropped:
        titles_now = {(o.get("title") or "").strip().lower(): o for o in new_orders}
        lines = []
        for o in sorted(dropped, key=lambda o: o["number"]):
            twin = titles_now.get((o.get("title") or "").strip().lower())
            hint = f" -- same title now listed as **{twin['number']}** (renumbered?)" if twin else ""
            lines.append(f"- {_label(o)}{hint}")
        sections.append((
            f"Orders no longer listed ({len(old_orders)} -> {len(new_orders)} total) - check these",
            lines + ["", "The fetch merges additively, so this is unusual: the Governor's office "
                         "withdrew or renumbered an order, or something wrote the file other than the fetch."]))

    changed = [(by_old[n], o) for n, o in by_new.items()
               if n in by_old and ((by_old[n].get("title") or "") != (o.get("title") or "")
                                   or (by_old[n].get("url") or "") != (o.get("url") or ""))]
    if changed:
        lines = []
        for was, now in changed:
            if was.get("title") != now.get("title"):
                lines.append(f"- **{now['number']}** retitled: \"{was.get('title')}\" -> \"{now.get('title')}\"")
            else:
                lines.append(f"- **{now['number']}** PDF link moved (it will be re-hashed): {now.get('url')}")
        sections.append(("Existing orders edited at the source", lines))

    unhashed = [o for o in new_orders if not o.get("sha256")]
    if unhashed:
        sections.append((
            "Orders awaiting their PDF hash",
            [f"- {_label(o)}" for o in unhashed[:10]]
            + ([f"- ... and {len(unhashed) - 10} more"] if len(unhashed) > 10 else [])
            + ["", "The enricher retries on the next run; these only matter if they persist."]))
    return sections


def render(path, sections):
    out = [f"## GA executive orders: what changed in `{os.path.basename(path)}`", ""]
    if not sections:
        out.append("No material change this run.")
    else:
        heads = [h for h, _ in sections]
        routine = all(h.startswith(INFORMATIONAL) for h in heads)
        out.append("None of these blocked the update - the data is committed. They are here "
                   "because they change what a reader sees, or something upstream moved.")
        if routine:
            out.append("")
            out.append("No action needed: only routine items this run.")
        out.append("")
        for heading, lines in sections:
            out += [f"### {heading}", ""] + lines + [""]
    return "\n".join(out).rstrip() + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", metavar="path",
                    help="one or more year files; every one must pass before anything is committed")
    ap.add_argument("--baseline-ref", default="HEAD")
    ap.add_argument("--report-out")
    ap.add_argument("--today", help="ISO date to treat as today (testing the January state)")
    args = ap.parse_args()
    reports = []
    for path in args.paths:
        code, report, needs_look = check_file(path, args)
        if code:
            return code
        reports.append((report, needs_look))
    # The workflow reads one report and opens an issue unless it says it is routine, so a
    # quiet year must not speak for one that needs a look. Every report is printed above.
    shown = [r for r, needs_look in reports if needs_look] or [r for r, _ in reports]
    if args.report_out:
        with open(args.report_out, "w", encoding="utf-8") as f:
            f.write("\n".join(shown))
    return 0


def check_file(path, args):
    """(exit code, report, whether a person should look) for one year file."""
    year = file_year(path)
    old = baseline(path, args.baseline_ref)

    if not os.path.exists(path):
        if old is not None:
            print(f"FAIL: {path} is committed but was not generated", file=sys.stderr)
            return 1, None, True
        # Never committed and not produced: a new calendar year before the first
        # order. The fetch only writes a file once it has an order to put in it.
        new = {"metadata": {"year": year}, "orders": []}
        errors = []
    else:
        try:
            new = load(path)
        except json.JSONDecodeError as exc:
            print(f"FAIL: {path} is not valid JSON: {exc}", file=sys.stderr)
            return 1, None, True
        errors = tier1(new, year)
    if errors:
        print("TIER 1 FAILED - the file contradicts itself, refusing to commit:\n", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        print("\nThis is a producer bug, not a change in the data.", file=sys.stderr)
        return 1, None, True
    print(f"Tier 1 passed: {len(new.get('orders') or [])} orders in {os.path.basename(path)}.")

    held = held_for_person(new)
    if held:
        print("HELD FOR A PERSON - inauguration-day order(s) with no verified issuer, "
              "refusing to commit:\n", file=sys.stderr)
        for o in held:
            print(f"  - {o.get('number')} ({o.get('date')}): {o.get('title')}\n"
                  f"    {o.get('url')}", file=sys.stderr)
        print("\nBoth the outgoing and the incoming Governor could have signed these. Open "
              "each PDF, then add it to assets/data/ga-eo-issuers.json as\n"
              '  "orders": {"<number>": {"execId": "exec:...", "_note": "how it was verified"}}\n'
              "and re-run the workflow.", file=sys.stderr)
        return 1, None, True

    sections = issuer_sections(new, year) + tier2(new, old, today=_parse_date(args.today), year=year)
    report = render(path, sections)
    print()
    print(report)
    if sections:
        print(f"{sum(len(l) for _, l in sections)} line(s) - reported, not gated.")
    return 0, report, not all(h.startswith(INFORMATIONAL) for h, _ in sections)


if __name__ == "__main__":
    sys.exit(main())
