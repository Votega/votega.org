#!/usr/bin/env python3
"""Enrich GA executive-order records with integrity, archival, and full text.

Runs after fetch_ga_executive_orders.py in the daily and backfill workflows.
Two layers, both best-effort and non-fatal:

Layer 1 — per-order JSON fields, written back into
          assets/data/ga-executive-orders-{year}.json:
    sha256      hex SHA-256 of the downloaded PDF
    bytes       size of the PDF in bytes
    fetchedAt   ISO-8601 (UTC) timestamp of the download
    archiveUrl  Wayback Machine snapshot URL (may be null if archiving failed)
    iaUrl       VoteGA-owned copy of the PDF on archive.org (only with the
                IA_ACCESS_KEY / IA_SECRET_KEY account keys; null if the upload
                failed)

Layer 2 — full text, written to assets/data/eo-text/{year}/{number}.txt:
    poppler's `pdftotext` first; if that yields too little text (a scanned or
    image-only PDF) the page images are rasterised with `pdftoppm` and run
    through Tesseract OCR.

Idempotent: an order that already carries a sha256 and has a committed text
file is skipped, so re-runs only touch what is missing. A single order that
cannot be downloaded, archived, or OCR'd is logged and skipped — it never
aborts the run.

Run as `python scripts/enrich_ga_executive_orders.py [years...]`, using the
same year syntax as fetch_ga_executive_orders.py (no args = current year).
Text extraction is a no-op where poppler / Tesseract are not installed (e.g. a
dev laptop); CI installs poppler-utils and tesseract-ocr.
"""

import hashlib
import json
from lib.atomic_io import write_json_atomic
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import quote

from lib import internet_archive as ia
from lib.http import fetch_bytes
from fetch_ga_executive_orders import OUTPUT_DIR, parse_years

TEXT_DIR = os.path.join(OUTPUT_DIR, "eo-text")

# Below this many characters, assume pdftotext found no real text layer and
# fall back to OCR.
_MIN_TEXT_CHARS = 200

# Wayback archival is the slowest step (a save-now per order, rate-limited by
# archive.org). EO_ENRICH_ARCHIVE controls it:
#     '0'      skip archival entirely — e.g. during a large multi-year backfill,
#              then fill archives in later with an archive-on run.
#     '1'      (default, the daily job) archive orders that have never been
#              attempted; leave a recorded null alone so daily runs don't
#              re-hammer archive.org for orders it could not capture.
#     'retry'  (the manual archive sweep) also re-attempt orders whose recorded
#              archiveUrl is null. This is the pass that actually backfills the
#              nulls the daily job leaves behind.
_ARCHIVE_MODE = os.environ.get('EO_ENRICH_ARCHIVE', '1')
_ARCHIVE_ENABLED = _ARCHIVE_MODE != '0'
_ARCHIVE_RETRY_NULLS = _ARCHIVE_MODE == 'retry'

# VoteGA's archive.org account keys (IA_ACCESS_KEY / IA_SECRET_KEY). With them,
# Wayback captures go through authenticated Save Page Now 2 and each PDF is also
# uploaded to an archive.org item the account owns (iaUrl). Without them (a dev
# laptop, a fork) the enricher behaves exactly as before.
_IA_CREDS = ia.credentials()

# The account-owned mirror: one archive.org item per year, one PDF per order,
# e.g. https://archive.org/details/votega-ga-executive-orders-2026.
#     EO_ENRICH_MIRROR  '0' skip, '1' (default) upload orders never attempted,
#                       'retry' also re-attempt orders whose iaUrl is null.
#     EO_IA_MAX_UPLOADS cap per run, so the first runs backfill ~3,600 older
#                       orders in slices instead of blowing the job's timeout.
_MIRROR_MODE = os.environ.get('EO_ENRICH_MIRROR', '1')
_MIRROR_ENABLED = bool(_IA_CREDS) and _MIRROR_MODE != '0'
_MIRROR_RETRY_NULLS = _MIRROR_MODE == 'retry'
_IA_ITEM_PREFIX = os.environ.get('EO_IA_ITEM_PREFIX', 'votega-ga-executive-orders')


