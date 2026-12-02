#!/usr/bin/env python3
"""lib/sibling_publish skips a PUT when the sibling file already holds the same bytes.

The Contents API commits an identical PUT anyway, so before this every daily publish
re-committed LICENSE, NOTICE.md, CLAUDE.md and unchanged data files (about 10 empty
commits per sibling repo a day). Offline: the network calls are stubbed.

    python scripts/test_sibling_publish_unchanged.py
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import sibling_publish as SP  # noqa: E402

failures = []


def check(label, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + label + ("" if ok else f": got {got!r}, want {want!r}"))
    if not ok:
        failures.append(label)


def git_blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


puts = []


def fake_urlopen(req):
    puts.append(req.full_url)
    return json.dumps({"commit": {"sha": "abcdef1234567"}}).encode()


SP._urlopen_retry = fake_urlopen
data = b"Creative Commons Attribution 4.0\n"

# Matches the known git blob sha of the same bytes ("hello\n" is a fixed point).
check("blob sha matches git", SP._blob_sha(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")

SP._get_sha = lambda url, headers: git_blob_sha(data)
check("identical file: no PUT, returns None", SP._put_content("https://api.github.com/x", "LICENSE", data, {}), None)
check("identical file: nothing sent", puts, [])

SP._get_sha = lambda url, headers: git_blob_sha(b"older text\n")
res = SP._put_content("https://api.github.com/x", "LICENSE", data, {})
check("changed file: PUT sent", len(puts), 1)
check("changed file: returns the commit", res["commit"]["sha"], "abcdef1234567")

puts.clear()
SP._get_sha = lambda url, headers: None
SP._put_content("https://api.github.com/x", "NEW.md", data, {})
check("new file: PUT sent", len(puts), 1)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
