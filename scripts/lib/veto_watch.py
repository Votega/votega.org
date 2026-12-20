"""Vetoes and override attempts as facts, checked against what the site publishes.

Pure functions: no network, no files. scripts/watch_vetoes.py does the reading, the GitHub
issues and the refreshes. Design: docs/superpowers/specs/2026-12-20-veto-watch-design.md
"""
import re
import xml.etree.ElementTree as ET
from datetime import date

from lib.congress_session import congress_ordinal
from lib.federal_vote_text import is_override, override_result

WATCH_FROM = "2026-12-01"    # older vetoes open no issue
GRACE_DAYS = 7               # how long our data may lag before that is a problem
OUTAGE_DAYS = 3
COUNTS_PAGE = "https://www.senate.gov/legislative/vetoes/vetoCounts.htm"
SITE = "https://www.votega.org"

_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_LABELS = {"hr": "H.R.", "s": "S.", "hjres": "H.J.Res.", "sjres": "S.J.Res."}
_SLUGS = {"hr": "house-bill", "s": "senate-bill", "hjres": "house-joint-resolution",
          "sjres": "senate-joint-resolution"}
_OUTCOME = {"O": "overridden", "S": "sustained"}
_GA_OVERRIDE = re.compile(r"^\s*veto\s+override", re.IGNORECASE)


# -- the Senate's list ---------------------------------------------------------

def current_list_url(counts_html, year):
    """The XML list for the President serving in `year`, from the Senate's index page."""
    found = None
    for href, start, end in re.findall(
            r'<a href="([^"/]+)\.htm">[^<]*</a>\s*\((\d{4})\s*-\s*(\d{4})?\s*\)', counts_html):
        if int(start) <= year <= int(end or 9999):
            found = href              # in a handover year the later President wins
    return f"{COUNTS_PAGE.rsplit('/', 1)[0]}/{found}.xml" if found else None


def _text(node, path):
    return re.sub(r"\s+", " ", (node.findtext(path) or "")).strip()


def _int(s):
    s = (s or "").replace(",", "")
    return int(s) if s.isdigit() else None


def _action_date(text, vetoed):
    """'Dec 17' or 'Jan 8, 2026' -> ISO. With no year, the first such day after the veto."""
    m = re.match(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2})(?:, (\d{4}))?$", text or "")
    if not m or m.group(1).lower() not in _MONTHS:
        return None
    month, day = _MONTHS[m.group(1).lower()], int(m.group(2))
    start = date.fromisoformat(vetoed)
    year = int(m.group(3)) if m.group(3) else start.year + ((month, day) < (start.month, start.day))
    return date(year, month, day).isoformat()


def parse_list(xml_bytes):
    """[veto] newest first. Raises ValueError when the file is not a readable veto list."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise ValueError(f"not XML: {e}")
    if root.tag != "veto_table" or root.find("president") is None:
        raise ValueError("not a Senate veto list")
    out = []
    for congress in root.findall("congress"):
        for session in congress.findall("session"):
            for v in session.findall("veto"):
                m = re.match(r"([A-Za-z.]+?)(\d+)$", _text(v, "measure_number").replace(" ", ""))
                d = v.find("date_vetoed")
                try:
                    vetoed = date(int(d.get("year") or session.get("year")),
                                  int(d.get("month")), int(d.get("day"))).isoformat()
                    btype, number = m.group(1).replace(".", "").lower(), m.group(2)
                except (AttributeError, TypeError, ValueError):
                    raise ValueError(f"unreadable veto {_text(v, 'veto_no')!r}")
                doc = v.find("message_no/number")
                veto = {"congress": int(congress.get("number")), "type": btype, "number": number,
                        "title": _text(v, "subject") or None, "vetoed": vetoed,
                        "pocket": v.get("type") == "P",
                        "message": _text(v, "message_no/number") or None,
                        "messageUrl": doc.get("link") if doc is not None else None,
                        "chambers": {}}
                for chamber, tag in (("House", "house_action"), ("Senate", "senate_action")):
                    a = v.find(tag)
                    outcome = _OUTCOME.get(a.get("type") or "") if a is not None else None
                    if outcome:
                        veto["chambers"][chamber] = {
                            "outcome": outcome, "date": _action_date(_text(a, "date"), vetoed),
                            "yea": _int(_text(a, "vote/yeas")), "nay": _int(_text(a, "vote/nays"))}
                out.append(veto)
    return sorted(out, key=lambda x: x["vetoed"], reverse=True)


def key(v):
    return f"{v['congress']}-{v['type']}{v['number']}"


def label(v):
    return f"{_LABELS.get(v['type'], v['type'].upper())} {v['number']}"


def our_overrides(votes_doc):
    """{(type, number): {chamber: {...}}} from federal-member-votes.json."""
    out = {}
    for vid, v in (votes_doc.get("votes") or {}).items():
        if is_override(v) and v.get("billNumber"):
            out.setdefault((v["billType"], v["billNumber"]), {})[v["chamber"]] = {
                "voteId": vid, "title": v.get("title"), "date": v.get("date"),
                "yea": v.get("yea"), "nay": v.get("nay"),
                "outcome": {"Pass": "overridden", "Fail": "sustained"}.get(
                    override_result(v.get("resultText")))}
    return out


def add_unlisted(vetoes, votes_doc):
    """Backup: an override vote we hold for a bill the Senate's list does not show yet."""
    congress = (votes_doc.get("metadata") or {}).get("congress")
    known = {key(v) for v in vetoes}
    extra = []
    for (btype, number), chambers in our_overrides(votes_doc).items():
        v = {"congress": congress, "type": btype, "number": number,
             "title": next(iter(chambers.values()))["title"], "vetoed": None,
             "firstVote": min(c["date"] for c in chambers.values()), "pocket": False,
             "message": None, "messageUrl": None, "chambers": {}, "unlisted": True}
        if key(v) not in known:
            extra.append(v)
    return vetoes + extra


