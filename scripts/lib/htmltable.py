#!/usr/bin/env python3
"""Adapter for counties that publish meetings as a plain server-rendered HTML table
with Date | Agenda | Minutes (| Video) columns.

Houston County's Meeting Minutes page is the first: a table whose rows are present in
the static HTML (the page's DataTables script only sorts and pages them), one row per
meeting, each cell either empty or holding a link. No JavaScript is needed, so this is
a plain fetch.

Rules, because a table like this changes without notice:
  * Columns are found by HEADER TEXT (date / agenda / minutes / video), never by
    position, so a reordered or added column does not shift documents under the wrong
    heading.
  * The date comes from the first cell. Houston puts a hidden sortable `YYYYMMDD` in a
    span ahead of the visible `M/D/YYYY`; either is accepted, the hidden one first.
    A row with no parseable date is skipped and reported, never guessed.
  * Hrefs are made absolute and percent-encoded (the county's file names hold spaces
    and double spaces, e.g. `2026-10-20  Minutes.pdf`), without double-encoding a
    name that is already encoded.
  * A table with rows but no document links anywhere is treated as a layout change
    and fails, rather than publishing meetings stripped of their links.

A second mode covers tables with NO header row (Tift County's Revize "resource library":
`11/03/26 | Commission Work Session | Agenda | Minutes ...`, one row per meeting). When
no header-labelled table exists, rows whose first cell is a date are read instead, the
meeting type comes from the second cell, and each link is classified by its own text
(agenda / minutes / video). A link whose text says none of those is ignored, and two
different documents of one kind in a row are left unlinked, never picked between.

Two opt-in settings, for a page that splits meetings across many tables (Ben Hill: one
per meeting type per year, in tabs):

  * `all_tables` - read every table with the headers, not just the first. The h1-h6
    heading just before a table names its meeting type ("Special Called Meetings"), which
    goes into the title and id, so two types on one date stay two meetings. A table with
    no heading of its own inherits none. The body is unchanged.
  * `since` (YYYY-MM-DD) - drop meetings before this date.

And one for a table whose meeting type sits in its own column (Harris: Date | Description |
Minutes | Video, one table per year headed "2026 Approved BOC Minutes"):

  * `label_column` - header text of the column that names each row's meeting type
    ("Description"). Its cell becomes the title and id, so "Regular Session" and
    "Special Called Session" on one date stay two meetings; an empty cell falls back to
    the table heading (with `all_tables`). Opt-in, because switching an existing place
    to it renames every meeting id. A label_column that no matched table has is an error.

An href that begins with a quote (`href='"/uploads/x.pdf'`) is broken markup on the
source page and is never published.

`parse_table` is pure (HTML in, meetings out) so it is tested offline against a real
page; `fetch_htmltable_meetings` is the thin fetching wrapper.

Import from a generator in scripts/:
    from lib.htmltable import fetch_htmltable_meetings
"""

import re
import sys
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from lib.http import fetch_bytes
from lib.month_dates import parse_month_name_date

_HIDDEN_DATE = re.compile(r'^\d{8}$')
_SLASH_DATE = re.compile(r'(\d{1,2})/(\d{1,2})/(\d{4})')
_SLASH_DATE_2 = re.compile(r'(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})')


def _clean(s):
    return re.sub(r'\s+', ' ', (s or '').replace('\xa0', ' ')).strip()


