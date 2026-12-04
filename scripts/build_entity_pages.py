#!/usr/bin/env python3
"""Generate static, crawlable per-entity pages from the search-entities manifest.

Entity detail pages (legislators, members of Congress, races, candidates,
executives, justices) were served by single query-string templates
(ga-member.html?id=…) that rendered client-side and all self-canonicalized to one
URL — so thousands of high-intent pages could not be indexed. This script reads
assets/data/search-entities.json (the daily-rebuilt search manifest) and emits one
Jekyll page per entity into the _entities/ collection, each with a clean, stable
permalink, a unique title/description, server-rendered summary content, and
schema.org JSON-LD. GitHub Pages builds Jekyll in safe mode (no generator
plugins), so the pages are materialized here at deploy time instead.

It also writes _data/entity_urls.json (id → clean path, per type) so the legacy
?id= shells can client-redirect and hubs can link to clean URLs.

Both outputs are build artifacts (git-ignored). Run before `jekyll build`:
    python3 scripts/build_entity_pages.py

Phase 1 covers GA Legislators, U.S. Congress (GA delegation), and Races.
Additional categories (Candidate, Federal Executive, Justice) are added in later
phases via the CATEGORY_BUILDERS table.
"""
from __future__ import annotations

import hashlib
import html
import json
from lib.atomic_io import write_json_atomic, atomic_write
from lib.share_card import candidate_line
from lib.ga_legislator_record import legislator_record
from lib.ga_ledger import load_ledger, current_path
from lib.ga_former import (load_frozen, former_records, bienniums_for, departure_sentence,
                           departure_note, departure_source_html, job_title,
                           service_years)
from lib.ga_sessions import session_slug
from lib import ga_members_elect as members_elect
from lib import federal_pages as fedp
from lib.candidate_standing import (LIVE, OFF_BALLOT, LOST, WON, overall, standing, officeholder_target,
                                    active_candidates, all_candidate_ids, all_member_ids)
import os
import re
import sys
from datetime import datetime, date
from urllib.parse import urlparse, parse_qs, unquote


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "assets", "data")
ENTITIES_DIR = os.path.join(ROOT, "_entities")
PLACES_PATH = os.path.join(ROOT, "_data", "places.yml")
LOCAL_OFFICIALS_PATH = os.path.join(ROOT, "_data", "local_officials.yml")
ENTITY_URLS_PATH = os.path.join(ROOT, "_data", "entity_urls.json")
# A served copy of the same map, for clients that need it at runtime. The
# _data/ copy is Jekyll-build-time only (not published), and inlining 92 KB of
# mappings into every page is not an option, so site search fetches this one
# lazily to turn its legacy shell URLs into clean ones. Both are .gitignore'd
# build artifacts: when this script fails, the file is simply absent and every
# consumer falls back to the shell URLs, which still redirect -- the same
# degradation deploy-pages.yml already relies on.
SERVED_ENTITY_URLS_PATH = os.path.join(ROOT, "assets", "data", "entity-urls.json")
# The same maps as a classic script that the four entity includes load with a plain
# <script src>. They used to inline `entity_urls | jsonify` into every page (73-97 KB
# x ~1,100 pages). Build output, .gitignore'd; when it is missing window.VotegaEntityUrls
# is undefined, the maps are empty and links fall back to the ?id= shell URLs.
ENTITY_URL_MAPS_JS_PATH = os.path.join(ROOT, "assets", "scripts", "entity-url-maps.js")
ENTITY_URL_MAP_KEYS = ("candidate", "race", "ga-legislator", "us-congress", "us-congress-former")
# Persisted {permalink: {"h": content-hash, "d": "YYYY-MM-DD"}} so a page's
# last_modified_at only advances when its content actually changes. Restored from
# the Actions cache across deploys (see deploy-pages.yml); missing = treat all as
# changed on the current data date, a safe (if noisier) fallback.
LASTMOD_STATE_PATH = os.path.join(ROOT, "_data", "entity_lastmod.json")
# One row per entity for scripts/build_share_cards.py (build artifact, gitignored).
SHARE_MANIFEST_PATH = os.path.join(ROOT, ".share-cards", "manifest.json")
PORTRAIT_CACHE_PATH = os.path.join(SRC_DIR, "candidate-image-cache.json")

SITE_URL = "https://www.votega.org"


