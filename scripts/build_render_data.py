#!/usr/bin/env python3
"""Build compact server-render sidecars in _data/rendered/ from assets/data/*.json.

GitHub Pages builds Jekyll in safe mode (no custom plugins), and Liquid can only
read data from _data/ — not the large runtime JSON in assets/data/. This script
runs at deploy time (see .github/workflows/deploy-pages.yml), reading the runtime
JSON and emitting small, page-shaped sidecars so the data pages can server-render
a visible "last updated" date plus a meaningful, crawlable content summary in the
initial HTML. The full interactive tables still load client-side from assets/data.

Sidecars are build artifacts (git-ignored). Each is:
    { "updated": "August 30, 2026", "updatedISO": "2026-08-30",
      "count": <int>, "source": <str|null>, "rows": [ {..capped..} ] }

Pages must guard on presence ({% if site.data.rendered.X %}) so a missing or
skipped sidecar simply falls back to the existing client-rendered behavior.

Run locally before `jekyll serve` to preview the server-rendered blocks:
    python3 scripts/build_render_data.py
"""
from __future__ import annotations

import json
from lib.atomic_io import write_json_atomic
import os
import re
import sys
from datetime import datetime, date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "assets", "data")
OUT_DIR = os.path.join(ROOT, "_data", "rendered")


def _get(obj, dotted, default=None):
    """Fetch a value by dotted path, tolerating missing keys."""
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur


def _fmt_date(raw):
    """Normalize an ISO date/datetime string to (human, iso-date). Returns (raw, None) on failure."""
    if not raw or not isinstance(raw, str):
        return (raw, None)
    s = raw.strip().replace("Z", "+00:00")
    dt = None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
            try:
                dt = datetime.strptime(raw.strip()[:10], fmt)
                break
            except ValueError:
                continue
    if dt is None:
        return (raw, None)
    d = dt.date() if isinstance(dt, datetime) else dt
    # Cross-platform day without leading zero.
    human = "%s %d, %d" % (d.strftime("%B"), d.day, d.year)
    return (human, d.isoformat())


def _pick(item, fields):
    """Project selected top-level fields from a dict row (dropping empties keeps sidecars small)."""
    out = {}
    for f in fields:
        v = item.get(f) if isinstance(item, dict) else None
        if v is None or v == "" or v == []:
            continue
        # Trim long free text so the sidecar stays compact; pages don't need full abstracts.
        if isinstance(v, str) and len(v) > 240:
            v = v[:237].rstrip() + "…"
        out[f] = v
    return out


def rows_from_list(data, list_key, fields, cap):
    lst = _get(data, list_key, []) or []
    if not isinstance(lst, list):
        return [], 0
    total = len(lst)
    rows = [_pick(x, fields) for x in lst[:cap]]
    return rows, total


def build_elections(data, cfg):
    """races.json has no per-race office label (it's nested in phases), so summarize
    by level instead of listing races — a crawlable, honest overview for /elections."""
    races = data.get("races", []) or []
    labels = {
        "state": "State legislative", "state-judicial": "State judicial",
        "federal": "Federal", "state-executive": "State executive", "local": "Local",
    }
    counts = {}
    for r in races:
        lvl = r.get("level")
        counts[lvl] = counts.get(lvl, 0) + 1
    order = ["federal", "state-executive", "state", "state-judicial", "local"]
    rows = [{"label": labels.get(k, k or "Other"), "count": counts[k]}
            for k in order if k in counts]
    rows += [{"label": labels.get(k, k), "count": v} for k, v in counts.items() if k not in order]
    human, iso = _fmt_date(_get(data, cfg["date"]))
    return {"updated": human, "updatedISO": iso, "count": len(races),
            "shown": len(rows), "source": None, "rows": rows}


