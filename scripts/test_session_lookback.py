#!/usr/bin/env python3
"""Pin the figures the 2026 Session Lookback post publishes.

What would go wrong quietly: a roll call dated after midnight lands on a
non-calendar date and silently vanishes from the per-day line (the chart then
sums to less than the session total), the "final stretch" share double-counts
the Mar 7 after-midnight votes that belong to Crossover Day, or the outcome
buckets stop adding up to the bill count.

Usage:
  python scripts/test_session_lookback.py

Exits 0 on success, 1 on any failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_session_lookback as bsl  # noqa: E402

FAILURES = []


def check(label, condition, detail=''):
    if condition:
        print(f'  PASS {label}')
    else:
        print(f'  FAIL {label}{" - " + detail if detail else ""}')
        FAILURES.append(label)


def main():
    data = bsl.build()
    v, b, c = data['votes'], data['bills'], data['chart']

    print('votes per day')
    summed = sum(d['votes'] for d in v['days']) + v['afterMidnightTotal']
    check('every roll call is on a calendar day or counted as after-midnight',
          summed == v['total'], f"{summed} != {v['total']}")
    check('chamber split adds up to the total', sum(v['byChamber'].values()) == v['total'])
    check('forty legislative days', len(v['days']) == 40)
    first_thirty = v['days'][:30]
    busiest = max(first_thirty, key=lambda d: d['votes'])
    check('Crossover Day is the busiest of the first thirty days',
          busiest['date'] == bsl.CROSSOVER_DATE, busiest['date'])
    check('the peak is the last legislative day', v['peakDay']['day'] == 40)
    check('final-stretch share excludes the Mar 7 after-midnight votes',
          v['finalStretch']['votes'] == sum(d['votes'] for d in v['days'] if d['day'] >= bsl.FINAL_STRETCH_FROM_DAY)
          + v['afterMidnightFinal']['votes'])
    check('failed votes with more yeas than nays is a subset of failed',
          v['failed']['moreYeasThanNays'] <= v['failed']['votes'])

    print('chart geometry')
    check('one point per legislative day plus the after-midnight point',
          len(c['points']) == len(v['days']) + 1)
    xs = [p['x'] for p in c['points']]
    check('points run left to right inside the plot', xs == sorted(xs) and xs[0] >= c['left'] and xs[-1] <= c['right'])
    check('the tallest point sits at or under the top gridline',
          min(p['y'] for p in c['points']) >= c['yTicks'][-1]['y'])

    print('bill outcomes')
    check('outcome buckets add up to the bill count',
          sum(b['outcomes'].values()) == b['billsTotal'], str(b['outcomes']))
    check('every 2026 veto has a sponsor and a party',
          all(x['sponsor'] and x['party'] for x in b['vetoes']))
    check('2026 vetoes counted two ways agree', b['decidedIn2026']['vetoed'] == len(b['vetoes']))
    check('statewide plus local covers the 2026 introductions',
          b['statewideVsLocal']['statewide']['introduced'] + b['statewideVsLocal']['local']['introduced']
          == b['introducedIn2026'])

    print()
    if FAILURES:
        print(f'{len(FAILURES)} failure(s)')
        return 1
    print('all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
