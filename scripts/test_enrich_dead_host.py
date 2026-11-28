#!/usr/bin/env python3
"""The meeting enrichers stop asking a site that keeps timing out.

Run 46171164804 (2026-11-28): thomascountyboc.org and leecountyga.gov answered
nothing, each document cost three timed-out attempts, and the two counties used
up the PDF step's 80 minutes - four places behind them were never read.

Only the network is faked here (urllib's request/opener); the retry loop, the
cut-off and the enrichers' own place loop are the real ones.

No third-party imports: run-script-tests.yml installs none.

    python scripts/test_enrich_dead_host.py
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import enrich_granicus_meetings as GRAN  # noqa: E402
import enrich_ocr_meetings as OCR  # noqa: E402
import lib.http as HTTP  # noqa: E402
from lib.http import HostBreaker, fetch_bytes  # noqa: E402

failures = []
requested = []


def check(label, got, want):
    if got == want:
        print('  ok   %s' % label)
    else:
        print('  FAIL %s: got %r, want %r' % (label, got, want))
        failures.append(label)


class Response(io.BytesIO):
    headers = {}

    def getcode(self):
        return 200


def answer(url):
    """What the fake network does, keyed on markers in the URL."""
    requested.append(url)
    if 'slow' in url:
        raise urllib.error.URLError('timed out')
    if 'stall' in url:
        raise TimeoutError('The read operation timed out')
    if 'forbidden' in url:
        raise urllib.error.HTTPError(url, 403, 'Forbidden', {}, io.BytesIO(b''))
    if 'redirect' in url:
        raise urllib.error.HTTPError(
            url, 302, 'Found', {'Location': 'https://slow.files.example/a.pdf'},
            io.BytesIO(b''))
    if 'garbled' in url:
        raise ValueError('unknown url type')
    if 'badscheme' in url:
        raise urllib.error.URLError('unknown url type: httpx')
    return Response(b'<p>Rezoning request</p>')


class Opener:
    def open(self, req, timeout=None):
        return answer(req.full_url)


HTTP._request = lambda url, headers=None, timeout=None, data=None: answer(url)
urllib.request.build_opener = lambda *handlers: Opener()
time.sleep = lambda seconds: None


def quietly(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        result = fn(*a, **k)
    return result, out.getvalue()


def asked(urls, breaker):
    """Fetch each URL once; return how many requests reached the network."""
    del requested[:]
    for url in urls:
        quietly(fetch_bytes, url, retries=3, breaker=breaker)
    return len(requested)


def docs(host, count, start=0):
    return ['https://%s/%d.pdf' % (host, i) for i in range(start, start + count)]


# ---------------------------------------------------------------------------
print('A host that answers nothing is dropped after three documents')

breaker = HostBreaker()
check('ten documents cost three documents of attempts',
      asked(docs('slow.example', 10), breaker), 9)
check('another host is still asked', asked(docs('up.example', 2), breaker), 2)

_, log = quietly(lambda: [fetch_bytes(u, retries=1, breaker=HostBreaker())
                          for u in docs('slow.example', 1)])
check('one dead document is not announced', '::warning::' in log, False)
shared = HostBreaker()
_, log = quietly(lambda: [fetch_bytes(u, retries=1, breaker=shared)
                          for u in docs('slow.example', 8)])
check('the cut-off is announced once', log.count('::warning::'), 1)
check('and names the host', 'slow.example' in log, True)

check('a read that stalls counts like a refused connection',
      asked(docs('stall.example', 5), HostBreaker(limit=2)), 6)
check('without a breaker every document is still tried',
      asked(docs('slow.example', 5), None), 15)

# ---------------------------------------------------------------------------
print('Anything the host answers keeps it in play')


def mixed(good):
    """dead, dead, <good>, dead, dead on one host (the marker is in the path)."""
    base = 'https://h.example/'
    return [base + 'slow1', base + 'slow2', base + good, base + 'slow3', base + 'slow4']


check('a success resets the count', asked(mixed('ok'), HostBreaker()), 13)
check('so does a 403: refused at once, it costs no time',
      asked(mixed('forbidden'), HostBreaker()), 13)
check('403s alone never open it',
      asked(docs('forbidden.example', 6), HostBreaker()), 6)
check('a URL we could not request says nothing about the host',
      asked(docs('garbled.example', 5), HostBreaker()), 15)
check('nor does a scheme urllib does not know',
      asked(docs('badscheme.example', 5), HostBreaker()), 15)

# ---------------------------------------------------------------------------
print('Each enricher keeps what it had and moves on')


def meetings(host, count=10):
    return [{'id': str(i), 'date': '2026-10-%02d' % (i + 1), 'body': 'Commission',
             'title': 'Regular Meeting', 'agendaUrl': 'https://%s/%d' % (host, i)}
            for i in range(count)]


def prior(listing):
    return [{'id': m['id'], 'date': m['date'], 'body': m['body'], 'title': m['title'],
             'sourceUrl': m['agendaUrl'], 'textSourceUrl': m['agendaUrl'],
             'textMethod': 'pdftotext', 'textChars': 100, 'tags': ['land-use'],
             'topics': {'land-use': 1}, 'flags': [], 'dataCenterItems': [],
             'matchedTerms': {}, 'topicExcerpts': {}} for m in listing]


def run_place(module, slug, listing):
    tmp = tempfile.mkdtemp()
    real = module.DATA_DIR
    module.DATA_DIR = tmp
    try:
        for name, payload in (('meetings', listing), ('meetings-enriched', prior(listing))):
            with open(os.path.join(tmp, 'local-%s-%s.json' % (slug, name)), 'w',
                      encoding='utf-8') as f:
                json.dump({'meetings': payload}, f)
        del requested[:]
        quietly(module.enrich_place, {'slug': slug, 'name': slug.title()},
                {'platform': 'x'}, '2026-01-01', 25, reclassify=True)
        with open(os.path.join(tmp, 'local-%s-meetings-enriched.json' % slug),
                  encoding='utf-8') as f:
            return len(requested), json.load(f)['meetings']
    finally:
        module.DATA_DIR = real
        shutil.rmtree(tmp, ignore_errors=True)


for label, module in (('PDF', OCR), ('Granicus', GRAN)):
    count, kept = run_place(module, 'thomas', meetings('slow.example'))
    check('%s: ten meetings cost three documents of attempts' % label, count, 9)
    check('%s: every meeting keeps its prior tags' % label,
          [m['tags'] for m in kept], [['land-use']] * 10)
    count, _ = run_place(module, 'lee', meetings('slow.example'))
    check('%s: the next place starts afresh' % label, count, 9)

# Granicus answers with a redirect; the file host behind it can be the dead one.
count, _ = run_place(GRAN, 'floyd', meetings('redirect.example'))
check('Granicus: a dead file host behind a live viewer counts too', count, 18)

del requested[:]
breaker = HostBreaker()
for url in docs('forbidden.example', 6):
    quietly(GRAN.fetch_agenda_html, url, breaker=breaker)
check('Granicus: 4xx answers never open it', len(requested), 6)

del requested[:]
for url in docs('garbled.example', 5):
    quietly(GRAN.fetch_agenda_html, url, breaker=breaker)
check('Granicus: a URL we could not request does not count', len(requested), 15)

if failures:
    print('\nFAILED %d check(s)' % len(failures))
    sys.exit(1)
print('\nall dead-host checks passed')
