#!/usr/bin/env python3
"""Build the precinct dot map's data file for a general election (assets/data/<key>-precinct-map.json).

One dot per precinct: its location is the centroid of the precinct in the Reapportionment Office's statewide
precinct file, and it carries that precinct's certified Republican and Democratic votes in each mapped race,
plus ballots cast and registered voters. The map itself is _includes/precinct-map.html.

Two steps, because the fetch takes a few minutes and the build should be rerunnable offline:

  python scripts/build_precinct_map.py fetch   # GA SoS results API -> data-inputs/<cache>, ~700 requests
  python scripts/build_precinct_map.py build   # cache + precinct polygons -> assets/data/<key>-precinct-map.json

Sources:
  * Votes, ballots cast, registered voters: Georgia Secretary of State, results.sos.ga.gov (Enhanced Voting),
    one county `/data` call for the turnout table and one `/data/ballot-item/<id>` call per mapped race for
    its precinct breakdown. Public record.
  * Precinct locations: data-inputs/precincts-2024/ (Reapportionment Office 2024 statewide precinct file,
    see data-inputs/README.md). Precincts created or renamed since that file are left off the map and
    counted in the output's `unplaced` block; their votes stay in the race totals.
  * Check: the Redistricting Data Hub's precinct file for the same election (`--rdh`), when present, must
    agree with every precinct count exactly. It is used only as a check: the RDH terms bar redistributing
    their data, so none of it is written to the output.

The build exits 1 (writing nothing) if the precinct counts do not add up to the certified statewide and
district totals in _data/election_results/<key>-results.json, or disagree with the RDH file.
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import zipfile
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.atomic_io import write_json_atomic  # noqa: E402
from lib.http import fetch_json  # noqa: E402
from lib.precinct_match import match_county, norm  # noqa: E402
from lib.shapefile_lite import read_polygons  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = 'https://results.sos.ga.gov/results/public/api/elections'

ELECTIONS = {
    'ga-general-2026': {
        'slug': '11032026GeneralAndSpecialElection',
        'label': 'November 3, 2026 general election',
        'raw_zip': 'data-inputs/sos-results-2026-general/raw.zip',     # county /data files (the county list)
        'cache': 'data-inputs/sos-results-2026-general/precinct-results.json',
        'rdh': 'data-inputs/rdh-2026-general/ga_2026_gen_prec.csv',
        'polygons': 'data-inputs/precincts-2024/extracted/GaPrec_2024-Website-Shapefile',
        'polygons_label': 'Georgia Legislative and Congressional Reapportionment Office, 2024 statewide precinct file',
    },
}

#: Races on the map: cache title -> map key. US House districts are 'ush<N>'.
STATEWIDE = {'Governor': 'gov', 'Lieutenant Governor': 'ltgov', 'US Senate': 'ussen'}
HOUSE_RE = re.compile(r'^US House of Representatives - District (\d+)$')
MIN_PLACED_SHARE = 0.90     # of each race's votes; below this the boundary file is too stale to publish


def race_title(raw):
    """Gwinnett titles some races in two languages: 'US House ... - District 4/ Para la Cámara ...'."""
    return raw.split('/')[0].strip()


def race_key(title):
    if title in STATEWIDE:
        return STATEWIDE[title]
    m = HOUSE_RE.match(title)
    return f'ush{int(m.group(1))}' if m else None


PARTIES = {'REP': 'R', 'REPUBLICAN': 'R', 'DEM': 'D', 'DEMOCRAT': 'D', 'DEMOCRATIC': 'D'}


def party_of(option):
    """'R' / 'D' / 'O'. Counties differ: 'Rep' in most, 'REP' in Bryan, and the party block is missing on a
    few records, where the candidate name still ends '(Rep)'."""
    abbr = ((option.get('party') or {}).get('abbreviation') or '').strip().upper()
    if abbr not in PARTIES:
        m = re.search(r'\((Rep|Dem)\)\s*$', option['name'][0]['text'], re.I)
        abbr = m.group(1).upper() if m else abbr
    return PARTIES.get(abbr, 'O')


def clean_name(text):
    """'Austin Scott (I) (Rep)' -> 'Austin Scott'."""
    text = re.sub(r'\s*\((Rep|Dem|Lib|Ind|Grn)\)\s*$', '', text)
    return re.sub(r'\s*\(I\)\s*$', '', text).strip()


# ---------------------------------------------------------------- fetch

def fetch(cfg):
    z = zipfile.ZipFile(os.path.join(ROOT, cfg['raw_zip']))
    out = {'source': f"{API}/<county>/{cfg['slug']}", 'fetchedAt': dt.datetime.now(dt.timezone.utc).isoformat(),
           'counties': {}}
    failures = []
    for n, fn in enumerate(sorted(z.namelist()), 1):
        short = fn[:-5]
        county = fetch_json(f"{API}/{short}/{cfg['slug']}/data", label=short)
        if county is None:
            failures.append((short, '/data'))
            continue
        rec = {'name': county['jurisdiction']['name'][0]['text'],
               'turnout': {t['precinctName']: {'ballots': t['ballotsCast'], 'registered': t['voterRegistration']}
                           for t in county['voterTurnout']},
               'contests': {}}
        for item in county['ballotItems']:
            title = race_title(item['name'][0]['text'])
            if not race_key(title):
                continue
            r = fetch_json(f"{API}/{short}/{cfg['slug']}/data/ballot-item/{item['id']}", label=f'{short} {title}')
            bi = (r or {}).get('ballotItemWithBreakdown') or r
            if not bi:
                failures.append((short, title))
                continue
            opts = bi['summaryResults']['ballotOptions']
            cands = [{'name': clean_name(o['name'][0]['text']), 'party': party_of(o), 'votes': o['voteCount']} for o in opts]
            ids = [o['id'] for o in opts]
            precincts = {}
            for br in bi.get('breakdownResults') or []:
                by_id = {o['id']: o['voteCount'] for o in br['ballotOptions']}
                precincts[br['precinct']['name'][0]['text']] = [by_id.get(i) for i in ids]
            rec['contests'][title] = {'candidates': cands, 'precincts': precincts}
            time.sleep(0.25)
        out['counties'][short] = rec
        print(f'{n:3d} {short}: {", ".join(rec["contests"])}', flush=True)
    if failures:
        sys.exit(f'Fetch failed for {len(failures)} items, cache not written: {failures[:10]}')
    write_json_atomic(os.path.join(ROOT, cfg['cache']), out)
    print('wrote', cfg['cache'])


# ---------------------------------------------------------------- build

def fit_projection(polys_by_county, basemap):
    """Least-squares lon/lat -> basemap viewBox fit on each county's bounding box (both sides).

    assets/data/ga-counties.json was projected from a Census county file whose exact bounds are not kept,
    so rather than re-deriving its projection we fit x = a*lon + b, y = c*lat + d to the county boxes.
    """
    def path_bbox(d):
        xy = [tuple(map(float, m)) for m in re.findall(r'([-\d.]+)[ ,]([-\d.]+)', d)]
        return min(p[0] for p in xy), max(p[0] for p in xy), min(p[1] for p in xy), max(p[1] for p in xy)

    boxes = {c['name'].upper(): path_bbox(c['d']) for c in basemap['counties']}
    xs, ys = [], []
    for name, polys in polys_by_county.items():
        if name not in boxes:
            continue
        pts = [p for poly in polys for ring in poly['rings'] for p in ring]
        b = boxes[name]
        xs += [(min(p[0] for p in pts), b[0]), (max(p[0] for p in pts), b[1])]
        ys += [(max(p[1] for p in pts), b[2]), (min(p[1] for p in pts), b[3])]

    def fit(pairs):
        n, sx, sy = len(pairs), sum(a for a, _ in pairs), sum(b for _, b in pairs)
        sxx, sxy = sum(a * a for a, _ in pairs), sum(a * b for a, b in pairs)
        m = (n * sxy - sx * sy) / (n * sxx - sx * sx)
        return m, (sy - m * sx) / n

    (ax, bx), (ay, by) = fit(xs), fit(ys)
    resid = sorted([abs(ax * a + bx - b) for a, b in xs] + [abs(ay * a + by - b) for a, b in ys])
    median = resid[len(resid) // 2]
    if median > 1.0:
        sys.exit(f'Projection fit is off (median county-edge error {median:.2f} viewBox units); not writing.')
    print(f'projection fit: median county-edge error {median:.2f}, p95 {resid[int(len(resid) * .95)]:.2f} viewBox units')
    return lambda lon, lat: (round(ax * lon + bx, 1), round(ay * lat + by, 1))   # 0.1 of a 600-unit map is plenty


def certified_totals(key):
    """{race key: {'R': votes, 'D': votes}} from the site's certified results file."""
    path = os.path.join(ROOT, '_data', 'election_results', f'{key}-results.json')
    sections = json.load(open(path, encoding='utf-8'))
    out = {}
    for sec in sections:
        for race in sec.get('races', []):
            office = race['office']
            k = STATEWIDE.get(office) if sec['id'] == 'statewide' else None
            if sec['id'] == 'us-house':
                m = re.match(r'District (\d+)$', office)
                k = f'ush{int(m.group(1))}' if m else None
            if not k:
                continue
            tot = Counter()
            for c in race['contests'][0]['candidates']:
                p = re.search(r'\((Rep|Dem)\)\s*$', c['name'])
                tot[{'Rep': 'R', 'Dem': 'D'}.get(p.group(1) if p else '', 'O')] += c['votes']
            out[k] = tot
    return out