class _Tables(HTMLParser):
    """Collect every <table> as {'headers': [text], 'rows': [[cell]]}, a cell being
    {'text': str, 'links': [(href, text)]}."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self._t = None
        self._row = None
        self._cell = None
        self._in_th = False
        self._a = None
        self.base = None
        self._heading = None      # text of a heading currently open
        self._last_heading = ''   # the latest heading not yet claimed by a table

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'base' and a.get('href') and self.base is None:
            self.base = a['href'].strip()
        if tag == 'table':
            self._t = {'headers': [], 'rows': [], 'heading': self._last_heading}
            self._last_heading = ''
            self.tables.append(self._t)
        elif self._t is None:
            if re.fullmatch(r'h[1-6]', tag):
                self._heading = ''
            elif tag == 'br' and self._heading is not None:
                self._heading += ' '
            return
        elif tag == 'tr':
            self._row = {'cells': [], 'th': []}
        elif tag in ('td', 'th') and self._row is not None:
            self._cell = {'text': '', 'links': [], 'th': tag == 'th'}
        elif tag == 'a' and self._cell is not None and a.get('href'):
            self._a = {'href': a['href'], 'text': ''}

    def handle_data(self, data):
        if self._heading is not None:
            self._heading += data
        if self._cell is not None:
            self._cell['text'] += data
            if self._a is not None:
                self._a['text'] += data

    def handle_endtag(self, tag):
        if re.fullmatch(r'h[1-6]', tag) and self._heading is not None:
            self._last_heading = _clean(self._heading)
            self._heading = None
        elif tag == 'a' and self._a is not None and self._cell is not None:
            self._cell['links'].append((self._a['href'], _clean(self._a['text'])))
            self._a = None
        elif tag in ('td', 'th') and self._cell is not None and self._row is not None:
            self._cell['text'] = _clean(self._cell['text'])
            (self._row['th'] if self._cell['th'] else self._row['cells']).append(self._cell)
            self._cell = None
        elif tag == 'tr' and self._row is not None and self._t is not None:
            if self._cell is not None:
                # Houston never closes the Video </td>; flush it at the row end.
                if self._a is not None:
                    self._cell['links'].append((self._a['href'], _clean(self._a['text'])))
                    self._a = None
                self._cell['text'] = _clean(self._cell['text'])
                (self._row['th'] if self._cell['th'] else self._row['cells']).append(self._cell)
                self._cell = None
            if self._row['th'] and not self._row['cells']:
                self._t['headers'] = [c['text'] for c in self._row['th']]
            elif self._row['cells']:
                self._t['rows'].append(self._row['cells'])
            self._row = None
        elif tag == 'table':
            self._t = None


def _encode(base_url, href):
    """Absolute, percent-encoded URL; an already-encoded name is left alone."""
    parts = urlsplit(urljoin(base_url, href.strip()))
    path = quote(parts.path, safe="/%:@&=+$,;~()'!*")
    # Revize appends `?t=<timestamp>` to a file's URL and changes it on every edit; the
    # bare URL serves the same file, and a stable link keeps the enrichment cache warm.
    query = '' if re.fullmatch(r't=\d{10,}', parts.query) else parts.query
    return urlunsplit((parts.scheme, parts.netloc, path, query, ''))


def _iso(y, m, d):
    try:
        return datetime(int(y), int(m), int(d)).strftime('%Y-%m-%d')
    except ValueError:
        return None


def _row_date(cell):
    """ISO date for a row. Houston prints a hidden sortable `YYYYMMDD` immediately
    before the visible `M/D/YYYY`, so the cell text reads `202609229/22/2026` with no
    separator - a slash-date search on that string finds `29/22/2026`. The visible date
    is therefore taken from the link text (or the text after the 8 digits), and when
    both are present they must agree, or the row is skipped rather than guessed."""
    text = cell['text']
    hidden = None
    m = re.match(r'(\d{4})(\d{2})(\d{2})', text)
    if m and (len(text) == 8 or _SLASH_DATE.match(text[8:].lstrip())):
        hidden = _iso(*m.groups())
        text = text[8:].lstrip()
    visible = None
    for src in [t for _, t in cell['links']] + [text]:
        v = _SLASH_DATE.fullmatch(src.strip()) or (_SLASH_DATE.match(src.strip()) if src == text else None)
        if v:
            visible = _iso(v.group(3), v.group(1), v.group(2))
            break
    if hidden and visible and hidden != visible:
        return None
    if not (visible or hidden):
        # "January 13, 2026" (Lee County's nimbleCMS tables): a full month-name date only.
        for src in [t for _, t in cell['links']] + [text]:
            visible = parse_month_name_date(src)
            if visible:
                break
    return visible or hidden


def _long_date(iso):
    d = datetime.strptime(iso, '%Y-%m-%d')
    return '%s %d, %d' % (d.strftime('%B'), d.day, d.year)


def _col(headers, word):
    for i, h in enumerate(headers):
        if word in h.lower():
            return i
    return None


def _slug(s):
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')


def _add_meeting(meetings, seen, body, date, label, urls):
    """Append one meeting, or fold into an earlier same-date, same-label one when it
    adds fields and contradicts none (older years list one meeting as two rows: an
    agenda in one, minutes in the other)."""
    key = (date, label)
    host = next((m for m in seen.get(key, [])
                 if all(not (urls[k] and m[k] and urls[k] != m[k]) for k in urls)), None)
    if host:
        for k, v in urls.items():
            host[k] = host[k] or v
        return
    n = len(seen.setdefault(key, [])) + 1
    stem = date + '-' + (_slug(label) or 'meeting')
    m = {'body': body, 'date': date, 'id': stem + ('' if n == 1 else '-%d' % n),
         'title': ('%s %s' % (_long_date(date), label)) if label else '%s Meeting' % _long_date(date)}
    m.update(urls)
    m['hasPreviousVersions'] = False
    seen[key].append(m)
    meetings.append(m)


def _kind(text):
    t = (text or '').lower()
    if 'minute' in t:
        return 'minutesUrl'
    if 'agenda' in t:
        return 'agendaUrl'
    if 'packet' in t:
        return 'packetUrl'       # an agenda only when the row has no "Agenda" link
    if 'video' in t or 'watch' in t or 'youtube' in t or 'vimeo' in t:
        return 'videoUrl'
    return None


def _parse_linktext(tables, base_url, body):
    """Header-less mode (see module docstring). Returns (meetings, report) or None when
    no table looks like a meetings list."""
    meetings, skipped, seen, rows = [], [], {}, 0
    for t in tables:
        if t['headers']:
            continue
        for cells in t['rows']:
            if len(cells) < 2:
                continue
            dm = _SLASH_DATE_2.match(cells[0]['text'].strip())
            if not dm or not any(_kind(tx) for c in cells for _, tx in c['links']):
                continue
            rows += 1
            y = dm.group(3)
            date = _iso(('20' + y) if len(y) == 2 else y, dm.group(1), dm.group(2))
            if not date:
                skipped.append(cells[0]['text'])
                continue
            # The meeting type either follows the date in the same cell (Whitfield) or
            # is the next cell (Tift).
            rest = _clean(cells[0]['text'].strip()[dm.end():])
            label = rest or (_clean(cells[1]['text']) if not cells[1]['links'] else '')
            found = {}
            for c in cells[1:]:
                for href, tx in c['links']:
                    k = _kind(tx)
                    if k:
                        found.setdefault(k, set()).add(_encode(base_url, href))
            urls = {k: (next(iter(found[k])) if len(found.get(k, ())) == 1 else None)
                    for k in ('agendaUrl', 'minutesUrl', 'videoUrl', 'packetUrl')}
            if not urls['agendaUrl'] and 'agendaUrl' not in found:
                urls['agendaUrl'] = urls['packetUrl']
            del urls['packetUrl']
            _add_meeting(meetings, seen, body, date, label, urls)
    if not rows:
        return None
    return meetings, {'rows': rows, 'skippedRows': skipped}


def _type_label(heading):
    """A table heading as one meeting's type: "Public Hearings" -> "Public Hearing"."""
    return re.sub(r'(Meeting|Hearing)s$', r'\1', heading)