# -- a case: what happened, and whether the site says so -----------------------

def stage_of(chambers, over=False, pocket=False):
    outcomes = {c: x.get("outcome") for c, x in chambers.items()}
    if "sustained" in outcomes.values():
        return "Veto sustained"
    if outcomes.get("House") == outcomes.get("Senate") == "overridden":
        return "Veto overridden"
    for chamber, outcome in outcomes.items():
        if outcome == "overridden":
            return f"{chamber} voted to override; the other chamber has not voted"
    if pocket:
        return "Pocket veto (no override vote is possible)"
    return "Vetoed; Congress ended with no override vote" if over else "Vetoed; no override vote yet"


def _tally(c):
    return f"{c['yea']}–{c['nay']}"


def _vote_rows(chambers):
    return "\n".join(f"| {c} | {x.get('date') or 'date not given'} | {_tally(x)} | {x['outcome'] or 'unclear'} |"
                     for c, x in chambers.items()) or "| none yet | | | |"


def _late(day, today):
    return day is not None and (today - date.fromisoformat(day)).days > GRACE_DAYS


def federal_case(v, votes_doc, laws_doc, curated_doc, today):
    """One issue's worth: {key, title, stage, problems, refresh, body}."""
    comparable = (votes_doc.get("metadata") or {}).get("congress") == v["congress"]
    ours = our_overrides(votes_doc).get((v["type"], v["number"]), {}) if comparable else {}
    chambers = v["chambers"] or ours
    over = today >= date(2 * v["congress"] + 1789, 1, 3)
    stage = stage_of(chambers, over, v["pocket"])
    checks, refresh = [], set()

    for chamber, theirs in v["chambers"].items():
        mine, name = ours.get(chamber), f"{chamber} vote"
        if not comparable:
            checks.append(("skip", f"{name}: not compared, our vote data is for another Congress"))
        elif mine is None and _late(theirs["date"], today):
            checks.append(("problem", f"{name} ({_tally(theirs)}) is still missing from our data"))
        elif mine is None:
            checks.append(("wait", f"{name} ({_tally(theirs)}) is not in our data yet"))
            refresh.add("votes")
        elif (mine["yea"], mine["nay"], mine["outcome"]) != (theirs["yea"], theirs["nay"], theirs["outcome"]):
            checks.append(("problem", f"{name}: we have {_tally(mine)}, {mine['outcome']}; "
                                      f"the Senate lists {_tally(theirs)}, {theirs['outcome']}"))
        else:
            checks.append(("ok", f"{name} matches: {_tally(mine)}, {mine['outcome']}"))
    if v.get("unlisted"):
        checks.append(("wait", "Found from our own vote data; the Senate's veto list does not show it yet"))

    if (laws_doc.get("metadata") or {}).get("congress") == v["congress"]:
        law = next((x for x in laws_doc.get("laws") or []
                    if (x.get("type"), x.get("number")) == (v["type"], v["number"])), None)
        last = max((c["date"] for c in chambers.values() if c.get("date")), default=None)
        if stage != "Veto overridden":
            if law:
                checks.append(("problem", "The site lists this bill as a law, but the veto was not overridden"))
        elif law and law.get("enactedOverVeto"):
            checks.append(("ok", "Listed as a law enacted over the veto, not as signed"))
        else:
            text = ("The site still lists this law as signed" if law
                    else "The law is not on the President's page yet")
            checks.append(("problem" if _late(last, today) else "wait", text))
            if not _late(last, today) and not refresh:     # the law's label is read from the votes
                refresh.add("laws")

    ids = [c["voteId"] for c in ours.values()]
    curated = {i for b in (curated_doc.get("bills") or []) for i in (b.get("voteIds") or {}).values()}
    if not ids:
        key_vote = "No override vote in our data, so nothing to suggest."
    elif curated & set(ids):
        key_vote = "Already a Key Vote."
    else:
        key_vote = (f"Candidate: {', '.join(f'`{i}`' for i in ids)}. "
                    "Add it to `curated-federal-bills.json` if you want it.")
    message = f"[{v['message']}]({v['messageUrl']})" if v["messageUrl"] else (v["message"] or "not listed yet")
    todo = ["The votes and their wording look right on a Georgia member's Voting History tab",
            "I decided whether this should be a Key Vote"]
    if stage == "Veto overridden":
        todo.insert(1, "The President's page says \"Enacted over the President's veto\"")
    nth = congress_ordinal(v["congress"])
    facts = f"""| | |
|---|---|
| Bill | [{label(v)}](https://www.congress.gov/bill/{nth}-congress/{_SLUGS.get(v['type'], v['type'])}/{v['number']}) {v['title'] or ''} |
| Vetoed | {v['vetoed'] or 'date not listed yet'} |
| Veto message | {message} |

| Chamber | Date | Vote to override | Outcome |
|---|---|---|---|
{_vote_rows(chambers)}"""
    return _case(key(v), f"Veto watch: {label(v)} ({nth} Congress)", stage, checks, facts,
                 f"### Key Vote\n\n{key_vote}", todo, f"Georgia's delegation: {SITE}/federal-reps", refresh)


