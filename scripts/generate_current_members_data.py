#!/usr/bin/env python3
"""
Generate current-members.json from Congress.gov API
"""

import json
import os
import sys
import time
import urllib.request
import urllib.error
from urllib.parse import quote
from datetime import datetime, timezone

from lib.http import fetch_bytes, fetch_json
from lib.atomic_io import write_json_atomic
from lib.congress_session import congress_ordinal, current_congress
from lib import federal_turnover as turnover
from lib import federal_pages
from lib.federal_sponsorship import (
    as_recent_sponsored, carriable, fetch_member_legislation, load_previous,
    most_recent, write_sponsorship_artifacts,
)

# Configuration
API_KEY = os.environ.get('CONGRESS_API_KEY')
BASE_URL = "https://api.congress.gov/v3"
OUTPUT_FILE = sys.argv[1] if len(sys.argv) > 1 else "assets/data/current-members.json"
LEGISLATORS_BASE = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main"

# The Congress that the per-member sponsorship record covers. Overridable so a
# session rollover is a workflow env change, not a code edit (CLAUDE.md:
# cycle-agnostic design).
CURRENT_CONGRESS = current_congress()

# Pause between the paginated sponsorship page fetches. Congress.gov documents a
# 5,000 requests/hour limit; a full run is ~542 roster/detail requests plus ~131
# sponsorship pages for the 16-member Georgia delegation, so ~13% of the hourly
# budget. The delay is politeness, not a necessity — at 0.2s it adds ~26s.
API_DELAY = float(os.environ.get('CONGRESS_API_DELAY', '0.2'))

# Collected during enrichment, written as index + per-member slices after the
# roster file. {bioguideId: {name, primary[], cosponsored[]}} — a member whose
# fetch failed is deliberately absent rather than present-and-empty.
SPONSORSHIP = {}
# The previous run's published record, read once in main() before anything is
# overwritten, so a member whose fetch fails today keeps yesterday's complete
# record instead of losing the tab (see lib/federal_sponsorship.carriable).
PREVIOUS = {'members': {}, 'slices': {}, 'fetchedAt': {}}
CARRIED = {}

def fetch_url(url, retries=3, backoff=5):
    """Fetch data from Congress.gov API with error handling.
    Retries on 429/5xx only — 4xx errors are non-retryable client errors.

    The retry logic that used to live here is now lib.http.fetch_json, which
    was promoted from this function: it was the one implementation in the repo
    that already matched the policy in CLAUDE.md. See
    CODEBASE-REVIEW-2026-08-18.md 2.4.
    """
    if 'api_key=' not in url:
        separator = '&' if '?' in url else '?'
        url = f"{url}{separator}api_key={API_KEY}"

    safe_url = url.replace(API_KEY, "***") if API_KEY else url
    print(f"Fetching: {safe_url[:100]}...")

    return fetch_json(url, headers={'Accept': 'application/json'},
                      retries=retries, backoff=backoff,
                      redact=API_KEY, label=safe_url)

def get_member_details(bioguideId):
    """Fetch detailed member data"""
    url = f"{BASE_URL}/member/{bioguideId}?format=json"
    data = fetch_url(url)
    if data and 'member' in data:
        return data['member']
    return None

def extract_leadership(member_data):
    """Extract leadership positions"""
    leadership = member_data.get('leadership', [])
    
    # Handle both list and dict with 'item' key
    if isinstance(leadership, dict):
        leadership = leadership.get('item', [])
    
    if not isinstance(leadership, list):
        leadership = [leadership] if leadership else []
    
    # Extract current leadership positions
    current_leadership = []
    for position in leadership:
        if isinstance(position, dict):
            # Only include positions explicitly marked as current
            if position.get('current') is True:
                current_leadership.append({
                    'title': position.get('type', position.get('title', 'Unknown')),
                    'congress': position.get('congress', ''),
                    'current': position.get('current', True)
                })
    
    return current_leadership

