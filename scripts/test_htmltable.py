#!/usr/bin/env python3
"""Invariants of the HTML table adapter (lib/htmltable.py). No network.

The fixture is a trimmed copy of Houston County's real Meeting Minutes page: the 8
newest rows plus the older rows that exercise folding and same-day meetings.

What is pinned, and why:
  * The Oct 20, 2026 agenda / minutes / video are checked against links a person
    supplied by hand - an independent source of truth.
  * Houston prints a hidden YYYYMMDD directly before the visible date (the cell reads
    `202609229/22/2026`); the date must come out right, not `29/22/2026`.
  * File names with spaces and double spaces are percent-encoded once, not twice.
  * An agenda-only row (Nov 3) keeps minutesUrl and videoUrl as None, not "".
  * Columns are found by header text, so a reordered table lands the same documents.
  * A layout change fails loudly instead of publishing meetings without links.

Run: python scripts/test_htmltable.py
"""

import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from lib import htmltable as H  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
HTML = open(os.path.join(HERE, 'fixtures', 'htmltable-houston.html'), encoding='utf-8').read()
BASE = 'https://www.houstoncountyga.gov/commissioner/meeting-minutes.cms'
FILES = 'https://www.houstoncountyga.gov/minutes/'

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


meetings, rep = H.parse_table(HTML, BASE, body='Board of Commissioners')
by_id = {m['id']: m for m in meetings}

print('Real page fixture')
check(rep['skippedRows'] == [], 'no row skipped: %r' % rep['skippedRows'])
check([m['date'] for m in meetings] == sorted((m['date'] for m in meetings), reverse=True),
      'newest first')
oct20 = by_id['2026-10-20-meeting']
check(oct20['agendaUrl'] == FILES + '2026-10-20%20Department%20Head%20Copy.pdf',
      'Oct 20 agenda is the document the county gave us')
check(oct20['minutesUrl'] == FILES + '2026-10-20%20%20Minutes.pdf',
      'Oct 20 minutes is the document the county gave us (double space encoded once)')
check(oct20['videoUrl'] == 'https://vimeo.com/1233404332', 'Oct 20 video link')
check(oct20['title'] == 'October 20, 2026 Meeting', 'title: %r' % oct20['title'])
nov3 = by_id['2026-11-03-meeting']
check(nov3['agendaUrl'] and nov3['minutesUrl'] is None and nov3['videoUrl'] is None,
      'an agenda-only row leaves minutes and video None (not "")')
check(all('%2520' not in (u or '') for m in meetings
          for u in (m['agendaUrl'], m['minutesUrl'])), 'nothing is double-encoded')
check(set(m['body'] for m in meetings) == {'Board of Commissioners'}, 'body label applied')

print('Dates')
check(H._row_date({'text': '202609229/22/2026', 'links': [('/x', '9/22/2026')]}) == '2026-09-22',
      'hidden YYYYMMDD glued to the visible date is read correctly')
check(H._row_date({'text': '20260922 9/22/2026', 'links': []}) == '2026-09-22', 'with a space too')
check(H._row_date({'text': '202609229/23/2026', 'links': [('/x', '9/23/2026')]}) is None,
      'hidden and visible dates that disagree -> skipped, not guessed')
check(H._row_date({'text': '13/45/2026', 'links': []}) is None, 'impossible date -> None')

print('Same-date rows')
check(by_id['2015-09-15-meeting']['agendaUrl'] and by_id['2015-09-15-meeting']['minutesUrl'],
      'an agenda row and a minutes row for one date fold into one meeting')
aug19 = [m for m in meetings if m['date'] == '2025-08-19']
check(len(aug19) >= 1 and len({m['id'] for m in aug19}) == len(aug19),
      'same-day meetings keep distinct ids (%d)' % len(aug19))

print('Columns come from header text')
swapped = HTML.replace('<th>Agenda</th>', '<th>TMP</th>').replace('<th>Minutes</th>', '<th>Agenda</th>') \
              .replace('<th>TMP</th>', '<th>Minutes</th>')
sw = {m['id']: m for m in H.parse_table(swapped, BASE)[0]}
check(sw['2026-10-20-meeting']['agendaUrl'] == oct20['minutesUrl'],
      'swapping the headers swaps which documents are agendas (never position)')

