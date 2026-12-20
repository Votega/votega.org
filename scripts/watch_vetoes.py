#!/usr/bin/env python3
"""Notice vetoes and override votes, and keep one GitHub issue on each.

    python scripts/watch_vetoes.py                  # read, compare, print; change nothing
    python scripts/watch_vetoes.py --out DIR        # also write each issue body to DIR/<key>.md
    python scripts/watch_vetoes.py --apply          # CI: save state, sync issues, start refreshes

Rules and wording: lib/veto_watch.py. Design: docs/superpowers/specs/2026-12-20-veto-watch-design.md
--apply needs the gh CLI and GH_TOKEN (issues: write, actions: write).
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import veto_watch as W  # noqa: E402
from lib.atomic_io import write_json_atomic  # noqa: E402
from lib.http import fetch_bytes  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "assets", "data")
STATE_FILE = os.path.join(ROOT, "docs", "veto-watch.json")
LABEL = "veto-watch"
REFRESH = {"votes": "update-federal-votes.yml", "laws": "update-presidential-laws.yml"}
ABOUT = ("The last federal veto list read from senate.gov, kept so an outage cannot look like \"no "
         "vetoes\". Written by scripts/watch_vetoes.py, only when the list or its availability changes.")


def load(path, default=None):
    if default is not None and not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_list(today, fetch=fetch_bytes):
    """(url, [veto], None), or (url or None, None, why it could not be read)."""
    page = fetch(W.COUNTS_PAGE)
    if not page:
        return None, None, "the Senate's veto index page did not load"
    url = W.current_list_url(page.decode("utf-8", "replace"), today.year)
    if not url:
        return None, None, "the Senate's veto index page names no current President"
    raw = fetch(url)
    if not raw:
        return url, None, f"{url} did not load"
    try:
        return url, W.parse_list(raw), None
    except ValueError as e:
        return url, None, f"{url}: {e}"


def next_state(state, url, vetoes, error, today):
    """The state after one read. A list that lost a veto we hold is a bad read: vetoes are
    permanent. A different URL is a new President, whose list starts empty."""
    held = state.get("vetoes") or []
    if vetoes is not None and url == state.get("source"):
        lost = sorted({W.key(v) for v in held} - {W.key(v) for v in vetoes})
        if lost:
            vetoes, error = None, f"{url} no longer lists {', '.join(lost)}"
    if vetoes is None:
        return {"about": ABOUT, "source": state.get("source"), "vetoes": held,
                "failingSince": state.get("failingSince") or today.isoformat(),
                "error": state.get("error") or error}
    return {"about": ABOUT, "source": url, "vetoes": vetoes, "failingSince": None, "error": None}


def build_cases(state, today, data=DATA):
    votes = load(os.path.join(data, "federal-member-votes.json"))
    laws = load(os.path.join(data, "presidential-laws.json"))
    curated = load(os.path.join(data, "curated-federal-bills.json"), {"bills": []})
    cases = [W.federal_case(v, votes, laws, curated, today)
             for v in W.add_unlisted(state["vetoes"], votes)
             if (v["vetoed"] or v["firstVote"]) >= W.WATCH_FROM]
    cases += W.georgia_cases(load(os.path.join(data, "ga-bills.json")))
    since = state["failingSince"]
    if since and (today - date.fromisoformat(since)).days >= W.OUTAGE_DAYS:
        cases.append(W.outage_case(since, state["error"]))
    return cases


def gh(*args, stdin=None):
    r = subprocess.run(["gh", *args], input=stdin, capture_output=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"Error: gh {' '.join(args[:3])} failed: {r.stderr.strip()}")
    return r.stdout


def apply_plan(steps, run=gh):
    for s in steps:
        if s["do"] == "create":
            print("created", run("issue", "create", "--title", s["title"], "--label", LABEL,
                                 "--body-file", "-", stdin=s["body"]).strip())
            continue
        n = str(s["number"])
        if s["do"] == "close":
            run("issue", "close", n, "--comment", s["comment"])
            print(f"closed #{n}")
            continue
        run("issue", "edit", n, "--body-file", "-", stdin=s["body"])
        if s["reopen"]:
            run("issue", "reopen", n)
        if s["comment"]:
            run("issue", "comment", n, "--body-file", "-", stdin=s["comment"])
        print(f"{'reopened' if s['reopen'] else 'updated'} #{n}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="save state, sync issues, start refreshes")
    ap.add_argument("--out", help="write each issue body here")
    a = ap.parse_args(argv)
    today = datetime.now(ZoneInfo("America/New_York")).date()
    before = load(STATE_FILE, {"vetoes": []})
    state = next_state(before, *read_list(today), today)
    print(f"Senate veto list: {len(state['vetoes'])} veto(es)"
          + (f"; UNREADABLE since {state['failingSince']}: {state['error']}" if state["failingSince"] else ""))
    cases = build_cases(state, today)
    for c in cases:
        print(f"- {c['title']}: {c['stage']}"
              + "".join(f"\n    problem: {p}" for p in c["problems"])
              + (f"\n    refresh: {', '.join(c['refresh'])}" if c["refresh"] else ""))
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            with open(os.path.join(a.out, f"{c['key']}.md"), "w", encoding="utf-8") as f:
                f.write(c["body"])
    if not a.apply:
        return 0

    if state != before:
        write_json_atomic(STATE_FILE, state, indent=2, ensure_ascii=False)
    gh("label", "create", LABEL, "--force", "--color", "5319E7",
       "--description", "A veto or override tracked by watch-vetoes.yml")
    issues = json.loads(gh("issue", "list", "--label", LABEL, "--state", "all", "--limit", "500",
                           "--json", "number,state,body"))
    apply_plan(W.plan(cases, issues))
    for job in sorted({r for c in cases for r in c["refresh"]}):
        gh("workflow", "run", REFRESH[job], "--ref", "main")
        print(f"started {REFRESH[job]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
