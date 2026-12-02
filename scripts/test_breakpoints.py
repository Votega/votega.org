#!/usr/bin/env python3
"""Guard: width media queries use the four standard breakpoints (issue #602).

Fails when a tracked page, stylesheet or script has a width media query
(min-width / max-width, or a range such as width <= 700px) outside the standard set:

  xs  max-width 480
  sm  max-width 600 / min-width 601
  md  max-width 767 / min-width 768
  lg  max-width 1199 / min-width 1200

The set is also written up in the VoteGA Design System README ("Breakpoints"). Values must
be px; em/rem widths are reported. CSS variables cannot be used in @media, so this test is
the enforcement. Also fails on JavaScript that reads the screen width to switch layout
(matchMedia with a width, innerWidth comparisons), which would sit outside the standard.

Skipped: tools/ (internal pages), Roadmap/, docs/, vendored code and generated data.

Usage:
  python scripts/test_breakpoints.py
"""

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTENSIONS = (".html", ".css", ".scss", ".js", ".md")
SKIP_PREFIXES = ("assets/data/", "assets/img/", "assets/js/", "docs/", "mcp/", "scripts/",
                 "tools/", "Roadmap/")

ALLOWED = {("max", 480), ("max", 600), ("min", 601), ("max", 767), ("min", 768),
           ("max", 1199), ("min", 1200)}

COMMENTS = re.compile(r"/\*.*?\*/|<!--.*?-->", re.S)
MEDIA = re.compile(r"@media\b([^{]*)\{")
LEGACY = re.compile(r"\(\s*(min|max)-width\s*:\s*([^)]*?)\s*\)")
RANGE = re.compile(r"\(([^()]*\bwidth\b[^()]*[<>][^()]*)\)")
JS_WIDTH = re.compile(r"matchMedia\([^)]*width|\binnerWidth\s*[<>]=?|\bclientWidth\s*[<>]=?\s*\d")


def strip_comments(text):
    """Blank out comments, keeping line numbers."""
    return COMMENTS.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def problems(text):
    """Yield (line number, message) for each off-standard width in one file's text."""
    text = strip_comments(text)
    for match in MEDIA.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        condition = match.group(1)
        for kind, value in LEGACY.findall(condition):
            number = re.fullmatch(r"(\d+)px", value.strip())
            if not number:
                yield line, "width %s-width: %s is not a whole-pixel value" % (kind, value)
            elif (kind, int(number.group(1))) not in ALLOWED:
                yield line, "%s-width: %spx is not a standard breakpoint" % (kind, number.group(1))
        for expression in RANGE.findall(condition):
            yield line, "range-syntax width query (%s): use min-width/max-width" % expression.strip()
    for match in JS_WIDTH.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        yield line, "script reads the screen width (%s): use CSS at a standard breakpoint" % match.group(0)


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
    for path in out.decode("utf-8").split("\0"):
        if (path.endswith(EXTENSIONS) and ".min." not in path
                and not path.startswith(SKIP_PREFIXES)
                and path not in ("CLAUDE.md", "claude.md", "README.md", "CONTRIBUTING.md")):
            yield path


def self_test(failures):
    ok = [
        "@media (max-width: 600px) { a{} }",
        "@media (min-width:768px){a{}}",
        "@media screen and (max-width: 1199px) {a{}}",
        "@media (min-width: 601px) and (max-width: 767px) {a{}}",
        "/* @media (max-width: 640px) { } */",
        "@media (prefers-color-scheme: dark) {a{}}",
        "@media print {a{}}",
    ]
    bad = [
        "@media (max-width: 640px) {a{}}",
        "@media (min-width:561px){a{}}",
        "@media (max-width: 40em) {a{}}",
        "@media (width <= 700px) {a{}}",
        "@media screen and (min-width: 700px) and (max-width: 900px) {a{}}",
        "if (window.innerWidth < 700) {}",
        "window.matchMedia('(max-width: 700px)')",
    ]
    for sample in ok:
        if list(problems(sample)):
            failures.append("self-test: false finding in %r: %s" % (sample, list(problems(sample))))
    for sample in bad:
        if not list(problems(sample)):
            failures.append("self-test: missed %r" % sample)
    if len(list(problems(bad[4]))) != 2:
        failures.append("self-test: both widths in one query must be reported")


def main():
    failures = []
    self_test(failures)
    checked = 0
    for path in tracked_files():
        with open(os.path.join(ROOT, path), encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        checked += 1
        for line, message in problems(text):
            failures.append("%s:%d: %s" % (path, line, message))
    if checked < 50:
        failures.append("only %d files scanned: is this a git checkout?" % checked)
    if failures:
        print("FAIL: %d problem(s)" % len(failures))
        for failure in failures:
            print("  " + failure)
        print("Standard widths: max 480, 600, 767, 1199; min 601, 768, 1200 (README: Breakpoints).")
        return 1
    print("OK: width media queries in %d files all use the standard breakpoints" % checked)
    return 0


if __name__ == "__main__":
    sys.exit(main())
