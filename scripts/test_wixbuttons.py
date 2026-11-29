#!/usr/bin/env python3
"""lib/wixbuttons.py (Oglethorpe's month buttons). No browser, network or PDF tools.

The button says the month; only the PDF says the day. Pinned:
  * Section, year and type come from the page layout; `since` drops older buttons.
  * The first full date counts, and must match the button's month, year and weekday.
  * A file read before is not read again; an unreadable one never removes a meeting.
  * One file linked as both agenda and minutes is published as one kind only.
  * A page that no longer makes sense returns nothing rather than a short list.

Run: python scripts/test_wixbuttons.py
"""

import hashlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import text_handoff  # noqa: E402
from lib import wixbuttons as W  # noqa: E402

failures = []


def check(msg, got, want):
    ok = got == want
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', msg))
    if not ok:
        print('        got:  %r\n        want: %r' % (got, want))
        failures.append(msg)


D = 'https://x.example/_files/ugd/'


def link(name, text, y, x=0):
    return {'text': text, 'href': D + name, 'x': x, 'y': y}


# Document order is deliberately not visual order, as on the live page.
SNAP = {
    'headings': [{'text': 'Minutes', 'y': 600}, {'text': 'Agendas', 'y': 100},
                 {'text': '2025', 'y': 150}, {'text': '2026', 'y': 300},
                 {'text': '2026', 'y': 650}, {'text': 'Board of Commissioners', 'y': 20}],
    'links': [link('m-jan', 'January', 700), link('a-old', 'December', 200),
              link('a-jan', 'January', 350), link('a-sept', 'Sept Called Mtg', 400),
              link('a-ws', 'May Work Session', 350, 100), link('hdr', 'HERE', 10),
              link('foot', 'Here ', 900)],
}

print('Layout')
buttons = W.parse_snapshot(SNAP, since='2026-01-01')
check('section, month, type and order',
      sorted((b['kind'], b['month'], b['type'], b['href'][len(D):]) for b in buttons),
      [('agenda', '2026-01', 'Regular Meeting', 'a-jan'),
       ('agenda', '2026-05', 'Work Session', 'a-ws'),
       ('agenda', '2026-09', 'Called Meeting', 'a-sept'),
       ('minutes', '2026-01', 'Regular Meeting', 'm-jan')])
check('without since the older year is kept', len(W.parse_snapshot(SNAP)), 5)

print('Dates')
check('heading date', W.meeting_date('AGENDA\nMonday, January 5, 2026, 6:00 PM')[0], '2026-01-05')
check('only the first date counts',
      W.meeting_date('held on June 1, 2026. Minutes - May 4, 2026')[0], '2026-06-01')
check('OCR spacing and ordinals', W.meeting_date('JULY 21st,2026')[0], '2026-07-21')
check('a wrong weekday is refused', W.meeting_date('Tuesday, January 5, 2026'), None)
check('an impossible date is refused', W.meeting_date('June 31, 2026'), None)
check('no full date', W.meeting_date('June 2026'), None)

TEXT = {
    D + 'a-jan': 'AGENDA\nMonday, January 5, 2026',
    D + 'm-jan': 'A meeting was held on January 5, 2026.',
    D + 'a-ws': 'WORK SESSION AGENDA\nTuesday, May 26, 2026',
    D + 'a-sept': 'AGENDA\nThursday, September 10, 2026',
}
read = []


def reader(texts):
    def run(url):
        read.append(url[len(D):])
        return texts.get(url)
    return run


def build(btns, texts=TEXT, previous=None):
    del read[:]
    return W.build_meetings(btns, reader(texts), previous, 'Board of Commissioners')


def btn(kind, month, name, mtype='Regular Meeting'):
    return {'kind': kind, 'month': month, 'type': mtype, 'href': D + name}


def brief(ms):
    return [(m['id'], (m['agendaUrl'] or '')[len(D):], (m['minutesUrl'] or '')[len(D):])
            for m in ms]


print('Records')
ms, rep = build(buttons)
check('one record per date and type, newest first', brief(ms),
      [('2026-09-10-called-meeting', 'a-sept', ''),
       ('2026-05-26-work-session', 'a-ws', ''),
       ('2026-01-05-regular-meeting', 'a-jan', 'm-jan')])
check('fields', (ms[0]['title'], ms[0]['body'], ms[0]['date'], ms[0]['minutesUrl'],
                 ms[0]['videoUrl']),
      ('Called Meeting', 'Board of Commissioners', '2026-09-10', None, None))

ms, rep = build([btn('agenda', '2026-02', 'a-jan'), btn('agenda', '2026-01', 'm-jan'),
                 btn('agenda', '2026-05', 'a-ws'), btn('agenda', '2026-09', 'a-sept')])
check('a date outside the button month is skipped', len(ms), 3)
check('and counted', rep['mismatched'], [D + 'a-jan'])