print('Header-less mode (Revize lists: Tift, Whitfield)')
ROW = '<tr><td>%s</td>%s</tr>'
LINK = '<td><a href="%s">%s</a></td>'
TIFT = '<table>' + ROW % ('11/03/26', '<td>Commission Work Session</td>' + LINK % ('/a/Agenda 1.pdf?t=202610301521520', 'Agenda'))     + ROW % ('09/14/26', '<td>Commission Regular Session</td>' + LINK % ('/a/Agenda 2.pdf', 'Agenda') + LINK % ('/m/Minutes 2.pdf', 'Minutes')) + '</table>'
WHIT = '<table>' + ROW % ('10/12/26 Regular Business Meeting', LINK % ('/a/Agenda.pdf', 'Agenda') + LINK % ('/p/Packet.pdf', 'Packet') + LINK % ('https://youtu.be/x', 'Video'))     + ROW % ('08/10/26 Regular Business Meeting', LINK % ('/p/Packet2.pdf', 'Packet'))     + ROW % ('09/29/26 Special Called Meeting - 6:00 p.m.', LINK % ('/a/A6.pdf', 'Agenda'))     + ROW % ('09/29/26 Special Called Meeting - 12:00 p.m.', LINK % ('/a/A12.pdf', 'Agenda')) + '</table>'
tm, _ = H.parse_table(TIFT, 'https://t.example/gov/lib.php')
tb = {m['id']: m for m in tm}
check(tb['2026-11-03-commission-work-session']['agendaUrl'] == 'https://t.example/a/Agenda%201.pdf',
      'two-digit year read; the ?t= cache-buster is dropped; space encoded')
check(tb['2026-09-14-commission-regular-session']['minutesUrl'] == 'https://t.example/m/Minutes%202.pdf',
      'links classified by their own text')
check(tb['2026-11-03-commission-work-session']['minutesUrl'] is None, 'absent minutes stay None')
wm, _ = H.parse_table(WHIT, 'https://w.example/x/page.php')
wb = {m['id']: m for m in wm}
check(wb['2026-10-12-regular-business-meeting']['agendaUrl'] == 'https://w.example/a/Agenda.pdf',
      'an Agenda link wins over a Packet in the same row (not cancelled by it)')
check(wb['2026-08-10-regular-business-meeting']['agendaUrl'] == 'https://w.example/p/Packet2.pdf',
      'a Packet stands in for the agenda only when there is no Agenda link')
check(wb['2026-10-12-regular-business-meeting']['videoUrl'] == 'https://youtu.be/x', 'video link')
check('2026-09-29-special-called-meeting-6-00-p-m' in wb and '2026-09-29-special-called-meeting-12-00-p-m' in wb,
      'two meetings on one date with different types stay distinct')
check(wb['2026-10-12-regular-business-meeting']['title'] == 'October 12, 2026 Regular Business Meeting',
      'meeting type taken from the date cell')

print('Base href')
BASED = ('<html><head><base href="https://w.example/" /></head><body><table>'
         '<tr><td>10/12/26 Regular Business Meeting</td>'
         '<td><a href="Documents/BOC/Oct 12.pdf?t=202610120846160">Agenda</a></td></tr>'
         '</table></body></html>')
bm, _ = H.parse_table(BASED, 'https://w.example/gov/boc/agenda.php')
check(bm and bm[0]['agendaUrl'] == 'https://w.example/Documents/BOC/Oct%2012.pdf',
      'relative links resolve against <base href>, not the page folder: %r' % (bm and bm[0]['agendaUrl']))

print('Several tables, headings and a start date (Ben Hill)')


def table(heading, *rows):
    body = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % r for r in rows)
    return (heading + '<table><tr><th>Date</th><th>Agenda</th><th>Minutes</th></tr>'
            + body + '</table>')


def a(href):
    return '<a href="%s">doc</a>' % href


BH_URL = 'https://bh.example/county-commissioner-meetings/'
BH = (table('<h4>Regular Monthly Meetings</h4>',
            ('November 3, 2026', a('/nov-3/'), ''),
            ('October 6, 2026', a('/oct-6/'), a('/u/oct.pdf')))
      + table('<h4><b>Special Called<br/>Meetings</b></h4>',
              ('October 6, 2026', a('/oct-6-called/'), a('/u/called.pdf')))
      + table('<h4>Public Hearing</h4>',
              ('December 1, 2026', a('/dec-1/'), a('&quot;/u/june.pdf')))
      + table('<h4>Regular Monthly Meetings</h4>',
              ('December 2, 2025', a('/dec-2/'), a('/u/dec.pdf')))
      + table('', ('January 5, 2027', a('/jan-5/'), '')))

one, _ = H.parse_table(BH, BH_URL)
check([m['date'] for m in one] == ['2026-11-03', '2026-10-06'],
      'by default only the first table is read: %r' % [m['date'] for m in one])
check(one[0]['id'] == '2026-11-03-meeting', 'and headings change nothing by default')

