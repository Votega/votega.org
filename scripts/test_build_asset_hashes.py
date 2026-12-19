#!/usr/bin/env python3
"""Assert build_asset_hashes.py hashes first-party CSS/JS by content, and that every
`?v=` cache-bust in the templates reads those hashes rather than the build time.

Usage:
  python scripts/test_build_asset_hashes.py

Exits 0 on success, 1 on any failure.
"""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_asset_hashes as B  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


def write(root, rel, body):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(body)


with tempfile.TemporaryDirectory() as root:
    write(root, "assets/css/a.css", "a{}")
    write(root, "assets/scripts/b.js", "var b;")
    write(root, "assets/data/c.js", "var c;")
    write(root, "assets/img/d.png", "x")
    h = B.asset_hashes(root)
    check("CSS and JS hashed, data and images skipped", sorted(h),
          ["/assets/css/a.css", "/assets/scripts/b.js"])
    before = h["/assets/scripts/b.js"]
    check("same content, same hash", B.asset_hashes(root)["/assets/scripts/b.js"], before)
    write(root, "assets/scripts/b.js", "var b = 1;")
    check("changed content, new hash", B.asset_hashes(root)["/assets/scripts/b.js"] != before, True)

def generated(url):
    """A gitignored file built at deploy time (entity-url-maps.js): absent on CI, so
    it renders with the _build fallback there and is hashed in a real deploy."""
    import subprocess
    r = subprocess.run(["git", "check-ignore", "-q", url.lstrip("/")], cwd=B.ROOT)
    return r.returncode == 0


# Every linked asset in the live templates must resolve to a hash.
live = B.asset_hashes()
OLD = re.compile(r"\?v=\{\{ site\.time")
LITERAL = re.compile(r"\{\{ '([^']+)' \| relative_url \}\}\?v=\{\{ site\.data\.asset_hashes\['([^']+)'\]")
stale, mismatched, missing = [], [], []
for dirpath, dirnames, filenames in os.walk(B.ROOT):
    dirnames[:] = [d for d in dirnames if not d.startswith((".", "_site", "node_modules", "vendor"))]
    for name in filenames:
        if not name.endswith(".html"):
            continue
        path = os.path.join(dirpath, name)
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        rel = os.path.relpath(path, B.ROOT)
        if OLD.search(text):
            stale.append(rel)
        for url, key in LITERAL.findall(text):
            if url != key:
                mismatched.append(f"{rel}: {url} vs {key}")
            elif url.endswith((".css", ".js")) and url not in live and not generated(url):
                missing.append(f"{rel}: {url}")
check("no template still cache-busts on the build time", stale, [])
check("each ?v= key names the file it is on", mismatched, [])
check("each linked asset exists and is hashed", missing, [])

if failures:
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1)
print("\nall passed")