def ga_attempts(bill):
    """{chamber: vote} of a ga-bills.json bill's "Veto Override" votes, the latest per chamber."""
    out = {}
    for p in sorted(bill.get("passageVotes") or [], key=lambda p: (p.get("date") or "", p.get("time") or "")):
        if _GA_OVERRIDE.search(p.get("motionText") or ""):
            out[{"lower": "House", "upper": "Senate"}.get(p["chamber"], p["chamber"])] = {
                "date": p.get("date"), "yea": p.get("yea"), "nay": p.get("nay"),
                "outcome": {"pass": "overridden", "fail": "sustained"}.get(p.get("result"))}
    return out


def georgia_cases(bills_doc, since=WATCH_FROM):
    cases, years = [], {}
    for b in bills_doc.get("bills") or []:
        action, attempts = b.get("governorAction") or {}, ga_attempts(b)
        if action.get("status") == "Vetoed" and (action.get("decisionDate") or "") >= since:
            years.setdefault(action["decisionDate"][:4], []).append((b, attempts))
        if attempts and max(a["date"] or "" for a in attempts.values()) >= since:
            cases.append(_georgia_attempt(b, attempts))
    for year, items in sorted(years.items()):
        items.sort(key=lambda x: (x[0]["governorAction"].get("vetoNumber") or 0, x[0]["identifier"]))
        missing = [b["identifier"] for b, _ in items
                   if not any(s.get("kind") == "veto" for s in b.get("governorStatements") or [])]
        rows = "\n".join(f"| {b['governorAction'].get('vetoNumber') or ''} | [{b['identifier']}]({b.get('billUrl')}) "
                         f"| {b['title']} | {b['governorAction']['decisionDate']} "
                         f"| {stage_of(a) if a else 'none'} |" for b, a in items)
        names = ", ".join(missing[:12]) + (" and more" if len(missing) > 12 else "")
        checks = [("wait", f"{len(missing)} veto message(s) not imported yet ({names}); RECURRING-TASKS.md section 3d")
                  if missing else ("ok", "Every veto message is attached to its bill")]
        cases.append(_case(
            f"ga-{year}", f"Veto watch: Georgia {year} vetoes",
            f"{len(items)} bill{'' if len(items) == 1 else 's'} vetoed", checks,
            f"| Veto | Bill | Title | Date | Override attempt |\n|---|---|---|---|---|\n{rows}",
            "An override attempt on any of these opens its own issue.",
            ["The vetoes show as \"Vetoed\" in the bill tracker", "The veto messages are imported"],
            f"Bill tracker: {SITE}/ga-bills"))
    return cases


