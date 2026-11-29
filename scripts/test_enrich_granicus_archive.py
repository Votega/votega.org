#!/usr/bin/env python3
"""Granicus viewer links read by enrich_ocr_meetings.py. No network.

A place whose primary platform serves PDFs can carry a Granicus `archive:` (Floyd:
CivicClerk now, Granicus before Feb 2026). Those rows link to AgendaViewer.php, which
302s to an S3 bucket whose name has underscores, so a plain fetch fails TLS
verification every time. The agenda behind it is HTML, not a PDF.

Pinned:
  * The S3 redirect is read through the path-style URL, never by a plain fetch.
  * An HTML agenda is classified as HTML; a PDF one still goes through PDF extraction.
  * An unpublished agenda keeps the meeting's earlier record.
  * Other places' PDF links are fetched exactly as before.

Run: python scripts/test_enrich_granicus_archive.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enrich_granicus_meetings as G  # noqa: E402
import enrich_ocr_meetings as E  # noqa: E402

failures = []


def check(cond, msg):
    print('  %s  %s' % ('ok  ' if cond else 'FAIL', msg))
    if not cond:
        failures.append(msg)


VIEWER = 'https://floydcountyga.granicus.com/AgendaViewer.php?view_id=1&clip_id=131'
S3_VHOST = ('https://granicus_production_attachments.s3.amazonaws.com'
            '/floydcountyga/10dd.html')
S3_PATH = ('https://s3.amazonaws.com/granicus_production_attachments'
           '/floydcountyga/10dd.html')
PDF_URL = 'https://floydcountyga.api.civicclerk.com/v1/file(1)'
HTML = b'<html><body><p>Public hearing on a rezoning request.</p></body></html>'
PDF = b'%PDF-1.7 stand-in'

fetched, requested, routes = [], [], {}


def fake_fetch(url, **_):
    fetched.append(url)
    return PDF


def fake_get(url, timeout=30):
    requested.append(url)
    return routes.get(url, (404, None, None))


E.fetch_bytes = fake_fetch
E.extract_text = lambda path: ('The board heard a rezoning request.', 'pdftotext')
G._get = fake_get


def meeting(url):
    return {'id': 'granicus:131', 'date': '2026-01-27', 'body': 'Board of Commissioners',
            'title': 'Board of Commissioners', 'agendaUrl': url, 'minutesUrl': None}


def run(url, cache=None, **net):
    del fetched[:], requested[:]
    routes.clear()
    routes.update(net.get('net') or {})
    return E.enrich_meeting(meeting(url), cache or {}, reclassify=True)


print('HTML agenda behind the S3 redirect')
rec = run(VIEWER, net={VIEWER: (302, S3_VHOST, None), S3_PATH: (200, None, HTML)})
check(not fetched, 'no plain fetch of the viewer link: %r' % fetched)
check(requested == [VIEWER, S3_PATH], 'read through the path-style url: %r' % requested)
check(bool(rec) and rec['textMethod'] == 'html', 'classified as HTML: %r' % (rec and rec['textMethod']))
check(bool(rec) and 'rezoning' in rec['tags'], 'the agenda text is tagged')
check(bool(rec) and rec['topicExcerpts'].get('rezoning'), 'excerpts are captured from HTML text')
check(bool(rec) and rec['sourceUrl'] == VIEWER, 'the record links to the viewer')

print('PDF behind the viewer')
rec = run(VIEWER, net={VIEWER: (200, None, PDF)})
check(bool(rec) and rec['textMethod'] == 'pdftotext' and 'rezoning' in rec['tags'],
      'a PDF is still extracted as a PDF')

print('Unpublished agenda')
earlier = {'granicus:131': {'id': 'granicus:131', 'tags': ['budget'], 'textSourceUrl': VIEWER,
                            'textMethod': 'html', 'date': '2026-01-27',
                            'body': 'Board of Commissioners'}}
rec = run(VIEWER, cache=E.index_prior(list(earlier.values())),
          net={VIEWER: (302, 'https://floydcountyga.granicus.com/core/error/404', None)})
check(bool(rec) and rec['tags'] == ['budget'], 'the earlier record is kept: %r' % rec)

print('Any other PDF link')
rec = run(PDF_URL)
check(fetched == [PDF_URL] and not requested, 'fetched as before: %r %r' % (fetched, requested))

print('')
if failures:
    print('FAILED: %d' % len(failures))
    sys.exit(1)
print('Granicus archive reads hold.')