def build_bills_rows(data, cfg):
    """Same rows as the generic transform, but annotate each with a friendly
    sessionName (metadata.sessions maps the raw id like "2025_26" to
    "2025-2026 Regular Session") so ga-bills.html can attach it to the bill's
    Legislation structured data."""
    rows, total = rows_from_list(data, cfg["list"], cfg["fields"], cfg["cap"])
    names = {s.get("id"): s.get("name")
             for s in (_get(data, "metadata.sessions", []) or []) if isinstance(s, dict)}
    source = (_get(data, cfg["list"], []) or [])[:cfg["cap"]]
    for row, bill in zip(rows, source):
        nm = names.get(row.get("session"))
        if nm:
            row["sessionName"] = nm
        # legis.ga.gov's latest status for a VETOED bill is "Date Signed by Governor", so
        # the Governor's decision replaces it, and only an enacted bill is marked as
        # passed in the Legislation structured data.
        decision = ((bill or {}).get("governorAction") or {}).get("status")
        if decision == "Vetoed":
            row["status"] = "Vetoed by Governor"
        elif decision == "Signed":
            row["status"] = "Signed by Governor"
            row["enacted"] = True
    human, iso = _fmt_date(_get(data, cfg["date"]))
    return {"updated": human, "updatedISO": iso, "count": total,
            "shown": len(rows), "source": _get(data, "metadata.source"), "rows": rows}


def build_majority(data, cfg):
    """Compute per-chamber party balance from ga-members.json for the majority tracker."""
    members = data.get("members", []) or []
    chambers = {}
    for m in members:
        ch = m.get("chamber")
        if ch in (None, "", "executive"):
            continue
        # Same filter as the tracker's loadMembers(): departed members are historical
        # records kept for vote joins, and the seat is already held by a successor or a
        # Vacant placeholder, so counting them would inflate the chamber past its seats.
        if m.get("status") in ("Resigned", "Removed", "Deceased"):
            continue
        party = (m.get("party") or "").lower()
        c = chambers.setdefault(ch, {"chamber": ch, "republican": 0, "democratic": 0, "other": 0,
                                     "vacant": 0, "suspended": 0, "total": 0})
        if m.get("status") == "Vacant":
            c["vacant"] += 1
        elif m.get("status") == "Suspended":
            # Keeps the seat but cannot act (Ga. Const. Art. II, Sec. III): counted in the
            # chamber total, not for either party.
            c["suspended"] += 1
        elif party.startswith("rep"):
            c["republican"] += 1
        elif party.startswith("dem"):
            c["democratic"] += 1
        else:
            c["other"] += 1
        c["total"] += 1
    order = ["Senate", "House of Representatives"]
    rows = [chambers[k] for k in order if k in chambers]
    rows += [v for k, v in chambers.items() if k not in order]
    human, iso = _fmt_date(_get(data, cfg["date"]))
    return {"updated": human, "updatedISO": iso, "count": sum(r["total"] for r in rows),
            "shown": len(rows), "source": _get(data, "metadata.source"), "rows": rows}


def make_freshness_builder(extra_srcs, date_paths):
    """Build a rows-less 'data last updated' sidecar for interactive tools that have
    no single list to render. Reports the most recent date across several source files."""
    def _builder(data, cfg):
        best = None  # (iso, human)
        for path, data_obj in [(cfg["src"], data)] + [(s, None) for s in extra_srcs]:
            if data_obj is None:
                full = os.path.join(SRC_DIR, path)
                if not os.path.exists(full):
                    continue
                with open(full, encoding="utf-8") as fh:
                    data_obj = json.load(fh)
            for dp in date_paths:
                human, iso = _fmt_date(_get(data_obj, dp))
                if iso and (best is None or iso > best[0]):
                    best = (iso, human)
                    break
        if best is None:
            return None
        return {"updated": best[1], "updatedISO": best[0], "count": None,
                "shown": 0, "source": None, "rows": []}
    return _builder


def exec_order_year_files():
    """`ga-executive-orders-<year>.json` on disk, newest year first.

    The executive-orders dataset is partitioned per calendar year, so naming one
    file here means naming a year — and this config used to do exactly that
    (`ga-executive-orders-2026.json`), which goes stale the moment the year rolls
    over and silently keeps rendering last year as "recent". The year comes off
    the filenames instead; see the cycle-agnostic rule in CLAUDE.md.
    """
    found = []
    for name in os.listdir(SRC_DIR):
        m = re.fullmatch(r"ga-executive-orders-(\d{4})\.json", name)
        if m:
            found.append((int(m.group(1)), name))
    return [name for _, name in sorted(found, reverse=True)]


def exec_orders_src():
    """The newest year's file, or None when there is none (build_one then skips)."""
    files = exec_order_year_files()
    return files[0] if files else None


