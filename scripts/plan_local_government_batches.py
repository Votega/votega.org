#!/usr/bin/env python3
"""Split update-local-government.yml into jobs that each fit the time limit.

An ordinary run is incremental and is one batch with no place filter. A
reclassify re-downloads every document in the window - about 150 minutes for ~1,500
meetings on top of the steps around it, against a 120-minute job (run 46092542196
was cancelled with nothing committed) - so it is cut into batches of at most
--max-meetings meetings. The workflow runs one job per batch, one at a time, and
each commits its own places.

At the observed 4-7 seconds a meeting, 300 meetings is about 35 minutes, well
inside the 80 the PDF step is given.

Usage:
    python scripts/plan_local_government_batches.py
    python scripts/plan_local_government_batches.py --reclassify [--places newton,cobb]

Prints `batches=<json>`, and appends it to $GITHUB_OUTPUT when that is set.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

KINDS = ('ocr', 'granicus', 'legistar')
MAX_MEETINGS = 300


def _batch(label, members):
    out = {'label': label}
    for kind in KINDS:
        out[kind] = ','.join(slug for slug, k, _ in members if k == kind)
    return out


def plan(places, reclassify, only='', max_meetings=MAX_MEETINGS):
    """The matrix: one {label, ocr, granicus, legistar} dict per job.

    `places` is [(slug, kind, meetings in the window)] in registry order. A normal
    run ignores it: empty slug lists mean "every place" to the workflow.
    """
    wanted = [s.strip() for s in (only or '').split(',') if s.strip()]
    if not reclassify:
        if wanted:
            sys.exit('`places` only applies to a reclassify run - tick reclassify, '
                     'or leave places blank')
        return [_batch('all', [])]

    unknown = sorted(set(wanted) - {p[0] for p in places})
    if unknown:
        sys.exit('not a visible meetings place: %s' % ', '.join(unknown))
    chosen = [p for p in places if not wanted or p[0] in wanted]
    if not chosen:
        sys.exit('no places to reclassify')

    groups, size = [[]], 0
    for place in chosen:
        count = place[2]
        if groups[-1] and size + count > max_meetings:
            groups.append([])
            size = 0
        groups[-1].append(place)
        size += count
    return [_batch('%d-of-%d' % (i, len(groups)), g) for i, g in enumerate(groups, 1)]


def registry_places(months, limit):
    """Every visible meetings place with the size of its reclassify window.

    Asks the enrichers themselves which places are theirs and which meetings they
    would read, so the planner cannot drift from them. Legistar counts as zero: it
    re-reads a structured API in seconds on every run.
    """
    import enrich_granicus_meetings as granicus  # noqa: PLC0415 - reclassify only
    import enrich_legistar_meetings as legistar  # noqa: PLC0415
    import enrich_ocr_meetings as ocr  # noqa: PLC0415

    since = (datetime.now(timezone.utc) - timedelta(days=30 * months)).strftime('%Y-%m-%d')
    out = [(p['slug'], 'legistar', 0) for p, _ in legistar.legistar_places()]
    for kind, module, listing in (('ocr', ocr, ocr.ocr_places),
                                  ('granicus', granicus, granicus.granicus_places)):
        for place, _ in listing():
            data = module.load_meetings(place['slug']) or {}
            window = module.recent_meetings(data.get('meetings') or [], since, limit)
            out.append((place['slug'], kind, len(window)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reclassify', action='store_true')
    ap.add_argument('--places', default='', help='comma-separated slugs (reclassify only)')
    ap.add_argument('--months', type=int, default=12)
    ap.add_argument('--limit', type=int, default=25,
                    help="must match the enrich steps' --limit")
    ap.add_argument('--max-meetings', type=int, default=MAX_MEETINGS)
    args = ap.parse_args()

    places = registry_places(args.months, args.limit) if args.reclassify else []
    batches = plan(places, args.reclassify, args.places, args.max_meetings)
    line = 'batches=%s' % json.dumps(batches)
    print(line)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            f.write(line + '\n')


if __name__ == '__main__':
    main()
