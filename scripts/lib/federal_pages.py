"""Former members of Georgia's congressional delegation: the frozen on-site record, the
page URLs, and the wording. The federal counterpart of lib/ga_former.py (decision D12).

`/us-congress/<slug>/` pages are built from current-members.json, so on 2027-01-03 every
member who did not return would lose their page. `scripts/freeze_federal_congress.py` copies
what a page needs into assets/data/federal-congresses/<slug>/ (the live per-Congress files
are replaced or deleted at the turnover); the page builder then builds one page per frozen
member who is no longer in the live roster.

A member who leaves MID-TERM (death, resignation, expulsion) is dropped from
current-members.json by the daily roster run, long before any freeze. That run calls
`snapshot_departed()` first: the member's committed record and the files their page reads are
copied to federal-congresses/<slug>/departed/<bioguideId>/ (same file names, so the page reads
them through `frozenRoot`), and `load_frozen()` folds those snapshots into their Congress.

The wording is fact and date only (D6): no "retired", "ousted" or "unseated", and no label
names the winner of a contest the member lost. An approved departure label
(assets/data/federal-departure-labels.json, keyed by bioguideId) is shown verbatim; with
none, the page says only that the member served in the Congress.
"""
import datetime
import json
import os
import shutil

from lib.congress_session import congress_years
from lib.ga_legislator_pages import slugify  # the one slug rule (build_entity_pages mirrors it)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FROZEN_ROOT = "assets/data/federal-congresses"
DEFAULT_ROOT = os.path.join(REPO_ROOT, FROZEN_ROOT)
LABELS_PATH = os.path.join(REPO_ROOT, "assets", "data", "federal-departure-labels.json")
PERMALINK = "/us-congress/{}/"

# File names mirror the live files, so the page needs only a different root.
MANIFEST = "freeze.json"
MEMBERS = "current-members.json"
VOTES_INDEX = "federal-votes-index.json"
VOTES_KEYVOTES = "federal-votes-keyvotes.json"
VOTES_DIR = "federal-votes"
#: Absent from a freeze taken before the file existed; the page copes without it.
EN_BLOC = "federal-en-bloc-nominees.json"
UNITY = "federal-party-unity.json"
SPONSOR_INDEX = "federal-sponsorship-index.json"
SPONSOR_DIR = "federal-sponsorship"
CURATED = "curated-federal-bills.json"

#: Mid-term departures: federal-congresses/<slug>/departed/<bioguideId>/ (see snapshot_departed).
DEPARTED_DIR = "departed"
#: The Congress-wide files a page reads, copied into a departed member's snapshot as they
#: stood the day the departure was seen (EN_BLOC only when present).
SHARED_FILES = (VOTES_INDEX, VOTES_KEYVOTES, UNITY, SPONSOR_INDEX, CURATED, EN_BLOC)

OFFICE_END = "January 3, {}"  # a Congress's members' terms end at noon on 3 January
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def member_name(m):
    """"First Last" as the page builder derives it: firstName + lastName, else the
    "Last, First" `name` reversed."""
    n = " ".join(x for x in (m.get("firstName"), m.get("lastName")) if x)
    if n:
        return n
    t = m.get("name") or ""
    return " ".join(reversed([p.strip() for p in t.split(",")])) if "," in t else t


def chamber_of(m):
    """Chamber of the member's most recent term (terms run oldest -> newest)."""
    items = (m.get("terms") or {}).get("item") or []
    return (items[-1].get("chamber") or "") if items else ""


def is_senate(m):
    return "senate" in chamber_of(m).lower()


def federal_slug(m):
    """The slug rule of build_entity_pages.build_federal_legislators, before collisions."""
    anchor = "senate" if is_senate(m) else f"ga-{m.get('district')}"
    return slugify(member_name(m), anchor)


def federal_permalink(m):
    return PERMALINK.format(federal_slug(m))


def congress_slug_years(slug):
    """"119th" -> (2025, 2027): the years the Congress sits across, last year being the
    January the terms end."""
    n = int("".join(ch for ch in slug if ch.isdigit()))
    first, second = congress_years(n)
    return first, second + 1


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def departed_root(slug, bid):
    """The data root, relative to federal-congresses/, of a mid-term departure's snapshot."""
    return f"{slug}/{DEPARTED_DIR}/{bid}"


