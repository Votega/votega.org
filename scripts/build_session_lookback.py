#!/usr/bin/env python3
"""Derive the numbers behind the "2026 Session Lookback" post.

WHY THIS EXISTS. A lookback post is mostly arithmetic on two files: how many
roll calls the General Assembly took each day, and what became of each bill. Typed
by hand those figures drift the moment a vote is corrected or a bill's status is
re-read, so they are generated here and the post prints them from
`_data/session_lookback_2026.json`. The post's framing and its handful of named
stories (a vetoed bill that passed unanimously, a bill that lost and came back)
are editorial and stay written by hand.

Scope: the 2026 REGULAR session (session tag `2025_26`, legislative days 1-40,
Jan 12 - Apr 2, 2026). The special session (`2026_ss`) is excluded. Bill
outcomes are BIENNIUM outcomes because 2025 bills carry over; the output labels
each figure with the scope it covers.

Inputs:
  assets/data/ga-member-votes.json   recorded roll calls (votes dict only)
  assets/data/ga-bills.json          bills, outcomes (`stage`), calendar
  assets/data/ga-members.json        roster, to put a party on a sponsor

Output:
  _data/session_lookback_2026.json

Usage:
  python scripts/build_session_lookback.py [--check]

  --check exits 3 if the file on disk is not what this run would write,
  without touching it.
"""

import json
import os
import re
import sys
from collections import Counter

from lib.atomic_io import write_json_atomic

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VOTES = os.path.join(ROOT, 'assets', 'data', 'ga-member-votes.json')
BILLS = os.path.join(ROOT, 'assets', 'data', 'ga-bills.json')
ROSTER = os.path.join(ROOT, 'assets', 'data', 'ga-members.json')
OUT = os.path.join(ROOT, '_data', 'session_lookback_2026.json')

SESSION = '2025_26'
YEAR = '2026'
# Crossover Day: the last day a bill can pass its first chamber and stay alive.
# A rule-calendar date, not derivable from votes, so it is named here and the
# test pins that it is the busiest day of the first thirty.
CROSSOVER_DATE = '2026-03-06'
# "The final stretch" in the post: legislative days from this one on.
FINAL_STRETCH_FROM_DAY = 33

# Chart geometry (viewBox units). The include only prints these numbers.
W, H = 720, 340
LEFT, RIGHT, TOP, BOTTOM = 44, 18, 54, 44


