#!/usr/bin/env python3
"""Write _data/asset_hashes.json: a short content hash for every first-party CSS/JS file.

Templates link each file as `{{ 'PATH' | relative_url }}?v={{ site.data.asset_hashes['PATH']
| default: site.data.asset_hashes._build }}`. The `?v=` value used to be the build time,
which changed on every deploy (about twice a day), so returning visitors re-downloaded
every stylesheet and script even when none had changed. Now it changes only when the
file does.

`_build` (the build time) is the fallback for a file this script did not hash.

Built at deploy time in deploy-pages.yml, before Jekyll runs: GitHub's Pages builder
is in safe mode, so a plugin cannot do this, but Liquid can read _data/. Stdlib only.
The output is gitignored.

Usage:
    python3 scripts/build_asset_hashes.py [output]
"""

import hashlib
import json
import os
import sys
import time

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
OUTPUT = os.path.join(ROOT, "_data", "asset_hashes.json")
EXTENSIONS = (".css", ".js")
SKIP_DIRS = {os.path.join("assets", "data")}   # data files are fetched, not linked


def asset_hashes(root=ROOT):
    """{"/assets/css/x.css": "1a2b3c4d5e", ...} for every .css/.js under assets/."""
    out = {}
    base = os.path.join(root, "assets")
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, root)
        dirnames[:] = sorted(d for d in dirnames
                             if os.path.join(rel_dir, d) not in SKIP_DIRS)
        for name in sorted(filenames):
            if not name.endswith(EXTENSIONS):
                continue
            path = os.path.join(dirpath, name)
            with open(path, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()[:10]
            url = "/" + os.path.relpath(path, root).replace(os.sep, "/")
            out[url] = digest
    return out


def main(argv):
    out = argv[1] if len(argv) > 1 else OUTPUT
    hashes = asset_hashes()
    if not hashes:
        print("FAIL: no CSS or JS files found under assets/", file=sys.stderr)
        return 1
    hashes["_build"] = str(int(time.time()))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(hashes, f, indent=0, sort_keys=True)
    os.replace(tmp, out)
    print(f"Wrote {len(hashes) - 1} asset hashes to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
