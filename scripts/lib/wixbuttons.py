#!/usr/bin/env python3
"""Adapter for a Wix page of month-labelled document buttons (Oglethorpe County).

The page has "Agendas" and "Minutes" headings, a heading per year, and under each a
grid of buttons reading "January", "June Called Mtg" and so on. Two things make it
unreadable to a plain HTTP scrape:

  * The markup order is not the on-screen order, so which year a button belongs to is
    stated only by the RENDERED page (the same problem as lib.wixtable).
  * No button, URL or filename says the DAY. Only the PDF does, and most agendas are
    scans.

So the layout gives agenda-or-minutes, year, month and meeting type, and page 1 of the
PDF gives the day. A meeting is published only when they agree: the FIRST full date on
the page must fall in the button's month and year, and a written weekday must match.
Later dates are never tried - an agenda lists last month's minutes further down.

The previously published file is the date cache: a document read before is not
downloaded again. A document that cannot be read never removes a meeting published
earlier, and a page that stops making sense fails the run.

Design: docs/superpowers/specs/2026-11-29-oglethorpe-meetings-design.md

Import from a generator in scripts/:
    from lib.wixbuttons import fetch_wixbuttons_meetings
"""

import datetime
import hashlib
import os
import re
import sys
import tempfile
import time

from lib import text_handoff
from lib.http import fetch_bytes
from lib.pdf_text import MIN_PAGE_CHARS, extract_text, ocr_pdf, pdftotext_pages

VIEWPORT = {'width': 1280, 'height': 1000}
# Fail the run when more than this share of the files read name another month: the
# year headings and buttons are no longer being matched up correctly.
MAX_MISMATCH_SHARE = 0.25
# Wix answers 429 after a couple of quick downloads, so they are a minute apart, a
# refused one gets one retry two minutes later, and several refusals in a row stop the
# run: the rest are read next run.
PAUSE_SECONDS = 60
RATE_LIMIT_WAIT = 120
ATTEMPTS = 2
MAX_FAILED_IN_A_ROW = 3

_MONTHS = ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
           'september', 'october', 'november', 'december')
_LABEL_RE = re.compile(
    r'^(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|'
    r'sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![a-z])\.?(.*)$',
    re.I)
_DATE_RE = re.compile(
    r'(?:\b(mon|tues|wednes|thurs|fri|satur|sun)day\s*,?\s*)?'
    r'\b(%s)\s+(\d{1,2})\s*(?:st|nd|rd|th)?\s*,\s*(\d{4})\b' % '|'.join(_MONTHS), re.I)
_WEEKDAYS = ('mon', 'tues', 'wednes', 'thurs', 'fri', 'satur', 'sun')

# Runs in the page. Plain positions only: every rule lives in Python where it is tested.
COLLECT_JS = r"""
() => {
  const top = el => el.getBoundingClientRect().top + window.scrollY;
  return {
    headings: [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')]
      .map(h => ({text: h.textContent, y: top(h)})),
    links: [...document.querySelectorAll('a[href*="/_files/ugd/"]')]
      .map(a => ({text: a.textContent, href: a.href, y: top(a),
                  x: a.getBoundingClientRect().left})),
  };
}
"""


def _clean(s):
    return re.sub(r'\s+', ' ', (s or '').replace('​', '')).strip()


def _meeting_type(rest):
    words = _clean(rest).lower()
    if not words:
        return 'Regular Meeting'
    if 'work session' in words:
        return 'Work Session'
    if 'called' in words:
        return 'Called Meeting'
    return _clean(rest).title()


def parse_snapshot(snap, since=None):
    """Position snapshot -> buttons: [{'kind', 'month': 'YYYY-MM', 'type', 'href'}].

    A link takes the nearest section heading above it and the nearest year heading
    between the two. A link whose label does not start with a month is ignored."""
    headings = sorted((snap or {}).get('headings') or [], key=lambda h: h['y'])
    buttons = []
    for link in (snap or {}).get('links') or []:
        label = _LABEL_RE.match(_clean(link.get('text')))
        if not label:
            continue
        kind = year = None
        for h in headings:
            if h['y'] > link['y']:
                break
            text = _clean(h['text']).lower()
            if text in ('agendas', 'minutes'):
                kind, year = {'agendas': 'agenda', 'minutes': 'minutes'}[text], None
            elif re.match(r'^20\d\d$', text):
                year = int(text)
        if not kind or not year:
            continue
        prefix = label.group(1).lower()[:3]
        number = next(i for i, m in enumerate(_MONTHS, 1) if m.startswith(prefix))
        month = '%04d-%02d' % (year, number)
        if since and month < since[:7]:
            continue
        buttons.append({'kind': kind, 'month': month,
                        'type': _meeting_type(label.group(2)), 'href': link['href']})
    return buttons