def load(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def clock_minutes(text):
    """'11:23 PM' -> minutes since midnight."""
    m = re.match(r'^(\d{1,2}):(\d{2})\s*([AP]M)$', text or '')
    if not m:
        return None
    h, mi, ap = int(m.group(1)) % 12, int(m.group(2)), m.group(3)
    return (h + (12 if ap == 'PM' else 0)) * 60 + mi


def session_votes(votes_doc):
    return [v for v in votes_doc['votes'].values()
            if v.get('session') == SESSION and str(v.get('date', '')).startswith(YEAR)]


def calendar_days(bills_doc):
    cal = bills_doc['metadata']['legislativeCalendar'][SESSION]
    days = {}
    for chamber in ('lower', 'upper'):
        for n, d in cal[chamber]:
            if d.startswith(YEAR):
                days[d] = n
    return days  # date -> legislative day number


def pretty_date(iso):
    y, m, d = (int(x) for x in iso.split('-'))
    return ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'][m - 1] + f' {d}'


def build_votes(votes, days):
    by_date = Counter(v['date'] for v in votes)
    ordered = sorted(days, key=lambda d: days[d])
    last_day = ordered[-1]
    # Roll calls dated after the last calendar day (or on a non-calendar day)
    # are after-midnight votes of the sitting before them.
    after = [v for v in votes if v['date'] not in days]
    after_by_date = Counter(v['date'] for v in after)
    series = [{'day': days[d], 'date': d, 'label': pretty_date(d), 'votes': by_date.get(d, 0)}
              for d in ordered]
    after_final = sum(n for d, n in after_by_date.items() if d > last_day)
    total = len(votes)
    final = [s for s in series if s['day'] >= FINAL_STRETCH_FROM_DAY]
    # The Apr 3 after-midnight votes belong to the last sitting; the three on
    # Mar 7 belong to Crossover Day, not to the final stretch.
    final_votes = sum(s['votes'] for s in final) + after_final
    # After-midnight roll calls carry the next calendar date, so date then clock
    # time orders the whole session correctly.
    last = max(votes, key=lambda v: (v['date'], clock_minutes(v['time']) or 0))
    peak = max(series, key=lambda s: s['votes'])
    crossover = next(s for s in series if s['date'] == CROSSOVER_DATE)
    unanimous = sum(1 for v in votes if v['nay'] == 0)
    failed = [v for v in votes if v['result'] == 'Fail']
    return {
        'total': total,
        'byChamber': dict(Counter(v['chamber'] for v in votes)),
        'days': series,
        'afterMidnightFinal': {'date': pretty_date(max(after_by_date)) if after_by_date else None,
                               'votes': after_final},
        'afterMidnightTotal': len(after),
        'finalStretch': {'fromDay': FINAL_STRETCH_FROM_DAY, 'votes': final_votes,
                         'sharePercent': round(100 * final_votes / total)},
        'firstTwentyDays': sum(s['votes'] for s in series if s['day'] <= 20),
        'peakDay': peak,
        'crossover': crossover,
        'lastVote': {'bill': last['bill'], 'chamber': last['chamber'], 'time': last['time'],
                     'date': last['date']},
        'unanimous': {'votes': unanimous, 'sharePercent': round(100 * unanimous / total, 1)},
        'failed': {'votes': len(failed),
                   'moreYeasThanNays': sum(1 for v in failed if v['yea'] > v['nay'])},
        'after9pm': sum(1 for v in votes if v['time'].endswith('PM') and (clock_minutes(v['time']) or 0) >= 21 * 60),
    }


def chart_geometry(votes_block):
    series = votes_block['days']
    after = votes_block['afterMidnightFinal']['votes']
    pts = [(s['day'], s['votes']) for s in series] + [(len(series) + 1, after)]
    top = max(v for _, v in pts)
    ymax = ((top + 49) // 50) * 50
    n = pts[-1][0]
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    def px(i):
        return round(LEFT + pw * (i - 1) / (n - 1), 1)

    def py(v):
        return round(TOP + ph * (1 - v / ymax), 1)

    by_day = {d: v for d, v in pts}
    xt = [{'x': px(d), 'label': lab} for d, lab in
          [(1, 'Jan 12'), (10, series[9]['label']), (20, series[19]['label']),
           (30, series[29]['label']), (40, series[39]['label'])]]
    return {
        'width': W, 'height': H, 'left': LEFT, 'right': W - RIGHT, 'bottom': H - BOTTOM,
        'ymax': ymax,
        'yTicks': [{'y': py(t), 'label': t} for t in range(0, ymax + 1, 50)],
        'xTicks': xt,
        'points': [{'x': px(d), 'y': py(v), 'votes': v} for d, v in pts],
        'polyline': ' '.join(f'{px(d)},{py(v)}' for d, v in pts),
        'crossover': {'x': px(votes_block['crossover']['day']), 'y': py(by_day[votes_block['crossover']['day']])},
        'peak': {'x': px(votes_block['peakDay']['day']), 'y': py(by_day[votes_block['peakDay']['day']])},
        'afterMidnight': {'x': px(n), 'y': py(after)},
    }


def build_bills(bills_doc, roster):
    party_by_id = {m['legisGaGovId']: m['party'] for m in roster if m.get('legisGaGovId') is not None}
    bills = [b for b in bills_doc['bills'] if b['session'] == SESSION and b['billType'] == 'bill']
    outcomes = Counter(b['stage']['kind'] for b in bills)

    def decided(b):
        g = b.get('governorAction') or {}
        return (g.get('decisionDate') or '')[:4] == YEAR, g

    signed26 = [b for b in bills if decided(b)[0] and decided(b)[1].get('status') == 'Signed']
    vetoed26 = [b for b in bills if decided(b)[0] and decided(b)[1].get('status') == 'Vetoed']

    def primary(b):
        s = next((s for s in b['sponsors'] if s.get('primary')), None)
        return s

    def first_year(b):
        hist = b.get('statusHistory') or []
        return hist[0][0][:4] if hist else None

    intro26 = [b for b in bills if first_year(b) == YEAR]
    gap = {}
    for party in ('Republican', 'Democratic'):
        grp = [b for b in intro26 if primary(b) and party_by_id.get(primary(b)['legisGaGovId']) == party]
        sg = sum(1 for b in grp if b['stage']['kind'] == 'signed')
        gap[party] = {'introduced': len(grp), 'signed': sg,
                      'percent': round(100 * sg / len(grp)) if grp else None}
    gen = [b for b in intro26 if b['legislationType'] == 'GEN']
    loc = [b for b in intro26 if b['legislationType'] == 'LOC']

    def rate(g):
        s = sum(1 for b in g if b['stage']['kind'] == 'signed')
        return {'introduced': len(g), 'signed': s, 'percent': round(100 * s / len(g)) if g else None}

    died_in = Counter()
    for b in bills:
        if b['stage']['kind'] == 'died-committee':
            died_in[re.sub(r'^Died in ', '', b['stage']['label'])] += 1

    vetoes = []
    for b in sorted(vetoed26, key=lambda b: b['governorAction'].get('vetoNumber') or 0):
        p = primary(b)
        vetoes.append({'number': b['governorAction'].get('vetoNumber'),
                       'bill': b['identifier'], 'title': b['title'],
                       'sponsor': p['name'] if p else None,
                       'party': party_by_id.get(p['legisGaGovId']) if p else None})
    passed_both_no_final = sum(1 for b in bills if str(b['stage'].get('label', '')).startswith('Passed both'))
    return {
        'scopeNote': 'Outcomes cover the whole 2025-2026 biennium: bills introduced in 2025 carried over and everything unfinished died at sine die on Apr 2, 2026.',
        'billsTotal': len(bills),
        'outcomes': {
            'signed': outcomes['signed'], 'vetoed': outcomes['vetoed'],
            'diedCommittee': outcomes['died-committee'], 'diedFloor': outcomes['died-floor'],
            'lost': outcomes['lost'],
        },
        'decidedIn2026': {'signed': len(signed26), 'vetoed': len(vetoed26),
                          'signedMay11to12': sum(1 for b in signed26 if b['governorAction']['decisionDate'] in ('2026-05-11', '2026-05-12'))},
        'introducedIn2026': len(intro26),
        'sponsorPartyGap': gap,
        'statewideVsLocal': {'statewide': rate(gen), 'local': rate(loc)},
        'committeeGraveyard': [{'committee': c, 'bills': n} for c, n in died_in.most_common(5)],
        'vetoes': vetoes,
        'vetoSponsorParties': dict(Counter(v['party'] for v in vetoes)),
        'passedBothNoFinalVersion': passed_both_no_final,
    }


def build():
    votes_doc, bills_doc, roster_doc = load(VOTES), load(BILLS), load(ROSTER)
    days = calendar_days(bills_doc)
    votes = session_votes(votes_doc)
    vb = build_votes(votes, days)
    bb = build_bills(bills_doc, roster_doc['members'])
    return {
        # Thousands separators for the prose; Liquid has no number formatter.
        'display': {'totalVotes': f"{vb['total']:,}", 'billsTotal': f"{bb['billsTotal']:,}",
                    'diedCommittee': f"{bb['outcomes']['diedCommittee']:,}"},
        'metadata': {
            'session': SESSION, 'year': int(YEAR), 'legislativeDays': len(days),
            'firstDay': min(days), 'lastDay': max(days),
            'votesGeneratedAt': votes_doc['metadata']['generatedAt'],
            'billsGeneratedAt': bills_doc['metadata']['generatedAt'],
        },
        'votes': vb,
        'chart': chart_geometry(vb),
        'bills': bb,
    }


def main(argv):
    data = build()
    if '--check' in argv:
        on_disk = load(OUT) if os.path.exists(OUT) else None
        if on_disk != json.loads(json.dumps(data)):
            print('session_lookback_2026.json is stale: run scripts/build_session_lookback.py')
            return 3
        print('session_lookback_2026.json is current')
        return 0
    write_json_atomic(OUT, data, indent=1)
    print(f"wrote {OUT}: {data['votes']['total']} votes, {data['bills']['billsTotal']} bills")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
