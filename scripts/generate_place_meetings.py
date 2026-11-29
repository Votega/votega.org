#!/usr/bin/env python3
"""Generate local-government public-meeting data from the places registry.

Reads _data/places.yml and, for each place that declares a `meetings` domain,
dispatches on the domain's `platform` to the matching adapter and writes
assets/data/local-<slug>-meetings.json:

    {
      "metadata": { generatedAt, source, sourceUrl, place, type, fips, count },
      "bodies":   [ "Board of Commissioners", ... ],
      "meetings": [ { body, date, id, title, agendaUrl, minutesUrl,
                      videoUrl, hasPreviousVersions }, ... ]
    }

The output schema is platform-agnostic: a CivicPlus Agenda Center and a CoreCode
PDF list both normalize to the shape above, so the /local/<slug>/ page never
knows which platform produced the data (see LOCAL-GOVERNMENT-IA.md). Only meeting
*links* are stored, never the PDFs — the committed JSON stays small.

Usage:
    python scripts/generate_place_meetings.py [--slug newton] [--registry PATH]

Exits non-zero if a place's meetings source cannot be fetched or parses to zero
meetings — refusing to overwrite good data with nothing. Other places still
succeed; failures are reported at the end.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone


sys.path.insert(0, os.path.dirname(__file__))
from lib.civicplus import fetch_agenda_center  # noqa: E402
from lib.corecode import fetch_council_meetings, DEFAULT_MEETINGS_PATH  # noqa: E402
from lib.civicclerk import fetch_civicclerk_meetings, portal_url  # noqa: E402
from lib.legistar import fetch_legistar_meetings, portal_url as legistar_portal  # noqa: E402
from lib.teammunicode import fetch_teammunicode_meetings  # noqa: E402
from lib.primegov import fetch_primegov_meetings  # noqa: E402
from lib.granicus import fetch_granicus_meetings  # noqa: E402
from lib.gwinnett import fetch_gwinnett_meetings  # noqa: E402
from lib.iqm2 import fetch_iqm2_meetings  # noqa: E402
from lib.municode import fetch_municode_meetings  # noqa: E402
from lib.agendapub import fetch_agendapub_meetings  # noqa: E402
from lib.agendaplus import fetch_agendaplus_meetings  # noqa: E402
from lib.revize import fetch_revize_meetings  # noqa: E402
from lib.pdflinks import fetch_pdflinks_meetings  # noqa: E402
from lib.wpmedia import fetch_wpmedia_meetings  # noqa: E402
from lib.wixtable import fetch_wixtable_meetings  # noqa: E402
from lib.wixbuttons import fetch_wixbuttons_meetings  # noqa: E402
from lib.weblink import fetch_weblink_meetings  # noqa: E402
from lib.htmltable import fetch_htmltable_meetings  # noqa: E402
from lib.sharepoint import fetch_sharepoint_meetings  # noqa: E402
from lib.nimblecal import fetch_nimblecal_meetings  # noqa: E402
from lib.packetarchive import fetch_packetarchive_meetings  # noqa: E402
from lib.drupalviews import fetch_drupalviews_meetings  # noqa: E402
from lib.civicplus_rss import supplement as rss_supplement  # noqa: E402
from lib.http import fetch_bytes  # noqa: E402
from lib.wpdatatables import fetch_wpdatatables_meetings  # noqa: E402
from lib.gdrive import fetch_gdrive_meetings  # noqa: E402
from lib.atomic_io import write_json_atomic  # noqa: E402
from lib.cfmagenda import fetch_cfmagenda_meetings  # noqa: E402
from lib.archive_merge import merge_archive, carry_forward_history  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_REGISTRY = os.path.join(ROOT, '_data', 'places.yml')
OUT_DIR = os.path.join(ROOT, 'assets', 'data')

# Platforms with a scraper adapter (see fetch_meetings' dispatch below).
ADAPTER_PLATFORMS = {'civicplus', 'corecode', 'civicclerk', 'legistar', 'teammunicode',
                     'primegov', 'granicus', 'gwinnett', 'iqm2', 'municode', 'agendapub',
                     'agendaplus', 'revize', 'gdrive', 'wpdatatables', 'pdflinks', 'wpmedia',
                     'wixtable', 'htmltable', 'sharepoint', 'nimblecal', 'packetarchive', 'drupalviews', 'cfmagenda',
                     'wixbuttons', 'weblink'}
# Platforms/markers we RECOGNIZE but have no scraper for — recorded on the place for
# provenance and skipped silently (the schedule / agendas_url still render, nothing
# is scraped): `unknown` (platform not yet identified) plus real but adapter-less
# systems, mostly bespoke CMSs that just list agenda PDFs (Wix, WordPress,
# GovernmentWindow). Add a value here to register it as a silent no-op;
# anything NOT in either set is treated as a typo and warned about.
# NOTE: `granicus` is NOT here — it has a ViewPublisher adapter (lib.granicus).
# `revize` is NOT here either — it now has a link-harvesting adapter (lib.revize)
# for the county Agendas & Minutes pages. A Granicus- or Revize-hosted site that is
# a truly bespoke CMS rather than one of those recognized surfaces should use
# `unknown`/`custom`.
# NOTE: `wordpress` stays here, but a WordPress site whose meetings are in a
# wpDataTables grid now has an adapter — use `wpdatatables` (lib.wpdatatables).
# `squarespace` and `sharepoint` name the MEETING surface, not the CMS behind
# it: LaFayette runs Revize but parks its agendas in a SharePoint folder, and
# Rossville's Squarespace page carries only the current month's packet. Both
# are client-rendered with no archive to walk, so there is nothing to scrape
# even though the surrounding CMS is one we otherwise handle.
NO_SCRAPER_PLATFORMS = {'unknown', 'custom', 'wix', 'wordpress',
                        'governmentwindow', 'squarespace'}


def load_registry(path):
    import yaml  # lazy: the offline test job installs no packages
    with open(path, encoding='utf-8') as f:
        data = yaml.safe_load(f)
    return data.get('places', []) if data else []


def _norm(name):
    return ' '.join((name or '').lower().split())


def fetch_meetings(cfg, previous=None):
    """Dispatch on platform. Returns (meetings, bodies_seen) or (None, None).
    `previous` is the last published meeting list, passed only to platforms that
    keep history the source itself discards (packetarchive)."""
    platform = cfg.get('platform')
    if platform == 'civicplus':
        # Only paginate history for the categories this place actually publishes —
        # the body_map match terms / include_bodies (None = paginate every category,
        # right for a body_label place that folds them all).
        only = None
        if cfg.get('body_map'):
            only = [str(r['match']) for r in cfg['body_map']]
        elif cfg.get('include_bodies'):
            only = list(cfg['include_bodies'])
        return fetch_agenda_center(cfg['base_url'].rstrip('/'),
                                   module_id=cfg.get('agenda_module_id', 65),
                                   only_bodies=only)
    if platform == 'corecode':
        return fetch_council_meetings(
            cfg['base_url'].rstrip('/'),
            path=cfg.get('meetings_path', DEFAULT_MEETINGS_PATH))
    if platform == 'civicclerk':
        return fetch_civicclerk_meetings(cfg['subdomain'])
    if platform == 'legistar':
        return fetch_legistar_meetings(cfg['client'],
                                       detail_links=bool(cfg.get('detail_links')),
                                       previous=previous)
    if platform == 'teammunicode':
        return fetch_teammunicode_meetings(cfg['base_url'].rstrip('/'),
                                           meetings_path=cfg.get('meetings_path', '/meetings'),
                                           max_pages=cfg.get('max_pages', 1))
    if platform == 'primegov':
        return fetch_primegov_meetings(cfg['base_url'].rstrip('/'))
    if platform == 'granicus':
        return fetch_granicus_meetings(cfg['agendas_url'], view_ids=cfg.get('view_ids'))
    if platform == 'gwinnett':
        return fetch_gwinnett_meetings(cfg['agendas_url'])
    if platform == 'iqm2':
        return fetch_iqm2_meetings(cfg['agendas_url'])
    if platform == 'municode':
        return fetch_municode_meetings(cfg['agendas_url'])
    if platform == 'agendapub':
        return fetch_agendapub_meetings(cfg['agendas_url'])
    if platform == 'agendaplus':
        return fetch_agendaplus_meetings(cfg['agendas_url'])
    if platform == 'revize':
        return fetch_revize_meetings(cfg['agendas_url'],
                                     base_url=cfg.get('base_url'),
                                     split_committees=bool(cfg.get('split_committees')))
    if platform == 'pdflinks':
        return fetch_pdflinks_meetings(cfg['agendas_url'],
                                       extra_urls=cfg.get('extra_urls'),
                                       body=cfg.get('body_label', 'Board of Commissioners'),
                                       year_from_order=bool(cfg.get('year_from_order')),
                                       heading_dates=bool(cfg.get('heading_dates')))
    if platform == 'wixtable':
        return fetch_wixtable_meetings(cfg['agendas_url'],
                                       body=cfg.get('body_label', 'Board of Commissioners'))
    if platform == 'wixbuttons':
        return fetch_wixbuttons_meetings(cfg['agendas_url'],
                                         body=cfg.get('body_label', 'Board of Commissioners'),
                                         since=cfg.get('since'), previous=previous)
    if platform == 'weblink':
        return fetch_weblink_meetings(cfg['base_url'], cfg['dbid'], cfg['log_name'],
                                      cfg['folder_id'],
                                      body=cfg.get('body_label', 'Board of Commissioners'),
                                      since=cfg.get('since'))
    if platform == 'nimblecal':
        return fetch_nimblecal_meetings(
            cfg['calendar_url'], base_url=cfg.get('base_url'),
            from_year=cfg.get('from_year', 2026),
            body_labels=cfg.get('body_labels'), exclude=cfg.get('exclude_calendars'),
            include=cfg.get('include_calendars'), minutes_url=cfg.get('minutes_url'),
            minutes_body=cfg.get('minutes_body', 'Board of Commissioners'))
    if platform == 'drupalviews':
        return fetch_drupalviews_meetings(
            cfg['agendas_url'], recent_url=cfg.get('recent_url'), body_paths=cfg.get('body_paths'),
            body=cfg.get('body_label', 'City Council'), pages=cfg.get('_saved_pages'),
            previous=previous)
    if platform == 'packetarchive':
        return fetch_packetarchive_meetings(
            cfg['agendas_url'], body=cfg.get('body_label', 'City Council'),
            meeting_nth=cfg.get('meeting_nth'), meeting_weekday=cfg.get('meeting_weekday'),
            previous=previous)
    if platform == 'htmltable':
        return fetch_htmltable_meetings(cfg['agendas_url'],
                                        body=cfg.get('body_label', 'Board of Commissioners'),
                                        all_tables=bool(cfg.get('all_tables')),
                                        since=cfg.get('since'),
                                        label_column=cfg.get('label_column'))
    if platform == 'sharepoint':
        return fetch_sharepoint_meetings(cfg['share_url'], cfg['agenda_folder'],
                                         cfg['minutes_folder'],
                                         body=cfg.get('body_label', 'City Council'))
    if platform == 'wpmedia':
        return fetch_wpmedia_meetings(cfg['base_url'], cfg.get('media_bodies'),
                                      terms=cfg.get('media_terms'))
    if platform == 'wpdatatables':
        return fetch_wpdatatables_meetings(cfg['agendas_url'],
                                           table_ids=cfg.get('table_ids'),
                                           body_label=cfg.get('body_label'))
    if platform == 'cfmagenda':
        return fetch_cfmagenda_meetings(cfg['agendas_url'])
    if platform == 'gdrive':
        return fetch_gdrive_meetings(cfg['folder_id'],
                                     body=cfg.get('body_label', 'City Council'))
    raise ValueError('unknown meetings platform %r' % platform)


def source_url(cfg):
    platform = cfg.get('platform')
    if platform == 'civicplus':
        return '%s/AgendaCenter' % cfg['base_url'].rstrip('/')
    if platform == 'corecode':
        return cfg['base_url'].rstrip('/') + cfg.get('meetings_path', DEFAULT_MEETINGS_PATH)
    if platform == 'civicclerk':
        return portal_url(cfg['subdomain'])
    if platform == 'legistar':
        return legistar_portal(cfg['client'])
    if platform == 'teammunicode':
        return cfg['base_url'].rstrip('/') + cfg.get('meetings_path', '/meetings')
    if platform == 'primegov':
        return cfg['base_url'].rstrip('/') + '/public/portal'
    if platform == 'granicus':
        return cfg['agendas_url']
    if platform == 'gwinnett':
        return cfg['agendas_url']
    if platform == 'iqm2':
        return cfg['agendas_url']
    if platform == 'municode':
        return cfg['agendas_url']
    if platform == 'agendapub':
        return cfg['agendas_url']
    if platform == 'agendaplus':
        return cfg['agendas_url']
    if platform == 'revize':
        return cfg['agendas_url']
    if platform == 'wpdatatables':
        return cfg['agendas_url']
    if platform == 'pdflinks':
        return cfg['agendas_url']
    if platform in ('wixtable', 'wixbuttons'):
        return cfg['agendas_url']
    if platform in ('htmltable', 'cfmagenda'):
        return cfg['agendas_url']
    if platform in ('packetarchive', 'drupalviews'):
        return cfg['agendas_url']
    if platform == 'nimblecal':
        return cfg['calendar_url']
    if platform == 'weblink':
        # The public auto-login: the only WebLink URL a visitor can open (see lib.weblink).
        from lib.weblink import login_url
        return login_url(cfg['base_url'], cfg['dbid'], cfg['log_name'])
    if platform == 'sharepoint':
        return cfg.get('agendas_url') or cfg['share_url']
    if platform == 'wpmedia':
        return cfg.get('agendas_url') or cfg['base_url']
    if platform == 'gdrive':
        # The friendly city page, not the raw Drive folder — it's the stable,
        # human-facing home for these documents.
        return cfg.get('agendas_url') or cfg.get('base_url')
    return cfg.get('base_url')


def scope_bodies(cfg, meetings, slug):
    """Narrow meetings to the bodies we publish, and optionally relabel them.

    Policy (see LOCAL-GOVERNMENT-IA.md): each county publishes its legislative and
    land-use bodies — the Board of Commissioners plus the Planning Commission and
    zoning boards, where rezonings and special-use permits (data centers, ware-
    houses, quarries, solar, etc.) are heard — and drops purely administrative
    bodies (Elections & Registration, Recreation, Solid Waste / utility
    authorities). Optional keys under domains.meetings:

      include_bodies  keep only meetings whose body contains one of these
                      (case-insensitive substring) — an allow-list.
      exclude_bodies  drop meetings whose body contains one of these.
      body_label      relabel every kept meeting to this single body name.
      body_map        ordered [{match, label}] rules for sources that store the
                      meeting *type* in the body field (Cobb, Douglas via
                      CivicClerk) rather than a clean body name: the first rule
                      whose `match` is a substring of the body wins and sets the
                      body to `label`; a meeting matching no rule is DROPPED
                      (so body_map is an allow-list + rename in one). When set,
                      body_map supersedes include/exclude/body_label.
      body_from       which field the include/exclude/body_map matching reads:
                      'body' (default) or 'title'. Some Agenda Centers group by
                      document TYPE ("Agendas"/"Minutes") so the real body is only
                      in the meeting title (Banks): body_from: title + a body_map
                      allow-list on the title keeps the Board of Commissioners and
                      drops Board of Elections etc. body_map still relabels `body`.

    Returns (meetings, bodies_seen) recomputed from the kept set.
    """
    field = cfg.get('body_from', 'body')
    def match_text(m):
        return (m.get(field) or '').lower()

    # A document-type-grouped Agenda Center (body_from: title) splits ONE meeting
    # across "Agendas"/"Minutes" panels; remember each row's source panel (its
    # pre-relabel body) so _merge_type_grouped can route its file correctly below.
    if field == 'title':
        for m in meetings:
            m['_panel'] = m.get('body') or ''

    body_map = cfg.get('body_map')
    if body_map:
        rules = [(str(r['match']).lower(), r['label']) for r in body_map]
        kept = []
        for m in meetings:
            b = match_text(m)
            for pat, label in rules:
                if pat in b:
                    m['body'] = label
                    kept.append(m)
                    break
            # a meeting matching no rule is dropped
        meetings = kept
    else:
        inc = [p.lower() for p in (cfg.get('include_bodies') or [])]
        exc = [p.lower() for p in (cfg.get('exclude_bodies') or [])]
        label = cfg.get('body_label')
        if inc or exc:
            def keep(m):
                b = match_text(m)
                if inc and not any(p in b for p in inc):
                    return False
                if exc and any(p in b for p in exc):
                    return False
                return True
            meetings = [m for m in meetings if keep(m)]
        if label:
            for m in meetings:
                m['body'] = label

    if field == 'title':
        meetings = _merge_type_grouped(meetings)

    bodies_seen = sorted({m['body'] for m in meetings})
    return meetings, bodies_seen


def drop_misfiled(cfg, meetings, slug):
    """Remove documents the SOURCE filed under the wrong meeting.

    A clerk can attach one body's agenda or minutes to another body's meeting row
    (Social Circle's portal lists the Development Authority's 2026-07-09 agenda and
    minutes under the 2026-07-02 Mayor and Council work session). Nothing in the
    listing says so, and every downstream reader would otherwise credit that body's
    actions to the wrong one, so a person records the case under
    domains.meetings.misfiled:

      misfiled:
        - meeting: "2674"           # the source's own meeting id
          url: "https://...ID=2136..."   # the exact document URL to drop
          note: "what the document really is, and how that was checked"

    Only an exact URL match on that meeting is removed, so the entry goes inert once
    the source fixes its link (reported, so it can be deleted). A past meeting left
    with no document is dropped, the same rule the adapters apply to a bare row."""
    rules = cfg.get('misfiled') or []
    if not rules:
        return meetings
    today = datetime.now(timezone.utc).date().isoformat()
    by_id = {str(m.get('id')): m for m in meetings}
    for r in rules:
        m = by_id.get(str(r.get('meeting')))
        hit = False
        for key in ('agendaUrl', 'minutesUrl', 'videoUrl'):
            if m and m.get(key) and m[key] == r.get('url'):
                m[key] = None
                hit = True
        print('  misfiled %s on meeting %s: %s' % (
            'document removed' if hit else 'rule no longer matches (delete it?)',
            r.get('meeting'), r.get('url')))
    kept = [m for m in meetings
            if m.get('agendaUrl') or m.get('minutesUrl') or m.get('videoUrl')
            or (m.get('date') or '') >= today]
    if len(kept) < len(meetings):
        print('  %d meeting(s) left with no document after misfiled removal, dropped'
              % (len(meetings) - len(kept)))
    return kept


def _merge_type_grouped(meetings):
    """Collapse rows for one meeting that a document-type-grouped Agenda Center
    split across "Agendas"/"Minutes" panels into a single record, routing each
    panel's file to agendaUrl / minutesUrl. Keyed by (date, normalized title);
    newest-first order is preserved. The internal `_panel` marker is dropped."""
    merged = {}
    order = []
    for m in meetings:
        key = (m.get('date'), _norm(m.get('title') or ''))
        tgt = merged.get(key)
        if tgt is None:
            tgt = {k: v for k, v in m.items() if k != '_panel'}
            tgt['agendaUrl'] = None
            tgt['minutesUrl'] = None
            merged[key] = tgt
            order.append(key)
        doc = m.get('agendaUrl') or m.get('minutesUrl')
        if 'minute' in (m.get('_panel') or '').lower():
            tgt['minutesUrl'] = tgt['minutesUrl'] or doc
        else:
            tgt['agendaUrl'] = tgt['agendaUrl'] or doc
        tgt['videoUrl'] = tgt.get('videoUrl') or m.get('videoUrl')
        tgt['hasPreviousVersions'] = tgt.get('hasPreviousVersions') or m.get('hasPreviousVersions')
    return [merged[k] for k in order]


def load_previous(slug):
    """The last published meeting list for a place, or [] (first run / unreadable)."""
    path = os.path.join(OUT_DIR, 'local-%s-meetings.json' % slug)
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('meetings') or []
    except (OSError, ValueError):
        return []


def rss_topup(place, cfg):
    """Add feed-announced agendas to the committed file. Returns the payload to write, or
    None when nothing was added (the file is then left untouched, like any blocked place).
    generatedAt is deliberately NOT refreshed: the full record is exactly as old as before,
    and the feed only added the newest items."""
    slug = place['slug']
    path = os.path.join(OUT_DIR, 'local-%s-meetings.json' % slug)
    try:
        with open(path, encoding='utf-8') as f:
            payload = json.load(f)
    except (OSError, ValueError):
        print('  ERROR: no committed file to top up for %s' % slug)
        return None
    raw = fetch_bytes(cfg['rss_url'], headers={'User-Agent': 'Mozilla/5.0 (votega.org meeting-list)'})
    if not raw:
        print('  ERROR: RSS feed for %s could not be read' % slug)
        return None
    try:
        meetings, added, skipped = rss_supplement(
            payload.get('meetings') or [], raw.decode('utf-8', 'replace'),
            cfg['base_url'], cfg.get('rss_bodies'))
    except ValueError as e:
        print('  ERROR: RSS feed for %s: %s' % (slug, e))
        return None
    for title, why in skipped:
        print('  feed item skipped (%s): %s' % (why, title))
    if not added:
        print('  RSS feed: nothing new for %s' % slug)
        return None
    print('  RSS feed: added %d meeting(s) for %s' % (len(added), slug))
    md = dict(payload.get('metadata') or {})
    md['count'] = len(meetings)
    md['supplementedAt'] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    md['supplementedFrom'] = cfg['rss_url']
    payload.update({'metadata': md, 'meetings': meetings,
                    'bodies': sorted({m['body'] for m in meetings})})
    return payload


def add_archive(cfg, meetings, slug):
    """Merge `domains.meetings.archive` (a second platform config) under the primary
    meetings. Its own body rules scope it; the primary wins any (date, body) overlap
    (lib/archive_merge.py). An archive that cannot be fetched carries the previous
    file's older history forward instead of dropping it."""
    acfg = cfg['archive']
    try:
        got, _ = fetch_meetings(acfg, previous=None)
    except (ValueError, KeyError) as e:
        print('  ERROR: bad archive config for %s: %s' % (slug, e))
        got = None
    if got:
        got, _ = scope_bodies(acfg, got, slug)
        # Two systems number meetings independently (both have a "58"); the enrichers
        # key sidecars by id, so namespace the archive's by its platform.
        for g_ in got:
            if g_.get('id'):
                g_['id'] = '%s:%s' % (acfg.get('platform'), g_['id'])
    if got:
        merged = merge_archive(meetings, got)
        print('  archive (%s): +%d meeting(s)' % (acfg.get('platform'), len(merged) - len(meetings)))
    else:
        old = carry_forward_history(meetings, load_previous(slug))
        print('  WARNING: archive source for %s unavailable; carrying %d earlier '
              'meeting(s) forward' % (slug, len(old)))
        merged = merge_archive(meetings, old)
    return merged, sorted({m['body'] for m in merged})


