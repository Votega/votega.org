#!/usr/bin/env python3
"""Adapter for minutes kept in a Laserfiche WebLink 9 repository (e.g. MCCi's
weblink.mccinnovations.com, which hosts Mitchell County's minutes).

A WebLink repository is a folder tree. Mitchell keeps one document per meeting under
Minutes > 2020's > <year>, each named "MM-DD-YYYY <meeting type>" ("09-08-2026 Regular
Meeting"). There is no meetings list or agenda: the adapter walks the configured
folder, reads every document name, and turns each dated name into a meeting.

ACCESS. The repository has no anonymous access; it offers a public "LogName"
auto-login (Login.aspx?dbid=<n>&LogName=<name>) that sets a session cookie. The
adapter logs in that way, then reads folder listings within the session.

LINKS - read before changing. A document URL (DocView.aspx?id=..., doc/<id>/Page1.aspx,
or the openpdf / ElectronicFile download forms) opened WITHOUT that session lands on a
Sign In page, and the PDF export is also session-bound (the repository requires an
export reason). So a per-document link would be dead for every visitor. Each meeting's
`minutesUrl` is therefore the repository's public login URL, which does work: it opens
the repository, from which the visitor browses to the meeting. The document id is kept
as `docId` so a direct link can be switched on if the repository ever allows it.

Rules, because a listing like this changes without notice:
  * Folders and documents are told apart by link target (<id>/Row1.aspx vs
    doc/<id>/Page1.aspx), never by icon or position.
  * The date comes only from the start of the document name; a name without one, or
    with an impossible date, is skipped and reported, never guessed.
  * Folders list 25 entries a page. Later pages are reached through the pager's
    next-page link (Row26.aspx, Row51.aspx...), and the entries read across all pages
    must equal the folder's "N Entries" total.
  * A Sign In page (the login did not take), a page with no listing, a "Page 1 of 2"
    with no next-page link, a short count and a tree with no dated documents all fail
    loudly.

`parse_listing` and `to_meetings` are pure, so they are tested offline against real
pages (scripts/test_weblink.py); `fetch_weblink_meetings` is the thin network wrapper.

Import from a generator in scripts/:
    from lib.weblink import fetch_weblink_meetings
"""

import html
import http.cookiejar
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import quote

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120 Safari/537.36')
MAX_DEPTH = 3        # e.g. Minutes > 2020's > 2026 is depth 2 from "Minutes"
MAX_FOLDERS = 200    # a guard against a mis-set folder_id walking a whole repository

# Inside a folder page, a subfolder links as `../<id>/Row1.aspx` and a document as
# `../../doc/<id>/Page1.aspx`, so Row1 vs Page1 is what tells them apart.
_LINK = re.compile(
    r'<a\b[^>]*\bhref="(?:\.\./)*(?:(?:fol|doc)/)?(\d+)/(Row|Page)1\.aspx"[^>]*'
    r'class="DocumentBrowserNameLink"[^>]*>(.*?)</a>', re.S | re.I)
_SPAN = re.compile(r'<span>(.*?)</span>', re.S)
_PAGES = re.compile(r'Page\s+(\d+)\s+of\s+(\d+)', re.I)
_TOTAL = re.compile(r'(\d+)\s+Entr(?:y|ies)', re.I)
_NEXT = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*class="[^"]*PageableListNextPageLink', re.I)
_TITLE = re.compile(r'<title>\s*(.*?)\s*</title>', re.S | re.I)
_DATE = re.compile(r'^\s*(\d{1,2})[-./](\d{1,2})[-./](\d{4}|\d{2})\b\s*(.*)$')


def login_url(base_url, dbid, log_name):
    return '%s/Login.aspx?dbid=%s&LogName=%s' % (str(base_url).rstrip('/'), dbid,
                                                  quote(str(log_name)))


def folder_url(base_url, dbid, folder_id):
    return '%s/%s/fol/%s/Row1.aspx' % (str(base_url).rstrip('/'), dbid, folder_id)


def _clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))).strip()


def next_url(base_url, href):
    """A pager href ("/WebLink/3/fol/174702/Row26.aspx") as an absolute URL."""
    m = re.match(r'(https?://[^/]+)', str(base_url))
    return href if href.startswith('http') else (m.group(1) if m else '') + href


def parse_listing(page_html):
    """One page of a folder listing -> {'folders': [(id, name)], 'documents': [(id, name)],
    'next': href of the next page or None, 'total': the folder's entry count or None}.
    Folders list 25 entries a page; follow 'next' for the rest.
    Raises ValueError when the page cannot be trusted (see module docstring)."""
    title = _TITLE.search(page_html)
    if title and 'sign in' in _clean(title.group(1)).lower():
        raise ValueError('got the Sign In page - the LogName auto-login did not take')
    pages = _PAGES.search(page_html)
    if not pages:
        raise ValueError('no folder listing on the page (layout change?)')
    nxt = _NEXT.search(page_html)
    if int(pages.group(1)) < int(pages.group(2)) and not nxt:
        raise ValueError('%s but no next-page link - the rest would be missed' % pages.group(0))
    total = _TOTAL.search(page_html)
    out = {'folders': [], 'documents': [],
           'next': html.unescape(nxt.group(1)) if nxt and int(pages.group(1)) < int(pages.group(2)) else None,
           'total': int(total.group(1)) if total else None}
    for ident, kind, inner in _LINK.findall(page_html):
        span = _SPAN.search(inner)
        name = _clean(span.group(1) if span else inner.replace('[Icon]', ''))
        out['folders' if kind.lower() == 'row' else 'documents'].append((int(ident), name))
    return out


