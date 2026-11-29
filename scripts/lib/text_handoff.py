#!/usr/bin/env python3
"""Text the scrape already read, passed to the topic tagger in the same CI job.

Some file hosts allow only a few downloads before answering 429 (Wix, for
Oglethorpe). A scraper that has to read a document anyway leaves its text here, and
the enricher uses it instead of asking for the file again.

The folder is named by the MEETING_TEXT_HANDOFF environment variable and lives
outside the repository: raw text is never committed. Unset (a local run) means
nothing is written or read.
"""

import hashlib
import json
import os

from lib.atomic_io import write_json_atomic

ENV = 'MEETING_TEXT_HANDOFF'


def _path(url):
    root = os.environ.get(ENV)
    if not root:
        return None
    return os.path.join(root, '%s.json' % hashlib.sha256(url.encode('utf-8')).hexdigest())


def save(url, text, method, pdf_sha):
    """Leave `url`'s extracted text for the tagger. Nothing is kept for an unread file."""
    path = _path(url)
    if path and text and method != 'none':
        write_json_atomic(path, {'text': text, 'method': method, 'pdfSha256': pdf_sha})


def load(url):
    """{'text', 'method', 'pdfSha256'} handed over for `url`, or None."""
    path = _path(url)
    if not path:
        return None
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None