def rdh_check(path, results, blanks=()):
    """Compare every precinct's R/D count with the Redistricting Data Hub file. Returns a list of problems."""
    readme = os.path.join(os.path.dirname(path), 'README.txt')
    desc = {}
    for line in open(readme, encoding='utf-8'):
        m = re.match(r'^(G\w+)\s+(.+?)-:-(\w+)-:-', line)
        if m:
            desc[m.group(1)] = (race_title(m.group(2)), {'REP': 'R', 'DEM': 'D'}.get(m.group(3), 'O'))
    problems, compared = [], 0
    # The two files spell some precincts differently ("03" vs "3" in Barrow), so compare on norm()'d names.
    results_norm = {(c, norm(p)): v for (c, p), v in results.items()}
    blanks_norm = {(c, norm(p), k) for (c, p, k) in blanks}
    known = []
    if len(results_norm) != len(results):
        problems.append('two precincts in one county share a normalized name; RDH check would be ambiguous')
    for row in csv.DictReader(open(path, encoding='utf-8')):
        county = row['County'].upper()
        sums = defaultdict(Counter)
        for col, (title, party) in desc.items():
            k = race_key(title)
            if k and row.get(col) not in (None, ''):
                sums[k][party] += int(float(row[col]))
        for k, tot in sums.items():
            ours = results_norm.get((county, norm(row['Precinct'])), {}).get(k)
            if ours is None and (county, norm(row['Precinct']), k) in blanks_norm:
                known.append(f"{county} {row['Precinct']} {k}")   # SoS reports no count; certified totals include it
                continue
            if ours is None:
                if tot['R'] or tot['D']:
                    problems.append(f"{county} {row['Precinct']} {k}: in RDH, not in SoS pull")
                continue
            compared += 1
            if (ours['R'], ours['D']) != (tot['R'], tot['D']):
                problems.append(f"{county} {row['Precinct']} {k}: SoS {ours['R']}/{ours['D']} vs RDH {tot['R']}/{tot['D']}")
    print(f'RDH check: {compared} precinct-race counts compared, {len(problems)} differ; '
          f'{len(known)} are precincts the Secretary of State reports as blank (left off the map for that race)')
    return problems