def build_place(place, saved_pages=None):
    """Fetch + normalize one place's meetings. Returns the output dict, or None."""
    slug = place['slug']
    cfg = (place.get('domains') or {}).get('meetings')
    if not cfg:
        return 'skip'  # place has no meetings domain — not an error
    platform = cfg.get('platform')
    if not platform or platform in NO_SCRAPER_PLATFORMS:
        # No platform = a schedule / agendas_url-only block; or a recognized
        # no-scraper platform (`unknown`, Revize, Wix, …). Either way there is
        # nothing to scrape — the schedule and agendas_url still render — so skip
        # silently (NOT an error). A value in neither set falls through to
        # fetch_meetings and is reported as an unknown platform.
        return 'skip'

    if saved_pages is not None:
        # Pages a person saved from a real browser, for a place whose origin blocks us.
        cfg = dict(cfg, _saved_pages=saved_pages)
    print('Fetching meetings for %s (%s)...' % (place['name'], cfg.get('platform')))
    try:
        meetings, bodies_seen = fetch_meetings(cfg, previous=load_previous(slug))
    except (ValueError, KeyError) as e:
        # Unknown platform or missing required key for this platform — a config
        # error in one place must not abort the whole weekly run for every other.
        print('  ERROR: bad meetings config for %s: %s' % (slug, e))
        return None

    if meetings is None and cfg.get('rss_url') and saved_pages is None:
        # The site blocks us but its RSS feed answers: top the committed file up with
        # whatever the feed announces, never replacing it (lib/civicplus_rss.py).
        return rss_topup(place, cfg)
    if meetings is None:
        print('  ERROR: could not fetch meetings source for %s' % slug)
        return None
    if not meetings:
        print('  ERROR: parsed zero meetings for %s (source markup may have changed)'
              % slug)
        return None

    meetings, bodies_seen = scope_bodies(cfg, meetings, slug)
    meetings = drop_misfiled(cfg, meetings, slug)
    bodies_seen = sorted({m['body'] for m in meetings})
    if meetings and cfg.get('archive'):
        meetings, bodies_seen = add_archive(cfg, meetings, slug)
    if not meetings:
        print('  ERROR: body filter for %s matched zero meetings — check '
              'include_bodies/exclude_bodies against the source' % slug)
        return None

    with_minutes = sum(1 for m in meetings if m['minutesUrl'])
    print('  %d meeting(s) across %d body(ies); %d with minutes'
          % (len(meetings), len(bodies_seen), with_minutes))

    expected = {_norm(b) for b in (cfg.get('bodies') or {})}
    present = {_norm(b) for b in bodies_seen}
    for missing in sorted(expected - present):
        print('  note: registry body not present on source: %s' % missing)

    return {
        'metadata': {
            'generatedAt': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'source': '%s (%s)' % (place['name'], cfg.get('platform')),
            'sourceUrl': source_url(cfg),
            'place': place['name'],
            'type': place.get('type'),
            'fips': place.get('fips'),
            'count': len(meetings),
        },
        'bodies': bodies_seen,
        'meetings': meetings,
    }


