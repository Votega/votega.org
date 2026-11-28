#!/usr/bin/env python3
"""Granicus screen-reader labels never reach a meeting's text.

Some ViewPublisher portals now open every cell with a hidden label,
`<span class="visuallyHidden">Name, </span>`. Stripping only the tags kept its
text, so every Spalding, Catoosa and Glynn title published as "Name, ...".

Run: python scripts/test_granicus_hidden_labels.py      (no network)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from enrich_granicus_meetings import enrich_meeting
from lib.granicus import _parse_row

# Spalding's two live row shapes (2026-11-28): label flush against the name, and
# label on its own line.
ROW_FLUSH = '\n'.join([
    '<tr class="listingRow">',
    '<td class="listItem" tabindex="0" headers="Name" scope="row">'
    '<span class="visuallyHidden">Name, </span>Parks &amp; Recreation </td>',
    '<td class="listItem" tabindex="0" headers="Date">',
    '<span class="visuallyHidden">Date, </span>',
    'Dec&nbsp;10,&nbsp;2026 - 06:00&nbsp;PM</td>',
    '<td class="listItem"><a href="//x.granicus.com/AgendaViewer.php'
    '?view_id=1&event_id=9">Agenda</a></td></tr>',
])
ROW_SPACED = '\n'.join([
    '<tr class="listingRow">',
    '<td class="listItem" tabindex="0" headers="Name" id="Planning-Commission" scope="row">',
    '  <span class="visuallyHidden">Name, </span>',
    '  Planning Commission',
    '</td>',
    '<td class="listItem" tabindex="0" headers="Date Planning-Commission">',
    '  <span class="visuallyHidden">Date, </span>',
    '  10&nbsp;/&nbsp;06&nbsp;/&nbsp;2026',
    '</td></tr>',
])

failures = []


def check(name, got, want):
    if got != want:
        failures.append('%s: got %r want %r' % (name, got, want))


flush = _parse_row(ROW_FLUSH.replace('&amp;', 'and'), 'https')
check('flush title', flush['title'], 'Parks and Recreation')
check('flush body', flush['body'], 'Parks and Recreation')
check('flush date', flush['date'], '2026-12-10')

spaced = _parse_row(ROW_SPACED.replace('</td></tr>', '</td><td><a href='
                    '"//x.granicus.com/AgendaViewer.php?view_id=1">A</a></td></tr>'),
                    'https')
check('spaced title', spaced['title'], 'Planning Commission')
check('numeric date', spaced['date'], '2026-10-06')
# A row with no clip_id/event_id builds its id from the name.
check('fallback id', spaced['id'], '2026-10-06-planning-commission')
# Cherokee words the same label differently.
cherokee = _parse_row(ROW_FLUSH.replace('>Name, <', '>Meeting Name, <'), 'https')
check('longer label', cherokee['title'], 'Parks &amp; Recreation')

# A sidecar record reused from the incremental cache takes the listing's current
# title (no re-fetch), so a title fix reaches already-classified meetings.
URL = 'https://x.granicus.com/AgendaViewer.php?view_id=1&event_id=9'
listed = {'id': '9', 'date': '2026-12-10', 'body': 'Planning Commission',
          'title': 'Planning Commission', 'agendaUrl': URL, 'minutesUrl': None}
stale = {'id': '9', 'date': '2026-12-10', 'body': 'Planning Commission',
         'title': 'Name, Planning Commission', 'textSourceUrl': URL,
         'textMethod': 'html', 'tags': ['data-center'],
         'dataCenterItems': [{'title': 'Name, Planning Commission',
                              'date': '2026-12-10', 'sourceUrl': URL}]}
reused = enrich_meeting(listed, {'9': [stale]})
check('reused title', reused['title'], 'Planning Commission')
check('reused watch item', reused['dataCenterItems'][0]['title'], 'Planning Commission')
check('reused tags', reused['tags'], ['data-center'])

if failures:
    print('\n'.join(failures))
    sys.exit(1)
print('ok')
