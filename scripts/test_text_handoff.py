#!/usr/bin/env python3
"""Text passed from the scrape to the topic tagger (lib/text_handoff). No network.

Oglethorpe's file host answers 429 after a couple of downloads, so a file the
scraper has read must not be downloaded again to tag it. Pinned:
  * Without the handoff folder nothing is written or read.
  * Only real text is handed over; a damaged entry counts as missing.
  * The tagger reads handed-over text with no request at all.
  * A wixbuttons file it still has to download goes through the paced downloader.

Run: python scripts/test_text_handoff.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enrich_ocr_meetings as E  # noqa: E402
from lib import text_handoff as H  # noqa: E402
from lib import wixbuttons as W  # noqa: E402

failures = []


def check(msg, got, want):
    ok = got == want
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', msg))
    if not ok:
        print('        got:  %r\n        want: %r' % (got, want))
        failures.append(msg)


URL = 'https://x.example/_files/ugd/a.pdf'
TEXT = 'The board heard a rezoning request.'
plain, paced = [], []
E.fetch_bytes = lambda url, **_: plain.append(url)
E.extract_text = lambda path: (TEXT, 'pdftotext')


def paced_fetch(url, **_):
    paced.append(url)
    return b'%PDF-1.7 stand-in'


W.fetch_bytes = paced_fetch

meeting = {'id': '2026-01-05-regular-meeting', 'date': '2026-01-05',
           'body': 'Board of Commissioners', 'title': 'Regular Meeting',
           'agendaUrl': URL, 'minutesUrl': None}

with tempfile.TemporaryDirectory() as tmp:
    os.environ.pop(H.ENV, None)
    print('No handoff folder')
    H.save(URL, TEXT, 'ocr', 'abc')
    check('nothing is read back', H.load(URL), None)

    os.environ[H.ENV] = os.path.join(tmp, 'handoff')
    print('Store')
    check('an unknown file', H.load(URL), None)
    H.save(URL, TEXT, 'ocr', 'abc')
    check('round trip', H.load(URL), {'text': TEXT, 'method': 'ocr', 'pdfSha256': 'abc'})
    check('another file is not it', H.load(URL + '?x'), None)
    H.save(URL + 'n', '', 'none', 'abc')
    check('no text, nothing handed over', H.load(URL + 'n'), None)

    print('Tagger')
    rec = E.enrich_meeting(meeting, {})
    check('no request at all', (plain, paced), ([], []))
    check('classified from the handed text',
          (rec['textMethod'], rec['pdfSha256'], 'rezoning' in rec['tags']),
          ('ocr', 'abc', True))

    for name in os.listdir(os.environ[H.ENV]):
        with open(os.path.join(os.environ[H.ENV], name), 'w', encoding='utf-8') as f:
            f.write('{not json')
    check('a damaged entry is missing', H.load(URL), None)

    print('Download')
    E.DATA_DIR = tmp
    E.load_meetings = lambda slug: {'meetings': [meeting]}
    E.load_cache = lambda slug: {}
    place = {'slug': 'oglethorpe', 'name': 'Oglethorpe County'}
    E.enrich_place(place, {'platform': 'wixbuttons'}, '2026-01-01', 25)
    check('wixbuttons goes through the paced downloader', (plain, paced), ([], [URL]))

    del paced[:]
    E.enrich_place(place, {'platform': 'civicclerk'}, '2026-01-01', 25)
    check('other platforms fetch as before', (plain, paced), ([URL], []))
    os.environ.pop(H.ENV, None)

print('')
if failures:
    print('FAILED: %d' % len(failures))
    sys.exit(1)
print('Text handoff holds.')
