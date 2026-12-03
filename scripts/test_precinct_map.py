#!/usr/bin/env python3
"""Offline checks for the precinct dot map (scripts/build_precinct_map.py, _includes/precinct-map.html).

1. The name matcher (lib/precinct_match.py): the spellings that differ between the Secretary of State's results
   and the Reapportionment Office's precinct file match, one-to-one, and an unknown name stays unmatched rather
   than being given a neighbour's location.
2. The shapefile reader's centroid (lib/shapefile_lite.py) on known shapes, including a hole.
3. The published file (assets/data/*-precinct-map.json): its race totals equal the certified results the
   site publishes, every placed dot sits inside the basemap, and it carries no Redistricting Data Hub data
   (the Hub's terms bar redistributing it; the map uses it only as a check).
4. The race-title fix for Gwinnett's bilingual titles.

Needs no network and none of the gitignored data-inputs/.
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from lib.precinct_match import match_county, norm  # noqa: E402
from lib.shapefile_lite import centroid  # noqa: E402
import build_precinct_map as bpm  # noqa: E402

failures = []


def ok(label, cond, detail=''):
    print(('  ok   ' if cond else '  FAIL ') + label + ('' if cond else f'  -- {detail}'))
    if not cond:
        failures.append(label)


def poly(ident, name):
    return {'attr': {'PRECINCT_I': ident, 'PRECINCT_N': name}}


def matcher_cases():
    ok('leading zeros and id+name: "001 Harbins A" ~ (1, HARBINS A)', norm('001 Harbins A') == norm('1 HARBINS A'))
    ok('abbreviations: "Moses MS" ~ "MOSES MIDDLE SCHOOL"', norm('Moses MS') == norm('MOSES MIDDLE SCHOOL'))
    ok('"P4" ~ "4"', norm('P4') == norm('4'))
    polys = [poly('1', 'HARBINS A'), poly('151', 'HARBINS C'), poly('0015C', 'CARL SCOGGINS MIDDLE SCHOOL'),
             poly('5', 'CANNONGATE'), poly('9', 'GRANTVILLE')]
    names = ['001 Harbins A', '151 Harbins C', 'Carl Scoggins MS', 'Canongate', 'Brand New Precinct']
    m, how = match_county(names, polys)
    ok('exact matches', m['001 Harbins A'] is polys[0] and m['151 Harbins C'] is polys[1], how)
    ok('abbreviation match', m['Carl Scoggins MS'] is polys[2], how)
    ok('fuzzy match on a misspelling', m['Canongate'] is polys[3] and how['Canongate'].startswith('fuzzy'), how)
    ok('a precinct missing from the boundary file is left unplaced', m['Brand New Precinct'] is None, how)
    placed = [id(p) for p in m.values() if p]
    ok('matching is one-to-one', len(placed) == len(set(placed)))
    m2, _ = match_county(['Harbins'], [poly('1', 'HARBINS A'), poly('2', 'HARBINS B')])
    ok('an ambiguous name is not guessed', m2['Harbins'] is None, m2)


def centroid_cases():
    sq = [(0, 0), (0, 2), (2, 2), (2, 0), (0, 0)]                    # clockwise, as shapefiles store shells
    c = centroid([sq])
    ok('square centroid', abs(c[0] - 1) < 1e-9 and abs(c[1] - 1) < 1e-9, c)
    hole = [(1.5, 1.5), (1.9, 1.5), (1.9, 1.9), (1.5, 1.9), (1.5, 1.5)]  # counter-clockwise: subtracts
    c = centroid([sq, hole])
    ok('a hole pulls the centroid away from it', c[0] < 1 and c[1] < 1, c)
    c = centroid([[(0, 0), (1, 0), (2, 0), (0, 0)]])
    ok('a zero-area ring falls back to the vertex mean', c is not None, c)


def title_cases():
    t = bpm.race_title('US House of Representatives - District 4/ Para la Cámara de Representantes - Distrito 4')
    ok('bilingual title is cut to its English part', t == 'US House of Representatives - District 4', t)
    ok('race_key on House and statewide titles', bpm.race_key(t) == 'ush4' and bpm.race_key('Governor') == 'gov')
    ok('party from the name when the party block is missing',
       bpm.party_of({'name': [{'text': 'Austin Scott (I) (Rep)'}], 'party': None}) == 'R')
    ok('party abbreviation is case-insensitive (Bryan County says "REP")',
       bpm.party_of({'name': [{'text': 'Rick Jackson (Rep)'}], 'party': {'abbreviation': 'REP'}}) == 'R')
    ok('candidate name cleaned', bpm.clean_name('Austin Scott (I) (Rep)') == 'Austin Scott')


def published_cases():
    files = sorted(glob.glob(os.path.join(ROOT, 'assets', 'data', '*-precinct-map.json')))
    ok('at least one published precinct map file', files)
    basemap = json.load(open(os.path.join(ROOT, 'assets', 'data', 'ga-counties.json'), encoding='utf-8'))
    vx, vy, vw, vh = basemap['viewBox']
    for path in files:
        key = os.path.basename(path).replace('-precinct-map.json', '')
        data = json.load(open(path, encoding='utf-8'))
        name = os.path.basename(path)
        md = data['metadata']
        ok(f'{name}: metadata.count == number of precincts', md['count'] == len(data['precincts']))
        certified = bpm.certified_totals(key)
        bad = []
        for k, c in data['contests'].items():
            got = {'R': sum(x['votes'] for x in c['cands'] if x['party'] == 'R'),
                   'D': sum(x['votes'] for x in c['cands'] if x['party'] == 'D')}
            want = certified.get(k)
            if want is None or (got['R'], got['D']) != (want['R'], want['D']):
                bad.append((k, got, dict(want or {})))
        ok(f'{name}: race totals equal the certified results exactly', not bad, bad[:3])
        outside = [p['n'] for p in data['precincts'] if not (vx <= p['x'] <= vx + vw and vy <= p['y'] <= vy + vh)]
        ok(f'{name}: every dot is inside the basemap', not outside, outside[:5])
        rd = [p['n'] for p in data['precincts'] for v in p['r'].values() if v[0] + v[1] <= 0]
        ok(f'{name}: no zero-vote race entries', not rd, rd[:5])
        placed = 1 - sum(u['votes'] for u in md['unplaced'].values()) / sum(u['total'] for u in md['unplaced'].values())
        ok(f'{name}: at least {bpm.MIN_PLACED_SHARE:.0%} of votes placed', placed >= bpm.MIN_PLACED_SHARE, f'{placed:.1%}')
        text = open(path, encoding='utf-8').read()
        ok(f'{name}: carries no Redistricting Data Hub columns or ids', not re.search(r'G26[A-Z]{3}[RD]|GCON\d\d|UNIQUE_ID', text))


if __name__ == '__main__':
    print('precinct map:')
    print(' matcher:'); matcher_cases()
    print(' centroid:'); centroid_cases()
    print(' titles:'); title_cases()
    print(' published file:'); published_cases()
    if failures:
        print(f'\n{len(failures)} failure(s)')
        sys.exit(1)
    print('\nAll checks passed.')