def _georgia_attempt(b, attempts):
    stage, shown = stage_of(attempts), (b.get("stage") or {}).get("label") or b.get("status")
    if stage == "Veto overridden" and (b.get("stage") or {}).get("kind") == "vetoed":
        checks = [("problem", f"The bill tracker still shows \"{shown}\", but both chambers voted to override. "
                              "Georgia had no successful override when the tracker was built, so it has no wording for one")]
    else:
        checks = [("ok", f"The bill tracker shows \"{shown}\"")]
    facts = f"""| | |
|---|---|
| Bill | [{b['identifier']}]({b.get('billUrl')}) {b['title']} |
| Vetoed | {(b.get('governorAction') or {}).get('decisionDate') or 'date not recorded'} |

| Chamber | Date | Vote to override | Outcome |
|---|---|---|---|
{_vote_rows(attempts)}

An override needs two-thirds of all seats: 120 in the House, 38 in the Senate."""
    return _case(f"ga-{b['session']}-{b['identifier'].replace(' ', '').lower()}",
                 f"Veto watch: Georgia {b['identifier']} override attempt ({b['session'].replace('_', '-')})",
                 stage, checks, facts,
                 "### Key Vote\n\nAdd the bill to `curated-ga-bills.json` if you want it.",
                 ["The override vote and the bill's status look right in the bill tracker",
                  "I decided whether this should be a Key Vote"], f"Bill tracker: {SITE}/ga-bills")


def outage_case(since, error):
    return _case("source", "Veto watch: the Senate's veto list cannot be read", f"Unreadable since {since}", [],
                 f"The error was: `{error}`\n\nNew federal vetoes will not be noticed until this works; the last "
                 "list we read is still being tracked. senate.gov has blocked automated readers before.",
                 "This issue closes itself when the list can be read again.",
                 [f"I opened {COUNTS_PAGE} in a browser"], "")


# -- the issue -----------------------------------------------------------------

_ICON = {"ok": "✅", "wait": "⏳", "problem": "❌", "skip": "➖"}


def _case(key_, title, stage, checks, facts, extra, todo, links, refresh=()):
    problems = [t for s, t in checks if s == "problem"]
    lines = "\n".join(f"- {_ICON[s]} {t}" for s, t in checks) or "- Nothing to compare yet"
    boxes = "\n".join(f"- [ ] {t}" for t in todo)
    return {"key": key_, "title": title, "stage": stage, "problems": problems, "refresh": sorted(refresh),
            "body": f"""**{stage}**

{facts}

### Does the site match?

{lines}

{extra}

### For you to check, then close this issue

{boxes}

{links}

<sub>Kept up to date by `watch-vetoes.yml`. Ticked boxes are kept; other edits here are overwritten.</sub>
<!-- veto-watch key={key_} state={stage}; {len(problems)} problem(s) -->
"""}


_MARKER = re.compile(r"<!-- veto-watch key=(\S+) state=(.*?) -->")


def marker(body):
    """(key, state) written in an issue body, or (None, None)."""
    m = _MARKER.search(body or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def keep_ticks(new, old):
    ticked = {t.strip() for t in re.findall(r"^- \[[xX]\] (.+)$", old or "", re.M)}
    return re.sub(r"^- \[ \] (.+)$",
                  lambda m: f"- [x] {m.group(1)}" if m.group(1).strip() in ticked else m.group(0), new, flags=re.M)


def plan(cases, issues):
    """What to do on GitHub: [{do, ...}]. `issues` are the labelled ones, in any state."""
    by_key = {marker(i["body"])[0]: i for i in sorted(issues, key=lambda i: i["number"])}
    by_key.pop(None, None)
    steps = []
    for c in cases:
        old = by_key.get(c["key"])
        if old is None:
            steps.append({"do": "create", "title": c["title"], "body": c["body"]})
            continue
        closed, was_body = old["state"].upper() == "CLOSED", (old["body"] or "").replace("\r\n", "\n")
        body = keep_ticks(c["body"], was_body)
        was, now = marker(was_body)[1], marker(body)[1]
        # A closed issue stays closed unless something new happened to the veto itself.
        if body.strip() == was_body.strip() and not (closed and c["key"] == "source") or (
                closed and was == now and c["key"] != "source"):
            continue
        steps.append({"do": "edit", "number": old["number"], "body": body, "reopen": closed,
                      "comment": (f"Was: {was}\nNow: {now}" + "".join(f"\n- {p}" for p in c["problems"])
                                  if was != now else None)})
    source = by_key.get("source")
    if source and source["state"].upper() == "OPEN" and not any(c["key"] == "source" for c in cases):
        steps.append({"do": "close", "number": source["number"], "comment": "The list can be read again."})
    return steps