def build_exec_orders(data, cfg):
    """Recent orders across year boundaries, newest first.

    Reading only the newest year's file would be rollover-correct but would put
    a cliff where the old hardcoded year had one: on 1 January the new year's
    file holds nothing (the Governor has signed none yet — the fetcher now
    writes it empty rather than failing), so the panel would go blank, and the
    first order of the year would leave it showing a single row. "Recent
    executive orders" is not "this calendar year's", so this walks back through
    older years until it has `cap` rows.

    `count` is the orders held by the years actually drawn from, which keeps the
    "showing 60 of 318" line meaning the span on screen rather than every year
    ever archived.
    """
    rows, total = [], 0
    best_iso, best_human = None, None
    for name in exec_order_year_files():
        if name == cfg["src"]:
            year_data = data            # already loaded by build_one
        else:
            path = os.path.join(SRC_DIR, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    year_data = json.load(fh)
            except (OSError, json.JSONDecodeError):
                continue
        orders = _get(year_data, "orders", []) or []
        if not isinstance(orders, list):
            continue
        total += _get(year_data, "metadata.count", len(orders)) or 0
        rows += [_pick(o, cfg["fields"]) for o in orders[:cfg["cap"] - len(rows)]]
        human, iso = _fmt_date(_get(year_data, cfg["date"]))
        if iso and (best_iso is None or iso > best_iso):
            best_iso, best_human = iso, human
        if len(rows) >= cfg["cap"]:
            break
    return {
        "updated": best_human,
        "updatedISO": best_iso,
        "count": total,
        "shown": len(rows),
        "source": _get(data, "metadata.source"),
        "rows": rows,
    }


def rows_from_bymember_trades(data, list_key, fields, cap):
    """ga-congress-trades stores byMember as a name-keyed dict; flatten to rows sorted by tradeCount."""
    bm = _get(data, list_key, {}) or {}
    if not isinstance(bm, dict):
        return [], 0
    rows = []
    for name, v in bm.items():
        if not isinstance(v, dict):
            continue
        row = {"name": name}
        row.update(_pick(v, fields))
        rows.append(row)
    rows.sort(key=lambda r: r.get("tradeCount", 0), reverse=True)
    total = len(rows)
    return rows[:cap], total


def build_ga_executive(data, cfg):
    """The officials now, plus `incoming`: winners waiting to be sworn in. Their start date
    and predecessor are read from the seat, the same source the page's script uses."""
    rows, total = rows_from_list(data, cfg["list"], cfg["fields"], cfg["cap"])
    with open(os.path.join(SRC_DIR, "ga-executive-seats.json"), encoding="utf-8") as fh:
        seats = {s["id"]: s for s in json.load(fh)["seats"]}
    names = {o["id"]: o["name"] for o in data["officials"]}
    incoming = []
    for p in data.get("incoming") or []:
        new, old = seats[p["officeId"]]["holders"][:2]
        human, iso = _fmt_date(new["start"])
        incoming.append({"title": p["electTitle"], "name": p["name"], "party": p["party"],
                         "start": human, "startISO": iso, "succeeds": names.get(old["execId"])})
    human, iso = _fmt_date(_get(data, cfg["date"]))
    return {"updated": human, "updatedISO": iso, "count": total, "shown": len(rows),
            "source": _get(data, "metadata.source"), "rows": rows, "incoming": incoming}


# name -> config. `transform` defaults to rows_from_list.
CONFIG = {
    "ga_executive": {
        "src": "ga-executive.json", "date": "metadata.updatedAt", "list": "officials",
        "fields": ["title", "name", "party", "termNote"], "cap": 25,
        "builder": build_ga_executive,
    },
    "supreme_court": {
        "src": "supreme-court.json", "date": "metadata.generatedAt", "list": "justices",
        "fields": ["name", "title", "appointedBy", "confirmationDate", "homeState"], "cap": 12,
    },
    "scotus_decisions": {
        "src": "scotus-decisions.json", "date": "metadata.generatedAt", "count": "metadata.count",
        "list": "cases", "fields": ["name", "term", "decidedDate", "winningParty", "decisionType"], "cap": 60,
    },
    "ga_ballot_measures": {
        "src": "ga-ballot-measures.json", "date": "metadata.generatedAt", "list": "measures",
        "fields": ["title", "status", "type", "summary", "subjects"], "cap": 25,
    },
    "ga_party_unity": {
        "src": "ga-party-unity.json", "date": "metadata.generatedAt", "list": "members",
        "fields": ["name", "party", "chamber", "district", "partyUnity", "votedWithParty", "totalRollCalls"],
        "cap": 260,
    },
    "ga_congress_trades": {
        "src": "ga-congress-trades.json", "date": "metadata.generatedAt", "count": "metadata.totalTrades",
        "list": "byMember", "transform": rows_from_bymember_trades,
        "fields": ["party", "chamber", "office", "state", "tradeCount", "purchases", "sales", "lateFilings"],
        "cap": 20,
    },
    "ga_bills": {
        "src": "ga-bills.json", "date": "metadata.generatedAt", "list": "bills",
        "fields": ["identifier", "billType", "chamber", "title", "status", "statusDate", "session"],
        "cap": 100, "builder": build_bills_rows,
    },
    "ga_executive_orders": {
        "src": exec_orders_src, "date": "metadata.updatedAt", "count": "metadata.count",
        "list": "orders", "fields": ["date", "number", "title", "category"], "cap": 60,
        "builder": build_exec_orders,
    },
    "ga_election_calendar": {
        "src": "ga-election-calendar.json", "date": "metadata.generatedAt", "list": "elections",
        "fields": ["name", "type", "date", "earlyVotingStart", "earlyVotingEnd", "registrationDeadline"],
        "cap": 12,
    },
    "elections": {
        "src": "races.json", "date": "updatedAt", "builder": build_elections,
    },
    "ga_majority": {
        "src": "ga-members.json", "date": "metadata.generatedAt", "builder": build_majority,
    },
    # Interactive lookup tools: no list to render, just a "data last updated" signal
    # from the most recent of their underlying sources.
    "find_my_reps": {
        "src": "ga-members.json",
        "builder": make_freshness_builder(
            ["current-members.json"],
            ["metadata.generatedAt", "metadata.updatedAt", "updatedAt"],
        ),
    },
    "sample_ballot": {
        "src": "races.json",
        "builder": make_freshness_builder(
            ["ga-members.json", "current-members.json", "ga-ballot-measures.json", "ga-election-calendar.json"],
            ["updatedAt", "metadata.generatedAt", "metadata.updatedAt"],
        ),
    },
}


def build_one(name, cfg):
    # `src` may be a callable, for a dataset whose filename carries a year or a
    # session and so must be resolved from what is on disk rather than written
    # down here. It returns None when it finds nothing to read.
    src = cfg["src"]() if callable(cfg["src"]) else cfg["src"]
    if src is None:
        print(f"  skip {name}: no source file found", file=sys.stderr)
        return None
    cfg = {**cfg, "src": src}
    path = os.path.join(SRC_DIR, src)
    if not os.path.exists(path):
        print(f"  skip {name}: {src} not found", file=sys.stderr)
        return None
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)

    builder = cfg.get("builder")
    if builder is not None:
        return builder(data, cfg)

    transform = cfg.get("transform", rows_from_list)
    rows, total = transform(data, cfg["list"], cfg["fields"], cfg["cap"])
    if "count" in cfg:
        total = _get(data, cfg["count"], total)

    human, iso = _fmt_date(_get(data, cfg["date"]))
    return {
        "updated": human,
        "updatedISO": iso,
        "count": total,
        "shown": len(rows),
        "source": _get(data, "metadata.source"),
        "rows": rows,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    written = 0
    for name, cfg in CONFIG.items():
        try:
            payload = build_one(name, cfg)
        except Exception as exc:  # never fail the deploy over one bad dataset
            print(f"  skip {name}: {exc}", file=sys.stderr)
            continue
        if payload is None:
            continue
        out_path = os.path.join(OUT_DIR, f"{name}.json")
        write_json_atomic(out_path, payload, separators=(",", ":"))
        print(f"  wrote _data/rendered/{name}.json  ({payload['shown']}/{payload['count']} rows, updated {payload['updated']})")
        written += 1
    print(f"build_render_data: {written}/{len(CONFIG)} sidecars written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