def meeting_date(text):
    """(iso_date, heading) from the first full date in `text`, else None.

    `heading` is the text up to the end of that date. None when there is no full
    date, it is not a real one, or the weekday written before it disagrees."""
    m = _DATE_RE.search(text or '')
    if not m:
        return None
    weekday, month, day, year = m.groups()
    try:
        date = datetime.date(int(year), _MONTHS.index(month.lower()) + 1, int(day))
    except ValueError:
        return None
    if weekday and _WEEKDAYS[date.weekday()] != weekday.lower():
        return None
    return date.isoformat(), text[:m.end()]


def _shared_kind(heading):
    """Which kind one file linked in both sections is, by what its heading calls it."""
    low = heading.lower()
    if 'minutes' in low and 'agenda' not in low:
        return 'minutes'
    return 'agenda'


def build_meetings(buttons, read_page, previous, body):
    """Date every button's document. Returns (meetings, report).

    `read_page(url)` returns page 1's text, or None when it cannot be read.
    report: {'read', 'mismatched': [url], 'unreadable': [url],
    'conflicts': [(date, type, kind)]}."""
    known, earlier = {}, {}  # url -> (date, kinds); (month, type, kind) -> (date, url)
    for m in previous or []:
        for kind in ('agenda', 'minutes'):
            url = m.get('%sUrl' % kind)
            if url:
                known.setdefault(url, (m['date'], set()))[1].add(kind)
                earlier[(m['date'][:7], m.get('title'), kind)] = (m['date'], url)

    kinds_by_url = {}
    for b in buttons:
        kinds_by_url.setdefault(b['href'], set()).add(b['kind'])

    pages, slots = {}, {}
    report = {'read': 0, 'mismatched': [], 'unreadable': [], 'conflicts': []}
    for b in buttons:
        url, kind = b['href'], b['kind']
        shared = len(kinds_by_url[url]) > 1
        cached = known.get(url)
        if cached and cached[0][:7] == b['month']:
            if shared and kind not in cached[1]:
                continue
            date = cached[0]
        else:
            if url not in pages:
                pages[url] = meeting_date(read_page(url))
                if pages[url]:
                    report['read'] += 1
                else:
                    report['unreadable'].append(url)
            found = pages[url]
            if not found:
                held = earlier.get((b['month'], b['type'], kind))
                if held:
                    slots.setdefault((held[0], b['type'], kind), set()).add(held[1])
                continue
            date, heading = found
            if date[:7] != b['month']:
                if url not in report['mismatched']:
                    report['mismatched'].append(url)
                continue
            if shared and kind != _shared_kind(heading):
                continue
        slots.setdefault((date, b['type'], kind), set()).add(url)

    records = {}
    for (date, mtype, kind), urls in sorted(slots.items()):
        if len(urls) > 1:
            report['conflicts'].append((date, mtype, kind))
            continue
        mid = '%s-%s' % (date, re.sub(r'[^a-z0-9]+', '-', mtype.lower()).strip('-'))
        record = records.setdefault(mid, {
            'body': body, 'date': date, 'id': mid, 'title': mtype,
            'agendaUrl': None, 'minutesUrl': None, 'videoUrl': None,
            'hasPreviousVersions': False,
        })
        record['%sUrl' % kind] = next(iter(urls))
    meetings = sorted(records.values(), key=lambda m: (m['date'], m['id']), reverse=True)
    return meetings, report


def snapshot_page(url, timeout=60, settle=3):
    """Render `url` in headless Chrome and return the position snapshot.

    Waits until the button count holds steady across `settle` polls, as Wix keeps
    adding components after first paint."""
    from playwright.sync_api import sync_playwright  # lazy: parser tests need no browser

    launch = {'channel': os.environ['CHROME_CHANNEL']} if os.environ.get('CHROME_CHANNEL') else {}
    count = "document.querySelectorAll('a[href*=\"/_files/ugd/\"]').length"
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch)
        try:
            page = browser.new_page(viewport=VIEWPORT)
            # Not 'networkidle': Wix polls analytics forever, so it never fires.
            page.goto(url, wait_until='domcontentloaded', timeout=timeout * 1000)
            page.wait_for_selector('a[href*="/_files/ugd/"]', timeout=timeout * 1000)
            last, steady = -1, 0
            deadline = time.time() + timeout
            while steady < settle and time.time() < deadline:
                n = page.evaluate(count)
                steady = steady + 1 if n == last else 0
                last = n
                time.sleep(1)
            return page.evaluate(COLLECT_JS)
        finally:
            browser.close()


