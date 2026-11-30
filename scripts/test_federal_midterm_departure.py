#!/usr/bin/env python3
"""A Georgia member of Congress who leaves MID-TERM keeps their page and their files.

Simulates a resignation inside the 120th Congress, end to end and offline:
  1. the daily roster run sees them no longer serving and snapshots their committed record
     and page files to federal-congresses/120th/departed/<id>/ (snapshot_departures);
  2. load_frozen folds the snapshot into the 120th, which has no freeze yet;
  3. the page builder builds their former page at their URL, reading the snapshot through
     `frozenRoot`, saying when they left office as far as is known;
  4. a later freeze of the 120th (the live roster no longer lists them) does not count their
     URL as dropped, because the snapshot keeps it;
  5. a snapshot is taken once: a second run, a non-Georgia member, a member never published,
     and a turnover run do not write one.

Usage: python scripts/test_federal_midterm_departure.py   (no network; exit 0 ok, 1 on failure)
"""
import datetime
import json
import os
import re
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import yaml  # noqa: F401
except ImportError:  # run-script-tests.yml installs no pip packages; this path never calls yaml
    sys.modules["yaml"] = types.ModuleType("yaml")

import build_entity_pages as B  # noqa: E402
import freeze_federal_congress as F  # noqa: E402
from lib import federal_pages as fedp  # noqa: E402

failures = []
NOW = datetime.datetime(2027, 6, 15, 12, 0, tzinfo=datetime.timezone.utc)


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


def member(bid, first, last, district=None, chamber="House of Representatives", state="Georgia", **kw):
    m = {"bioguideId": bid, "firstName": first, "lastName": last, "name": f"{last}, {first}",
         "state": state, "district": district, "partyName": "Republican",
         "terms": {"item": [{"chamber": chamber, "startYear": 2023}]},
         "officialWebsiteUrl": "https://example.house.gov"}
    m.update(kw)
    return m


def write(root, rel, doc):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)


RESIGNS = member("R000001", "Rae", "Resigns", 4, committees=[{"name": "Armed Services"}])
STAYS = member("S000002", "Sam", "Stays", 5)
OHIO = member("O000003", "Oz", "Ohio", 2, state="Ohio")


def live_dir(members, congress=120):
    """The live data files the day the resignation is seen (the departed row still in them)."""
    d = tempfile.mkdtemp()
    write(d, "current-members.json", {"metadata": {"congress": congress,
                                                   "generatedAt": "2027-06-14T00:00:00+00:00"},
                                      "members": members})
    meta = {"congress": congress, "generatedAt": "2027-06-14T01:00:00+00:00", "totalVotes": 3}
    write(d, "federal-votes-index.json", {"metadata": meta, "voteIds": [], "rows": []})
    write(d, "federal-votes-keyvotes.json", {"metadata": meta, "voteIds": [], "rows": []})
    write(d, "federal-party-unity.json", {"metadata": meta, "members": {}})
    write(d, "federal-sponsorship-index.json",
          {"metadata": {"congress": congress, "totalSponsored": 1, "totalCosponsored": 1,
                        "generatedAt": "2027-06-14T02:00:00+00:00"},
           "members": {m["bioguideId"]: [1, 1] for m in members if m["state"] == "Georgia"}})
    write(d, "curated-federal-bills.json", [])
    for m in members:
        if m["state"] == "Georgia":
            b = m["bioguideId"]
            write(d, f"federal-votes/{b}.json", {"bioguideId": b, "compact": {"0": "Y"}})
            write(d, f"federal-sponsorship/{b}.json", {"bioguideId": b, "congress": congress, "primary": []})
    return d


def test_roster_run_snapshots_a_georgia_departure_once():
    d = live_dir([RESIGNS, STAYS, OHIO])
    root = os.path.join(d, "federal-congresses")
    gone = [dict(RESIGNS, currentMember=False), dict(OHIO, currentMember=False),
            member("N000009", "Nev", "Published", 9, currentMember=False)]
    committed = {m["bioguideId"]: m for m in (RESIGNS, STAYS, OHIO)}
    out = fedp.snapshot_departures(gone, committed, "120th", 120, d, root, now=NOW)
    check("Georgia departure snapshotted; Ohio ignored; an unpublished member noted",
          out, [("R000001", "snapshot"), ("N000009", "not on the committed roster")])
    snap = os.path.join(root, "120th", "departed", "R000001")
    files = sorted(os.path.relpath(os.path.join(a, f), snap).replace(os.sep, "/")
                   for a, _, fs in os.walk(snap) for f in fs)
    check("snapshot holds the page's files", files, [
        "curated-federal-bills.json", "current-members.json", "federal-party-unity.json",
        "federal-sponsorship-index.json", "federal-sponsorship/R000001.json",
        "federal-votes-index.json", "federal-votes-keyvotes.json", "federal-votes/R000001.json",
        "freeze.json"])
    rec = json.load(open(os.path.join(snap, "current-members.json"), encoding="utf-8"))
    check("the COMMITTED record is kept (committees and all)",
          rec["members"][0]["committees"], [{"name": "Armed Services"}])
    man = json.load(open(os.path.join(snap, "freeze.json"), encoding="utf-8"))
    check("manifest", (man["kind"], man["slug"], man["detectedOn"], man["urls"]),
          ("departed", "120th", "2027-06-15", {"R000001": "/us-congress/rae-resigns-ga-4/"}))
    again = fedp.snapshot_departures(gone[:1], committed, "120th", 120, d, root, now=NOW)
    check("a second run does not rewrite it", again, [("R000001", "already")])
    check("no partial directory left behind",
          os.listdir(os.path.join(root, "120th", "departed")), ["R000001"])
    return d