def load_frozen(root=DEFAULT_ROOT):
    """{slug: {"manifest": {...}, "members": {bioguideId: record}, "roots": {bioguideId: path},
    "departed": {bioguideId: snapshot manifest}}} for every frozen Congress under `root`
    (empty when there is none).

    A Congress's mid-term departures (federal-congresses/<slug>/departed/<bioguideId>/) are
    folded in: their record joins `members`, `roots` says where their page reads its files,
    and their URL joins the manifest's `urls`. A snapshot wins over the same member in a
    whole-Congress freeze: it is the later record. A Congress with departures but no freeze
    yet (the one sitting now) gets a manifest of its own carrying just those."""
    out = {}
    if not os.path.isdir(root):
        return out
    for slug in sorted(os.listdir(root)):
        mpath = os.path.join(root, slug, MANIFEST)
        rpath = os.path.join(root, slug, MEMBERS)
        if os.path.isfile(mpath) and os.path.isfile(rpath):
            members = _read(rpath).get("members") or []
            out[slug] = {"manifest": _read(mpath),
                         "members": {m["bioguideId"]: m for m in members if m.get("bioguideId")},
                         "roots": {}, "departed": {}}
        ddir = os.path.join(root, slug, DEPARTED_DIR)
        if not os.path.isdir(ddir):
            continue
        for bid in sorted(os.listdir(ddir)):
            smpath = os.path.join(ddir, bid, MANIFEST)
            srpath = os.path.join(ddir, bid, MEMBERS)
            if not (os.path.isfile(smpath) and os.path.isfile(srpath)):
                continue
            snap = _read(smpath)
            recs = [m for m in (_read(srpath).get("members") or []) if m.get("bioguideId") == bid]
            if not recs:
                continue
            entry = out.setdefault(slug, {
                "manifest": {"slug": slug, "congress": snap.get("congress"), "kind": "departed-only",
                             "frozenAt": snap.get("frozenAt"), "urls": {}},
                "members": {}, "roots": {}, "departed": {}})
            entry["manifest"] = dict(entry["manifest"],
                                     urls=dict(entry["manifest"].get("urls") or {},
                                               **(snap.get("urls") or {})))
            entry["members"][bid] = recs[0]
            entry["roots"][bid] = departed_root(slug, bid)
            entry["departed"][bid] = snap
    return out


def departed_ids(root, slug):
    """bioguideIds with a mid-term snapshot under root/<slug>/departed/."""
    ddir = os.path.join(root, slug, DEPARTED_DIR)
    if not os.path.isdir(ddir):
        return set()
    return {b for b in os.listdir(ddir) if os.path.isfile(os.path.join(ddir, b, MANIFEST))}