def _since_iso(since):
    """`since` as YYYY-MM-DD (YAML hands an unquoted date over as a date object)."""
    s = str(since)
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s) or not _iso(*s.split('-')):
        raise ValueError('since must be a YYYY-MM-DD date, got %r' % since)
    return s


def _finish(meetings, report, since):
    """Apply the start date, refuse a result that cannot be trusted, sort newest first."""
    if not meetings:
        raise ValueError('table found but no row had a parseable date')
    if since:
        start = _since_iso(since)
        kept = [m for m in meetings if m['date'] >= start]
        report['olderRows'] = len(meetings) - len(kept)
        meetings = kept
        if not meetings:
            raise ValueError('no meeting on or after %s' % start)
    report['documents'] = sum(1 for m in meetings for k in ('agendaUrl', 'minutesUrl') if m[k])
    if not report['documents']:
        raise ValueError('%d meetings but no document links - the page layout has changed'
                         % len(meetings))
    meetings.sort(key=lambda m: (m['date'], m['id']), reverse=True)
    return meetings, report


def parse_table(html, base_url, body='Board of Commissioners', all_tables=False,
                since=None, label_column=None):
    """HTML -> (meetings, report). report: {'rows', 'skippedRows', 'documents'}, plus
    'olderRows' when `since` is set.
    Raises ValueError when the page cannot be trusted (see module docstring)."""
    p = _Tables()
    p.feed(html)
    if p.base:
        # A <base href> redirects every relative link (Whitfield's points at the site
        # root, so `Documents/...` is NOT under the page's own folder).
        base_url = urljoin(base_url, p.base)
    matched = []
    for t in p.tables:
        ci = {k: _col(t['headers'], k) for k in ('date', 'agenda', 'minutes', 'video')}
        if ci['date'] is not None and (ci['agenda'] is not None or ci['minutes'] is not None):
            matched.append((t, ci))
            if not all_tables:
                break
    if not any(t['rows'] for t, _ in matched):
        alt = _parse_linktext(p.tables, base_url, body)
        if alt is None:
            raise ValueError('no meetings table with Date and Agenda/Minutes headers found')
        return _finish(alt[0], alt[1], since)

    def link(cells, idx):
        if idx is None or idx >= len(cells):
            return None
        links = {_encode(base_url, h) for h, _ in cells[idx]['links']
                 if not h.strip().startswith(('"', "'"))}
        if len(links) != 1:      # none, or two different documents: never pick one
            return None
        return links.pop()

    if label_column:
        want = label_column.strip().lower()
        for table, cols in matched:
            cols['label'] = _col(table['headers'], want)
        if all(cols['label'] is None for _, cols in matched):
            raise ValueError('label_column %r is not a header of the meetings table' % label_column)

    meetings, skipped, seen, rows = [], [], {}, 0
    for table, cols in matched:
        heading_label = _type_label(table['heading']) if all_tables else ''
        rows += len(table['rows'])
        for cells in table['rows']:
            date = _row_date(cells[cols['date']]) if cols['date'] < len(cells) else None
            if not date:
                skipped.append(_clean(' | '.join(c['text'] for c in cells[:2])))
                continue
            urls = {'agendaUrl': link(cells, cols['agenda']),
                    'minutesUrl': link(cells, cols['minutes']),
                    'videoUrl': link(cells, cols['video'])}
            li = cols.get('label')
            cell_label = _clean(cells[li]['text']) if li is not None and li < len(cells) else ''
            _add_meeting(meetings, seen, body, date, cell_label or heading_label, urls)

    return _finish(meetings, {'rows': rows, 'skippedRows': skipped}, since)


def fetch_htmltable_meetings(agendas_url, body='Board of Commissioners', timeout=40,
                             all_tables=False, since=None, label_column=None):
    """Returns (meetings, bodies_seen), or (None, None) if the page cannot be read or
    cannot be trusted."""
    raw = fetch_bytes(agendas_url, timeout=timeout, label='htmltable')
    if not raw:
        return None, None
    try:
        meetings, report = parse_table(raw.decode('utf-8', 'replace'), agendas_url, body=body,
                                       all_tables=all_tables, since=since,
                                       label_column=label_column)
    except ValueError as e:
        print('  htmltable: %s (%s)' % (e, agendas_url), file=sys.stderr)
        return None, None
    print('  htmltable: %d meetings, %d documents; skipped rows %s'
          % (len(meetings), report['documents'], report['skippedRows'] or 'none'))
    return meetings, [body]