def fetch_yaml(url):
    """Fetch and parse a YAML file from a URL (no API key needed).

    Now retries via lib.http; previously a single transient failure fetching
    the congress-legislators YAML silently dropped that enrichment source.
    """
    # PyYAML is third-party: import it here, not at module level, so the
    # stdlib-only script tests (run-script-tests.yml) can import this module.
    import yaml
    print(f"Fetching YAML: {url}...")
    raw = fetch_bytes(url, label=url)
    if raw is None:
        return None
    try:
        return yaml.safe_load(raw.decode('utf-8'))
    except Exception as e:
        print(f"Error parsing YAML {url}: {e}")
        return None

def get_sponsorship(bioguideId, name):
    """Fetch this member's COMPLETE sponsored + cosponsored record for the current
    Congress. Returns (recentSponsored[], summary) and stashes the full lists in
    SPONSORSHIP for the slice writer.

    Replaces a single ``?limit=20`` page that was filtered to the current Congress
    *after* the fact — see lib/federal_sponsorship.py for why that both truncated
    and non-deterministically sampled the record. Pagination, the 429/5xx-only
    retry policy and the "a failed page discards the whole list" rule all live in
    that module and lib.http; this is just the per-member call site.
    """
    lists = {}
    for kind in ('sponsored', 'cosponsored'):
        rows = fetch_member_legislation(fetch_url, bioguideId, kind,
                                        CURRENT_CONGRESS, base_url=BASE_URL,
                                        delay=API_DELAY)
        if rows is None:
            prev = PREVIOUS['members'].get(bioguideId) or {}
            prev_slice = PREVIOUS['slices'].get(bioguideId)
            if carriable(prev.get('sponsorship'), prev_slice, CURRENT_CONGRESS):
                fetched_at = PREVIOUS['fetchedAt'].get(bioguideId)
                CARRIED[bioguideId] = {'slice': prev_slice, 'fetchedAt': fetched_at}
                print(f"  Warning: {name} ({bioguideId}) {kind} legislation unavailable "
                      f"— carrying forward the complete record fetched {fetched_at}")
                return list(prev.get('recentSponsored') or []), prev['sponsorship']
            print(f"  Warning: {name} ({bioguideId}) {kind} legislation unavailable "
                  f"— no sponsorship slice will be written for this member")
            return [], None
        lists[kind] = rows

    SPONSORSHIP[bioguideId] = {
        'name':        name,
        'primary':     lists['sponsored'],
        'cosponsored': lists['cosponsored'],
    }
    # Kept inline on the member: the counts (so the entity page can hide the tab
    # without fetching anything) and the 20 most recent sponsored bills, which the
    # sibling ga-federal-legislators dataset documents and republishes. The full
    # record goes to the slices, not into a file every visitor fetches.
    summary = {
        'congress':    CURRENT_CONGRESS,
        'sponsored':   len(lists['sponsored']),
        'cosponsored': len(lists['cosponsored']),
    }
    print(f"  {name}: {summary['sponsored']} sponsored, "
          f"{summary['cosponsored']} cosponsored in the {congress_ordinal(CURRENT_CONGRESS)}")
    recent = [as_recent_sponsored(b) for b in most_recent(lists['sponsored'], 20)]
    return recent, summary


def keep_stamps(members, committed_members):
    """Carry each unchanged member's committed dataUpdatedAt forward, in place."""
    old = {m.get('bioguideId'): m for m in committed_members}
    kept = 0
    for m in members:
        prev = old.get(m.get('bioguideId'))
        if not prev or not prev.get('dataUpdatedAt'):
            continue
        same = ({k: v for k, v in m.items() if k != 'dataUpdatedAt'} ==
                {k: v for k, v in prev.items() if k != 'dataUpdatedAt'})
        if same:
            m['dataUpdatedAt'] = prev['dataUpdatedAt']
            kept += 1
    print(f"dataUpdatedAt kept for {kept} unchanged members")
    return kept


