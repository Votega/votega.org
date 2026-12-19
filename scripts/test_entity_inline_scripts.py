#!/usr/bin/env python3
"""Guard: entity-page includes keep their code and URL tables in cached files (issue #619).

Every candidate / race / GA legislator / federal legislator page used to inline its whole
page script (37-100 KB) and the id -> URL maps (73-97 KB of `entity_urls | jsonify`),
identical on every page of the type: ~175 MB of the site's 218 MB of HTML. The code now
lives in assets/scripts/entity/<name>.js and the maps in assets/scripts/entity-url-maps.js
(build output of build_entity_pages.py). This test fails when either creeps back:

  * an inline <script> in one of the four moved includes over INLINE_LIMIT bytes;
  * Liquid `entity_urls ... jsonify` inside any entity include's <script>;
  * a moved include that does not load its page script / the maps with a ?v= cache-buster;
  * write_entity_url_maps_js producing something that is not window.VotegaEntityUrls = {...}.

Other entity includes (place, federal-executive, ...) still carry large inline blocks; they
are pinned at their current size in LEGACY_INLINE so they can only shrink.

Usage:
  python scripts/test_entity_inline_scripts.py
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
INCLUDES = os.path.join(ROOT, "_includes", "entity")

MOVED = ("candidate", "race", "ga-legislator", "federal-legislator")
INLINE_LIMIT = 4096  # bytes of inline script per include; real logic goes in assets/scripts/entity/

# Largest inline <script> body (bytes) in each include not yet moved. Ratchet: only down.
LEGACY_INLINE = {
    "federal-executive": 26400,
    "justice": 11100,
    "millage": 0,
    "place-tabs": 2900,
    "place": 800,
    "school-boards": 0,
}

failures = []


def check(label, ok, detail=""):
    print(("  ok   " if ok else "  FAIL ") + label + ("" if ok else "  " + str(detail)))
    if not ok:
        failures.append(label)


def inline_scripts(html):
    """Bodies of <script> tags without a src attribute."""
    out = []
    for m in re.finditer(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", html, re.S | re.I):
        if "src=" not in m.group("attrs"):
            out.append(m.group("body"))
    return out


def read(name):
    with open(os.path.join(INCLUDES, name + ".html"), encoding="utf-8") as fh:
        return fh.read()


print("Inline scripts in the moved entity includes:")
for name in MOVED:
    html = read(name)
    biggest = max((len(b.encode("utf-8")) for b in inline_scripts(html)), default=0)
    check(f"{name}: largest inline script {biggest} B <= {INLINE_LIMIT}", biggest <= INLINE_LIMIT,
          "move it into assets/scripts/entity/%s.js" % name)
    check(f"{name}: loads the URL maps with ?v=",
          re.search(r"assets/scripts/entity-url-maps\.js' \| relative_url \}\}\?v=\{\{ site\.data\.asset_hashes\[", html)
          is not None)
    check(f"{name}: loads its page script with ?v=",
          re.search(r"assets/scripts/entity/%s\.js' \| relative_url \}\}\?v=\{\{ site\.data\.asset_hashes\[" % re.escape(name), html)
          is not None)
    js = os.path.join(ROOT, "assets", "scripts", "entity", name + ".js")
    check(f"{name}: assets/scripts/entity/{name}.js exists", os.path.isfile(js))
    if os.path.isfile(js):
        with open(js, encoding="utf-8") as fh:
            src = fh.read()
        check(f"{name}.js has no Liquid", "{{" not in src and "{%" not in src,
              "page values must reach the script through the HTML (data attributes), not Liquid")

print("No URL-table Liquid in entity include scripts:")
for fn in sorted(os.listdir(INCLUDES)):
    if fn.endswith(".html"):
        html = read(fn[:-5])
        bad = [b for b in inline_scripts(html) if re.search(r"entity_urls[^}]*jsonify", b)]
        check(f"{fn}: no inlined entity_urls table", not bad,
              "use window.VotegaEntityUrls from entity-url-maps.js")

print("Unmoved includes only shrink:")
for name, cap in LEGACY_INLINE.items():
    biggest = max((len(b.encode("utf-8")) for b in inline_scripts(read(name))), default=0)
    check(f"{name}: inline script {biggest} B <= {cap}", biggest <= cap)
unknown = [f[:-5] for f in os.listdir(INCLUDES) if f.endswith(".html")
           and f[:-5] not in MOVED and f[:-5] not in LEGACY_INLINE]
for name in unknown:
    biggest = max((len(b.encode("utf-8")) for b in inline_scripts(read(name))), default=0)
    check(f"{name}: new include's inline script {biggest} B <= {INLINE_LIMIT}", biggest <= INLINE_LIMIT)

print("entity-url-maps.js writer:")
import build_entity_pages as B  # noqa: E402

tmp = tempfile.mkdtemp()
try:
    path = os.path.join(tmp, "entity-url-maps.js")
    B.write_entity_url_maps_js({"candidate": {"c1": "/candidates/x/"}, "race": {"r1": "/races/y/"},
                                "ga-legislator": {"g1": "/ga-legislators/z/"},
                                "us-congress": {"b1": "/us-congress/a/"},
                                "us-congress-former": {"b2": "/us-congress/b/"},
                                "place": {"p": "/local/p/"}}, path)
    text = open(path, encoding="utf-8").read()
    check("assigns window.VotegaEntityUrls", "window.VotegaEntityUrls=" in text)
    payload = text.split("window.VotegaEntityUrls=", 1)[1].rstrip().rstrip(";")
    maps = json.loads(payload)
    check("carries exactly the five maps the pages use", sorted(maps) == sorted(B.ENTITY_URL_MAP_KEYS), sorted(maps))
    check("values survive", maps["us-congress-former"] == {"b2": "/us-congress/b/"})
    if shutil.which("node"):
        r = subprocess.run(["node", "-e",
                            "global.window={};require(%s);process.stdout.write(String(Object.keys(window.VotegaEntityUrls).length))"
                            % json.dumps(path)], capture_output=True, text=True)
        check("evaluates as a classic script", r.stdout == "5", r.stderr)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

if failures:
    print("\n%d check(s) failed." % len(failures))
    sys.exit(1)
print("\nAll entity inline-script invariants hold.")