def _env_float(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


# Time budget for the whole run, in seconds (0 = none). Results are written once
# per year, after its loop, so a job killed at its timeout loses everything and
# the next run starts over: a batch too big for one run then never lands. That
# happened on 2026-12-22, when 148 orders were posted at once. Past the budget no
# further order is started; the rest keep their missing keys, which is what makes
# a later run pick them up.
_TIME_BUDGET = _env_float('EO_TIME_BUDGET', 0)


class _Mirror:
    uploads_left = int(os.environ.get('EO_IA_MAX_UPLOADS') or 100)
    consecutive_fails = 0
    disabled = False


def ia_identifier(year):
    return f'{_IA_ITEM_PREFIX}-{year}'


def ia_item_metadata(year):
    return {
        'mediatype': 'texts',
        'collection': 'opensource',
        'title': f'Georgia Governor Executive Orders, {year}',
        'creator': 'Office of the Governor of Georgia',
        'publisher': 'VoteGA (votega.org)',
        'date': str(year),
        'language': 'eng',
        'subject': ['Georgia', 'executive orders', 'governor', 'public records'],
        'description': (f'Copies of the executive orders the Governor of Georgia issued in {year}, '
                        'downloaded from gov.georgia.gov by votega.org and stored here as a '
                        'permanent backup. Each file is named by its order number. Hashes and '
                        'source URLs: https://github.com/Votega/ga-executive-orders'),
        'source': f'https://gov.georgia.gov/executive-action/executive-orders/{year}',
    }


def mirror_pdf(pdf, number, year):
    """Upload one PDF to the year's archive.org item. Returns its URL or None."""
    if _Mirror.disabled:
        return None
    _Mirror.uploads_left -= 1
    url = ia.upload_file(ia_identifier(year), f'{number}.pdf', pdf, _IA_CREDS,
                         item_metadata=ia_item_metadata(year))
    if url:
        _Mirror.consecutive_fails = 0
    else:
        _Mirror.consecutive_fails += 1
        if _Mirror.consecutive_fails >= 5:
            _Mirror.disabled = True
            print('    internet archive: 5 failed uploads in a row — skipping the mirror '
                  'for the rest of this run')
    return url


_PDF_HEADERS = {
    'User-Agent': 'votega.org/1.0 (executive-orders-enricher)',
    'Accept':     'application/pdf',
}

# Circuit breaker: when archive.org is genuinely unreachable (CI runner IPs are
# refused/timed out, or an outage), keep failing fast instead of burning tens of
# seconds per order. It is driven purely by the availability API's reachability
# (see _wayback_snapshot): a 429 or a missing snapshot does NOT count — those
# mean archive.org is up, just throttled or not-yet-crawled — so a rate-limited
# sweep backs off and finishes rather than aborting. Only connection-level
# failures (refused/timeout/DNS) accumulate toward the trip.
_WAYBACK_MAX_CONSECUTIVE_FAILS = 6

# Save-now pacing. archive.org rate-limits anonymous save-page-now hard, so
# captures are spaced out and, on a 429, we back off and permanently slow the
# pace for the rest of the run — letting a sweep respect the limit and finish
# (slowly) instead of hammering it into more 429s. Existing-snapshot lookups are
# NOT paced, so already-archived orders stay fast. EO_WAYBACK_DELAY (seconds)
# sets the starting pace between save-now calls.
_SAVE_DELAY_START = _env_float('EO_WAYBACK_DELAY', 8.0)
_SAVE_DELAY_MAX = 60.0
_RATE_BACKOFF = 20          # base seconds for the escalating 429 backoff
_SAVE_MAX_TRIES = 3         # 429 retries per order before leaving it null

# Save-now (capture) health, separate from availability reachability. When the
# capture service hangs/times out for many orders in a row it is effectively
# down even though availability still answers — so after this many consecutive
# save failures we stop requesting new captures and race through the rest of the
# run resolving existing snapshots only, leaving the uncaptured ones for a later
# sweep instead of burning ~45s timing out on each.
_SAVE_MAX_CONSECUTIVE_FAILS = 5


class _Wayback:
    consecutive_fails = 0      # availability reachability failures (→ breaker)
    disabled = False           # archive.org unreachable → skip archival entirely
    save_delay = _SAVE_DELAY_START
    save_fails = 0             # consecutive save-now capture failures
    saves_disabled = False     # capture service unhealthy → availability-only


def _note_wayback(ok):
    if ok:
        _Wayback.consecutive_fails = 0
        return
    _Wayback.consecutive_fails += 1
    if _Wayback.consecutive_fails >= _WAYBACK_MAX_CONSECUTIVE_FAILS and not _Wayback.disabled:
        _Wayback.disabled = True
        print(f"    wayback: {_Wayback.consecutive_fails} consecutive unreachable responses — "
              "archive.org looks down/blocked; skipping archival for the rest of this run "
              "(re-run EO_ENRICH_ARCHIVE=retry later to fill these in)")


def _note_save(ok):
    if ok:
        _Wayback.save_fails = 0
        return
    _Wayback.save_fails += 1
    if _Wayback.save_fails >= _SAVE_MAX_CONSECUTIVE_FAILS and not _Wayback.saves_disabled:
        _Wayback.saves_disabled = True
        print(f"    wayback: {_Wayback.save_fails} save-now failures in a row — capture "
              "service looks unavailable; resolving existing snapshots only for the rest "
              "of this run (re-run later to capture the rest)")


# ── Downloads ─────────────────────────────────────────────────────────────────

def download_pdf(url):
    """Fetch a PDF as bytes via the shared HTTP policy. None on failure."""
    return fetch_bytes(url, headers=_PDF_HEADERS, retries=3, backoff=5, label=url)


# ── Wayback archival (best-effort) ────────────────────────────────────────────

def _wayback_snapshot(url):
    """Query the Wayback availability API. Returns (snapshot_url_or_None, reachable).

    reachable is False only on a connection-level failure (refused/timeout/DNS);
    any HTTP response — even one carrying no snapshot — counts as reachable. That
    is the signal the circuit breaker keys on to tell "archive.org is down" apart
    from "reachable but not yet crawled / throttled".
    """
    api = "https://archive.org/wayback/available?url=" + quote(url, safe='')
    req = urllib.request.Request(api, headers={'User-Agent': _PDF_HEADERS['User-Agent']})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
    except urllib.error.HTTPError:
        return None, True   # got an HTTP status → reachable, just no usable snapshot
    except Exception:       # noqa: BLE001 - refused/timeout/DNS → treat as unreachable
        return None, False
    snap = ((data or {}).get('archived_snapshots') or {}).get('closest') or {}
    if snap.get('available') and snap.get('url'):
        return snap['url'].replace('http://', 'https://'), True
    return None, True


def _do_save(url):
    """Trigger a save-now and return the snapshot URL from its response headers.

    The save endpoint names the fresh capture in `Content-Location` (a
    /web/<ts>/<url> path) or a `Link` rel="memento" header, long before the
    availability API indexes it. Raises on HTTP/connection errors so the paced
    caller can distinguish a 429 (back off) from other failures.

    With the VoteGA account keys this goes through authenticated SPN2 instead,
    so the capture is made as the account.
    """
    if _IA_CREDS:
        return ia.spn2_save(url, _IA_CREDS)
    req =urllib.request.Request("https://web.archive.org/save/" + url,
                                 headers=_PDF_HEADERS)
    with urllib.request.urlopen(req, timeout=45) as resp:
        loc = resp.headers.get('Content-Location')
        if loc:
            return "https://web.archive.org" + loc if loc.startswith('/') else loc
        link = resp.headers.get('Link') or ''
        m = re.search(r'<([^>]+)>;\s*rel="memento"', link)
        if m:
            return m.group(1).replace('http://', 'https://')
    return None


def _save_now_paced(url):
    """Paced save-now with adaptive 429 backoff. Returns (snapshot_url, should_poll).

    Sleeps the current pace before each attempt. On a 429 it slows the pace for
    the rest of the run (so we stop provoking more 429s) and retries with an
    escalating backoff; after _SAVE_MAX_TRIES it gives up on this order (leaving
    it null for a later sweep) rather than stalling forever. Never raises.

    should_poll is True only when the save connected but did not name the capture
    in its headers — the one case where polling the availability API can still
    turn it up. On a 429 give-up or a connection error it is False, so a
    throttled sweep does not waste a 20s poll per order chasing a save that never
    happened.
    """
    for attempt in range(_SAVE_MAX_TRIES):
        time.sleep(_Wayback.save_delay)
        try:
            result = _do_save(url)
            _note_save(True)   # capture service responded
            return result, True
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                _Wayback.save_delay = min(_Wayback.save_delay * 1.5, _SAVE_DELAY_MAX)
                backoff = _RATE_BACKOFF * (2 ** attempt)
                print(f"    wayback 429 — backing off {backoff}s "
                      f"(pace now {_Wayback.save_delay:.0f}s/save)")
                time.sleep(backoff)
                continue
            print(f"    wayback save failed: HTTP {exc.code}")
            _note_save(False)
            return None, False
        except Exception as exc:  # noqa: BLE001 - connection/timeout: this order fails, run continues
            print(f"    wayback save failed: {exc}")
            _note_save(False)
            return None, False
    print(f"    wayback: still rate-limited after {_SAVE_MAX_TRIES} tries — "
          "leaving null for a later sweep")
    _note_save(False)
    return None, False


def wayback_archive(url):
    """Existing snapshot if any; otherwise a paced save-now, then a short re-check.

    Returns a snapshot URL or None. Best-effort: the circuit breaker (reachability
    only) short-circuits the whole run when archive.org is down, while 429s are
    handled by pacing/backoff in _save_now_paced rather than tripping it.
    """
    if _Wayback.disabled:
        return None

    snap, reachable = _wayback_snapshot(url)
    if not reachable:
        _note_wayback(False)
        return None
    _note_wayback(True)
    if snap:
        return snap

    # No existing snapshot. Once the capture service has proven unhealthy this
    # run, stop requesting saves and leave the order null — availability already
    # answered, so we've captured everything already archived at no extra cost.
    if _Wayback.saves_disabled:
        return None

    # Request a paced capture and take its reported URL.
    saved, should_poll = _save_now_paced(url)
    if saved:
        return saved

    # If the save connected but named no capture, the availability API lags it,
    # so poll briefly. Skip the poll entirely when the save was throttled/failed.
    if should_poll:
        for delay in (5, 15):
            time.sleep(delay)
            s2, _ = _wayback_snapshot(url)
            if s2:
                return s2
    return None


# ── Text extraction (Layer 2) ─────────────────────────────────────────────────

def _run(cmd, timeout):
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


def pdftotext(pdf_path):
    """Extract an embedded text layer with poppler. '' if unavailable/empty."""
    if not shutil.which('pdftotext'):
        return ''
    try:
        proc = _run(['pdftotext', '-layout', '-nopgbrk', pdf_path, '-'], timeout=120)
        if proc.returncode == 0:
            return proc.stdout.decode('utf-8', errors='replace').strip()
        print(f"    pdftotext exit {proc.returncode}")
    except Exception as exc:  # noqa: BLE001
        print(f"    pdftotext failed: {exc}")
    return ''


def ocr_pdf(pdf_path, workdir):
    """Rasterise with pdftoppm and OCR each page with Tesseract. '' if unavailable."""
    if not (shutil.which('pdftoppm') and shutil.which('tesseract')):
        return ''
    try:
        prefix = os.path.join(workdir, 'page')
        proc = _run(['pdftoppm', '-r', '300', '-png', pdf_path, prefix], timeout=300)
        if proc.returncode != 0:
            print(f"    pdftoppm exit {proc.returncode}")
            return ''
        pages = sorted(f for f in os.listdir(workdir)
                       if f.startswith('page') and f.endswith('.png'))
        chunks = []
        for pg in pages:
            r = _run(['tesseract', os.path.join(workdir, pg), 'stdout'], timeout=180)
            if r.returncode == 0:
                chunks.append(r.stdout.decode('utf-8', errors='replace'))
        return '\n'.join(chunks).strip()
    except Exception as exc:  # noqa: BLE001
        print(f"    OCR failed: {exc}")
    return ''


def extract_text(pdf_bytes):
    """Best text available: pdftotext, then OCR fallback. Returns (text, method)."""
    with tempfile.TemporaryDirectory() as tmp:
        pdf_path = os.path.join(tmp, 'order.pdf')
        with open(pdf_path, 'wb') as f:
            f.write(pdf_bytes)
        text = pdftotext(pdf_path)
        if len(text) >= _MIN_TEXT_CHARS:
            return text, 'pdftotext'
        ocr = ocr_pdf(pdf_path, tmp)
        if len(ocr) > len(text):
            return ocr, 'ocr'
        return text, ('pdftotext' if text else 'none')


def text_path(year, number):
    return os.path.join(TEXT_DIR, str(year), f"{number}.txt")


# ── Per-order enrichment ──────────────────────────────────────────────────────

def enrich_order(order, year):
    """Enrich one order in place. Returns True if the JSON entry was modified.

    Text files are written as a side effect and tracked separately from the
    JSON, so this can return False (JSON unchanged) while still having created
    a new text file.
    """
    number = order.get('number')
    url = order.get('url')
    if not url or not number:
        return False

    tpath = text_path(year, number)
    needs_hash = 'sha256' not in order
    needs_text = not os.path.exists(tpath)
    # Archival is gated on its own key, independent of the hash. In the default
    # mode a recorded attempt (key present, url-or-null) is left alone so daily
    # runs don't re-hammer archive.org; the 'retry' sweep re-attempts orders
    # whose recorded archiveUrl is still null.
    if not _ARCHIVE_ENABLED:
        needs_arch = False
    elif _ARCHIVE_RETRY_NULLS:
        needs_arch = order.get('archiveUrl') is None
    else:
        needs_arch = 'archiveUrl' not in order
    if not _MIRROR_ENABLED:
        needs_mirror = False
    elif _MIRROR_RETRY_NULLS:
        needs_mirror = order.get('iaUrl') is None
    else:
        needs_mirror = 'iaUrl' not in order
    if needs_mirror and _Mirror.uploads_left <= 0:
        needs_mirror = False   # this run's slice is used up; a later run continues
    if not (needs_hash or needs_text or needs_arch or needs_mirror):
        return False  # already enriched — idempotent skip

    changed = False

    # The hash, text and mirror steps need the PDF bytes; archival needs just the URL.
    if needs_hash or needs_text or needs_mirror:
        pdf = download_pdf(url)
        if pdf is None:
            print(f"    {number}: PDF download failed — skipping")
        else:
            if needs_mirror:
                # Mirror only the bytes the hash describes: a PDF that changed
                # under a known hash is left for a human, not overwritten.
                if 'sha256' in order and order['sha256'] != hashlib.sha256(pdf).hexdigest():
                    print(f"    {number}: PDF no longer matches its recorded sha256 — not mirroring")
                elif not _Mirror.disabled:
                    # A null records a failed upload, like archiveUrl; a run whose
                    # mirror tripped its breaker records nothing, so the next run
                    # tries those orders again.
                    order['iaUrl'] = mirror_pdf(pdf, number, year)
                    changed = True
            if needs_hash:
                order['sha256'] = hashlib.sha256(pdf).hexdigest()
                order['bytes'] = len(pdf)
                order['fetchedAt'] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                changed = True
            if needs_text:
                _write_text(pdf, tpath, number)

    if needs_arch:
        # May be null when no snapshot exists and save-now fails; recording the
        # key stops daily runs from retrying. The 'retry' archive sweep
        # (EO_ENRICH_ARCHIVE=retry) re-attempts these nulls later.
        order['archiveUrl'] = wayback_archive(url)
        changed = True

    return changed


def _write_text(pdf, tpath, number):
    """Extract full text and write it to tpath. Side-effect only."""
    text, method = extract_text(pdf)
    if text:
        os.makedirs(os.path.dirname(tpath), exist_ok=True)
        with open(tpath, 'w', encoding='utf-8') as f:
            f.write(text + '\n')
        print(f"    {number}: text via {method} ({len(text)} chars)")
    else:
        print(f"    {number}: no text extracted "
              "(poppler/tesseract missing or image-only PDF)")


# ── Per-year driver ───────────────────────────────────────────────────────────

def _needs_work(order, year):
    """True if the order still lacks its hash, text or first archive attempt."""
    if not order.get('url') or not order.get('number'):
        return False
    return ('sha256' not in order
            or not os.path.exists(text_path(year, order['number']))
            or (_ARCHIVE_ENABLED and 'archiveUrl' not in order))


def enrich_year(year, deadline=None):
    """Enrich every order for one year. Returns True if the JSON file changed.

    `deadline` is a time.monotonic() value; once it passes, the remaining orders
    are left for a later run and what is done so far is still written.
    """
    path = os.path.join(OUTPUT_DIR, f"ga-executive-orders-{year}.json")
    if not os.path.exists(path):
        print(f"  {year}: no data file — skipping")
        return False

    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    orders = data.get('orders', [])
    print(f"Enriching {len(orders)} order(s) for {year}...")

    changed = 0
    for i, order in enumerate(orders):
        if deadline is not None and time.monotonic() >= deadline:
            left = sum(_needs_work(o, year) for o in orders[i:])
            print(f"  Time budget used up: {left} order(s) still to enrich for {year}; "
                  "saving progress, a later run continues")
            break
        try:
            if enrich_order(order, year):
                changed += 1
        except Exception as exc:  # noqa: BLE001 - one bad order must not abort the year
            print(f"    {order.get('number')}: enrichment error (non-fatal): {exc}")

    if changed:
        write_json_atomic(path, data, indent=2)
        print(f"  Wrote {changed} enriched order(s) -> {path}")
    else:
        print(f"  No JSON changes for {year}")
    return changed > 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    years = parse_years(argv)
    any_change = False
    deadline = time.monotonic() + _TIME_BUDGET if _TIME_BUDGET > 0 else None
    for year in years:
        if enrich_year(year, deadline):
            any_change = True
    print("Enrichment complete." + ("" if any_change else " No JSON changes."))


if __name__ == '__main__':
    main()