def snapshot_departed(record, slug, congress, data_dir, root=DEFAULT_ROOT, now=None):
    """Copy what a mid-term departure's page needs to root/<slug>/departed/<bioguideId>/,
    before the roster run drops them. Returns the snapshot's manifest, or None when one
    already exists (a snapshot is taken once and never rewritten).

    `record` is the member's COMMITTED roster record (committees, links and bio included);
    `data_dir` holds the live files. The Congress-wide files are copied as they stand that
    day, with the member's own vote and sponsorship slices. `detectedOn` is that day: the
    roster only says the member is no longer serving, not when they left."""
    bid = record["bioguideId"]
    dest = os.path.join(root, slug, DEPARTED_DIR, bid)
    if os.path.isfile(os.path.join(dest, MANIFEST)):
        return None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    tmp = dest + ".partial"
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    copied = []
    for name in SHARED_FILES:
        src = os.path.join(data_dir, name)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(tmp, name))
            copied.append(name)
    for sub in (VOTES_DIR, SPONSOR_DIR):
        src = os.path.join(data_dir, sub, f"{bid}.json")
        if os.path.isfile(src):
            os.makedirs(os.path.join(tmp, sub), exist_ok=True)
            shutil.copyfile(src, os.path.join(tmp, sub, f"{bid}.json"))
            copied.append(f"{sub}/{bid}.json")
    with open(os.path.join(tmp, MEMBERS), "w", encoding="utf-8") as f:
        json.dump({"metadata": {"congress": congress, "departed": True,
                                "generatedAt": record.get("dataUpdatedAt") or now.isoformat(),
                                "source": "Congress.gov API", "snapshotAt": now.isoformat()},
                   "members": [record]}, f, indent=2)
    manifest = {
        "congress": congress, "slug": slug, "kind": "departed", "frozenAt": now.isoformat(),
        "detectedOn": now.date().isoformat(), "members": [bid],
        "urls": {bid: federal_permalink(record)}, "files": sorted(copied),
        "note": "Mid-term departure: the member's record and page files as they stood the day "
                "the roster run first saw them no longer serving (scripts/lib/federal_pages.py).",
    }
    with open(os.path.join(tmp, MANIFEST), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    if os.path.isdir(dest):  # a half-written snapshot from an interrupted run
        shutil.rmtree(dest)
    os.replace(tmp, dest)
    return manifest


def sitting_ids(live_members):
    """bioguideIds the live roster currently lists as serving. A record flagged
    currentMember: false is NOT sitting, whatever else it carries."""
    return {m["bioguideId"] for m in live_members
            if m.get("bioguideId") and m.get("currentMember") is not False}


def former_records(live_members, frozen):
    """[(record, slug)]: every member of a frozen Congress who is not sitting, from the
    NEWEST Congress that holds them. Sorted by name, then id, for a stable page order."""
    sitting = sitting_ids(live_members)
    newest = {}
    for slug in sorted(frozen, key=lambda s: congress_slug_years(s)[0]):  # later overwrites
        for bid, rec in frozen[slug]["members"].items():
            if bid not in sitting:
                newest[bid] = (rec, slug)
    return [newest[b] for b in sorted(newest, key=lambda b: (member_name(newest[b][0]), b))]


def frozen_urls(frozen):
    """{bioguideId: permalink} every URL a frozen Congress promised, newest Congress wins.
    The manifest's `urls` is what was published at freeze time, so it is authoritative over
    a slug recomputed from a roster whose name may since have changed."""
    out = {}
    for slug in sorted(frozen, key=lambda s: congress_slug_years(s)[0]):
        out.update(frozen[slug]["manifest"].get("urls") or {})
    return out


def load_labels(path=LABELS_PATH):
    """{bioguideId: label record} from the APPROVED labels file; {} when absent or empty.
    Nothing here is drafted: only entries in this file are shown on a page."""
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return (json.load(f).get("labels")) or {}


def snapshot_departures(departed, committed, slug, congress, data_dir, root=DEFAULT_ROOT,
                        now=None):
    """Snapshot every GEORGIA member in `departed` (roster rows Congress.gov reports as no
    longer serving) from their committed record in `committed` ({bioguideId: record}).
    Returns [(bioguideId, "snapshot" | "already" | "not on the committed roster")].

    Called inside a Congress only: at a turnover the whole-Congress freeze covers everyone."""
    out = []
    for m in departed:
        if m.get("state") != "Georgia" or not m.get("bioguideId"):
            continue
        bid = m["bioguideId"]
        rec = committed.get(bid)
        if rec is None:  # never published, so there is no page to keep
            out.append((bid, "not on the committed roster"))
            continue
        made = snapshot_departed(rec, slug, congress, data_dir, root, now)
        out.append((bid, "snapshot" if made else "already"))
    return out


def long_date(iso):
    d = datetime.date.fromisoformat(iso[:10])
    return f"{_MONTHS[d.month - 1]} {d.day}, {d.year}"


def left_office_text(slug, snapshot=None, label=None):
    """When the member left office, as the page shows it. A whole-Congress member left at
    the end of the term; a mid-term departure on the date an approved label gives
    (`leftOffice`), else only "before" the day the roster run saw it: the roster does not
    say when they left."""
    if not snapshot:
        return term_end_text(slug)
    if label and label.get("leftOffice"):
        return label["leftOffice"]
    return f"before {long_date(snapshot['detectedOn'])}"


def departure_sentence(m, slug, label=None, left=None):
    """Fact and date only. Without an approved label the sentence says only that the member
    served in the Congress (and, for a mid-term departure, that they left office and when,
    as far as is known); the label, once approved, supplies the departure."""
    first, end = congress_slug_years(slug)
    where = ("the U.S. Senate" if is_senate(m)
             else f"the U.S. House, Georgia District {m.get('district')}")
    s = (f"Served in {where} in the {slug} Congress and left office {left}." if left
         else f"Served in {where} in the {slug} Congress ({first}–{end}).")
    if label:
        s += f" {label.rstrip('.')}."
    return s


def job_title(m):
    return "Former U.S. Senator" if is_senate(m) else "Former U.S. Representative"


def term_end_text(slug):
    return OFFICE_END.format(congress_slug_years(slug)[1])