def _date_only(s):
    """Best-effort YYYY-MM-DD from an ISO date/datetime; today if unparseable."""
    if isinstance(s, str) and s.strip():
        try:
            return datetime.fromisoformat(s.strip().replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            m = re.match(r"(\d{4}-\d{2}-\d{2})", s.strip())
            if m:
                return m.group(1)
    return date.today().isoformat()


def resolve_lastmod(permalink, fingerprint, data_date, prior, new_state):
    """Return a page's last-modified date.

    - Content hash unchanged vs the prior deploy: keep the stored date.
    - Content changed vs a KNOWN prior: stamp today. The rendered output changed
      now, even when the change came from a code/template edit rather than fresh
      source data. Using data_date here (the date the *source* was produced) left
      lastmod in the past for copy/template changes, so the sitemap never advanced
      and indexnow_submit.py — which diffs on lastmod — never re-pinged those
      pages (that stranded the 2026-09 server-rendered-copy fix: pages were fixed
      but Bing kept its old "insufficient content" verdict because it was never
      told to re-crawl).
    - No prior record (new page, or a cache miss): fall back to data_date, which
      is deterministic from the inputs so a lost lastmod cache doesn't spuriously
      bump every page to today.
    """
    h = hashlib.sha1(
        json.dumps(fingerprint, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    prev = prior.get(permalink)
    if prev and prev.get("d"):
        d = prev["d"] if prev.get("h") == h else date.today().isoformat()
    else:
        d = data_date
    new_state[permalink] = {"h": h, "d": d}
    return d


def load(name):
    with open(os.path.join(SRC_DIR, name), encoding="utf-8") as fh:
        return json.load(fh)


def slugify(*parts):
    s = " ".join(str(p) for p in parts if p not in (None, ""))
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return re.sub(r"-{2,}", "-", s)


def yaml_quote(s):
    """Double-quote a scalar for YAML front matter, escaping backslashes and quotes."""
    # Collapse newlines/tabs and drop control characters: scraped bios can carry
    # them, and a raw one makes the front matter unparseable for Jekyll.
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s)).strip()
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# Compact office/chamber labels used ONLY in the SEO <title> tag (share-title),
# which head.html appends " | Vote GA" to. Bing flags titles over 70 characters,
# and the verbose forms below blow past that on every districted entity page. The
# full names stay in page.title (the H1) and in descriptions — this only trims the
# browser-tab/search-result title. Longest replacement wins, so order isn't load-
# bearing, but keep specific phrases (e.g. "of Representatives") intact.
_OFFICE_ABBREV = (
    ("Georgia House of Representatives", "GA House"),
    ("U.S. House of Representatives", "U.S. House"),
    ("Georgia State Senate", "GA Senate"),
    ("Insurance & Fire Safety Commissioner", "Insurance Commissioner"),
    ("Public Service Commissioner", "PSC"),
    ("State School Superintendent", "School Superintendent"),
    ("Commissioner of Agriculture", "Agriculture Commissioner"),
    ("Secretary of Health and Human Services", "HHS Secretary"),
    ("Director of the Office of Management and Budget", "OMB Director"),
    ("Supreme Court of Georgia", "GA Supreme Court"),
    ("Georgia Court of Appeals", "GA Court of Appeals"),
    ("District Attorney", "DA"),
    ("Judicial Circuit", "Circuit"),
)


def abbrev_office(s):
    """Shorten verbose office/chamber names for the SEO <title> only (see above)."""
    if not s:
        return s
    for long, short in _OFFICE_ABBREV:
        s = s.replace(long, short)
    return s


#: Longest <title> (before the " | Vote GA" suffix the head adds) that search results
#: show whole: ~60 characters in total, of which the suffix takes 10.
TITLE_BUDGET = 50


def fit_title(options, budget=TITLE_BUDGET):
    """First option that fits the title budget; else the last, cut at a word boundary.

    Options run from richest to barest ("X — Candidates & Results", "X — Candidates",
    "X"), so a short race keeps its full title and a long circuit-court seat gives up
    the suffix before it gives up its own name."""
    for opt in options:
        if len(opt) <= budget:
            return opt
    last = options[-1]
    cut = last[: budget - 1].rsplit(" ", 1)[0].rstrip(" ,;:-—–")
    return cut + "…"


def fit_description(parts, limit=158):
    """Join sentences while they fit a ~160-character meta description, never cutting
    mid-sentence; the first part is always kept (truncated at a word boundary if alone
    too long)."""
    out = ""
    for p in parts:
        p = (p or "").strip()
        if not p:
            continue
        cand = (out + " " + p).strip()
        if len(cand) <= limit or not out:
            out = cand
        else:
            break
    if len(out) > limit:
        out = out[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-—–") + "…"
    return out


# ─────────────────────── Server-rendered "about" copy ───────────────────────
# Bing Webmaster flags pages with too few words. Candidate / race / legislator
# pages hydrate their real content client-side, so the crawlable HTML was a
# one-line stub. These helpers build a few factual paragraphs from the same
# data (no invented claims) and hand them to the include as entity.about; the
# JS profile still overwrites the container for human visitors.

def _fmt_date(iso):
    try:
        d = datetime.fromisoformat(str(iso)[:10]).date()
        return f"{d.strftime('%B')} {d.day}, {d.year}"
    except (ValueError, TypeError):
        return None


def _office_blurb(race):
    ch = (race.get("chamber") or "").lower()
    if ch == "georgia house of representatives":
        return ("The Georgia House of Representatives has 180 members, each elected "
                "from a single district to a two-year term. Representatives vote on "
                "state laws, the annual state budget, and how tax dollars are spent.")
    if ch == "georgia state senate":
        return ("The Georgia State Senate has 56 members, each elected from a single "
                "district to a two-year term. Senators vote on state laws and the "
                "state budget, and confirm certain appointments.")
    if ch == "superior court":
        return ("Superior Court judges hear felony criminal cases, major civil disputes, "
                "and land title cases in Georgia's judicial circuits. Judges are elected "
                "in nonpartisan elections to four-year terms.")
    if ch == "district attorney":
        return ("A District Attorney prosecutes felony cases on behalf of the state "
                "within a judicial circuit and is elected to a four-year term.")
    if ch == "u.s. house":
        return ("Georgia sends 14 members to the U.S. House of Representatives. "
                "Members serve two-year terms and vote on federal legislation and spending.")
    if ch == "u.s. senate":
        return ("Georgia's two U.S. senators serve six-year terms and vote on federal "
                "legislation, treaties, and confirmations of judges and cabinet officials.")
    if ch in ("georgia court of appeals", "supreme court of georgia"):
        return ("Georgia appellate judges and justices are elected statewide in "
                "nonpartisan elections and review decisions made by lower courts.")
    if (race.get("level") or "") == "state-executive":
        return ("This is a statewide executive office, so every Georgia voter "
                "can vote in this race regardless of where in the state they live.")
    return ""


_ROSTER_CACHE = {}


def _roster_name_party(source, mid):
    """(name, party) for a nameless ballot entry keyed by memberId.

    Curated incumbents (federal ones especially) are stored in races.json as
    {type: "incumbent", memberId} with no name or party; those live in the member
    rosters. Without this they were dropped from every server-rendered candidate
    list, and the browser-side list (candidate.html hydrateRivalIncumbents) was
    the only place they appeared. Mirrors that function's name rule."""
    if source not in _ROSTER_CACHE:
        fname = "current-members.json" if source == "congress" else "ga-members.json"
        key = "bioguideId" if source == "congress" else "id"
        try:
            members = load(fname).get("members") or []
        except (OSError, ValueError):
            members = []
        _ROSTER_CACHE[source] = {m.get(key): m for m in members if m.get(key)}
    m = _ROSTER_CACHE[source].get(mid)
    if not m:
        return None, None
    if source == "congress":
        name = " ".join(x for x in (m.get("firstName"), m.get("lastName")) if x).strip() or m.get("name")
    else:
        name = m.get("name")
    return (name or "").strip() or None, (m.get("partyName") or m.get("party") or "").strip() or None


def _with_roster_name(c):
    """The ballot entry, with name/party filled from the roster when it has none."""
    if (c.get("name") or "").strip():
        return c
    mid = c.get("existingMemberId") or c.get("memberId")
    if not mid:
        return c
    name, party = _roster_name_party(c.get("memberSource") or c.get("existingMemberSource") or "congress", mid)
    if not name:
        return c
    out = dict(c)
    out["name"] = name
    if party and not out.get("party"):
        out["party"] = party
    if c.get("type") == "incumbent":
        out["isIncumbent"] = True
    return out


def _race_active_candidates(race):
    """(phase_key, candidates) on the race's current ballot, names filled from the rosters."""
    return active_candidates(race, _with_roster_name)


def _party_txt(c):
    p = (c.get("party") or "").strip()
    return "nonpartisan" if p.lower() in ("non-partisan", "nonpartisan") else p


def _cand_phrase(c):
    tags = [t for t in (_party_txt(c), "incumbent" if c.get("isIncumbent") else "") if t]
    txt = c["name"].strip() + (f" ({', '.join(tags)})" if tags else "")
    bits = []
    if c.get("occupation"):
        bits.append(c["occupation"].strip().lower() if c["occupation"].isupper() else c["occupation"].strip())
    if c.get("county"):
        bits.append(f"{c['county'].strip()} County")
    return txt + (f", {', '.join(bits)}" if bits else "")


def _candidate_index(races):
    """cid -> (candidate, race). A candidate id is stable per person across phases, so
    the first occurrence wins."""
    index = {}
    for r in races:
        for phase in (r.get("phases") or {}).values():
            if not isinstance(phase, dict):
                continue
            groups = list((phase.get("ballots") or {}).values()) + [phase.get("candidates") or []]
            for group in groups:
                for c in (group or []):
                    cid = c.get("id")
                    if cid and cid not in index:
                        index[cid] = (c, r)
    return index


#: cid -> "/candidates/<slug>/", filled once per run by plan_candidate_permalinks().
#: Race pages (built BEFORE candidates, because candidate breadcrumbs need the race
#: URLs) link to candidates through this, so it has to exist before either builder runs
#: and be the single source of candidate slugs.
_CAND_PERMALINKS = {}


def plan_candidate_permalinks(records, races):
    """Decide every candidate page's permalink up front.

    Slug is name + seat, never the candidate id: make_candidate_id() ends ids with a
    positional row index (…-d-1), so a re-ordered source export would silently move a
    URL. The seat comes from the race id with its cycle stripped, which is stable. Walks
    the manifest in the same order build_candidates does, so collision handling (two
    different people with the same name and seat) resolves identically."""
    index = _candidate_index(races)
    plan, seen = {}, set()
    for rec in records:
        if rec.get("category") != "Candidate":
            continue
        cid = qs_id(rec["url"])
        if not cid:  # federal incumbent: redirected to /us-congress/, no page of its own
            continue
        # slugName, when present, is the name this page was ALREADY slugged from
        # before the candidate's displayed name became the one on their ballot.
        # Preferring it keeps 66 live URLs where they are; the title is what the
        # page shows. Dropping slugName from the search corpus is what turns this
        # into a real rename, and that wants redirect_from on the old paths.
        name = rec.get("slugName") or rec.get("title") or ""
        desc = rec.get("desc") or ""
        race = (index.get(cid) or (None, {}))[1]
        rid = race.get("id") or ""
        anchor = re.sub(r"-20\d\d$", "", rid) if rid else slugify(desc)
        slug = slugify(name, anchor) or slugify(cid)
        if slug in seen:
            slug = slugify(slug, hashlib.sha1(cid.encode()).hexdigest()[:6])
        seen.add(slug)
        plan[cid] = f"/candidates/{slug}/"
    return plan


def candidate_links(cands, urls):
    """[{name, party, incumbent, url}] for a race's candidates, so server-rendered pages
    can link each name to its profile: /candidates/<slug>/ where a page exists, the
    /us-congress/ page for a sitting member of Congress on the ballot, else no link."""
    us_urls = urls.get("us-congress", {})
    out = []
    for c in cands:
        url = _CAND_PERMALINKS.get(c.get("id"))
        if not url:
            mid = c.get("existingMemberId") or c.get("memberId")
            url = us_urls.get(mid) if mid else None
        out.append({"name": c["name"].strip(), "party": _party_txt(c) or None,
                    "incumbent": bool(c.get("isIncumbent")), "url": url})
    return out


def _election_dates_txt(race):
    ph = race.get("phases") or {}
    bits = []
    for key, label in (("primary", "primary"), ("runoff", "runoff"), ("general", "general election")):
        d = _fmt_date((ph.get(key) or {}).get("electionDate")) if isinstance(ph.get(key), dict) else None
        if d:
            bits.append(f"the {label} on {d}")
    return bits


_VOTE_HOWTO = ("To vote in Georgia, you must be registered by the state's registration deadline "
               "ahead of each election. You can check your registration, find your polling place, "
               "and see your personal sample ballot on the Georgia Secretary of State's My Voter "
               "Page (mvp.sos.ga.gov), or vote early in person or by absentee ballot.")


def race_about(name, race):
    paras = []
    seat = race.get("displayTitle") or name
    # The manifest-derived name has the cycle baked in (e.g. "Labor Commissioner
    # 2026"), so the sentence below would read "…2026 race on Georgia's 2026
    # ballot". Strip a trailing cycle year from the seat for the prose only; the
    # page <title> still carries the year. displayTitles never end in the cycle,
    # so clean labels (legislative seats) are untouched.
    cycle = str(race.get("cycle") or "").strip()
    if cycle and seat.endswith(cycle):
        seat = seat[: -len(cycle)].rstrip(" -–—")
    paras.append(f"This page covers the {seat} race on Georgia's {cycle} ballot. "
                 "Georgia voters choose who fills this office in the elections listed below, and "
                 "the candidate list is updated as the Georgia Secretary of State and campaigns "
                 "publish new information.")
    dates = _election_dates_txt(race)
    if dates:
        paras.append("Key dates for this race: " + "; ".join(dates) + ". Early voting runs "
                     "before each election, and voters can confirm their registration and "
                     "polling place on the Georgia Secretary of State's My Voter Page.")
    key, cands = _race_active_candidates(race)
    if cands:
        label = {"general": "general election", "runoff": "runoff", "primary": "primary"}.get(key, "ballot")
        paras.append(f"Candidates on the {label} ballot: " + "; ".join(_cand_phrase(c) for c in cands) + ".")
    blurb = _office_blurb(race)
    if blurb:
        paras.append(blurb)
    paras.append(_VOTE_HOWTO)
    return paras


def candidate_about(name, race, cand, race_label):
    paras = []
    party = _party_txt(cand)
    seat = race_label or "office"
    role = "the incumbent" if cand.get("isIncumbent") else "a candidate"
    art = "an" if party[:1].upper() in "AEIOU" else "a"
    paras.append(f"{name} is {role} for {seat} in Georgia's {race.get('cycle') or ''} elections"
                 f"{', running as ' + art + ' ' + party + ' candidate' if party and party != 'nonpartisan' else ''}"
                 f"{', on the nonpartisan ballot' if party == 'nonpartisan' else ''}.")
    facts = []
    if cand.get("occupation"):
        facts.append(f"Listed occupation: {cand['occupation'].strip()}")
    if cand.get("county"):
        facts.append(f"County of residence: {cand['county'].strip()}")
    if facts:
        paras.append("; ".join(facts) + ". This information comes from the candidate's "
                     "qualifying paperwork with the Georgia Secretary of State.")
    bio = (cand.get("bio") or "").strip()
    if bio:
        paras.append(bio)
    dates = _election_dates_txt(race)
    if dates:
        paras.append("Election dates for this race: " + "; ".join(dates) + ".")
    others = [c for c in _race_active_candidates(race)[1] if (c.get("id") or c["name"]) != (cand.get("id") or name)]
    if others:
        paras.append("Also on the ballot in this race: " + "; ".join(_cand_phrase(c) for c in others) + ".")
    blurb = _office_blurb(race)
    if blurb:
        paras.append(blurb)
    paras.append(_VOTE_HOWTO)
    return paras


def ga_legislator_about(name, role, m, is_senate, record=(), past_tag=None):
    """`past_tag` is a former member's biennium tag: past tense, and no contact details (D5)."""
    chamber = "State Senate" if is_senate else "House of Representatives"
    party = (m.get("party") or "").strip()
    d = m.get("district")
    paras = [f"{name} {'was' if past_tag else 'is'} a{'n' if party[:1].upper() in 'AEIOU' and party else ''} "
             f"{party + ' ' if party else ''}member of the Georgia {chamber}"
             f"{', representing District ' + str(d) if d else ''}."
             + (f" {name} served {service_years(m, past_tag)}." if past_tag and service_years(m, past_tag)
                else f" {name} has served in the General Assembly since {m['termStartYear']}."
                if m.get("termStartYear") and not past_tag else "")]
    comms = [c for c in (m.get("committees") or []) if c]
    if comms:
        label = (f"Committees in the {session_slug(past_tag).replace('-', '–')} General Assembly"
                 if past_tag else "Committee assignments")
        paras.append(f"{label}: {', '.join(comms)}. Committees review bills in their "
                     "subject area before those bills reach a vote of the full chamber.")
    paras.extend(record)
    if m.get("address") and not past_tag:
        paras.append(f"Capitol office: {m['address'].strip()}.")
    paras.append(("The Georgia State Senate has 56 members" if is_senate else
                  "The Georgia House of Representatives has 180 members")
                 + ", each elected from a single district to a two-year term. This profile also "
                 + ("shows voting record, sponsored bills and campaign finance once the "
                    "interactive profile loads." if past_tag else
                    "shows voting record, party-line loyalty, campaign finance, and contact "
                    "information once the interactive profile loads."))
    paras.append("Not sure who represents you? Use VoteGA's Find My Representatives tool to look up "
                 "your U.S. Congress members and your Georgia House and Senate districts by address.")
    return paras


_CARDS = []
_PORTRAIT_MAP = {}


def _portrait(url):
    """Repo-relative path of the cached portrait for a URL, or None. The cache holds
    government-hosted images only (CLAUDE.md), so a card never reproduces a campaign photo."""
    if not url:
        return None
    if not _PORTRAIT_MAP:
        try:
            with open(PORTRAIT_CACHE_PATH, encoding="utf-8") as fh:
                _PORTRAIT_MAP.update(json.load(fh).get("images") or {})
        except (OSError, ValueError):
            _PORTRAIT_MAP["_"] = None  # remember the miss; every card then has no photo
    local = _PORTRAIT_MAP.get(url)
    return local.lstrip("/") if local else None


def add_card(section, slug, name, **fields):
    """Queue a share-card row (see lib/share_card.card_html for the fields it reads)."""
    _CARDS.append({"section": section, "slug": slug, "name": name, **fields})


def _first_election_date(race):
    """The date a card should name: the general, else the runoff, else the primary."""
    ph = (race or {}).get("phases") or {}
    for key in ("general", "runoff", "primary"):
        d = _fmt_date((ph.get(key) or {}).get("electionDate")) if isinstance(ph.get(key), dict) else None
        if d:
            return ("General election" if key == "general" else key.capitalize()) + f": {d}"
    return None


_LEGISLATIVE_OFFICES = ("Georgia House of Representatives", "Georgia State Senate")


def _active_election_date(race, phase_key):
    """"General election: November 3, 2026" for the phase the ballot is currently in."""
    ph = (race.get("phases") or {}).get(phase_key)
    d = _fmt_date(ph.get("electionDate")) if isinstance(ph, dict) else None
    label = {"general": "General election", "runoff": "Runoff", "primary": "Primary"}.get(phase_key)
    return f"{label}: {d}" if d and label else None


_CROSSWALK = []


def _crosswalk_people():
    """id-crosswalk.json's people, loaded once; empty if the file is absent."""
    if not _CROSSWALK:
        try:
            _CROSSWALK.extend((load("id-crosswalk.json") or {}).get("people") or [])
        except (OSError, ValueError):
            pass
    return _CROSSWALK


def candidate_standing(races, cand_obj, cid, name):
    """live / off-ballot / lost / won for a candidate page (see lib/candidate_standing.py).

    `races` is every race the candidate appears in (a person can be in a special election and
    a full-term race at once; the page itself is about the one `_candidate_index` picked).
    Everything is derived from races.json: a race that is `status: certified` with a
    `winner.candidateId` decides won/lost; otherwise a candidate not on the race's active
    ballot (while that ballot exists) is off-ballot. No races at all means live.
    """
    states = []
    for race in races:
        _phase, active = _race_active_candidates(race)
        states.append(standing(race, active, cand_obj.get("id") or cid or name,
                               all_candidate_ids(race), all_member_ids(race)))
    return overall(states)


def _races_by_candidate(races):
    """candidate id -> every race (any phase) that lists them."""
    out = {}
    for race in races:
        for cid in all_candidate_ids(race):
            out.setdefault(cid, []).append(race)
    return out


def candidate_card_lines(race, cand_obj, cid, name):
    """(fact, fact2) for a candidate's share card, or None when they are not on the ballot.

    A card is drawn only for someone on the race's ACTIVE ballot (the general once it
    exists, else the runoff or primary). Anyone who lost out keeps the site default card
    rather than a card that implies they are still running; that is derived from the data,
    so it needs no per-cycle edit. The distinguishing line is per office: legislative
    candidates have occupation and county in the filing data, and nobody else does, so
    every other office gets the opponents line. Within a race every candidate gets the
    same kind of line.
    """
    if not race:
        return None
    phase_key, active = _race_active_candidates(race)
    on_ballot, fact = candidate_line(active, cand_obj.get("id") or cid or name,
                                     legislative=race.get("chamber") in _LEGISLATIVE_OFFICES)
    if not on_ballot:
        return None
    return fact, _active_election_date(race, phase_key)


def qs_id(url, key="id"):
    return (parse_qs(urlparse(url).query).get(key) or [None])[0]


def write_page(subdir, slug, front_matter, body):
    out_dir = os.path.join(ENTITIES_DIR, subdir)
    os.makedirs(out_dir, exist_ok=True)
    lines = ["---"]
    for k, v in front_matter.items():
        if isinstance(v, dict):
            lines.append(f"{k}:")
            for kk, vv in v.items():
                if isinstance(vv, dict) or (isinstance(vv, list) and any(not isinstance(x, str) for x in vv)):
                    # Nested structures (a list of {name, url} candidates, a {name, url}
                    # race link): JSON is valid YAML flow style, and keeps types and
                    # quoting exact. Only plain lists of strings use the quoted form below.
                    lines.append(f"  {kk}: {json.dumps(vv, ensure_ascii=False)}")
                elif isinstance(vv, list):
                    lines.append(f"  {kk}: [{', '.join(yaml_quote(x) for x in vv)}]")
                elif vv is not None:
                    lines.append(f"  {kk}: {yaml_quote(vv)}")
                else:
                    lines.append(f"  {kk}: ")
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    with open(os.path.join(out_dir, slug + ".html"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n" + body + "\n")


def json_ld(obj):
    return ('<script type="application/ld+json">'
            + json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            + "</script>")


def breadcrumb_ld(items):
    """items: list of (name, path_or_None). Final crumb (the page itself) omits the url."""
    elements = []
    for i, (name, path) in enumerate(items, start=1):
        el = {"@type": "ListItem", "position": i, "name": name}
        if path:
            el["item"] = SITE_URL + path
        elements.append(el)
    return json_ld({"@context": "https://schema.org", "@type": "BreadcrumbList",
                    "itemListElement": elements})


def breadcrumbs(fm, items):
    """Attach a visible trail to `fm` and return its JSON-LD.

    One items list feeds both the `breadcrumb:` front matter that
    _includes/breadcrumbs.html renders and the schema.org BreadcrumbList that
    structured-data.html emits, so the two cannot drift apart. Serialized as
    JSON because write_page passes a top-level string through verbatim and JSON
    is valid YAML flow style.
    """
    fm["breadcrumb"] = json.dumps(
        [{"name": n, "url": p} if p else {"name": n} for n, p in items],
        ensure_ascii=False)
    return breadcrumb_ld(items)


def _nth_weekday(year, month, weekday, n):
    """Date of the nth `weekday` (Mon=0…Sun=6) in month; e.g. 2nd Sunday of March."""
    first = date(year, month, 1)
    return date(year, month, 1 + (weekday - first.weekday()) % 7 + (n - 1) * 7)


def _eastern_offset(d):
    """UTC offset for America/New_York on date d, per US DST rules (2007+): EDT
    (-04:00) from the 2nd Sunday of March to the 1st Sunday of November, else EST
    (-05:00). Computed locally so the build needs no tzdata dependency."""
    dst_start = _nth_weekday(d.year, 3, 6, 2)   # 2nd Sunday of March
    dst_end = _nth_weekday(d.year, 11, 6, 1)    # 1st Sunday of November
    return "-04:00" if dst_start <= d < dst_end else "-05:00"


def _parse_clock(when):
    """Pull a HH:MM:SS 24-hour time from a free-text schedule string like
    "1st Tuesday of every month, 5:30 p.m." Returns None when no time is present."""
    if not when:
        return None
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?", when, re.I)
    if not m:
        return None
    hour = int(m.group(1)) % 12
    if m.group(3).lower() == "p":
        hour += 12
    return f"{hour:02d}:{int(m.group(2) or 0):02d}:00"


def build_meeting_events(place, slug, name, permalink, org_id, limit=10):
    """Server-rendered schema.org Event JSON-LD for a place's *upcoming* meetings.

    Joins concrete dates from the meetings sidecar
    (assets/data/local-<slug>-meetings.json, otherwise loaded client-side) with the
    time + location from the curated per-body schedule in _data/places.yml, matched
    on the meeting body. Emits only future-dated meetings (Google favors upcoming
    events and a long tail of past ones adds no value) whose body has a curated
    location: Google rejects an Event without `location`, and we never guess one.
    Returns (jsonld_str, fingerprint_list); both empty when nothing qualifies.
    """
    path = os.path.join(SRC_DIR, f"local-{slug}-meetings.json")
    if not os.path.exists(path):
        return "", []
    try:
        with open(path, encoding="utf-8") as fh:
            meetings = (json.load(fh) or {}).get("meetings", []) or []
    except (ValueError, OSError):
        return "", []

    # Per-body schedule lookup (exact, then case-insensitive) → {when, location}.
    sched = ((place.get("domains") or {}).get("meetings") or {}).get("schedule") or []
    by_body = {s.get("body"): s for s in sched if isinstance(s, dict) and s.get("body")}
    by_body_lc = {b.lower(): s for b, s in by_body.items()}

    today = date.today().isoformat()
    upcoming = sorted(
        (m for m in meetings if isinstance(m, dict) and (m.get("date") or "") >= today),
        key=lambda m: m["date"],
    )

    events, fp = [], []
    for m in upcoming:
        if len(events) >= limit:
            break
        d = _date_only(m["date"])
        body = m.get("body") or ""
        title = m.get("title") or "Meeting"
        s = by_body.get(body) or by_body_lc.get(body.lower()) or {}
        loc = (s.get("location") or "").strip()
        if not loc:
            continue
        clock = _parse_clock(s.get("when"))
        try:
            start = f"{d}T{clock}{_eastern_offset(date.fromisoformat(d))}" if clock else d
        except ValueError:
            start = d

        # Build a non-redundant name: some titles already restate the body/place
        # (e.g. "Banks County Board of Commissioners Meeting"), others are generic
        # ("Regular Meeting"). Join only when neither string contains the other.
        base = f"{name} {body}".strip()
        t = title.strip()
        if t and t.lower() not in base.lower() and base.lower() not in t.lower():
            label = f"{base} — {t}"
        else:
            label = t if len(t) >= len(base) else base

        cancelled = "cancel" in title.lower()
        ev = {
            "@context": "https://schema.org",
            "@type": "Event",
            "name": label,
            "startDate": start,
            "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
            "eventStatus": ("https://schema.org/EventCancelled" if cancelled
                            else "https://schema.org/EventScheduled"),
            "organizer": {"@id": org_id},
            "url": SITE_URL + permalink,
            "location": {"@type": "Place", "name": loc, "address": loc},
        }
        agenda = m.get("agendaUrl")
        if agenda:
            ev["subjectOf"] = {"@type": "CreativeWork", "name": "Agenda", "url": agenda}
        events.append(ev)
        fp.append(f"{start}|{ev['name']}")

    if not events:
        return "", []
    return "\n".join(json_ld(e) for e in events), fp


# ─────────────────────────── GA Legislators ───────────────────────────

def _ga_general_election_date(year):
    """Date of the November general election in `year`: the first Tuesday
    after the first Monday of November (GA follows the federal rule)."""
    d = date(year, 11, 1)
    while d.weekday() != 0:            # advance to the first Monday (Mon == 0)
        d = date(year, 11, d.day + 1)
    return date(year, 11, d.day + 1)   # the Tuesday immediately after


def ga_next_general_election(today=None):
    """Year of the next Georgia General Assembly general election.

    Both chambers of the GA General Assembly serve two-year terms, so every
    House and Senate seat is on the ballot at the November general election of
    each even-numbered year. The *year* is derived from the current date rather
    than hardcoded, so this never needs a per-cycle edit (cycle-agnostic rule).
    """
    today = today or date.today()
    y = today.year
    if y % 2 == 1:                     # odd year → next even year
        return y + 1
    # Even year: this cycle if the general hasn't happened yet, else the next.
    return y if today <= _ga_general_election_date(y) else y + 2


# Statuses for which a member still holds the seat and is on the next ballot.
_GA_ACTIVE_STATUSES = (None, "", "Suspended", "Vacant")


# ─────────────────────────── Directory / browse index pages ───────────────────────────
# WHY: every entity page was reachable only via sitemap.xml — the finder/hub pages
# build their lists client-side, so Googlebot saw no internal <a href> to any of the
# ~1,400 profiles. GSC reported them all as "Discovered – currently not indexed"
# (Referring page: None detected, Last crawl: N/A). These server-rendered directory
# pages give every profile a real inbound link, and are themselves linked site-wide
# from the footer sitemap, turning sitemap-only orphans into a crawlable graph.
#
# Each builder appends one record here as it already computes name/permalink/group,
# so the directory never drifts from the pages it lists. build_directory_pages()
# consumes it after all builders run.
_DIRECTORY = []
# Former GA legislators, one row per built former page, collected by build_ga_legislators
# and written to _data/former_legislators.json for the server-rendered list on
# /ga-state-reps (the human path to these pages; the directory is the crawl path).
_FORMER = []
FORMER_LEGISLATORS_PATH = os.path.join(ROOT, "_data", "former_legislators.json")
# The incoming General Assembly (assets/data/ga-members-elect.json), read once; written as
# _data/members_elect.json for the Members-elect list on /ga-state-reps, and used for the
# "takes office" line on new members' candidate pages. Both stop on the convening date.
_MEMBERS_ELECT = members_elect.load()
MEMBERS_ELECT_PATH = os.path.join(ROOT, "_data", "members_elect.json")
# The federal counterpart (D12), for the server-rendered list on /federal-reps.
_FORMER_FEDERAL = []
FORMER_FEDERAL_PATH = os.path.join(ROOT, "_data", "former_congress.json")


def _dir_add(section, group, group_order, sort_key, name, url, group_url=None):
    _DIRECTORY.append({"section": section, "group": group, "group_order": group_order,
                       "sort": sort_key, "name": name, "url": url, "group_url": group_url})


def _race_category(chamber):
    """(section-heading label, order) bucket for a race/candidate's office."""
    cl = (chamber or "").strip().lower()
    if cl in ("u.s. senate", "u.s. house"):
        return ("U.S. Congress", 1)
    if cl == "georgia state senate":
        return ("Georgia State Senate", 2)
    if cl == "georgia house of representatives":
        return ("Georgia House of Representatives", 3)
    if "court" in cl:  # Supreme Court of Georgia, Court of Appeals, Superior Court
        return ("Judicial", 4)
    if cl == "district attorney":
        return ("District Attorney", 5)
    if any(x in cl for x in ("governor", "lieutenant", "attorney general", "commissioner",
                             "secretary of state", "superintendent")):
        return ("Statewide Executive", 0)
    return ("Other Races", 6)


# The races a voter looks for first, as plain server-rendered links on /elections/.
# Race pages were reachable only from the 363-link /directory/races/ (Search Console:
# the Governor race showed "Referring page: None detected, Last crawl: N/A"), and the
# hub's own race lists are built by JS, so there was no <a> for a crawler to follow.
# Derived from the directory records, never a hand-kept slug list, so it follows the cycle.
FEATURED_RACE_GROUPS = ("Statewide Executive", "U.S. Congress")
FEATURED_RACES_PATH = os.path.join(ROOT, "_data", "featured_races.json")


def _natural_key(text):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text or "")]


def former_legislators(rows):
    """{"groups": [{"biennium": "2025–2026", "members": [{name, chamber, district, party,
    left, url}]}], "pastBiennium": bool}: newest biennium first, Senate before House, then
    district. `pastBiennium` is True once anyone listed is off the live roster (`frozen`
    rows), i.e. after a rollover; find-my-reps.html's Former Legislators card reads it."""
    by_tag = {}
    for r in rows:
        by_tag.setdefault(r["tag"], []).append({k: v for k, v in r.items() if k not in ("tag", "frozen")})
    groups = []
    for tag in sorted(by_tag, reverse=True):
        members = sorted(by_tag[tag], key=lambda r: (
            r["chamber"] != "Senate", r["district"] if isinstance(r["district"], int) else 9999,
            r["name"]))
        groups.append({"biennium": session_slug(tag).replace("-", "–"), "members": members})
    return {"groups": groups, "pastBiennium": any(r.get("frozen") for r in rows)}


def former_federal(rows):
    """{"groups": [{"congress": "119th", "members": [{name, chamber, district, party, left, url}]}]}:
    newest Congress first, Senate before House, then district."""
    by = {}
    for r in rows:
        by.setdefault(r["congress"], []).append({k: v for k, v in r.items() if k != "congress"})
    groups = []
    for c in sorted(by, key=lambda s: int("".join(ch for ch in s if ch.isdigit())), reverse=True):
        ms = sorted(by[c], key=lambda r: (r["chamber"] != "Senate",
                                          r["district"] if isinstance(r["district"], int) else 9999, r["name"]))
        groups.append({"congress": c, "members": ms})
    return {"groups": groups}


def featured_races(directory):
    """{"groups": [{"name", "races": [{"name", "url"}]}]} from _dir_add() records.
    Natural sort keeps "District 2" before "District 10"."""
    by_group = {}
    for rec in directory:
        if rec["section"] == "races" and rec["group"] in FEATURED_RACE_GROUPS:
            by_group.setdefault((rec["group_order"], rec["group"]), []).append(rec)
    groups = []
    for (_order, name) in sorted(by_group):
        # U.S. Senate leads its group, then natural order by name.
        rows = sorted(by_group[(_order, name)],
                      key=lambda r: (not r["sort"].startswith("U.S. Senate"), _natural_key(r["sort"])))
        names = [r["name"] for r in rows]
        races = []
        for r in rows:
            label = r["name"]
            # A special election shares its regular race's name (U.S. House District 13);
            # without a label the two links are indistinguishable.
            if names.count(label) > 1 and "-special-" in r["url"]:
                label += " (special election)"
            races.append({"name": label, "url": r["url"]})
        groups.append({"name": name, "races": races})
    return {"groups": groups}


def _ga_slug_of(path):
    return path.strip("/").split("/")[-1]


def build_ga_legislators(records, urls, prior, new_state):
    data = load("ga-members.json")
    live_members = data.get("members", [])
    members = {m["id"]: m for m in live_members}
    live_tag = (data.get("metadata") or {}).get("session")
    data_date = _date_only((data.get("metadata") or {}).get("generatedAt"))
    frozen = load_frozen(os.path.join(SRC_DIR, "ga-bienniums"))
    ledger = load_ledger(os.path.join(SRC_DIR, "ga-legislator-ledger.json"))
    # Former members: live records with a departed status, plus anyone who is only in a
    # frozen biennium. {roster id: (record, tag)}; tag is "current" for a live record.
    former_by_id = {}
    for rec_m, tag in former_records(live_members, frozen):
        former_by_id[rec_m["id"]] = (rec_m, tag)
        members.setdefault(rec_m["id"], rec_m)
    # Record sentences come from the generated files, never recomputed here.
    unity = {u["id"]: u for u in load("ga-party-unity.json").get("members", [])}
    spon = load("ga-sponsorship-index.json").get("members", {})

    # Pass 1: every page's permalink, so a former member's banner can link to the
    # current holder of the seat whatever order the records come in.
    seen = set()
    plan = []  # (rec, mid, m, permalink)
    # The ledger, not the search corpus, is the page set: search-entities.json is regenerated
    # on its own schedule and can lag a ledger entry, so a ledger person the corpus lacks is
    # built from the roster (or newest frozen) record rather than left without a page.
    ga_records = [r for r in records if r.get("category") == "GA Legislator"]
    corpus_mids = {qs_id(r["url"]) for r in ga_records}
    mid_by_gid = {str(m["legisGaGovId"]): mid for mid, m in members.items()
                  if m.get("legisGaGovId") is not None}
    for lgid in sorted(ledger["people"]):
        lmid = mid_by_gid.get(lgid)
        if lmid and lmid not in corpus_mids:
            ga_records.append({"category": "GA Legislator", "title": members[lmid].get("name") or "",
                               "desc": None, "url": f"ga-member.html?id={lmid}"})
            corpus_mids.add(lmid)
    for rec in ga_records:
        mid = qs_id(rec["url"])
        if not mid:
            continue
        m = members.get(mid, {})
        gid = m.get("legisGaGovId")
        name = m.get("name") or rec.get("title") or ""
        chamber = m.get("chamber") or ""
        chamber_short = "senate" if "senate" in chamber.lower() else "house"
        ledger_path = current_path(ledger, gid) if gid is not None else None
        if ledger_path:
            slug = _ga_slug_of(ledger_path)
        else:
            slug = slugify(name, chamber_short, m.get("district"))
            if slug in seen:  # extremely unlikely; disambiguate with a short id fragment
                slug = slugify(slug, mid.split("/")[-1][:8])
            print(f"  WARNING: {name} (legisGaGovId {gid}) is not in the page ledger yet; "
                  f"using computed slug {slug}", file=sys.stderr)
        seen.add(slug)
        plan.append((rec, mid, m, f"/ga-legislators/{slug}/"))

    # The sitting holder of each seat, for the banner on a former member's page.
    holders = {}
    for rec, mid, m, permalink in plan:
        if mid in former_by_id or m.get("status") == "Vacant" or not m.get("name"):
            continue
        key = ("senate" in (m.get("chamber") or "").lower(), m.get("district"))
        holders.setdefault(key, (m["name"], permalink))

    count = 0
    built_gids = set()
    for rec, mid, m, permalink in plan:
        name = m.get("name") or rec.get("title") or ""
        chamber = m.get("chamber") or ""
        district = m.get("district")
        party = m.get("party") or ""
        is_senate = "senate" in chamber.lower()
        role = "State Senator" if is_senate else "State Representative"
        role_short = "Senator" if is_senate else "Representative"
        gid = m.get("legisGaGovId")
        if gid is not None:
            built_gids.add(str(gid))

        former_tag = former_by_id[mid][1] if mid in former_by_id else None
        is_former = former_tag is not None
        real_tag = live_tag if former_tag == "current" else former_tag
        in_live = (not is_former) or former_tag == "current"
        if gid is None:
            bienniums = ["current"] if in_live else []
        else:
            bienniums = bienniums_for(gid, live_tag if in_live else None, frozen)
        former = ({"biennium": former_tag, "status": m.get("status"),
                   "statusDate": m.get("statusDate")} if is_former else None)

        urls.setdefault("ga-legislator", {})[mid] = permalink
        if is_former:
            urls.setdefault("retired", {}).setdefault("ga-legislator", {})[mid] = True
            _dir_add("legislators", f"Former Georgia Legislators ({session_slug(real_tag)})", 2,
                     (district if isinstance(district, int) else 9999, name),
                     (f"District {district} — {name}" if district else name), permalink)
            _FORMER.append({"tag": real_tag, "frozen": former_tag != "current", "name": name,
                            "chamber": "Senate" if is_senate else "House",
                            "district": district, "party": party or None,
                            "left": departure_note(m), "url": permalink})
        else:
            _dir_add("legislators",
                     "Georgia State Senate" if is_senate else "Georgia House of Representatives",
                     0 if is_senate else 1, (district if isinstance(district, int) else 9999, name),
                     (f"District {district} — {name}" if district else name), permalink)

        dist_txt = f", District {district}" if district else ""
        # <title> uses the compact "GA House/Senate District N" form to stay under
        # 70 chars; the full "Georgia State Representative, District N" lives in the
        # description below and the page H1.
        former_pre = "Former " if is_former else ""
        share_title = (f"{name} — {former_pre}GA {'Senate' if is_senate else 'House'} District {district}"
                       if district else f"{name} — {former_pre}Georgia {role}")
        if is_former:
            desc = (f"Former Georgia {role}{dist_txt}. Voting record, sponsored bills, "
                    f"committee assignments and campaign finance for {name} in the "
                    f"{session_slug(real_tag).replace('-', '–')} General Assembly.")
        else:
            desc = (f"{rec.get('desc') or (role + dist_txt)}. Voting record, party-line "
                    f"loyalty, committee assignments, campaign finance, and contact "
                    f"information for {name}.")

        # High-value, stable facts baked into the page for crawlers / no-JS
        # readers (the JS profile still overwrites #memberDetails for humans).
        committees = [c for c in (m.get("committees") or []) if c]
        phone = None if is_former else (m.get("phone") or None)
        website = None if is_former else (m.get("officialWebsiteUrl") or None)
        status = m.get("status")
        next_election = (ga_next_general_election()
                         if status in _GA_ACTIVE_STATUSES and not is_former else None)

        org = "Georgia State Senate" if is_senate else "Georgia House of Representatives"
        person = {
            "@context": "https://schema.org", "@type": "Person", "name": name,
            "jobTitle": job_title(m, True) if is_former else role, "url": SITE_URL + permalink,
            "memberOf": {"@type": "GovernmentOrganization", "name": org,
                         "url": SITE_URL + "/ga-state-reps"},
            "affiliation": party or None,
        }
        if is_former:
            del person["memberOf"]  # schema.org memberOf states a current membership
        if phone:
            person["telephone"] = phone
        ld = json_ld(person)

        banner = ""
        if is_former:
            sentence = departure_sentence(m, real_tag)
            source = departure_source_html(m)
            if source:
                sentence += f" {source}"
            holder = holders.get((is_senate, district))
            if holder:
                sentence += (f' The seat is now held by <a href="{html.escape(holder[1], quote=True)}">'
                             f'{html.escape(holder[0])}</a>.')
            elif former_tag == "current":
                sentence += " This seat may be subject to a special election."
            banner = ('<p class="former-member-banner"><i class="fa-solid fa-clock-rotate-left" '
                      f'aria-hidden="true"></i> {sentence}</p>\n')

        past = session_slug(real_tag).replace("-", "–") if is_former else None
        entity = {"type": "ga-legislator", "id": mid, "name": name,
                  "title": f"{former_pre}{role_short}", "chamber": chamber, "district": district,
                  "party": party, "committees": committees, "phone": phone,
                  "website": website, "nextElection": next_election,
                  "about": ga_legislator_about(
                      name, role, m, is_senate,
                      legislator_record(m, unity.get(mid), spon.get(str(m.get("legisGaGovId"))), past),
                      real_tag if is_former else None)}
        if former:
            entity["former"] = former
        if len(bienniums) > 1:
            entity["bienniums"] = bienniums
        fingerprint = {"e": entity, "t": share_title, "d": desc}
        if is_former:
            fingerprint["b"] = banner
        lastmod = resolve_lastmod(permalink, fingerprint, data_date, prior, new_state)
        fm = {
            "layout": "default",
            "title": yaml_quote(name),
            "share-title": yaml_quote(share_title),
            "share-description": yaml_quote(desc),
            "permalink": permalink,
            "last_modified_at": lastmod,
            "entity": entity,
        }
        bc = breadcrumbs(fm, [("Home", "/"), ("Georgia Legislators", "/ga-state-reps"), (name, None)])
        ve = {"id": mid, "bienniums": bienniums, "former": former}
        body = (f'<script>window.VOTEGA_ENTITY = {json.dumps(ve)};</script>\n'
                f"{ld}\n{bc}\n{banner}"
                f"{{% include entity/ga-legislator.html %}}")
        write_page("ga-legislators", _ga_slug_of(permalink), fm, body)
        add_card("ga-legislators", _ga_slug_of(permalink), name, kind="person",
                 role=(f"Georgia {'Senate' if is_senate else 'House'} · District {district}" if district
                       else f"Georgia {role}"),
                 party=party or None,
                 badges=["Former Officeholder" if is_former else "Current Officeholder"],
                 fact="Voting record, committees & campaign finance",
                 photo=_portrait(m.get("imageUrl")), stamp=data_date, source="legis.ga.gov")
        count += 1

    # Every URL the ledger has ever recorded must resolve: the current one to a page, the
    # older ones to a redirect. A person with no page is exactly the 404 this prevents.
    missing = []
    for gid, person in sorted(ledger["people"].items()):
        if gid not in built_gids:
            missing.append(gid)
            continue
        entries = person.get("urls") or []
        for entry in entries[1:]:
            target = SITE_URL + entries[0]["path"]
            if entry.get("biennium") != entries[0].get("biennium"):
                target += "?biennium=" + session_slug(entry["biennium"])
            write_page("ga-legislators", _ga_slug_of(entry["path"]),
                       {"permalink": entry["path"], "redirect_to": target, "sitemap": "false"}, "")
            count += 1
    if missing:
        # Raised only after every other page and stub is written, and as a normal
        # exception so main() reports this category degraded instead of dying.
        raise RuntimeError("ledger person(s) with no page (in neither the roster nor a "
                           "frozen biennium): " + ", ".join(missing))
    return count


# ─────────────────────────── U.S. Congress (GA delegation) ───────────────────────────

def build_federal_legislators(records, urls, prior, new_state):
    data = load("current-members.json")
    members = {m.get("bioguideId"): m for m in (data.get("members") or [])}
    data_date = _date_only((data.get("metadata") or {}).get("generatedAt"))
    seen = set()
    count = 0
    # Members of a frozen Congress who are no longer sitting (rollover decision D12): they keep
    # their page, built from the frozen record below. A roster that still lists one with
    # currentMember false must not also get a "sitting" page built from the live record.
    frozen = fedp.load_frozen(os.path.join(SRC_DIR, "federal-congresses"))
    former = fedp.former_records(data.get("members") or [], frozen)
    former_ids = {r["bioguideId"] for r, _slug in former}
    for rec in records:
        if rec.get("category") != "U.S. Congress":
            continue
        bid = qs_id(rec["url"], "bioguideId")
        if not bid or bid in former_ids:
            continue
        m = members.get(bid, {})
        name = " ".join(x for x in (m.get("firstName"), m.get("lastName")) if x)
        if not name:  # manifest name is "Last, First"
            t = rec.get("title") or ""
            name = " ".join(reversed([p.strip() for p in t.split(",")])) if "," in t else t
        desc_txt = rec.get("desc") or ""
        is_senate = "senate" in desc_txt.lower()
        district = m.get("district")
        party = m.get("party") or (desc_txt.split(",")[-1].strip() if "," in desc_txt else "")
        role = "U.S. Senator" if is_senate else "U.S. Representative"
        chamber = "U.S. Senate" if is_senate else "U.S. House of Representatives"

        anchor = "senate" if is_senate else f"ga-{district}"
        slug = slugify(name, anchor)
        if slug in seen:
            slug = slugify(slug, bid)
        seen.add(slug)
        permalink = f"/us-congress/{slug}/"
        urls.setdefault("us-congress", {})[bid] = permalink
        _dir_add("congress", "U.S. Senate" if is_senate else "U.S. House",
                 0 if is_senate else 1, (district if isinstance(district, int) else 0, name),
                 (f"{name} — District {district}" if district and not is_senate else name),
                 permalink)

        dist_txt = f", Georgia District {district}" if district and not is_senate else " for Georgia"
        share_title = f"{name} — {role}{dist_txt}"
        desc = (f"{desc_txt or role}. Voting record, sponsored legislation, committee "
                f"assignments, campaign finance, and contact information for {name}, "
                f"member of the {chamber} from Georgia.")
        ld = json_ld({
            "@context": "https://schema.org", "@type": "Person", "name": name,
            "jobTitle": role, "url": SITE_URL + permalink,
            "memberOf": {"@type": "GovernmentOrganization", "name": chamber},
            "affiliation": party or None,
        })
        entity = {"type": "us-congress", "id": bid, "name": name,
                  "title": role, "chamber": chamber, "district": district, "party": party}
        lastmod = resolve_lastmod(permalink, {"e": entity, "t": share_title, "d": desc},
                                  data_date, prior, new_state)
        fm = {
            "layout": "default",
            "title": yaml_quote(name),
            "share-title": yaml_quote(share_title),
            "share-description": yaml_quote(desc),
            "permalink": permalink,
            "last_modified_at": lastmod,
            "entity": entity,
        }
        bc = breadcrumbs(fm, [("Home", "/"), ("U.S. Congress", "/federal-reps"), (name, None)])
        body = (f'<script>window.VOTEGA_ENTITY = {{"id": {json.dumps(bid)}}};</script>\n'
                f"{ld}\n{bc}\n"
                f"{{% include entity/federal-legislator.html %}}")
        write_page("us-congress", slug, fm, body)
        add_card("us-congress", slug, name, kind="person",
                 role=(f"U.S. House · Georgia District {district}" if district and not is_senate
                       else f"{role} · Georgia"),
                 party=party or None, badges=["Current Officeholder"],
                 fact="Votes, sponsored bills & campaign finance",
                 photo=_portrait((m.get("depiction") or {}).get("imageUrl")),
                 stamp=data_date, source="congress.gov")
        count += 1
    count += _build_former_federal(former, frozen, data, urls, seen, prior, new_state)
    return count


def _former_federal_banner(m, slug, label, holder, left=None):
    """The "Former member" banner: fact and date only (D6), then the approved label, whose
    certified-results links are how each departure is sourced, then the seat's holder.
    `left` is set for a mid-term departure (when they left office, as far as is known)."""
    sentence = html.escape(fedp.departure_sentence(m, slug, left=left))
    if label:
        sentence += " " + html.escape(label["label"].rstrip(".")) + "."
        links = [f'<a href="{html.escape(r["url"], quote=True)}">{html.escape(r["title"])}</a>'
                 for r in (label.get("results") or []) if r.get("url") and r.get("title")]
        if links:
            sentence += " Certified results: " + "; ".join(links) + "."
    if holder:
        sentence += (f' The seat is now held by <a href="{html.escape(holder[1], quote=True)}">'
                     f'{html.escape(holder[0])}</a>.')
    return ('<p class="former-member-banner"><i class="fa-solid fa-clock-rotate-left" '
            f'aria-hidden="true"></i> {sentence}</p>\n')


def _build_former_federal(former, frozen, data, urls, seen, prior, new_state):
    """One page per frozen-Congress member who is no longer sitting (decision D12, option B),
    at the URL the freeze promised; plus a redirect from any promised URL a sitting member's
    page no longer occupies. Built from the frozen on-site copy (assets/data/federal-congresses/),
    never from the live roster, which no longer lists them. A promised URL with no page raises
    AFTER every other page is written, so main() reports the category degraded rather than dying."""
    labels = fedp.load_labels(os.path.join(SRC_DIR, "federal-departure-labels.json"))
    promised = fedp.frozen_urls(frozen)
    us_urls = urls.setdefault("us-congress", {})
    holders = {}
    for m in data.get("members") or []:
        bid = m.get("bioguideId")
        if (bid in us_urls and m.get("state") == "Georgia" and m.get("currentMember") is not False
                and not fedp.is_senate(m) and isinstance(m.get("district"), int)):
            holders[m["district"]] = (fedp.member_name(m), us_urls[bid])
    count, built = 0, set()
    for m, slug in former:
        bid = m["bioguideId"]
        permalink = promised.get(bid) or fedp.federal_permalink(m)
        pslug = permalink.strip("/").split("/")[-1]
        if pslug in seen:
            raise RuntimeError(f"former member {bid} would take the page URL {permalink}, "
                               f"which a sitting member already has")
        seen.add(pslug)
        built.add(bid)
        urls.setdefault("us-congress-former", {})[bid] = permalink
        name = fedp.member_name(m)
        district = m.get("district")
        party = m.get("partyName") or ""
        sen = fedp.is_senate(m)
        role = "U.S. Senator" if sen else "U.S. Representative"
        chamber = "U.S. Senate" if sen else "U.S. House of Representatives"
        years = "–".join(str(y) for y in fedp.congress_slug_years(slug))
        label = labels.get(bid)
        # A mid-term departure reads its own snapshot (federal-congresses/<slug>/departed/<id>/)
        # and says when it left office; everyone else left at the end of the term.
        snapshot = (frozen[slug].get("departed") or {}).get(bid)
        data_root = (frozen[slug].get("roots") or {}).get(bid)
        left = fedp.left_office_text(slug, snapshot, label)
        _dir_add("congress", f"Former Members from Georgia ({slug} Congress)", 2,
                 (district if isinstance(district, int) else 0, name),
                 (f"{name} — District {district}" if district and not sen else name), permalink)
        dist_txt = f", Georgia District {district}" if district and not sen else " for Georgia"
        share_title = f"{name} — Former {role}{dist_txt}"
        desc = (f"Former {role}{dist_txt}. Voting record, sponsored legislation and committee "
                f"assignments for {name} in the {slug} Congress ({years}).")
        ld = json_ld({
            "@context": "https://schema.org", "@type": "Person", "name": name,
            "jobTitle": fedp.job_title(m), "url": SITE_URL + permalink,
            "affiliation": party or None,
        })
        banner = _former_federal_banner(m, slug, label, holders.get(district) if not sen else None,
                                        left if snapshot else None)
        entity = {"type": "us-congress", "id": bid, "name": name, "title": fedp.job_title(m),
                  "chamber": chamber, "district": district, "party": party,
                  "former": {"congress": slug, "leftOffice": left,
                             "label": label["label"] if label else None}}
        manifest = snapshot or frozen[slug]["manifest"]
        data_date = _date_only(manifest.get("frozenAt"))
        lastmod = resolve_lastmod(permalink, {"e": entity, "t": share_title, "d": desc, "b": banner},
                                  data_date, prior, new_state)
        fm = {"layout": "default", "title": yaml_quote(name),
              "share-title": yaml_quote(share_title), "share-description": yaml_quote(desc),
              "permalink": permalink, "last_modified_at": lastmod, "entity": entity}
        bc = breadcrumbs(fm, [("Home", "/"), ("U.S. Congress", "/federal-reps"), (name, None)])
        ve = {"id": bid, "frozen": slug, "former": {"leftOffice": left}}
        if data_root:  # the page's files live in the snapshot, not the whole-Congress freeze
            ve["frozenRoot"] = data_root
        body = (f'<script>window.VOTEGA_ENTITY = {json.dumps(ve)};</script>\n'
                f"{ld}\n{bc}\n{banner}"
                f"{{% include entity/federal-legislator.html %}}")
        write_page("us-congress", pslug, fm, body)
        add_card("us-congress", pslug, name, kind="person",
                 role=(f"U.S. House · Georgia District {district}" if district and not sen
                       else f"{role} · Georgia"),
                 party=party or None, badges=["Former Officeholder"],
                 fact="Votes, sponsored bills & committees",
                 photo=_portrait((m.get("depiction") or {}).get("imageUrl")),
                 stamp=data_date, source="congress.gov")
        _FORMER_FEDERAL.append({"congress": slug, "name": name, "chamber": "Senate" if sen else "House",
                                "district": district, "party": party or None,
                                "left": label["label"] if label else None, "url": permalink})
        count += 1
    # Every URL a freeze promised must resolve: a sitting member's moved page redirects.
    missing = []
    for bid, path in sorted(promised.items()):
        if bid in built:
            continue
        live = us_urls.get(bid)
        if not live:
            missing.append(bid)
        elif live != path:
            write_page("us-congress", path.strip("/").split("/")[-1],
                       {"permalink": path, "redirect_to": SITE_URL + live, "sitemap": "false"}, "")
            count += 1
    if missing:
        raise RuntimeError("frozen federal member(s) with no page (neither sitting nor built as "
                           "former): " + ", ".join(missing))
    return count


# ─────────────────────────── Races ───────────────────────────

def build_races(records, urls, prior, new_state):
    data = load("races.json")
    races = {r["id"]: r for r in data.get("races", [])}
    data_date = _date_only(data.get("updatedAt"))
    seen = set()
    count = 0
    for rec in records:
        if rec.get("category") != "Race":
            continue
        rid = qs_id(rec["url"])
        if not rid:
            continue
        r = races.get(rid, {})
        name = rec.get("title") or rid
        chamber = r.get("chamber") or ""
        cycle = r.get("cycle")
        level = (r.get("level") or "").replace("-", " ")

        slug = slugify(rid)  # race ids are already clean & stable (e.g. senate-2026, ga-01-2026)
        if slug in seen:
            slug = slugify(slug, str(count))
        seen.add(slug)
        permalink = f"/races/{slug}/"
        urls.setdefault("race", {})[rid] = permalink
        _rcat, _rorder = _race_category(chamber)
        _dir_add("races", _rcat, _rorder, name, name, permalink)

        _office = abbrev_office(name)
        share_title = fit_title([f"{_office} — Candidates & Results",
                                 f"{_office} — Candidates", _office])
        desc = (f"Candidates, the incumbent, district information, and results for the "
                f"{name} race in Georgia.")
        # Candidates in this race, across phases, deduped by id/name — for an
        # ItemList of Person so search engines read the page as "who is running
        # for <office>". We link each Person to their own website (sameAs) when
        # present, not to a /candidates/ page: that URL map is built by the later
        # Candidate pass, and not every named candidate gets a page.
        cands, seen_c = [], set()
        for phase in (r.get("phases") or {}).values():
            if not isinstance(phase, dict):
                continue
            groups = list((phase.get("ballots") or {}).values()) + [phase.get("candidates") or []]
            for group in groups:
                for c in (group or []):
                    cn = (c.get("name") or "").strip()
                    key = c.get("id") or cn
                    if not cn or key in seen_c:
                        continue
                    seen_c.add(key)
                    cands.append(c)

        il = ""
        if cands:
            items = []
            for i, c in enumerate(cands, start=1):
                person = {"@type": "Person", "name": c["name"].strip()}
                party = (c.get("party") or "").strip()
                if party:
                    person["affiliation"] = party
                site = (c.get("website") or "").strip()
                if site.startswith("http"):
                    person["sameAs"] = site
                items.append({"@type": "ListItem", "position": i, "item": person})
            il = json_ld({
                "@context": "https://schema.org", "@type": "ItemList",
                "name": f"Candidates for {name}",
                "numberOfItems": len(items),
                "itemListElement": items,
            })

        entity = {"type": "race", "id": rid, "name": name, "chamber": chamber,
                  "cycle": cycle, "summary": (level.title() + " race") if level else None,
                  "about": race_about(name, r),
                  # Linked ballot for crawlers / no-JS readers: the people in this race,
                  # each pointing at their own profile page.
                  "candidates": candidate_links(_race_active_candidates(r)[1], urls)}
        lastmod = resolve_lastmod(
            permalink,
            {"e": entity, "t": share_title, "d": desc, "c": [c["name"] for c in cands]},
            data_date, prior, new_state)
        fm = {
            "layout": "default",
            "title": yaml_quote(name),
            "share-title": yaml_quote(share_title),
            "share-description": yaml_quote(desc),
            "permalink": permalink,
            "last_modified_at": lastmod,
            "entity": entity,
        }
        bc = breadcrumbs(fm, [("Home", "/"), ("2026 Elections", "/elections/"), (name, None)])
        body = (f'<script>window.VOTEGA_ENTITY = {{"id": {json.dumps(rid)}}};</script>\n'
                f"{bc}\n"
                + (f"{il}\n" if il else "")
                + "{% include entity/race.html %}")
        write_page("races", slug, fm, body)
        add_card("races", slug, re.sub(r"\s+20\d\d$", "", abbrev_office(name)), kind="race",
                 role="Georgia election",
                 fact=_first_election_date(r) or "Candidates, incumbent & results",
                 stamp=data_date, source="Georgia Secretary of State")
        count += 1
    return count


# ─────────────────────────── Candidates ───────────────────────────

def build_candidates(records, urls, prior, new_state):
    """One page per candidate at /candidates/<slug>/.

    Runs AFTER build_federal_legislators so urls['us-congress'] is populated: the
    11 federal incumbents running for re-election appear in the manifest with a
    ?raceId=&memberId= url (no candidate id) and already have a /us-congress/ page,
    so we point the legacy shell at that page rather than build a duplicate profile.

    Slug is name + seat, never the candidate id: make_candidate_id() ends ids with a
    positional row index (…-d-1), so a re-ordered source export would silently move
    a URL. The seat comes from the race id with its cycle stripped, which is stable.
    """
    data = load("races.json")
    data_date = _date_only(data.get("updatedAt"))
    races = data.get("races", [])

    cand_index = _candidate_index(races)
    cand_races = _races_by_candidate(races)

    us_urls = urls.get("us-congress", {})
    seen = set()
    count = 0
    for rec in records:
        if rec.get("category") != "Candidate":
            continue
        name = rec.get("title") or ""
        desc = rec.get("desc") or ""
        cid = qs_id(rec["url"])

        # Federal incumbent (?raceId=&memberId=…): redirect the shell to their
        # /us-congress/ page; don't emit a duplicate candidate page.
        if not cid:
            member_id = qs_id(rec["url"], "memberId")
            dest = us_urls.get(member_id)
            if member_id and dest:
                urls.setdefault("candidate", {})[member_id] = dest
            continue

        race = (cand_index.get(cid) or (None, {}))[1]
        rid = race.get("id") or ""
        # The slug was decided up front (plan_candidate_permalinks) so race pages could
        # link here before this builder runs; it stays the one source of truth.
        permalink = _CAND_PERMALINKS[cid]
        slug = permalink.strip("/").split("/")[-1]
        urls.setdefault("candidate", {})[cid] = permalink

        dist = race.get("district")
        race_label = (race.get("displayTitle")
                      or ((race.get("chamber") or "") + (f" District {dist}" if dist else ""))
                      or rid)
        race_url = urls.get("race", {}).get(rid)
        _ccat_order = _race_category(race.get("chamber"))[1]
        # Party from the structured candidate object; fall back to the desc prefix
        # ("Republican — U.S. Senate 2026"). The old "·" split never matched (the
        # separator is an em dash), so affiliation had silently been null.
        cand_obj = (cand_index.get(cid) or ({}, None))[0] or {}
        state = candidate_standing(cand_races.get(cid) or ([race] if race else []), cand_obj, cid, name)
        retired = state in (OFF_BALLOT, LOST)
        # A winner goes to their officeholder page once the roster carries one; until then the
        # candidate page keeps serving, noting the win (it is the only page about them).
        redirect = officeholder_target(cand_obj.get("id") or cid, _crosswalk_people(), urls) if state == WON else None
        if retired or redirect:
            urls.setdefault("retired", {}).setdefault("candidate", {})[cid] = True
        else:  # the directory is the crawlable index; a noindex page does not belong in it
            _dir_add("candidates", race_label, (_ccat_order, race_label), name, name, permalink,
                     group_url=race_url)
        party = (cand_obj.get("party") or "").strip()
        if not party and "—" in desc:
            party = desc.split("—")[0].strip()

        # Compact office label + "Candidate," (not "Candidate for") keeps the
        # <title> under 70 chars; the full race_label stays in jobTitle/description.
        _seat = abbrev_office(race_label)
        share_title = fit_title([f"{name} — Candidate, {_seat}".strip(),
                                 f"{name} — {_seat}".strip(), name])
        # ~700 candidates used to share a description of just "Party — Office", which
        # reads as duplicate content. Lead with the person and seat, add what is specific
        # to them (occupation, county) and who they are running against, then the page's
        # purpose; fit_description drops whole sentences from the end to stay ~160 chars.
        _party = _party_txt(cand_obj)
        _intro = (f"{name} is {'the incumbent' if cand_obj.get('isIncumbent') else 'a'} "
                  f"{(_party + ' ') if _party and _party != 'nonpartisan' else ''}"
                  f"{'candidate ' if not cand_obj.get('isIncumbent') else ''}for {race_label}"
                  f" in Georgia's {race.get('cycle') or ''} election.").replace("  ", " ")
        _facts = ", ".join(x.strip() for x in (cand_obj.get("occupation"),
                                               (cand_obj.get("county") or "") and f"{cand_obj['county'].strip()} County")
                           if x and x.strip())
        _rivals = [c["name"].strip() for c in _race_active_candidates(race)[1]
                   if (c.get("id") or c["name"]) != (cand_obj.get("id") or name)] if race else []
        page_desc = fit_description([
            _intro,
            (_facts + ".") if _facts else "",
            ("Also on the ballot: " + ", ".join(_rivals[:3]) + ".") if _rivals else "",
            "Race, campaign finance and results on VoteGA.",
        ]) if race else (desc or f"Candidate profile for {name}.")
        person = {
            "@context": "https://schema.org", "@type": "Person", "name": name,
            "url": SITE_URL + permalink,
            "description": desc or None,
        }
        if race_label:  # office sought — the candidacy context
            person["jobTitle"] = f"Candidate for {race_label}"
        if party:       # typed party (schema.org affiliation expects an Organization)
            person["affiliation"] = {"@type": "PoliticalParty", "name": party}
        ld = json_ld(person)
        # Rivals as links, and the race page, so a candidate page leads to its ballot.
        rivals = [x for x in candidate_links(_race_active_candidates(race)[1], urls)
                  if x["name"] != name.strip()] if race else []
        entity = {"type": "candidate", "id": cid, "name": name,
                  # The election year, so the page's voter-links label can be derived
                  # rather than hardcoded (see ga_next_general_election's cycle-agnostic
                  # rule). Race pages already carry this; candidate pages did not.
                  "cycle": race.get("cycle") if race else None,
                  "about": candidate_about(name, race, cand_obj, race_label),
                  "race": {"name": race_label, "url": race_url} if race_url else None,
                  "rivals": rivals}
        # Only set when applicable, so a live candidate's content fingerprint (and lastmod) is untouched.
        if retired:
            entity["retired"] = state
        elif state == WON:
            entity["won"] = True
            # A new member's only page until the roster lists them: say when they take
            # office (lib/ga_members_elect.py; gone on the convening date).
            took = members_elect.candidate_takes_office(_MEMBERS_ELECT, cid)
            if took:
                entity["takesOffice"] = took
        lastmod = resolve_lastmod(permalink, {"e": entity, "t": share_title, "d": page_desc},
                                  data_date, prior, new_state)
        fm = {
            "layout": "default",
            "title": yaml_quote(name),
            "share-title": yaml_quote(share_title),
            "share-description": yaml_quote(page_desc),
            "permalink": permalink,
            "last_modified_at": lastmod,
            "entity": entity,
        }
        if retired or redirect:  # kept for existing links, but not advertised (see head.html's noindex note)
            fm.update({"noindex": "true", "sitemap": "false", "search": "false"})
        if redirect:  # jekyll-redirect-from turns this page into a redirect to the officeholder page
            fm["redirect_to"] = redirect
        crumbs = [("Home", "/"), ("2026 Elections", "/elections/")]
        if race_url:
            crumbs.append((race_label, race_url))
        crumbs.append((name, None))
        bc = breadcrumbs(fm, crumbs)
        flags = (f', "retired": {json.dumps(state)}' if retired
                 else ', "won": true' if state == WON else "")
        if entity.get("takesOffice"):
            flags += f', "takesOffice": {json.dumps(entity["takesOffice"])}'
        body = (f'<script>window.VOTEGA_ENTITY = {{"id": {json.dumps(cid)}{flags}}};</script>\n'
                f"{ld}\n{bc}\n"
                f"{{% include entity/candidate.html %}}")
        write_page("candidates", slug, fm, body)
        lines = candidate_card_lines(race, cand_obj, cid, name) if state == LIVE else None
        if lines:  # not live (off the ballot, decided, or redirected): no card, so the page keeps the default
            add_card("candidates", slug, name, kind="person",
                     role=abbrev_office(race_label) if race_label else "Candidate",
                     party=party or None,
                     badges=["Incumbent"] if cand_obj.get("isIncumbent") else [],
                     fact=lines[0], fact2=lines[1], stamp=data_date, source="Georgia Secretary of State")
        count += 1
    return count


# ─────────────────────────── Federal Executives ───────────────────────────

def build_federal_executives(records, urls, prior, new_state):
    """One page per federal executive at /federal-executives/<slug>/.

    Data (bios, tabs) is rendered client-side by _includes/entity/federal-executive.html;
    the builder only needs the manifest record (name + role + the shell's ?id=). Slug is
    the person's name — the 19 names are unique — so it is stable and readable.
    """
    # executive.json is a Jekyll-rendered template (front matter), not plain JSON, so
    # it can't be loaded here — and isn't needed: the body renders client-side and the
    # builder works from the manifest record. Stamp with today's date.
    data_date = date.today().isoformat()
    seen = set()
    count = 0
    for rec in records:
        if rec.get("category") != "Federal Executive":
            continue
        oid = qs_id(rec["url"])
        if not oid:
            continue
        name = rec.get("title") or oid
        role = rec.get("desc") or ""
        slug = slugify(name) or slugify(oid)
        if slug in seen:
            slug = slugify(slug, oid)
        seen.add(slug)
        permalink = f"/federal-executives/{slug}/"
        urls.setdefault("federal-executive", {})[oid] = permalink
        _dir_add("executive", "Federal Executive Branch", 0, name, name, permalink)

        share_title = f"{name} — {abbrev_office(role)}" if role else name
        desc = (f"{role}. Profile, background, and official actions for {name} in the "
                f"U.S. federal executive branch.") if role else f"Profile of {name}."
        ld = json_ld({
            "@context": "https://schema.org", "@type": "Person", "name": name,
            "jobTitle": role or None, "url": SITE_URL + permalink,
        })
        entity = {"type": "federal-executive", "id": oid, "name": name}
        lastmod = resolve_lastmod(permalink, {"e": entity, "t": share_title, "d": desc},
                                  data_date, prior, new_state)
        fm = {
            "layout": "default",
            "title": yaml_quote(name),
            "share-title": yaml_quote(share_title),
            "share-description": yaml_quote(desc),
            "permalink": permalink,
            "last_modified_at": lastmod,
            "entity": entity,
        }
        bc = breadcrumbs(fm, [("Home", "/"), ("Executive Branch", "/executive-branch.html"), (name, None)])
        body = (f'<script>window.VOTEGA_ENTITY = {{"id": {json.dumps(oid)}}};</script>\n'
                f"{ld}\n{bc}\n"
                f"{{% include entity/federal-executive.html %}}")
        write_page("federal-executives", slug, fm, body)
        add_card("federal-executives", slug, name, kind="person", role=role or "Federal executive",
                 fact="Profile, background & official actions")
        count += 1
    return count


# ─────────────────────────── Supreme Court Justices ───────────────────────────

def build_justices(records, urls, prior, new_state):
    """One page per justice at /justices/<slug>/. Body renders client-side from
    supreme-court.json + scotus-decisions.json; the builder uses the manifest record."""
    court = load("supreme-court.json")
    data_date = _date_only((court.get("metadata") or {}).get("generatedAt"))
    seen = set()
    count = 0
    for rec in records:
        if rec.get("category") != "U.S. Supreme Court":
            continue
        jid = qs_id(rec["url"])
        if not jid:
            continue
        name = rec.get("title") or jid
        role = rec.get("desc") or "Justice of the Supreme Court of the United States"
        slug = slugify(name) or slugify(jid)
        if slug in seen:
            slug = slugify(slug, jid)
        seen.add(slug)
        permalink = f"/justices/{slug}/"
        urls.setdefault("justice", {})[jid] = permalink
        _dir_add("judges", "U.S. Supreme Court", 0, name, name, permalink)

        share_title = f"{name} — U.S. Supreme Court"
        desc = (f"{role}. Appointment, tenure, and voting record for {name} on the "
                f"Supreme Court of the United States.")
        ld = json_ld({
            "@context": "https://schema.org", "@type": "Person", "name": name,
            "jobTitle": role, "url": SITE_URL + permalink,
            "memberOf": {"@type": "GovernmentOrganization",
                         "name": "Supreme Court of the United States"},
        })
        entity = {"type": "justice", "id": jid, "name": name}
        lastmod = resolve_lastmod(permalink, {"e": entity, "t": share_title, "d": desc},
                                  data_date, prior, new_state)
        fm = {
            "layout": "default",
            "title": yaml_quote(name),
            "share-title": yaml_quote(share_title),
            "share-description": yaml_quote(desc),
            "permalink": permalink,
            "last_modified_at": lastmod,
            "entity": entity,
        }
        bc = breadcrumbs(fm, [("Home", "/"), ("Supreme Court", "/supreme-court.html"), (name, None)])
        body = (f'<script>window.VOTEGA_ENTITY = {{"id": {json.dumps(jid)}}};</script>\n'
                f"{ld}\n{bc}\n"
                f"{{% include entity/justice.html %}}")
        write_page("justices", slug, fm, body)
        add_card("justices", slug, name, kind="person", role=role,
                 fact="Appointment, tenure & voting record", stamp=data_date,
                 source="Supreme Court records")
        count += 1
    return count


# ─────────────────────────── Local government (places) ───────────────────────────

def _places_source_fallback(place):
    """Best public URL to link when data is missing, per meetings platform.

    Prefer an explicit agendas_url (the county's agenda/minutes hub); else derive
    from base_url (CivicPlus exposes its hub at /AgendaCenter)."""
    cfg = ((place.get("domains") or {}).get("meetings")) or {}
    agendas = (cfg.get("agendas_url") or "").strip()
    if agendas:
        return agendas
    base = (cfg.get("base_url") or "").rstrip("/")
    if not base:
        return ""
    return base + "/AgendaCenter" if cfg.get("platform") == "civicplus" else base


def build_places(records, urls, prior, new_state):
    """Emit /local/<slug>/ pages from the places registry.

    Unlike the other builders this iterates _data/places.yml directly rather than
    the search manifest: the registry is the authoritative, committed source of
    truth for which places exist, so pages materialize at deploy even before the
    (separately scheduled) search index has picked a new place up.
    """
    if not os.path.exists(PLACES_PATH):
        return 0
    # Imported here, below the early return, not at module scope. run-script-tests.yml
    # installs no pip packages, so a module-level `import yaml` makes this whole module
    # unimportable in CI — a test that imports it for slugify/plan_candidate_permalinks
    # then dies with ModuleNotFoundError while passing locally. PyYAML is only needed to
    # read the places registry, which is the one path that reaches it.
    import yaml

    with open(PLACES_PATH, encoding="utf-8") as fh:
        places = (yaml.safe_load(fh) or {}).get("places", [])
    by_slug = {p["slug"]: p for p in places}
    # Officials is a derived domain: a place has it when a jurisdiction in
    # local_officials.yml shares its slug (join key == slug == id). See
    # LOCAL-GOVERNMENT-IA.md. It is the precedence domain, so it leads the list.
    officials_slugs = set()
    if os.path.exists(LOCAL_OFFICIALS_PATH):
        with open(LOCAL_OFFICIALS_PATH, encoding="utf-8") as fh:
            for j in (yaml.safe_load(fh) or {}).get("jurisdictions", []) or []:
                if isinstance(j, dict) and j.get("id"):
                    officials_slugs.add(j["id"])
    data_date = date.today().isoformat()  # registry is hand-edited; use today

    count = 0
    for p in places:
        if p.get("hidden"):
            continue  # kept in the registry, but no /local/<slug>/ page is emitted
        slug = p["slug"]
        name = p.get("name") or slug
        ptype = p.get("type") or "county"
        permalink = f"/local/{slug}/"
        urls.setdefault("place", {})[slug] = permalink

        parent = by_slug.get(p.get("parentCounty") or "")
        # Officials leads (precedence domain), then the configured adapter domains.
        domains = (["officials"] if slug in officials_slugs else []) \
            + sorted((p.get("domains") or {}).keys())
        fallback = _places_source_fallback(p)

        kind = "City" if ptype == "city" else "County"
        has_officials = slug in officials_slugs
        share_title = f"{name}, Georgia — Local Government"
        if has_officials:
            desc = (f"Elected officials, plus public meeting agendas and minutes, for "
                    f"{name}, Georgia — who represents you locally, their seats, terms, "
                    f"and next elections, with meetings aggregated from the "
                    f"{'city' if ptype == 'city' else 'county'}'s official site.")
        else:
            desc = (f"Public meeting agendas, minutes, and video for {name}, Georgia. "
                    f"Board and commission meetings aggregated from the "
                    f"{'city' if ptype == 'city' else 'county'}'s official Agenda Center.")

        org_id = SITE_URL + permalink + "#organization"
        ld = json_ld({
            "@context": "https://schema.org", "@type": "GovernmentOrganization",
            "@id": org_id,
            "name": name, "url": SITE_URL + permalink,
            "areaServed": {"@type": "AdministrativeArea", "name": name},
            "containedInPlace": {"@type": "State", "name": "Georgia"},
        })
        events_ld, events_fp = build_meeting_events(p, slug, name, permalink, org_id)

        entity = {
            "type": "place", "slug": slug, "placeType": ptype, "name": name,
            "parentCountySlug": (parent or {}).get("slug"),
            "parentCountyName": (parent or {}).get("name"),
            "domains": domains,  # lets place.html branch server-side (officials/meetings)
        }
        # Cities that extend into other counties: nested under parentCounty only, linked
        # from the others. Key is omitted when empty so single-county places don't change.
        also = [{"slug": by_slug[c]["slug"], "name": by_slug[c].get("name") or c}
                for c in (p.get("alsoIn") or []) if c in by_slug]
        if also:
            entity["alsoIn"] = also
        lastmod = resolve_lastmod(
            permalink,
            {"e": entity, "t": share_title, "d": desc, "dom": domains, "ev": events_fp},
            data_date, prior, new_state)

        place_js = {"slug": slug, "placeName": name,
                    "sourceFallback": fallback, "domains": domains}
        # A bot-protected site cannot be scraped (registry `bot_protected`), so its meetings
        # are as old as the last manual update however recently the job ran. Key omitted
        # otherwise so every other place's emitted JSON is unchanged.
        if ((p.get("domains") or {}).get("meetings") or {}).get("bot_protected"):
            place_js["botProtected"] = True
        fm = {
            "layout": "default",
            "title": yaml_quote(name),
            "share-title": yaml_quote(share_title),
            "share-description": yaml_quote(desc),
            "permalink": permalink,
            "last_modified_at": lastmod,
            "entity": entity,
        }
        # After fm: breadcrumbs() writes the trail into it.
        bc = breadcrumbs(fm, [("Home", "/"), ("Local Government", "/local/"), (name, None)])
        head = f"<script>window.VOTEGA_PLACE = {json.dumps(place_js)};</script>\n{ld}\n{bc}\n"
        if events_ld:
            head += f"{events_ld}\n"
        body = head + "{% include entity/place.html %}"
        write_page("local", slug, fm, body)
        count += 1
    return count


_DIRECTORY_CSS = (
    "<style>\n"
    "  .dir-lede { font-size: 1.05rem; color: var(--color-text); line-height: 1.6; max-width: 46rem; margin: 0 0 1.5rem; }\n"
    "  .dir-group { font-size: 1.1rem; color: var(--color-text); margin: 1.6rem 0 0.4rem; border-bottom: 1px solid var(--color-border-subtle); padding-bottom: 0.25rem; }\n"
    "  .dir-group a { color: var(--color-link); }\n"
    "  .dir-count { font-size: 0.8rem; font-weight: 600; color: var(--color-text-muted); }\n"
    "  .dir-list { list-style: none; padding: 0; margin: 0.4rem 0 0; columns: 3 14rem; column-gap: 1.5rem; }\n"
    "  .dir-list li { margin: 0 0 0.3rem; break-inside: avoid; line-height: 1.4; }\n"
    "  .dir-list a { color: var(--color-link); text-decoration: none; }\n"
    "  .dir-list a:hover { text-decoration: underline; }\n"
    "  .dir-hub { list-style: none; padding: 0; margin: 0; display: grid; gap: 0.6rem; max-width: 34rem; }\n"
    "  .dir-hub li { font-size: 1.1rem; }\n"
    "</style>"
)

# (section-key, url-slug, <h1>/title, lede paragraph) — order = order on the hub page.
_DIR_SECTIONS = [
    ("candidates", "candidates", "All 2026 Georgia Candidates",
     "Every candidate on Georgia's 2026 ballot with a VoteGA profile, grouped by the office they are running for. Each race heading links to that race's full page."),
    ("races", "races", "All 2026 Georgia Races",
     "Every race on Georgia's 2026 ballot — federal, statewide executive, state legislative, judicial, and district attorney."),
    ("legislators", "legislators", "All Georgia Legislators",
     "Every current member of the Georgia General Assembly, by chamber and district."),
    ("congress", "congress", "Georgia's Members of U.S. Congress",
     "Georgia's delegation to the U.S. House and Senate."),
    ("executive", "executive", "Federal Executive Officials",
     "Officials of the U.S. federal executive branch profiled on VoteGA."),
    ("judges", "judges", "U.S. Supreme Court Justices",
     "The justices of the Supreme Court of the United States."),
]


def _dir_section_page(section, slug, title, lede, rows, prior, new_state):
    """Render one directory section into a grouped list of entity links."""
    groups = {}
    for r in rows:
        groups.setdefault((r["group_order"], r["group"], r.get("group_url")), []).append(r)
    parts = [f'<p class="dir-lede">{html.escape(lede)}</p>']
    fp = []
    for key in sorted(groups, key=lambda k: (k[0], str(k[1]))):
        _order, gname, gurl = key
        items = sorted(groups[key], key=lambda r: r["sort"])
        heading = f'<a href="{gurl}">{html.escape(gname)}</a>' if gurl else html.escape(gname)
        parts.append(f'<h2 class="dir-group">{heading} <span class="dir-count">{len(items)}</span></h2>')
        parts.append('<ul class="dir-list">')
        for it in items:
            parts.append(f'<li><a href="{it["url"]}">{html.escape(it["name"])}</a></li>')
            fp.append(it["url"])
        parts.append('</ul>')
    permalink = f"/directory/{slug}/"
    lastmod = resolve_lastmod(permalink, {"items": fp}, date.today().isoformat(), prior, new_state)
    fm = {
        "layout": "default",
        "title": yaml_quote(title),
        "share-title": yaml_quote(f"{title} — VoteGA"),
        "share-description": yaml_quote(lede),
        "permalink": permalink,
        "last_modified_at": lastmod,
    }
    bc = breadcrumbs(fm, [("Home", "/"), ("Directory", "/directory/"), (title, None)])
    body = f"{bc}\n{_DIRECTORY_CSS}\n" + "\n".join(parts)
    write_page("directory", slug, fm, body)


def build_directory_pages(prior, new_state):
    """Server-rendered browse/index pages that link every entity profile, plus a hub
    at /directory/. Consumes the records each builder appended to _DIRECTORY."""
    by_section = {}
    for rec in _DIRECTORY:
        by_section.setdefault(rec["section"], []).append(rec)

    hub = []
    for section, slug, title, lede in _DIR_SECTIONS:
        rows = by_section.get(section) or []
        if not rows:
            continue
        _dir_section_page(section, slug, title, lede, rows, prior, new_state)
        hub.append((title, f"/directory/{slug}/", len(rows)))

    if not hub:
        return 0

    parts = ['<p class="dir-lede">Browse every person and race profiled on VoteGA. '
             'These pages link to each profile so readers &mdash; and search engines &mdash; can reach them all.</p>',
             '<ul class="dir-hub">']
    for title, url, n in hub:
        parts.append(f'<li><a href="{url}">{html.escape(title)}</a> <span class="dir-count">{n}</span></li>')
    parts.append('</ul>')
    lastmod = resolve_lastmod("/directory/", {"hub": [u for _t, u, _n in hub]},
                              date.today().isoformat(), prior, new_state)
    fm = {
        "layout": "default",
        "title": yaml_quote("Site Directory"),
        "share-title": yaml_quote("Site Directory — VoteGA"),
        "share-description": yaml_quote("Browse every candidate, race, legislator, and official profiled on VoteGA."),
        "permalink": "/directory/",
        "last_modified_at": lastmod,
    }
    bc = breadcrumbs(fm, [("Home", "/"), ("Directory", None)])
    body = f"{bc}\n{_DIRECTORY_CSS}\n" + "\n".join(parts)
    write_page("directory", "index", fm, body)
    return len(hub) + 1


CATEGORY_BUILDERS = [
    ("GA Legislator", build_ga_legislators),
    ("U.S. Congress", build_federal_legislators),
    ("Race", build_races),
    ("Candidate", build_candidates),  # after U.S. Congress: reuses urls['us-congress']
    ("Federal Executive", build_federal_executives),
    ("U.S. Supreme Court", build_justices),
    ("Local Government", build_places),  # iterates _data/places.yml, ignores records
]


# A run whose entity set is more than this share smaller than the prior run's is
# treated as degraded, not as a real contraction: entities leave a few at a time
# (a candidate retires, a member departs), never a tenth of the site at once.
MAX_STATE_DROP = 0.10


def state_regressed(prior_count: int, new_count: int) -> bool:
    """True when new_count fell more than MAX_STATE_DROP below prior_count.

    No prior (first run, cold cache) is never a regression.
    """
    if prior_count <= 0:
        return False
    return new_count < prior_count * (1 - MAX_STATE_DROP)


def write_entity_url_maps_js(urls, path=None):
    """Write the id -> clean-URL maps the entity pages need as window.VotegaEntityUrls."""
    maps = {k: urls.get(k, {}) for k in ENTITY_URL_MAP_KEYS}
    with atomic_write(path or ENTITY_URL_MAPS_JS_PATH) as f:
        f.write("/* Generated by scripts/build_entity_pages.py. Do not edit or commit. */\n"
                "window.VotegaEntityUrls=")
        json.dump(maps, f, ensure_ascii=True, separators=(",", ":"))
        f.write(";\n")


def main():
    records = load("search-entities.json").get("records", [])
    os.makedirs(ENTITIES_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(ENTITY_URLS_PATH), exist_ok=True)

    prior = {}
    if os.path.exists(LASTMOD_STATE_PATH):
        try:
            with open(LASTMOD_STATE_PATH, encoding="utf-8") as fh:
                prior = json.load(fh)
        except (ValueError, OSError):
            prior = {}
    new_state = {}

    urls = {}
    total = 0
    _CAND_PERMALINKS.clear()
    _CAND_PERMALINKS.update(plan_candidate_permalinks(
        records, load("races.json").get("races", [])))
    _DIRECTORY[:] = []  # reset the cross-builder directory accumulator
    _FORMER[:] = []
    _FORMER_FEDERAL[:] = []
    _CARDS[:] = []
    failed = []
    for label, builder in CATEGORY_BUILDERS:
        try:
            n = builder(records, urls, prior, new_state)
        except Exception as exc:
            print(f"  {label}: FAILED — {exc}", file=sys.stderr)
            failed.append(label)
            continue
        print(f"  {label}: {n} pages")
        total += n
    try:
        n = build_directory_pages(prior, new_state)
        print(f"  Directory: {n} pages")
        total += n
    except Exception as exc:
        print(f"  Directory: FAILED — {exc}", file=sys.stderr)
        failed.append("Directory")
    # A category that raised contributed nothing to new_state, so writing it back
    # would shrink the baseline the NEXT run is compared with and make today's
    # damage look normal. Keep the prior state when this run is degraded.
    shrank = state_regressed(len(prior), len(new_state))
    degraded = bool(failed) or shrank
    write_json_atomic(ENTITY_URLS_PATH, urls, separators=(",", ":"))
    write_json_atomic(SERVED_ENTITY_URLS_PATH, urls, separators=(",", ":"))
    write_entity_url_maps_js(urls)
    write_json_atomic(FEATURED_RACES_PATH, featured_races(_DIRECTORY), separators=(",", ":"))
    write_json_atomic(FORMER_LEGISLATORS_PATH, former_legislators(_FORMER),
                      separators=(",", ":"))
    write_json_atomic(FORMER_FEDERAL_PATH, former_federal(_FORMER_FEDERAL), separators=(",", ":"))
    write_json_atomic(MEMBERS_ELECT_PATH, members_elect.page_view(_MEMBERS_ELECT, urls),
                      separators=(",", ":"))
    if not degraded:
        write_json_atomic(LASTMOD_STATE_PATH, new_state, separators=(",", ":"))
    os.makedirs(os.path.dirname(SHARE_MANIFEST_PATH), exist_ok=True)
    write_json_atomic(SHARE_MANIFEST_PATH, {"cards": _CARDS}, separators=(",", ":"))
    changed = sum(1 for k, v in new_state.items() if prior.get(k, {}).get("h") != v["h"])
    print(f"build_entity_pages: {total} pages, {sum(len(v) for v in urls.values())} URL mappings, "
          f"{changed} changed since last run")
    # One machine-readable line for the deploy workflow's step summary.
    print(f"ENTITY_BUILD_SUMMARY pages={total} prior_entities={len(prior)} "
          f"entities={len(new_state)} failed={','.join(failed) or 'none'} "
          f"degraded={'yes' if degraded else 'no'}")
    if degraded:
        reasons = []
        if failed:
            reasons.append(f"categories failed: {', '.join(failed)}")
        if shrank:
            reasons.append(f"entity count fell more than {int(MAX_STATE_DROP * 100)}% below the prior run")
        print("build_entity_pages: DEGRADED run - " + "; ".join(reasons)
              + ". Lastmod state not updated.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
