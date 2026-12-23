#!/usr/bin/env python3
"""Offline checks for lib/internet_archive.py and the enricher's archive.org mirror.

No network: a fake opener stands in for archive.org. Pins that
  * uploads carry the account auth, an MD5 and the item metadata headers,
  * a failed upload returns None instead of raising,
  * SPN2 saves poll to a snapshot URL, or give up with None,
  * the enricher records iaUrl, never mirrors bytes that contradict the
    recorded hash, respects the per-run cap, and does nothing without keys.

Usage: python scripts/test_internet_archive.py   (exit 0 ok, 1 on failure)
"""

import base64
import hashlib
import importlib
import io
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import internet_archive as ia  # noqa: E402

failures = []
CREDS = ('AK', 'SK')


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


class Resp(io.BytesIO):
    def __init__(self, body=b'', status=200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def http_error(code):
    return urllib.error.HTTPError('https://x', code, 'err', {}, io.BytesIO(b'nope'))


def upload_cases():
    op = Opener([Resp()])
    data = b'%PDF-1.4 hello'
    url = ia.upload_file('votega-ga-executive-orders-2026', '11.17.26.02.pdf', data, CREDS,
                         item_metadata={'title': 'GA EOs', 'subject': ['a', 'b'], 'creator': 'Gōv'},
                         opener=op)
    check('upload returns the download URL', url,
          'https://archive.org/download/votega-ga-executive-orders-2026/11.17.26.02.pdf')
    req = op.requests[0]
    h = {k.lower(): v for k, v in req.header_items()}
    check('PUT to the S3 endpoint', (req.get_method(), req.full_url),
          ('PUT', 'https://s3.us.archive.org/votega-ga-executive-orders-2026/11.17.26.02.pdf'))
    check('account auth header', h.get('authorization'), 'LOW AK:SK')
    check('Content-MD5', h.get('content-md5'), base64.b64encode(hashlib.md5(data).digest()).decode())
    check('auto-make-bucket', h.get('x-amz-auto-make-bucket'), '1')
    check('repeated metadata uses NN form', (h.get('x-archive-meta01-subject'), h.get('x-archive-meta02-subject')), ('a', 'b'))
    check('non-ASCII metadata is uri()-wrapped', h.get('x-archive-meta-creator', '').startswith('uri('), True)

    check('HTTP error returns None', ia.upload_file('i', 'f.pdf', b'x', CREDS, opener=Opener([http_error(403)])), None)
    check('timeout returns None', ia.upload_file('i', 'f.pdf', b'x', CREDS, opener=Opener([TimeoutError()])), None)
    check('no creds, no request', ia.upload_file('i', 'f.pdf', b'x', None, opener=Opener([])), None)

    check('credentials need both keys', ia.credentials({'IA_ACCESS_KEY': 'a'}), None)
    check('credentials read from env', ia.credentials({'IA_ACCESS_KEY': 'a', 'IA_SECRET_KEY': ' b '}), ('a', 'b'))


def spn2_cases():
    op = Opener([Resp(b'{"job_id":"j1"}'), Resp(b'{"status":"pending"}'),
                 Resp(b'{"status":"success","timestamp":"20261129120000","original_url":"https://g/x"}')])
    got = ia.spn2_save('https://g/x', CREDS, opener=op, sleep=lambda s: None)
    check('spn2 polls to a snapshot', got, 'https://web.archive.org/web/20261129120000/https://g/x')
    check('spn2 submit is an authenticated POST',
          (op.requests[0].get_method(), dict(op.requests[0].header_items()).get('Authorization')), ('POST', 'LOW AK:SK'))

    op = Opener([Resp(b'{"job_id":"j1"}'), Resp(b'{"status":"error","status_ext":"error:not-found"}')])
    check('spn2 capture error -> None', ia.spn2_save('u', CREDS, opener=op, sleep=lambda s: None), None)

    op = Opener([Resp(b'{"job_id":"j1"}')] + [Resp(b'{"status":"pending"}')] * 3)
    check('spn2 pending past max_wait -> None',
          ia.spn2_save('u', CREDS, opener=op, sleep=lambda s: None, poll_every=5, max_wait=10), None)

    try:
        ia.spn2_save('u', CREDS, opener=Opener([http_error(429)]), sleep=lambda s: None)
        check('spn2 submit 429 raises for pacing', False, True)
    except urllib.error.HTTPError as exc:
        check('spn2 submit 429 raises for pacing', exc.code, 429)


def load_enricher(env):
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        import enrich_ga_executive_orders as E
        return importlib.reload(E)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def enricher_cases(tmp):
    pdf = b'%PDF-1.4 order'
    sha = hashlib.sha256(pdf).hexdigest()

    def order(num, **kw):
        o = {'number': num, 'url': f'https://gov.georgia.gov/{num}', 'sha256': sha,
             'bytes': len(pdf), 'fetchedAt': 'x', 'archiveUrl': None}
        o.update(kw)
        return o

    E = load_enricher({'IA_ACCESS_KEY': 'AK', 'IA_SECRET_KEY': 'SK', 'EO_ENRICH_ARCHIVE': '0',
                       'EO_IA_MAX_UPLOADS': '2'})
    E.TEXT_DIR = tmp
    uploads = []
    E.download_pdf = lambda url: pdf
    E.ia.upload_file = lambda ident, name, data, creds, item_metadata=None: (
        uploads.append((ident, name)) or ia.download_url(ident, name))
    for n in ('a', 'b', 'c'):  # text files present so only the mirror is outstanding
        os.makedirs(os.path.join(tmp, '2026'), exist_ok=True)
        open(os.path.join(tmp, '2026', f'{n}.txt'), 'w').close()

    o = order('a')
    check('enricher records iaUrl', (E.enrich_order(o, 2026), o.get('iaUrl')),
          (True, 'https://archive.org/download/votega-ga-executive-orders-2026/a.pdf'))
    check('upload went to the year item', uploads[-1], ('votega-ga-executive-orders-2026', 'a.pdf'))

    o = order('b', sha256='0' * 64)
    check('hash mismatch is not mirrored', (E.enrich_order(o, 2026), 'iaUrl' in o), (False, False))

    o = order('c')
    E.enrich_order(o, 2026)
    o2 = order('c')
    check('per-run cap stops further uploads', (E.enrich_order(o2, 2026), 'iaUrl' in o2), (False, False))

    E = load_enricher({'IA_ACCESS_KEY': '', 'IA_SECRET_KEY': '', 'EO_ENRICH_ARCHIVE': '0'})
    E.TEXT_DIR = tmp
    E.download_pdf = lambda url: (_ for _ in ()).throw(AssertionError('should not download'))
    o = order('a')
    check('no keys: no mirror, no download', (E.enrich_order(o, 2026), 'iaUrl' in o), (False, False))


def time_budget_cases(tmp):
    """A run that reaches its budget keeps what it finished and leaves the rest."""
    E = load_enricher({'IA_ACCESS_KEY': '', 'IA_SECRET_KEY': '', 'EO_ENRICH_ARCHIVE': '0'})
    E.OUTPUT_DIR = tmp
    E.TEXT_DIR = os.path.join(tmp, 'eo-text')
    E.download_pdf = lambda url: b'%PDF-1.4 order'
    E.extract_text = lambda pdf: ('text', 'fake')
    clock = [0]
    real = E.time.monotonic

    def tick():
        clock[0] += 1
        return clock[0]

    path = os.path.join(tmp, 'ga-executive-orders-2026.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'orders': [{'number': n, 'url': f'https://gov.georgia.gov/{n}'}
                              for n in ('a', 'b', 'c')]}, f)

    def hashed():
        with open(path, encoding='utf-8') as f:
            return ['sha256' in o for o in json.load(f)['orders']]

    try:
        E.time.monotonic = tick
        E.enrich_year(2026, deadline=3)
        check('budget reached: finished orders are saved', hashed(), [True, True, False])
        E.enrich_year(2026)
        check('next run finishes the rest', hashed(), [True, True, True])
    finally:
        E.time.monotonic = real


def main():
    import tempfile
    upload_cases()
    spn2_cases()
    with tempfile.TemporaryDirectory() as tmp:
        enricher_cases(tmp)
    with tempfile.TemporaryDirectory() as tmp:
        time_budget_cases(tmp)
    if failures:
        print(f"\n{len(failures)} failure(s)")
        sys.exit(1)
    print("\nall ok")


if __name__ == '__main__':
    main()
