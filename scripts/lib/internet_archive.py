"""Internet Archive client tied to the VoteGA archive.org account.

Two things, both authenticated with the account's S3-style API keys
(https://archive.org/account/s3.php), read from the environment:

    IA_ACCESS_KEY / IA_SECRET_KEY

1. upload_file() puts a file VoteGA already holds into an archive.org item the
   account owns, over IA's S3-compatible API (the same API the `internetarchive`
   Python library wraps; https://archive.org/developers/internetarchive/). The
   first upload to an identifier creates the item, so the item, its files and
   its history all belong to the VoteGA account. It is our own copy: it keeps
   working when the source site moves or deletes the file.

2. spn2_save() asks the Wayback Machine for a capture through Save Page Now 2
   with the same keys, so captures are made as the VoteGA account (higher rate
   limits than the anonymous endpoint, and listed under the account).

stdlib only, on purpose: the data workflows install nothing (see
requirements-ci.txt). Every network call takes an `opener` so the offline tests
can stand in for archive.org.

None always means "not done (yet)", never "the file is gone". Nothing here raises
on a network failure, except spn2_submit(), whose HTTPError the caller's 429
pacing needs to see.
"""

import base64
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

UA = 'votega.org/1.0 (public-records archiver; https://www.votega.org)'
S3_ENDPOINT = 'https://s3.us.archive.org'
DOWNLOAD_BASE = 'https://archive.org/download'


def credentials(env=None):
    """(access, secret) from the environment, or None when either is missing."""
    env = os.environ if env is None else env
    access = (env.get('IA_ACCESS_KEY') or '').strip()
    secret = (env.get('IA_SECRET_KEY') or '').strip()
    return (access, secret) if access and secret else None


def _auth(creds):
    return f'LOW {creds[0]}:{creds[1]}'


def download_url(identifier, filename):
    return f'{DOWNLOAD_BASE}/{identifier}/{urllib.parse.quote(filename)}'


def _meta_value(value):
    # IA reads header metadata as ASCII; anything else must be wrapped in uri().
    s = str(value)
    try:
        s.encode('ascii')
        return s
    except UnicodeEncodeError:
        return 'uri(' + urllib.parse.quote(s, safe='') + ')'


def upload_file(identifier, filename, data, creds, item_metadata=None,
                opener=urllib.request.urlopen, timeout=120):
    """PUT `data` as `filename` in item `identifier`. Returns its download URL or None.

    item_metadata is applied only if this upload creates the item
    (x-amz-auto-make-bucket); IA ignores it for an item that already exists, so
    passing it on every call is harmless. A Content-MD5 header makes IA reject a
    corrupted transfer instead of storing it.
    """
    if not creds:
        return None
    headers = {
        'User-Agent': UA,
        'Authorization': _auth(creds),
        'Content-Type': 'application/pdf' if filename.lower().endswith('.pdf') else 'application/octet-stream',
        'Content-MD5': base64.b64encode(hashlib.md5(data).digest()).decode('ascii'),
        'x-amz-auto-make-bucket': '1',
        'x-archive-size-hint': str(len(data)),
    }
    for key, value in (item_metadata or {}).items():
        values = value if isinstance(value, (list, tuple)) else [value]
        for i, v in enumerate(values, 1):
            # Repeated fields (subject, collection) use the --NN suffix form.
            name = f'x-archive-meta{i:02d}-{key}' if len(values) > 1 else f'x-archive-meta-{key}'
            headers[name] = _meta_value(v)
    url = f'{S3_ENDPOINT}/{identifier}/{urllib.parse.quote(filename)}'
    req = urllib.request.Request(url, data=data, method='PUT', headers=headers)
    try:
        with opener(req, timeout=timeout) as resp:
            if 200 <= resp.status < 300:
                return download_url(identifier, filename)
            print(f'    internet archive upload {filename}: HTTP {resp.status}')
    except urllib.error.HTTPError as exc:
        body = ''
        try:
            body = exc.read().decode('utf-8', 'replace')[:300]
        except Exception:  # noqa: BLE001
            pass
        print(f'    internet archive upload {filename}: HTTP {exc.code} {body}')
    except Exception as exc:  # noqa: BLE001 - timeout/connection: leave for a later run
        print(f'    internet archive upload {filename}: {exc}')
    return None


def spn2_submit(url, creds, opener=urllib.request.urlopen, timeout=45):
    """Start an authenticated Save Page Now 2 capture. Returns the job id or None.

    Raises urllib.error.HTTPError so the caller's pacing can back off on a 429.
    """
    body = urllib.parse.urlencode({'url': url, 'skip_first_archive': '1'}).encode('ascii')
    req = urllib.request.Request('https://web.archive.org/save', data=body, method='POST', headers={
        'User-Agent': UA,
        'Accept': 'application/json',
        'Authorization': _auth(creds),
        'Content-Type': 'application/x-www-form-urlencoded',
    })
    with opener(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode('utf-8', 'replace') or '{}')
    return data.get('job_id')


def spn2_status(job_id, creds, opener=urllib.request.urlopen, timeout=30):
    """One status check. Returns the parsed JSON, or {} on any failure."""
    req = urllib.request.Request(f'https://web.archive.org/save/status/{job_id}', headers={
        'User-Agent': UA,
        'Accept': 'application/json',
        'Authorization': _auth(creds),
    })
    try:
        with opener(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8', 'replace') or '{}')
    except Exception:  # noqa: BLE001
        return {}


def spn2_save(url, creds, opener=urllib.request.urlopen, sleep=time.sleep,
              poll_every=5, max_wait=90):
    """Capture `url` as the VoteGA account. Returns the snapshot URL or None.

    Raises HTTPError from the submit (see spn2_submit); a capture that errors or
    is still pending after max_wait returns None for a later run to retry.
    """
    job = spn2_submit(url, creds, opener=opener)
    if not job:
        return None
    waited = 0
    while waited <= max_wait:
        sleep(poll_every)
        waited += poll_every
        st = spn2_status(job, creds, opener=opener)
        status = st.get('status')
        if status == 'success' and st.get('timestamp'):
            original = st.get('original_url') or url
            return f"https://web.archive.org/web/{st['timestamp']}/{original}"
        if status == 'error':
            print(f"    spn2 capture failed: {st.get('status_ext') or st.get('message') or 'error'}")
            return None
    print('    spn2 capture still pending — leaving for a later run')
    return None