def get_committee_memberships():
    """Fetch committee memberships from unitedstates/congress-legislators.
    Returns a dict keyed by bioguideId -> list of full committee names, or None when
    either YAML file could not be fetched (an outage, as distinct from a Congress
    whose committees are not assigned yet, which returns a sparse dict)."""

    # Build committee code -> name lookup (full committees only, not subcommittees)
    committees_data = fetch_yaml(f"{LEGISLATORS_BASE}/committees-current.yaml")
    if not committees_data:
        print("Warning: Could not fetch committees data")
        return None

    committees_lookup = {}
    for committee in committees_data:
        thomas_id = committee.get('thomas_id', '')
        name = committee.get('name', '')
        if thomas_id and name:
            committees_lookup[thomas_id] = name
    print(f"Loaded {len(committees_lookup)} committees")

    # Fetch membership: { committee_code: [ {bioguide, name, ...}, ... ] }
    membership_data = fetch_yaml(f"{LEGISLATORS_BASE}/committee-membership-current.yaml")
    if not membership_data:
        print("Warning: Could not fetch committee membership data")
        return None

    # Invert to bioguide -> [committee names]
    lookup = {}
    for code, members in membership_data.items():
        committee_name = committees_lookup.get(code)
        if not committee_name or not isinstance(members, list):
            continue
        for member in members:
            bioguide = member.get('bioguide', '')
            if not bioguide:
                continue
            if bioguide not in lookup:
                lookup[bioguide] = []
            if committee_name not in lookup[bioguide]:
                lookup[bioguide].append(committee_name)

    print(f"Built committee lookup for {len(lookup)} members")
    return lookup


def build_profile_enrichment():
    """Fetch congress-legislators id/bio + social-media YAML, keyed by bioguide.

    Returns {bioguide: {birthday, gender, externalLinks[], socialLinks[]}}, where
    each *Links entry is {"label", "url"} ready to render. congress-legislators
    is the canonical, public-domain (CC0) crosswalk of a member's identifiers
    across reference sites; the Congress.gov API carries none of these. Two
    separate YAML files:
      - legislators-current.yaml       id.{wikipedia,ballotpedia,opensecrets,
                                       govtrack}, bio.{birthday,gender}
      - legislators-social-media.yaml  social.{twitter,facebook,instagram,youtube*}

    Missing/failed fetches degrade to {} so the build never breaks on this
    optional enrichment; the caller only overwrites fields it actually got.
    """
    result = {}

    leg = fetch_yaml(f"{LEGISLATORS_BASE}/legislators-current.yaml")
    if leg:
        for person in leg:
            ids = person.get('id') or {}
            bio = person.get('bio') or {}
            bioguide = ids.get('bioguide')
            if not bioguide:
                continue
            links = []
            if ids.get('wikipedia'):
                slug = quote(ids['wikipedia'].replace(' ', '_'), safe='_()')
                links.append({'label': 'Wikipedia', 'url': f"https://en.wikipedia.org/wiki/{slug}"})
            if ids.get('ballotpedia'):
                slug = quote(ids['ballotpedia'].replace(' ', '_'), safe='_()')
                links.append({'label': 'Ballotpedia', 'url': f"https://ballotpedia.org/{slug}"})
            if ids.get('opensecrets'):
                links.append({'label': 'OpenSecrets',
                              'url': f"https://www.opensecrets.org/members-of-congress/summary?cid={ids['opensecrets']}"})
            if ids.get('govtrack'):
                links.append({'label': 'GovTrack',
                              'url': f"https://www.govtrack.us/congress/members/{ids['govtrack']}"})
            result[bioguide] = {
                'birthday': bio.get('birthday') or None,
                'gender': bio.get('gender') or None,
                'externalLinks': links,
            }
    else:
        print("Warning: legislators-current.yaml unavailable — profile links skipped")

    social = fetch_yaml(f"{LEGISLATORS_BASE}/legislators-social-media.yaml")
    if social:
        for person in social:
            ids = person.get('id') or {}
            bioguide = ids.get('bioguide')
            s = person.get('social') or {}
            if not bioguide:
                continue
            slinks = []
            if s.get('twitter'):
                slinks.append({'label': 'X (Twitter)', 'url': f"https://x.com/{s['twitter']}"})
            if s.get('facebook'):
                slinks.append({'label': 'Facebook', 'url': f"https://www.facebook.com/{s['facebook']}"})
            if s.get('instagram'):
                slinks.append({'label': 'Instagram', 'url': f"https://www.instagram.com/{s['instagram']}"})
            # Prefer the stable channel ID over the legacy /user/ vanity name.
            if s.get('youtube_id'):
                slinks.append({'label': 'YouTube', 'url': f"https://www.youtube.com/channel/{s['youtube_id']}"})
            elif s.get('youtube'):
                slinks.append({'label': 'YouTube', 'url': f"https://www.youtube.com/user/{s['youtube']}"})
            if slinks:
                result.setdefault(bioguide, {})['socialLinks'] = slinks
    else:
        print("Warning: legislators-social-media.yaml unavailable — social links skipped")

    return result