many, mrep = H.parse_table(BH, BH_URL, all_tables=True, since='2026-01-01')
mb = {m['id']: m for m in many}
check(sorted(mb) == ['2026-10-06-regular-monthly-meeting', '2026-10-06-special-called-meeting',
                     '2026-11-03-regular-monthly-meeting', '2026-12-01-public-hearing',
                     '2027-01-05-meeting'],
      'every table read, meeting type from its heading, same-day types distinct, '
      'a headingless table inherits none: %r' % sorted(mb))
check(mb.get('2026-10-06-special-called-meeting', {}).get('title')
      == 'October 6, 2026 Special Called Meeting', 'a <br> in a heading reads as a space')
check({m['body'] for m in many} == {'Board of Commissioners'}, 'the body is not the heading')
check(not [m for m in many if m['date'] < '2026-01-01'], 'rows before `since` are dropped')
check(mrep.get('olderRows') == 1, 'and counted: %r' % mrep.get('olderRows'))
hearing = mb.get('2026-12-01-public-hearing', {})
check(hearing.get('minutesUrl', 'missing') is None and hearing.get('agendaUrl')
      == 'https://bh.example/dec-1/',
      'an href that starts with a quote is broken markup and is not published')
check(raises(lambda: H.parse_table(BH, BH_URL, all_tables=True, since='2030-01-01'),
             'on or after'), 'a start date that leaves nothing -> refuse')
check(raises(lambda: H.parse_table(BH, BH_URL, since='2026'), 'since'),
      'a start date that is not YYYY-MM-DD -> refuse')
dated, _ = H.parse_table(BH, BH_URL, since=datetime.date(2026, 11, 1))
check([m['date'] for m in dated] == ['2026-11-03'],
      'an unquoted YAML date works too, with or without all_tables')

print('label_column (meeting type from a column, e.g. Harris County)')
HC_URL = 'https://hc.example/minutes_agendas/'
def hc_table(heading, *rows):
    body = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % r for r in rows)
    return (heading + '<table><tr><th>Date</th><th>Description</th><th>Minutes</th><th>Video</th></tr>'
            + body + '</table>')
HC = (hc_table('<h3>2026 Approved BOC Minutes</h3>',
               ('August 4, 2026', 'Regular Session', a('/u/mr260804.pdf'), ''),
               ('August 4, 2026', 'Special Called Session', a('/u/mc260804.pdf'), ''),
               ('June 2, 2026', '', a('/u/mr260602.pdf'), ''))
      + hc_table('<h3>2025 Approved BOC Minutes</h3>',
                 ('December 16, 2025', 'Regular  Session', a('/u/mr251216.pdf'), '')))
plain, _ = H.parse_table(HC, HC_URL, all_tables=True)
check(plain[0]['title'] == 'August 4, 2026 2026 Approved BOC Minutes',
      'without label_column the heading still names the type (unchanged ids): %r' % plain[0]['title'])
lab, _ = H.parse_table(HC, HC_URL, all_tables=True, label_column='Description')
lb = {m['id']: m for m in lab}
check(sorted(lb) == ['2025-12-16-regular-session', '2026-06-02-2026-approved-boc-minutes',
                     '2026-08-04-regular-session', '2026-08-04-special-called-session'],
      'type from the Description cell; an empty cell falls back to the heading: %r' % sorted(lb))
check(lb.get('2026-08-04-special-called-session', {}).get('minutesUrl')
      == 'https://hc.example/u/mc260804.pdf', 'same-day sessions keep their own minutes')
check(lb.get('2025-12-16-regular-session', {}).get('title') == 'December 16, 2025 Regular Session',
      'whitespace in the cell is collapsed')
check(raises(lambda: H.parse_table(HC, HC_URL, all_tables=True, label_column='Kind'), 'label_column'),
      'a label_column no table has -> refuse rather than silently ignore it')

print('Failure modes')
check(raises(lambda: H.parse_table('<html><body><p>nothing</p></body></html>', BASE),
             'no meetings table'), 'no table -> refuse')
no_links = re.sub(r'<a href="/(minutes|skins)[^>]*>[^<]*</a>', '', HTML)
no_links = re.sub(r'<a href="https://vimeo[^>]*>.*?</a>', '', no_links, flags=re.S)
check(raises(lambda: H.parse_table(no_links, BASE), 'layout has changed'),
      'rows but no document links -> refuse (layout change)')
check(raises(lambda: H.parse_table(HTML.replace('<th>Date</th>', '<th>When</th>'), BASE),
             'no meetings table'), 'unrecognised date header -> refuse')

if failures:
    print('\n%d check(s) FAILED' % len(failures))
    sys.exit(1)
print('\nAll HTML table adapter invariants hold.')