print('Cache and failures')
first, _ = build(buttons)
again, _ = build(buttons, texts={}, previous=first)
check('published files are not read again', read, [])
check('and give the same meetings', brief(again), brief(first))

moved = [btn('agenda', '2026-01', 'a-new'), btn('minutes', '2026-01', 'm-jan'),
         btn('agenda', '2026-09', 'a-sept', 'Called Meeting')]
kept, rep = build(moved, texts={}, previous=first)
check('an unreadable replacement keeps the earlier link', brief(kept)[-1],
      ('2026-01-05-regular-meeting', 'a-jan', 'm-jan'))
check('and is counted', rep['unreadable'], [D + 'a-new'])

new, rep = build([btn('agenda', '2026-01', 'a-jan'), btn('agenda', '2026-02', 'scan')])
check('an unreadable new file is skipped, never dated', brief(new),
      [('2026-01-05-regular-meeting', 'a-jan', '')])

print('Shared and conflicting files')
both = [btn('agenda', '2026-05', 'a-ws', 'Work Session'),
        btn('minutes', '2026-05', 'a-ws', 'Work Session')]
ms, rep = build(both)
check('heading says agenda', brief(ms), [('2026-05-26-work-session', 'a-ws', '')])
check('read once', read, ['a-ws'])
check('on the next run too', brief(build(both, texts={}, previous=ms)[0]), brief(ms))
ms, _ = build(both, texts={D + 'a-ws': 'MINUTES\nMay 26, 2026'})
check('heading says minutes', brief(ms), [('2026-05-26-work-session', '', 'a-ws')])
ms, _ = build(both, texts={D + 'a-ws': 'A session was held May 26, 2026. agenda'})
check('heading names neither: agenda', brief(ms), [('2026-05-26-work-session', 'a-ws', '')])

ms, rep = build([btn('agenda', '2026-01', 'a-jan'), btn('agenda', '2026-01', 'm-jan'),
                 btn('agenda', '2026-09', 'a-sept')])
check('two files for one slot give neither', brief(ms),
      [('2026-09-10-regular-meeting', 'a-sept', '')])
check('and are counted', rep['conflicts'], [('2026-01-05', 'Regular Meeting', 'agenda')])

print('Whole run')


def fetch(snap=SNAP, texts=TEXT, **kw):
    return W.fetch_wixbuttons_meetings('u', since='2026-01-01',
                                       snapshotter=lambda url, **_: snap,
                                       reader=reader(texts), **kw)


ms, bodies = fetch()
check('good page', (len(ms), bodies), (3, ['Board of Commissioners']))
check('no month buttons', fetch(snap={'headings': [], 'links': []}), (None, None))
check('nothing dated', fetch(texts={}), (None, None))
wrong = {u: 'AGENDA\nMarch 2, 2026' for u in TEXT}
wrong[D + 'a-jan'] = TEXT[D + 'a-jan']
check('most files disagreeing means the layout moved', fetch(texts=wrong), (None, None))

print('Downloads')
asked, pauses, answers, options, whole = [], [], {}, [], []


def fake_fetch(url, **kw):
    asked.append(url)
    options.append((kw.get('retries'), kw.get('rate_limit_backoff')))
    return answers.get(url)


def fake_extract(path):
    whole.append(path)
    return 'every page', 'pdftotext'


os.environ.pop(text_handoff.ENV, None)
W.fetch_bytes = fake_fetch
W.extract_text = fake_extract
W.pdftotext_pages = lambda path: ['A meeting was held on January 5, 2026. ' * 3, 'page two']
page = W.pdf_reader(sleep=pauses.append)
results = [page('u%d' % i) for i in range(6)]
check('a refusing site stops being asked', asked, ['u0', 'u1', 'u2'])
check('and every later file is unreadable', results, [None] * 6)
check('requests are a minute apart, first excepted', pauses, [60, 60])
check('one retry, two minutes later', options[0], (2, 120))

del asked[:]
answers.update({'b': b'%PDF-', 'e': b'%PDF-'})
page = W.pdf_reader(pause=2, sleep=pauses.append)
for u in 'abcdefg':
    page(u)
check('a download that works resets the count', asked, list('abcdefg'))
check('page 1 is what is returned', page('b').endswith('page two'), False)
check('without a handoff folder the file is not read twice', whole, [])

with tempfile.TemporaryDirectory() as tmp:
    os.environ[text_handoff.ENV] = tmp
    got = W.pdf_reader(pause=0, sleep=pauses.append)('b')
    check('dating still sees page 1 only', got.endswith('page two'), False)
    check('the whole text is handed to the tagger', text_handoff.load('b'),
          {'text': 'every page', 'method': 'pdftotext',
           'pdfSha256': hashlib.sha256(b'%PDF-').hexdigest()})
    os.environ.pop(text_handoff.ENV)

print('')
if failures:
    print('FAILED: %d' % len(failures))
    sys.exit(1)
print('wixbuttons invariants hold.')
