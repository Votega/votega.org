#!/usr/bin/env python3
"""Invariants of the Laserfiche WebLink 9 adapter (lib/weblink.py). No network.

Fixtures are trimmed copies of Mitchell County's real repository pages (MCCi
Innovations' WebLink 9, dbid 3), saved 2026-11-29 after the public "LogName"
auto-login:
  * weblink-mitchell-decade.html  Minutes > 2020's: seven year folders, no documents
  * weblink-mitchell-2026.html    Minutes > 2020's > 2026: 20 minutes documents
  * weblink-signin.html           what the same folder URL returns WITHOUT a session

What is pinned, and why:
  * Folders and documents are told apart by the link target (../<id>/Row1.aspx vs
    ../../doc/<id>/Page1.aspx), and a document name "09-08-2026 Regular Meeting" gives the
    date and the meeting type. The 2026 dates were checked by hand against the
    folder a person browsed.
  * A document whose name has no leading date is skipped and reported, never guessed.
  * Every meeting's minutes link is the repository's public login URL, NOT the
    document URL: without the session that login creates, a document URL lands on a
    Sign In page (checked 2026-11-29), so it would be a dead link for every visitor.
  * Folders list 25 entries a page; the next page is followed by its link
    (Row26.aspx), and a "Page 1 of 2" with no next link fails rather than stopping at
    page 1. weblink-mitchell-2020-p1/p2.html are the two pages of the 2020 folder.
  * A Sign In page and a listing with no table fail loudly; a silently partial or
    empty list would look like no meetings.

Run: python scripts/test_weblink.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from lib import weblink as W  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def fixture(name):
    return open(os.path.join(HERE, 'fixtures', name), encoding='utf-8').read()


DECADE = fixture('weblink-mitchell-decade.html')
Y2026 = fixture('weblink-mitchell-2026.html')
SIGNIN = fixture('weblink-signin.html')
BASE = 'https://weblink.mccinnovations.com/WebLink'
REPO = W.login_url(BASE, 3, 'Mitchell County')

failures = []


def check(cond, msg):
    print('  %s  %s' % ('ok  ' if cond else 'FAIL', msg))
    if not cond:
        failures.append(msg)


def raises(fn, needle):
    try:
        fn()
    except ValueError as e:
        return needle in str(e)
    return False


print('Login URL')
check(REPO == 'https://weblink.mccinnovations.com/WebLink/Login.aspx?dbid=3&LogName=Mitchell%20County',
      'the public auto-login URL, space percent-encoded: %s' % REPO)
check(W.login_url(BASE + '/', '3', 'Mitchell County') == REPO, 'a trailing slash on base_url changes nothing')

print('Listing pages')
dec = W.parse_listing(DECADE)
check([n for _, n in dec['folders']] == ['2020', '2021', '2022', '2023', '2024', '2025', '2026'],
      'decade folder lists its seven year folders: %r' % [n for _, n in dec['folders']])
check(dict((n, i) for i, n in dec['folders']).get('2026') == 201302, 'folder ids are read from the link')
check(dec['documents'] == [], 'and no documents')

yr = W.parse_listing(Y2026)
check(len(yr['documents']) == 20 and not yr['folders'], '2026 folder: 20 documents, no folders')
check(yr['documents'][0] == (201305, '01-13-2026 Regular Meeting'),
      'name is the visible text, without "[Icon]" or the aria "Document" suffix: %r' % (yr['documents'][0],))

print('Meetings')
meetings, skipped = W.to_meetings(yr['documents'], body='Board of Commissioners', repo_url=REPO)
by = {m['id']: m for m in meetings}
check(len(meetings) == 20 and not skipped, '20 dated documents -> 20 meetings, none skipped')
check([m['date'] for m in meetings][:2] == ['2026-09-28', '2026-09-08'], 'newest first')
sep = by.get('2026-09-08-regular-meeting', {})
check(sep.get('title') == 'September 8, 2026 Regular Meeting' and sep.get('body') == 'Board of Commissioners',
      'title = long date + type from the name: %r' % sep.get('title'))
check(sep.get('minutesUrl') == REPO, 'minutes link is the repository login, not a session-only doc URL')
check(sep.get('agendaUrl') is None and sep.get('videoUrl') is None, 'no agenda or video is invented')
check(sep.get('docId') == 202504, 'the WebLink document id is kept for reference: %r' % sep.get('docId'))
check('2026-06-29-public-hearing' in by and '2026-06-29-work-session' in by,
      'two meetings on one date with different types stay two meetings')
check('2026-04-13-regular-meeting' in by and '2026-04-14-regular-meeting' in by,
      'consecutive-day regular meetings are both kept')

odd, odd_skipped = W.to_meetings([(1, 'Minutes index'), (2, '13-45-2026 Regular Meeting'),
                                  (3, '1-9-26 Called Meeting'), (4, '03.02.2021 Regular Meeting')],
                                 body='BOC', repo_url=REPO)
check(sorted(m['date'] for m in odd) == ['2021-03-02', '2026-01-09'],
      'one-digit month/day, two-digit year and dotted dates parse: %r' % [m['date'] for m in odd])
check(odd_skipped == ['Minutes index', '13-45-2026 Regular Meeting'],
      'no date, or an impossible date -> skipped and reported: %r' % odd_skipped)
dup, _ = W.to_meetings([(1, '05-12-2026 Regular Meeting'), (2, '05-12-2026 Regular Meeting')],
                       body='BOC', repo_url=REPO)
check(sorted(m['id'] for m in dup) == ['2026-05-12-regular-meeting', '2026-05-12-regular-meeting-2'],
      'a repeated date + type gets a numbered id, never a collision')
messy, _ = W.to_meetings([(1, '06-29-2021 Public Hearing ‎(2)‎'), (2, '06-29-2021 Public Hearing'),
                          (3, '03-08-2022 - Regular Meeting'), (4, '03-09-2022 Called Meeting (Budget)')],
                         body='BOC', repo_url=REPO)
mb = {m['id']: m['title'] for m in messy}
check(sorted(mb) == ['2021-06-29-public-hearing', '2021-06-29-public-hearing-2',
                     '2022-03-08-regular-meeting', '2022-03-09-called-meeting-budget'],
      'Laserfiche\'s "(2)" copy suffix and its invisible direction marks are dropped (the copy '
      'gets a numbered id instead), a leading dash is dropped, a real parenthetical stays: %r' % sorted(mb))
check(mb.get('2022-03-08-regular-meeting') == 'March 8, 2022 Regular Meeting', 'clean title: %r'
      % mb.get('2022-03-08-regular-meeting'))
nolabel, _ = W.to_meetings([(9, '05-12-2026')], body='BOC', repo_url=REPO)
check(nolabel and nolabel[0]['id'] == '2026-05-12-meeting' and nolabel[0]['title'] == 'May 12, 2026 Meeting',
      'a bare date names a generic meeting')
recent, _ = W.to_meetings(yr['documents'], body='BOC', repo_url=REPO, since='2026-09-01')
check([m['date'] for m in recent] == ['2026-09-28', '2026-09-08'], '`since` drops older meetings')

print('Failure modes')
check(raises(lambda: W.parse_listing(SIGNIN), 'Sign In'), 'a Sign In page (no session) -> refuse')
check(raises(lambda: W.parse_listing('<html><head><title>x</title></head><body></body></html>'), 'listing'),
      'no listing at all -> refuse (layout change)')
paged = Y2026.replace('Page 1 of 1', 'Page 1 of 2')
check(raises(lambda: W.parse_listing(paged), 'next-page'),
      'says "Page 1 of 2" but has no next-page link -> refuse rather than read page 1 only')

print('Paging (2020: 33 entries, 25 per page)')
p1 = W.parse_listing(fixture('weblink-mitchell-2020-p1.html'))
p2 = W.parse_listing(fixture('weblink-mitchell-2020-p2.html'))
check(len(p1['documents']) == 25 and p1['next'] == '/WebLink/3/fol/174702/Row26.aspx',
      'page 1: 25 documents and the next-page link: %r' % p1['next'])
check(len(p2['documents']) == 8 and p2['next'] is None,
      'page 2: 8 documents, no next page (its "first page" links are not followed)')
check(p1['total'] == p2['total'] == 33, 'both pages report the folder total: %r' % p1['total'])
check(W.next_url(BASE, p1['next']) == BASE + '/3/fol/174702/Row26.aspx',
      'a root-relative next link resolves against the host, not doubled /WebLink/WebLink')
all20, _ = W.to_meetings(p1['documents'] + p2['documents'], body='BOC', repo_url=REPO)
check(len(all20) == 33 and min(m['date'] for m in all20).startswith('2020-01')
      and max(m['date'] for m in all20).startswith('2020-12'),
      '33 meetings spanning January-December 2020')
check(raises(lambda: W.to_meetings([], body='BOC', repo_url=REPO, require=True), 'no dated'),
      'walking the tree and finding no dated documents -> refuse')

if failures:
    print('\n%d check(s) FAILED' % len(failures))
    sys.exit(1)
print('\nAll WebLink adapter invariants hold.')