def pdf_downloader(pause=PAUSE_SECONDS, sleep=time.sleep):
    """A download(url) -> bytes | None for this site's files: spaced out, and silent
    once the site has refused several in a row. The topic tagger uses it too."""
    state = {'asked': False, 'failed': 0}

    def download(url):
        if state['failed'] >= MAX_FAILED_IN_A_ROW:
            return None
        if state['asked']:
            sleep(pause)
        state['asked'] = True
        data = fetch_bytes(url, headers={'User-Agent': 'votega.org/1.0 (meeting scraper)'},
                           retries=ATTEMPTS, rate_limit_backoff=RATE_LIMIT_WAIT)
        # Flushed so the CI log's timestamps show how often the site let us ask.
        print('  wixbuttons: %s %s' % ('refused' if data is None else 'downloaded',
                                       url.rsplit('/', 1)[-1]), flush=True)
        if data is None:
            state['failed'] += 1
            if state['failed'] == MAX_FAILED_IN_A_ROW:
                print('::warning::wixbuttons: %d downloads in a row failed; leaving the rest '
                      'for the next run' % MAX_FAILED_IN_A_ROW)
            return None
        state['failed'] = 0
        return data

    return download


def _hand_over(url, data):
    """Leave the WHOLE document's text for the tagger, so it is not downloaded again."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'meeting.pdf')
        with open(path, 'wb') as f:
            f.write(data)
        text, method = extract_text(path)
    text_handoff.save(url, text, method, hashlib.sha256(data).hexdigest())


def pdf_reader(pause=PAUSE_SECONDS, sleep=time.sleep):
    """A read_page(url) that downloads the PDF and returns page 1: text layer, else OCR."""
    download = pdf_downloader(pause=pause, sleep=sleep)

    def read_page(url):
        data = download(url)
        if data is None:
            return None
        if os.environ.get(text_handoff.ENV):
            _hand_over(url, data)
        # A folder of its own: OCR picks up every page image it finds beside the file.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'meeting.pdf')
            with open(path, 'wb') as f:
                f.write(data)
            pages = pdftotext_pages(path)
            if pages and len(pages[0].strip()) >= MIN_PAGE_CHARS:
                return pages[0]
            return ocr_pdf(path, tmp, max_pages=1) or None

    return read_page


def fetch_wixbuttons_meetings(agendas_url, body='Board of Commissioners', since=None,
                              previous=None, timeout=60, snapshotter=snapshot_page,
                              reader=None):
    """Returns (meetings, bodies_seen), or (None, None) if the page cannot be read or
    cannot be trusted. `snapshotter` and `reader` are injectable for tests."""
    buttons = []
    for attempt in range(2):
        try:
            buttons = parse_snapshot(snapshotter(agendas_url, timeout=timeout), since=since)
        except Exception as e:  # noqa: BLE001 - one place's failure must not stop the run
            print('  wixbuttons: attempt %d failed for %s: %s' % (attempt + 1, agendas_url, e),
                  file=sys.stderr)
        if buttons:
            break
    if not buttons:
        print('  wixbuttons: no month buttons found on %s - the page layout has changed'
              % agendas_url, file=sys.stderr)
        return None, None

    meetings, report = build_meetings(buttons, reader or pdf_reader(), previous, body)
    read, wrong = report['read'], len(report['mismatched'])
    print('  wixbuttons: %d buttons, %d meetings, %d file(s) newly dated; other month: %s; '
          'unreadable: %s; conflicting slots: %s'
          % (len(buttons), len(meetings), read, report['mismatched'] or 'none',
             report['unreadable'] or 'none', report['conflicts'] or 'none'))
    if read and wrong / read > MAX_MISMATCH_SHARE:
        print('  wixbuttons: %d of %d files name another month - the page layout has changed'
              % (wrong, read), file=sys.stderr)
        return None, None
    if not meetings:
        print('  wixbuttons: no document could be dated on %s' % agendas_url, file=sys.stderr)
        return None, None
    return meetings, [body]