def build(key, cfg):
    cache = json.load(open(os.path.join(ROOT, cfg['cache']), encoding='utf-8'))
    basemap = json.load(open(os.path.join(ROOT, 'assets', 'data', 'ga-counties.json'), encoding='utf-8'))
    polys_by_county = defaultdict(list)
    for p in read_polygons(os.path.join(ROOT, cfg['polygons'])):
        if p['rings'] and p['attr'].get('COUNTY'):     # 27 records have blank attributes (Fulton slivers)
            polys_by_county[p['attr']['COUNTY'].upper()].append(p)
    proj = fit_projection(polys_by_county, basemap)

    # precinct votes per (county, precinct) and race; candidate totals per race
    votes = defaultdict(dict)
    cands = {}
    nulls, blank_keys = Counter(), set()
    for short, county in cache['counties'].items():
        cname = county['name'].replace(' County', '').upper()
        for title, contest in county['contests'].items():
            k = race_key(title)
            parties = [c['party'] for c in contest['candidates']]
            meta = cands.setdefault(k, {'title': title, 'cands': {}, 'psum': Counter()})
            for c in contest['candidates']:      # county summary totals: the certified figures
                meta['cands'][(c['name'], c['party'])] = meta['cands'].get((c['name'], c['party']), 0) + c['votes']
            for pname, counts in contest['precincts'].items():
                if any(v is None for v in counts):
                    nulls[k] += 1                       # SoS reports no count for this precinct
                    blank_keys.add((cname, pname, k))
                    continue
                tot = Counter()
                for party, v in zip(parties, counts):
                    tot[party] += v
                meta['psum'].update(tot)
                votes[(cname, pname)][k] = tot

    # Race totals (county summaries) must equal the certified results file exactly, and the precincts must
    # add up to them except for the few votes in precincts the Secretary of State reports as blank.
    certified, problems = certified_totals(key), []
    for k, meta in cands.items():
        odd = [n for (n, p) in meta['cands'] if p not in ('R', 'D')]
        if odd:
            problems.append(f'{k}: candidates with no recognised party {odd} (check party_of against the county record)')
    for k, meta in cands.items():
        ours = Counter()
        for (name, party), v in meta['cands'].items():
            ours[party] += v
        want = certified.get(k)
        if want is None:
            problems.append(f'{k}: not in the certified results file')
            continue
        if (ours['R'], ours['D']) != (want['R'], want['D']):
            problems.append(f"{k}: county totals R {ours['R']} / D {ours['D']}, certified R {want['R']} / D {want['D']}")
        gap = abs(ours['R'] - meta['psum']['R']) + abs(ours['D'] - meta['psum']['D'])
        if gap and (not nulls[k] or gap > 10 * nulls[k]):
            problems.append(f"{k}: precincts sum to R {meta['psum']['R']} / D {meta['psum']['D']}, {gap} short of the county totals")
        elif gap:
            print(f'{k}: {gap} certified votes sit in {nulls[k]} precincts the Secretary of State reports as blank')
    missing = set(certified) - set(cands)
    if missing:
        problems.append(f'races in the certified file but not fetched: {sorted(missing)}')
    rdh = os.path.join(ROOT, cfg['rdh'])
    if os.path.exists(rdh):
        problems += rdh_check(rdh, votes, blank_keys)
    else:
        print(f'RDH check skipped: {cfg["rdh"]} not present')
    if problems:
        print('\n'.join(problems[:40]))
        sys.exit(f'{len(problems)} problems; {key}-precinct-map.json not written.')

    # join to polygons
    precincts, stats = [], Counter()
    unplaced, unplaced_votes, total_votes = Counter(), Counter(), Counter()
    for short, county in cache['counties'].items():
        cname = county['name'].replace(' County', '').upper()
        names = list(county['turnout'])
        matched, how = match_county(names, polys_by_county.get(cname, []))
        for pname in names:
            t = county['turnout'][pname]
            row = {'n': pname, 'c': county['name'].replace(' County', ''), 'b': int(t['ballots']), 'g': int(t['registered']), 'r': {}}
            for k, tot in sorted(votes.get((cname, pname), {}).items()):
                rd = tot['R'] + tot['D']
                if not rd:
                    continue
                mk = 'ush' if k.startswith('ush') else k
                entry = [tot['R'], tot['D'], tot['O']] + ([int(k[3:])] if mk == 'ush' else [])
                if mk in row['r']:            # precinct split between two congressional districts: show the larger part
                    stats['house-split'] += 1
                    if rd <= row['r'][mk][0] + row['r'][mk][1]:
                        entry = None
                if entry:
                    row['r'][mk] = entry
                total_votes[mk] += rd
                if not matched[pname]:
                    unplaced_votes[mk] += rd
            if not matched[pname]:
                stats['unplaced'] += 1
                for mk in row['r']:
                    unplaced[mk] += 1
                continue
            stats['placed'] += 1
            stats['match-' + how[pname][:5]] += 1
            row['x'], row['y'] = proj(*matched[pname]['centroid'])
            precincts.append(row)

    for mk, tv in total_votes.items():
        share = 1 - unplaced_votes[mk] / tv
        if share < MIN_PLACED_SHARE:
            sys.exit(f'Only {share:.1%} of {mk} votes could be placed (floor {MIN_PLACED_SHARE:.0%}); boundary file too stale.')
    print(dict(stats))

    contests = {}
    for k, meta in sorted(cands.items()):
        contests[k] = {'title': meta['title'],
                       'cands': sorted(({'name': n, 'party': p, 'votes': v} for (n, p), v in meta['cands'].items()),
                                       key=lambda c: -c['votes'])}
    turnout = [t for c in cache['counties'].values() for t in c['turnout'].values()]
    out = {
        'metadata': {
            'generatedAt': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
            'count': len(precincts),
            'election': cfg['label'],
            'sources': {
                'results': f"Georgia Secretary of State, results.sos.ga.gov ({cfg['slug']}), certified; fetched {cache['fetchedAt'][:10]}",
                'locations': cfg['polygons_label'],
                'check': 'Every precinct count matched the Redistricting Data Hub precinct file for this election'
                         if os.path.exists(rdh) else None,
            },
            'precinctsInResults': stats['placed'] + stats['unplaced'],
            'unplaced': {k: {'precincts': unplaced[k], 'votes': unplaced_votes[k], 'total': total_votes[k]} for k in sorted(total_votes)},
            'blankPrecinctCounts': dict(nulls) or None,
        },
        'state': {'ballots': int(sum(t['ballots'] for t in turnout)), 'registered': int(sum(t['registered'] for t in turnout))},
        'contests': contests,
        'precincts': precincts,
    }
    dest = os.path.join(ROOT, 'assets', 'data', f'{key}-precinct-map.json')
    write_json_atomic(dest, out, separators=(',', ':'))
    print(f'wrote {os.path.relpath(dest, ROOT)}: {len(precincts)} precincts, {os.path.getsize(dest):,} bytes')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('step', choices=['fetch', 'build'])
    ap.add_argument('--election', default='ga-general-2026', choices=sorted(ELECTIONS))
    a = ap.parse_args()
    cfg = ELECTIONS[a.election]
    fetch(cfg) if a.step == 'fetch' else build(a.election, cfg)


if __name__ == '__main__':
    main()