def enrich_member_data(bioguideId, basic_member):
    """Fetch and enrich member data. Returns (member, success)."""
    member_details = get_member_details(bioguideId)

    if not member_details:
        print(f"Warning: Could not fetch details for {bioguideId}, using basic data")
        basic_member['leadership'] = []
        basic_member['contactInfo'] = {}
        basic_member['officialWebsiteUrl'] = None
        basic_member['birthYear'] = None
        basic_member['currentMember'] = None
        basic_member['firstName'] = None
        basic_member['lastName'] = None
        basic_member['dataUpdatedAt'] = datetime.now(timezone.utc).isoformat()
        return basic_member, False

    basic_member['leadership'] = extract_leadership(member_details)
    basic_member['contactInfo'] = member_details.get('addressInformation', {})
    basic_member['officialWebsiteUrl'] = member_details.get('officialWebsiteUrl') or None
    basic_member['birthYear'] = member_details.get('birthYear') or None
    basic_member['currentMember'] = member_details.get('currentMember', False)
    basic_member['honorificName'] = member_details.get('honorificName', '')
    basic_member['firstName'] = member_details.get('firstName', '')
    basic_member['lastName'] = member_details.get('lastName', '')
    basic_member['sponsoredLegislation'] = member_details.get('sponsoredLegislation', {})
    basic_member['cosponsoredLegislation'] = member_details.get('cosponsoredLegislation', {})
    basic_member['dataUpdatedAt'] = datetime.now(timezone.utc).isoformat()

    # Sponsorship is fetched only for the Georgia delegation (16 members): doing it
    # nationally would be ~500 extra members' worth of paginated career lists, and
    # the delegation is the only scope the site renders. See CLAUDE.md.
    if basic_member.get('state') == 'Georgia':
        recent, summary = get_sponsorship(bioguideId, basic_member.get('name', bioguideId))
        basic_member['recentSponsored'] = recent
        basic_member['sponsorship'] = summary

    return basic_member, True

def get_current_members():
    """Fetch all current members of Congress using pagination (max limit=250)"""
    all_members = []
    url = f"{BASE_URL}/member?limit=250&offset=0&format=json"

    while url:
        data = fetch_url(url)

        if not data or 'members' not in data:
            print("Error: Could not fetch member list")
            return []

        members_data = data['members']
        if isinstance(members_data, list):
            page_members = members_data
        elif isinstance(members_data, dict):
            page_members = members_data.get('member', [])
            if not isinstance(page_members, list):
                page_members = [page_members] if page_members else []
        else:
            page_members = []

        all_members.extend(page_members)
        print(f"Fetched {len(page_members)} members (total so far: {len(all_members)})")

        # Follow pagination next link
        next_url = data.get('pagination', {}).get('next', '')
        if not next_url and isinstance(members_data, dict):
            next_url = members_data.get('next', '')
        url = next_url or None

    print(f"Found {len(all_members)} members total")

    # Filter to only current members
    current_year = datetime.now().year
    current_members = []
    for member in all_members:
        terms = member.get('terms', {}).get('item', [])
        if terms:
            has_current_term = any(
                term.get('endYear') is None or term.get('endYear', 0) >= current_year
                for term in terms
            )
            if has_current_term:
                current_members.append(member)

    print(f"Filtered to {len(current_members)} current members")
    return current_members