def write_place(slug, payload):
    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, 'local-%s-meetings.json' % slug)
    write_json_atomic(out_path, payload, separators=(',', ':'))
    print('  Wrote %s' % out_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--slug', help='only build this place (default: all in registry)')
    ap.add_argument('--registry', default=DEFAULT_REGISTRY)
    ap.add_argument('--strict', action='store_true',
                    help='exit non-zero if any place failed (default: warn and continue, '
                         'so one broken/transiently-down source does not block committing '
                         'every other place\'s good data)')
    ap.add_argument('--from-file', action='append', metavar='HTML',
                    help='build --slug from page(s) saved in a browser instead of fetching '
                         '(for a bot-protected place; repeatable). Earlier records are kept.')
    args = ap.parse_args()
    if args.from_file and not args.slug:
        sys.exit('--from-file needs --slug')

    places = load_registry(args.registry)
    if args.slug:
        places = [p for p in places if p['slug'] == args.slug]
        if not places:
            sys.exit('No place with slug %r in %s' % (args.slug, args.registry))

    failed = []
    blocked = []
    built = 0
    for place in places:
        saved = None
        if args.from_file:
            base = ((place.get('domains') or {}).get('meetings') or {}).get('agendas_url')
            saved = []
            for path in args.from_file:
                with open(path, 'rb') as f:
                    saved.append((base, f.read().decode('utf-8', 'replace')))
        payload = build_place(place, saved_pages=saved)
        if payload == 'skip':
            continue
        if payload is None:
            # A place whose origin blocks non-browser clients outright (Cloudflare
            # bot protection; see the registry's bot_protected note) fails every run
            # until a human gets us allowlisted. Report it separately so the run
            # annotation does not read as a scraper regression someone should debug.
            cfg = (place.get('domains') or {}).get('meetings') or {}
            (blocked if cfg.get('bot_protected') else failed).append(place['slug'])
            continue
        write_place(place['slug'], payload)  # good ones are written as we go
        built += 1

    print('Done (%d place(s) with meetings, %d failed, %d bot-blocked).'
          % (built, len(failed), len(blocked)))
    if blocked:
        print('NOTE: %d place(s) left unchanged - origin blocks non-browser '
              'clients (bot_protected): %s' % (len(blocked), ', '.join(blocked)))
    if failed:
        msg = '%d place(s) failed to scrape and were left unchanged: %s' % (
            len(failed), ', '.join(failed))
        # GitHub Actions annotation — surfaces prominently on the run without
        # failing the job, so the good data still commits. validate_place_meetings.py
        # is the hard guard on the committed JSONs (staleness / dead links / zero).
        print('::warning::%s' % msg)
        print('WARNING: %s' % msg, file=sys.stderr)
        if args.strict:
            sys.exit('FAILED (strict): %s' % ', '.join(failed))


if __name__ == '__main__':
    main()