def _label(rest):
    """The meeting type after the date. Laserfiche names a second document with the same
    name "<name> (2)", wrapped in invisible left-to-right marks: that is a copy marker,
    not part of the type, so it goes (the duplicate still gets its own numbered id).
    A separator left after the date ("03-08-2022 - Regular Meeting") goes too."""
    s = _clean(re.sub(r'[‎‏]', '', rest or ''))
    s = re.sub(r'\s*\(\d+\)$', '', s) if '‎' in (rest or '') else s
    return re.sub(r'^[-–—:,\s]+', '', s).strip()


def _slug(s):
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')


def _long_date(iso):
    d = datetime.strptime(iso, '%Y-%m-%d')
    return '%s %d, %d' % (d.strftime('%B'), d.day, d.year)


def to_meetings(documents, body, repo_url, since=None, require=False):
    """[(doc_id, name)] -> (meetings newest first, [skipped names]).
    `require` raises when no document yields a meeting (a whole-tree result)."""
    start = str(since) if since else None
    meetings, skipped, seen = [], [], {}
    for doc_id, name in documents:
        m = _DATE.match(name or '')
        date = None
        if m:
            mo, dy, yr = m.group(1), m.group(2), m.group(3)
            yr = ('20' + yr) if len(yr) == 2 else yr
            try:
                date = datetime(int(yr), int(mo), int(dy)).strftime('%Y-%m-%d')
            except ValueError:
                date = None
        if not date:
            skipped.append(name)
            continue
        if start and date < start:
            continue
        label = _label(m.group(4))
        key = (date, _slug(label))
        n = seen[key] = seen.get(key, 0) + 1
        stem = '%s-%s' % (date, _slug(label) or 'meeting')
        meetings.append({
            'body': body,
            'date': date,
            'id': stem if n == 1 else '%s-%d' % (stem, n),
            'title': '%s %s' % (_long_date(date), label or 'Meeting'),
            'agendaUrl': None,
            'minutesUrl': repo_url,
            'videoUrl': None,
            'docId': doc_id,
            'hasPreviousVersions': False,
        })
    if require and not meetings:
        raise ValueError('no dated documents found under the folder')
    meetings.sort(key=lambda x: (x['date'], x['id']), reverse=True)
    return meetings, skipped


def _get(opener, url, timeout, tries=3):
    for attempt in range(1, tries + 1):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with opener.open(req, timeout=timeout) as r:
                return r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        if attempt < tries:
            time.sleep(2 * attempt)
    raise urllib.error.URLError('gave up after %d tries: %s' % (tries, url))


def fetch_weblink_meetings(base_url, dbid, log_name, folder_id,
                           body='Board of Commissioners', since=None, timeout=40):
    """Returns (meetings, [body]), or (None, None) if the repository cannot be read or
    cannot be trusted."""
    repo = login_url(base_url, dbid, log_name)
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    try:
        _get(opener, repo, timeout)                 # sets the session cookie
        docs, queue, visited, skipped_all = [], [(int(folder_id), 0)], set(), []
        while queue:
            fid, depth = queue.pop(0)
            if fid in visited:
                continue
            visited.add(fid)
            if len(visited) > MAX_FOLDERS:
                raise ValueError('more than %d folders under %s - is folder_id right?'
                                 % (MAX_FOLDERS, folder_id))
            url, folders, here, total, pages = folder_url(base_url, dbid, fid), [], [], None, 0
            while url:
                pages += 1
                if pages > 40:
                    raise ValueError('folder %s: more than 40 pages - pager loop?' % fid)
                listing = parse_listing(_get(opener, url, timeout))
                here += listing['documents']
                folders += listing['folders']
                if listing['total'] is not None:
                    total = listing['total']
                url = next_url(base_url, listing['next']) if listing['next'] else None
            # Every page reports the folder's entry count; reading fewer (or more) entries
            # than that means a page was missed or read twice.
            if total is not None and len(folders) + len(here) != total:
                raise ValueError('folder %s lists %d entries but %d were read'
                                 % (fid, total, len(folders) + len(here)))
            docs += here
            if depth < MAX_DEPTH:
                queue += [(sub, depth + 1) for sub, _ in folders]
        meetings, skipped_all = to_meetings(docs, body, repo, since=since, require=True)
    except (ValueError, urllib.error.URLError, urllib.error.HTTPError) as e:
        print('  weblink: %s (%s)' % (e, folder_url(base_url, dbid, folder_id)), file=sys.stderr)
        return None, None
    print('  weblink: %d folder(s), %d document(s), %d meeting(s); skipped %s'
          % (len(visited), len(docs), len(meetings), skipped_all or 'none'))
    return meetings, [body]