def _read_json(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def main():
    if not API_KEY:
        print("Error: CONGRESS_API_KEY environment variable not set")
        sys.exit(1)
    
    data_dir = os.path.dirname(OUTPUT_FILE) or '.'
    PREVIOUS['fetchedAt'], PREVIOUS['slices'] = load_previous(data_dir, CURRENT_CONGRESS)
    try:
        with open(OUTPUT_FILE, encoding='utf-8') as fh:
            PREVIOUS['members'] = {m.get('bioguideId'): m
                                   for m in (json.load(fh).get('members') or [])
                                   if m.get('bioguideId')}
    except (OSError, ValueError):
        PREVIOUS['members'] = {}

    # Is this a run inside a Congress, or the one that opens a new one? Decided from the
    # committed file's Congress against the date-derived one, never from a flag, so a
    # turnover cannot be skipped or forced by accident (lib/federal_turnover.py).
    committed_doc = _read_json(OUTPUT_FILE)
    committed_index = _read_json(os.path.join(data_dir, 'federal-sponsorship-index.json'))
    prev_congress = turnover.committed_congress(committed_doc, committed_index)
    run_kind = turnover.classify_run(prev_congress, CURRENT_CONGRESS)
    freeze_info = None
    if run_kind == turnover.REGRESSION:
        print(f"Error: the committed roster is for Congress {prev_congress}, newer than the "
              f"{CURRENT_CONGRESS} this run derives (CONGRESS override?). Refusing to write "
              f"an older Congress over a newer one.")
        sys.exit(1)
    if run_kind == turnover.TURNOVER:
        slug = congress_ordinal(prev_congress)
        print(f"TURNOVER: committed roster is the {slug} Congress, this run builds the "
              f"{congress_ordinal(CURRENT_CONGRESS)}.")
        if turnover.freeze_confirmed():
            freeze_info = {'confirmed': True, 'slug': slug}
            print(f"  {turnover.ENV_FREEZE_CONFIRMED} set: not checking for a final {slug} freeze.")
        else:
            problems = turnover.freeze_problems(prev_congress, committed_doc)
            if problems:
                print(f"Error: the {slug} Congress is not safely frozen, and this run would "
                      f"replace it in the published data/. Refusing to write:")
                for p in problems:
                    print(f"  - {p}")
                print(f"Run the freeze-federal-delegation workflow (slug {slug}, final=true; "
                      f"overwrite=true if it complains a final freeze exists), then re-run "
                      f"this job. See RECURRING-TASKS.md, federal turnover.")
                sys.exit(1)
            freeze_info = {'kind': 'final', 'slug': slug}
            print(f"  final {slug} freeze found and matches the committed delegation.")

    print("Fetching current Congress members...")
    members = get_current_members()
    
    if not members:
        print("Error: No members fetched")
        sys.exit(1)

    if run_kind == turnover.TURNOVER:
        verdict, why = turnover.early_window(members, CURRENT_CONGRESS,
                                             accept=turnover.accept_turnover())
        print(f"  {why}")
        if verdict == 'hold':
            print(f"::notice title=Federal roster held::{why}")
            return
        if verdict == 'fail':
            sys.exit(1)
    
    print("Enriching member data with leadership positions...")
    enriched_members = []
    enrichment_failures = 0
    for i, member in enumerate(members):
        bioguideId = member.get('bioguideId', '')
        print(f"  Processing {i+1}/{len(members)}: {member.get('name', 'Unknown')} ({bioguideId})")
        enriched_member, ok = enrich_member_data(bioguideId, member)
        enriched_members.append(enriched_member)
        if not ok:
            enrichment_failures += 1

        if (i + 1) % 5 == 0:
            print(f"  Progress: {i+1}/{len(members)} members processed")

    if enrichment_failures:
        print(f"Warning: {enrichment_failures}/{len(members)} member(s) failed detail enrichment (missing name/currentMember data)")
        failure_rate = enrichment_failures / len(members)
        if enrichment_failures > 5 and failure_rate > 0.05:
            print(f"Error: enrichment failure rate too high ({enrichment_failures}/{len(members)}, {failure_rate:.1%}) — likely an API outage. Not committing.")
            sys.exit(1)

    # Drop members Congress.gov reports as no longer serving.
    #
    # get_current_members() filters on term endYear >= current year, which correctly
    # keeps everyone whose term runs through this year but cannot catch a seat vacated
    # mid-term by death, resignation, or expulsion — those members keep an endYear of
    # the current year and were being published as sitting members.
    #
    # Only `is False` is dropped: enrich_member_data() sets currentMember to None when
    # the detail lookup fails, and an API hiccup must not silently delete a member.
    departed = [m for m in enriched_members if m.get('currentMember') is False]
    if departed:
        print(f"Removing {len(departed)} member(s) Congress.gov reports as no longer serving:")
        for m in departed:
            print(f"  - {m.get('name', 'Unknown')} ({m.get('state')}, {m.get('bioguideId')})")
        # Inside a Congress a large jump means the flag or the API changed, not that
        # Congress emptied out. At a turnover it is the expected shape, and the sanity
        # checks below (a full Georgia delegation, a plausible count) replace the limit.
        ok, why = turnover.departure_verdict(run_kind, len(departed))
        print(f"  {why}")
        if not ok:
            sys.exit(1)
        # A Georgia member leaving MID-TERM would take their page and vgId with them: no
        # freeze holds them yet, and the votes and sponsorship runs drop their files next.
        # Copy what their page needs first (lib/federal_pages.snapshot_departed); at a
        # turnover the outgoing Congress's freeze already covers everyone.
        if run_kind != turnover.TURNOVER:
            try:
                kept = federal_pages.snapshot_departures(
                    departed, PREVIOUS['members'], congress_ordinal(CURRENT_CONGRESS),
                    CURRENT_CONGRESS, data_dir,
                    os.path.join(data_dir, os.path.basename(federal_pages.FROZEN_ROOT)))
            except OSError as e:
                print(f"Error: could not snapshot a departing Georgia member ({e}). Not committing: "
                      f"dropping them now would lose their page.")
                sys.exit(1)
            for bid, what in kept:
                print(f"  Georgia departure {bid}: {what}")
        enriched_members = [m for m in enriched_members if m.get('currentMember') is not False]

    rollover = None
    if run_kind == turnover.TURNOVER:
        vacant = os.environ.get(turnover.ENV_GA_VACANT, '')
        errors = turnover.turnover_errors(enriched_members, CURRENT_CONGRESS, vacant)
        if errors:
            print("Error: the new Congress's roster failed its sanity checks. Not committing:")
            for e in errors:
                print(f"  - {e}")
            print("If a Georgia seat is genuinely vacant, name it in ga_vacant "
                  "(for example GA-13 or GA-S) and re-run.")
            sys.exit(1)
        rollover = turnover.rollover_stamp(
            prev_congress, CURRENT_CONGRESS, len(departed),
            len((committed_doc or {}).get('members') or []), len(enriched_members),
            turnover.new_term_share(enriched_members, CURRENT_CONGRESS), vacant, freeze_info)

    print("Fetching committee memberships...")
    committee_lookup = get_committee_memberships()
    committees_carried = False
    if committee_lookup is None:
        # A failed fetch used to blank `committees` for every member. Keep each
        # member's committed list instead, but only inside the same Congress: a new
        # Congress's assignments are not the old ones, so there it stays empty.
        committees_carried = True
        prior = {}
        if prev_congress == CURRENT_CONGRESS:
            prior = {m.get('bioguideId'): m.get('committees') or []
                     for m in (committed_doc or {}).get('members') or []}
        print(f"Committee fetch failed: keeping the committed lists for "
              f"{sum(1 for v in prior.values() if v)} members")
        committee_lookup = prior
    for member in enriched_members:
        member['committees'] = committee_lookup.get(member.get('bioguideId', ''), [])
    committees_count = sum(1 for m in enriched_members if m.get('committees'))
    print(f"Members with committee data: {committees_count}")

    # Enrich with congress-legislators reference links + biographical detail
    # (Wikipedia/Ballotpedia/OpenSecrets/GovTrack, full birthday, gender, socials).
    # Additive and optional: only fields actually returned are written, so a
    # failed fetch leaves members exactly as Congress.gov provided them.
    print("Enriching with congress-legislators profile links & bio...")
    profile_lookup = build_profile_enrichment()
    profile_matched = 0
    for member in enriched_members:
        e = profile_lookup.get(member.get('bioguideId', ''))
        if not e:
            continue
        profile_matched += 1
        if e.get('birthday'):
            member['birthday'] = e['birthday']
        if e.get('gender'):
            member['gender'] = e['gender']
        if e.get('externalLinks'):
            member['externalLinks'] = e['externalLinks']
        if e.get('socialLinks'):
            member['socialLinks'] = e['socialLinks']
    print(f"Members enriched with profile data: {profile_matched}/{len(enriched_members)}")

    # dataUpdatedAt is when a member's record last changed. Stamping every member
    # with the run time rewrote ~540 lines of this file every day even when nothing
    # else moved, so a record identical to its committed copy keeps the old stamp.
    keep_stamps(enriched_members, (committed_doc or {}).get('members') or [])

    # Create output structure
    generated_at = datetime.now(timezone.utc).isoformat()
    output_data = {
        'metadata': {
            'generatedAt': generated_at,
            'source': 'Congress.gov API',
            'count': len(enriched_members),
            'apiVersion': 'v3',
            'congress': CURRENT_CONGRESS,
            'enrichmentFailures': enrichment_failures,
            'committeesCarriedForward': committees_carried
        },
        'members': enriched_members
    }
    
    if rollover:
        output_data['metadata']['rollover'] = rollover

    # Ensure output directory exists (simple approach)
    try:
        os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
        print(f"Directory check passed for {OUTPUT_FILE}")
    except Exception as e:
        print(f"Directory creation error: {e}")
        sys.exit(1)
    
    # Write to file
    try:
        write_json_atomic(OUTPUT_FILE, output_data, indent=2)
        print(f"Successfully wrote {len(enriched_members)} members to {OUTPUT_FILE}")
    except Exception as e:
        print(f"Error writing file: {e}")
        sys.exit(1)
    
    # Sponsorship index + per-member slices. Written AFTER the roster file so a
    # failure here cannot cost us the roster refresh, and only for members still in
    # the published list — a member dropped as departed above must not keep a slice
    # that the (now absent) entity page would never retire.
    #
    # Deliberately not gated on "did anything change": the slice writer clears the
    # directory and rewrites, and the rows are sorted deterministically, so a quiet
    # day produces byte-identical files and an empty commit.
    sitting = {m.get('bioguideId') for m in enriched_members}
    publishable = {bid: rec for bid, rec in SPONSORSHIP.items() if bid in sitting}
    dropped = sorted(set(SPONSORSHIP) - sitting)
    if dropped:
        print(f"Skipping sponsorship slices for {len(dropped)} member(s) no longer "
              f"in the roster: {dropped}")
    carried = {bid: c for bid, c in CARRIED.items() if bid in sitting}
    if carried:
        print(f"Carrying forward the last complete sponsorship record for "
              f"{len(carried)} member(s) whose fetch failed: "
              + ", ".join(f"{bid} (fetched {c['fetchedAt']})" for bid, c in sorted(carried.items())))
    if publishable:
        try:
            write_sponsorship_artifacts(os.path.dirname(OUTPUT_FILE) or '.',
                                        CURRENT_CONGRESS, publishable,
                                        generated_at=generated_at, carried=carried)
        except Exception as e:
            print(f"Error writing sponsorship artifacts: {e}")
            sys.exit(1)
    else:
        # Every delegation fetch failed. The previous artifacts are still on disk
        # (atomic writes, and nothing was cleared), so the page keeps serving the
        # last good record; failing loudly is what stops that going unnoticed.
        print("Error: no sponsorship records fetched for the Georgia delegation "
              "— leaving the previous index/slices in place. Not committing.")
        sys.exit(1)

    # Print summary
    leadership_count = sum(1 for m in enriched_members if m.get('leadership'))
    print(f"Members with leadership positions: {leadership_count}")
    print(f"Members with committee data: {committees_count}")

if __name__ == '__main__':
    main()