def test_load_frozen_folds_the_snapshot_into_an_unfrozen_congress():
    d = test_roster_run_snapshots_a_georgia_departure_once()
    frozen = fedp.load_frozen(os.path.join(d, "federal-congresses"))
    c = frozen.get("120th") or {}
    check("the 120th exists with no freeze of its own", (c.get("manifest") or {}).get("kind"),
          "departed-only")
    check("its member and data root", (sorted(c["members"]), c["roots"]),
          (["R000001"], {"R000001": "120th/departed/R000001"}))
    check("the promised URL", fedp.frozen_urls(frozen), {"R000001": "/us-congress/rae-resigns-ga-4/"})
    former = fedp.former_records([STAYS], frozen)
    check("former once off the live roster", [(r["bioguideId"], s) for r, s in former],
          [("R000001", "120th")])


def build_pages(src_dir, live):
    records = [{"category": "U.S. Congress", "title": f"{m['lastName']}, {m['firstName']}",
                "desc": f"{m['terms']['item'][-1]['chamber']}, Georgia",
                "url": f"member.html?bioguideId={m['bioguideId']}"} for m in live]
    pages = {}
    saved = (B.SRC_DIR, B.write_page, B.add_card, B.resolve_lastmod, B._DIRECTORY[:])
    B.SRC_DIR = src_dir
    B.write_page = lambda sub, slug, fm, body: pages.__setitem__(slug, (fm, body))
    B.add_card = lambda *a, **k: None
    B.resolve_lastmod = lambda *a, **k: "2000-01-01"
    B._DIRECTORY[:] = []
    try:
        B.build_federal_legislators(records, {}, {}, {})
    finally:
        B.SRC_DIR, B.write_page, B.add_card, B.resolve_lastmod = saved[:4]
        B._DIRECTORY[:] = saved[4]
    return pages


def test_page_builder_builds_the_former_page_from_the_snapshot():
    d = test_roster_run_snapshots_a_georgia_departure_once()
    # The next day: the roster no longer lists them.
    write(d, "current-members.json", {"metadata": {"congress": 120}, "members": [STAYS, OHIO]})
    pages = build_pages(d, [STAYS])
    check("former page at their URL", "rae-resigns-ga-4" in pages, True)
    fm, body = pages["rae-resigns-ga-4"]
    ve = json.loads(re.search(r"window\.VOTEGA_ENTITY = (\{.*?\});</script>", body).group(1))
    check("reads its files from the snapshot",
          (ve["frozen"], ve.get("frozenRoot")), ("120th", "120th/departed/R000001"))
    check("left office: as far as is known", ve["former"]["leftOffice"], "before June 15, 2027")
    banner = re.search(r'<p class="former-member-banner">.*?</p>', body, re.S).group(0)
    check("banner says they left office, not that they served the whole term",
          "and left office before June 15, 2027." in banner and "(2027–2029)" not in banner, True)
    check("entity carries the same date", fm["entity"]["former"]["leftOffice"], "before June 15, 2027")

    # An approved label with the real date replaces "before ...".
    write(d, "federal-departure-labels.json", {"labels": {"R000001": {
        "label": "Resigned June 10, 2027", "leftOffice": "June 10, 2027"}}})
    fm, body = build_pages(d, [STAYS])["rae-resigns-ga-4"]
    check("an approved label's date is used", fm["entity"]["former"]["leftOffice"], "June 10, 2027")


def test_a_later_freeze_keeps_the_departed_url():
    d = live_dir([RESIGNS, STAYS])
    out = tempfile.mkdtemp()
    F.freeze("120th", d, out)  # a provisional freeze while they still served
    fedp.snapshot_departures([dict(RESIGNS, currentMember=False)], {"R000001": RESIGNS},
                             "120th", 120, d, out, now=NOW)
    d2 = live_dir([STAYS])  # the live roster after they left
    try:
        F.freeze("120th", d2, out)
        ok = True
    except F.FreezeError as e:
        print("   ", e)
        ok = False
    check("re-freezing without them is not a dropped URL (the snapshot keeps it)", ok, True)
    frozen = fedp.load_frozen(out)
    check("the snapshot still wins for them", frozen["120th"]["roots"], {"R000001": "120th/departed/R000001"})
    check("and the URL stays promised", fedp.frozen_urls(frozen).get("R000001"),
          "/us-congress/rae-resigns-ga-4/")

    d3, out3 = live_dir([RESIGNS, STAYS]), tempfile.mkdtemp()
    F.freeze("120th", d3, out3)
    try:
        F.freeze("120th", live_dir([STAYS]), out3)
        refused = False
    except F.FreezeError:
        refused = True
    check("without a snapshot, dropping them is still refused", refused, True)


def test_roster_run_wires_the_snapshot_in():
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "generate_current_members_data.py"), encoding="utf-8").read()
    check("the roster run snapshots before dropping, inside a Congress only",
          "if run_kind != turnover.TURNOVER:" in src and "snapshot_departures(" in src
          and src.index("snapshot_departures(") < src.index(
              "enriched_members = [m for m in enriched_members if m.get('currentMember') is not False]"),
          True)
    wf = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           ".github", "workflows", "update-current-members.yml"), encoding="utf-8").read()
    check("the roster workflow commits the snapshot", "assets/data/federal-congresses" in wf, True)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            print(name)
            fn()
    print()
    if failures:
        print(f"FAILED: {len(failures)}")
        sys.exit(1)
    print("all passed")
