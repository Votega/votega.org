#!/usr/bin/env python3
"""An unreadable vote portal warns; it does not fail the run (generate_meeting_votes.py).

A Legistar 403 for one county once turned the whole local-government workflow red
although every other place committed and published. The script now reports such
places as a ::warning:: and exits 0; --strict keeps the old exit 1. A crash is not
an unreadable portal and still raises.

Run: python scripts/test_meeting_votes_unreadable.py        (no network, no writes)
"""
import contextlib
import io
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# The CI test job installs no pip packages, and the script imports yaml at module
# level. The registry is faked below anyway, so a stand-in module is enough.
try:
    import yaml  # noqa: F401
except ImportError:
    sys.modules["yaml"] = types.ModuleType("yaml")

import generate_meeting_votes as gmv  # noqa: E402

# A fixed registry: two vote-reader places and one place on another platform,
# which main() must skip. Read through the fake yaml.safe_load below, so the
# test never depends on _data/places.yml.
PLACES = [
    {"slug": "alpha", "domains": {"meetings": {"platform": "legistar", "client": "alpha"}}},
    {"slug": "beta", "domains": {"meetings": {"platform": "civicclerk", "subdomain": "beta"}}},
    {"slug": "gamma", "domains": {"meetings": {"platform": "not-a-vote-reader"}}},
]

failures = []


def check(label, cond, detail=""):
    if cond:
        print("  ok   %s" % label)
    else:
        print("  FAIL %s %s" % (label, detail))
        failures.append(label)


def run(build, argv):
    """main() with build() stubbed and the index write disabled. Returns
    (return value or SystemExit, stdout, raised exception or None)."""
    real_build, real_index, real_yaml = gmv.build, gmv.write_index, gmv.yaml
    gmv.build = build
    gmv.write_index = lambda places: None
    gmv.yaml = types.SimpleNamespace(safe_load=lambda f: {"places": PLACES})
    out, err = io.StringIO(), io.StringIO()
    result, exc = None, None
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = gmv.main(argv)
    except SystemExit as e:
        result = e
    except Exception as e:  # noqa: BLE001 - the crash case is what we test
        exc = e
    finally:
        gmv.build, gmv.write_index, gmv.yaml = real_build, real_index, real_yaml
    return result, out.getvalue(), exc


def unreadable(slugs):
    return lambda slug, cfg, years: slug not in slugs


def test_unreadable_portal_warns():
    seen = []
    result, out, exc = run(lambda slug, cfg, years: seen.append(slug) or True, ["--years", "2"])
    check("reads only vote-reader places", seen == ["alpha", "beta"], seen)
    bad = seen[:2]
    result, out, exc = run(unreadable(bad), ["--years", "2"])
    check("no exception", exc is None, exc)
    check("exits 0 (no SystemExit)", not isinstance(result, SystemExit), result)
    check("returns the unreadable places", result == bad, result)
    check("emits a GitHub warning annotation naming them",
          "::warning::2 place(s) could not be read" in out and all(s in out for s in bad), out)


def test_strict_fails():
    seen = []
    run(lambda slug, cfg, years: seen.append(slug) or True, [])
    result, out, exc = run(unreadable(seen[:1]), ["--strict"])
    check("--strict raises SystemExit", isinstance(result, SystemExit), result)
    check("--strict exit is non-zero", isinstance(result, SystemExit) and result.code not in (0, None),
          getattr(result, "code", None))


def test_all_readable_is_quiet():
    result, out, exc = run(lambda slug, cfg, years: True, [])
    check("all readable: returns empty list", result == [], result)
    check("all readable: no warning", "::warning::" not in out, out)


def test_crash_still_raises():
    def boom(slug, cfg, years):
        raise ValueError("bad config")
    result, out, exc = run(boom, [])
    check("a crash in build() still raises", isinstance(exc, ValueError), exc)


if __name__ == "__main__":
    for t in (test_unreadable_portal_warns, test_strict_fails,
              test_all_readable_is_quiet, test_crash_still_raises):
        t()
    print()
    if failures:
        print("FAILED: %d" % len(failures))
        for f in failures:
            print("  - %s" % f)
        sys.exit(1)
    print("Unreadable vote portals warn; --strict and crashes still fail.")
