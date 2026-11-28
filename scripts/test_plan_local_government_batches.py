#!/usr/bin/env python3
"""A local-government reclassify runs in batches that each fit in one job.

A full reclassify stopped fitting in the workflow's 120-minute job (run
46092542196, 2026-11-28: cancelled in the PDF step, nothing committed). These pin
the pieces that keep it bounded: the batch planner, the enrichers' multi-place
--slug, and the workflow wiring that commits each batch on its own.

No third-party imports: run-script-tests.yml installs none.

    python scripts/test_plan_local_government_batches.py
"""

import os
import subprocess
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)
import plan_local_government_batches as PLAN  # noqa: E402
from lib.enrich_runner import select_places  # noqa: E402

WORKFLOW = os.path.join(SCRIPTS, '..', '.github', 'workflows',
                        'update-local-government.yml')

failures = []


def check(name, got, want):
    if got != want:
        failures.append('%s\n    got:  %r\n    want: %r' % (name, got, want))


def exits(fn):
    """The message a call exits with, or None if it returns."""
    try:
        fn()
    except SystemExit as e:
        return str(e.code)
    return None


PLACES = [('fulton', 'legistar', 0), ('a', 'ocr', 25), ('b', 'ocr', 25),
          ('c', 'ocr', 10), ('g', 'granicus', 25), ('empty', 'ocr', 0)]


def slugs_in(batches, kind):
    return [s for b in batches for s in b[kind].split(',') if s]


def test_normal_run_is_one_unfiltered_batch():
    check('normal run', PLAN.plan([], reclassify=False),
          [{'label': 'all', 'ocr': '', 'granicus': '', 'legistar': ''}])


def test_reclassify_covers_every_place_once_within_the_cap():
    batches = PLAN.plan(PLACES, reclassify=True, max_meetings=50)
    check('ocr places', slugs_in(batches, 'ocr'), ['a', 'b', 'c', 'empty'])
    check('granicus places', slugs_in(batches, 'granicus'), ['g'])
    check('legistar places', slugs_in(batches, 'legistar'), ['fulton'])
    counts = {s: n for s, _, n in PLACES}
    for b in batches:
        total = sum(counts[s] for k in ('ocr', 'granicus') for s in b[k].split(',') if s)
        check('batch %s within cap' % b['label'], total <= 50, True)
    check('labels', [b['label'] for b in batches], ['1-of-2', '2-of-2'])


def test_a_place_over_the_cap_gets_its_own_batch():
    batches = PLAN.plan([('a', 'ocr', 5), ('big', 'ocr', 80), ('c', 'ocr', 5)],
                        reclassify=True, max_meetings=50)
    check('oversize', [b['ocr'] for b in batches], ['a', 'big', 'c'])


def test_places_filter():
    batches = PLAN.plan(PLACES, reclassify=True, only=' g, b ', max_meetings=300)
    check('filtered', batches,
          [{'label': '1-of-1', 'ocr': 'b', 'granicus': 'g', 'legistar': ''}])


def test_bad_requests_fail_loudly():
    msg = exits(lambda: PLAN.plan(PLACES, reclassify=True, only='b,nope'))
    check('unknown slug named', bool(msg and 'nope' in msg), True)
    check('places without reclassify',
          exits(lambda: PLAN.plan(PLACES, reclassify=False, only='b')) is None, False)
    check('nothing to plan',
          exits(lambda: PLAN.plan([], reclassify=True)) is None, False)


def test_normal_run_cli_needs_no_registry_or_packages():
    env = {k: v for k, v in os.environ.items() if k != 'GITHUB_OUTPUT'}
    # -S: no site-packages, so a stray module-level `import yaml` fails here.
    out = subprocess.run(
        [sys.executable, '-S', os.path.join(SCRIPTS, 'plan_local_government_batches.py')],
        capture_output=True, text=True, env=env)
    check('exit status', out.returncode, 0)
    check('output', out.stdout.strip(),
          'batches=[{"label": "all", "ocr": "", "granicus": "", "legistar": ""}]')


def test_enrichers_accept_several_slugs():
    places = [({'slug': s}, None) for s in ('a', 'b', 'c')]
    check('all', select_places(places, None, 'PDF-platform'), places)
    check('two', [p['slug'] for p, _ in select_places(places, 'c,a', 'PDF-platform')],
          ['a', 'c'])
    msg = exits(lambda: select_places(places, 'a,zz', 'PDF-platform'))
    check('one bad slug fails the lot', bool(msg and 'zz' in msg), True)


def test_workflow_wiring():
    with open(WORKFLOW, encoding='utf-8') as f:
        text = f.read()
    for needle in (
            'fail-fast: false',        # one batch failing never stops the others
            'max-parallel: 1',         # batches share local-flags.json
            'fromJSON(needs.plan.outputs.batches)',
            'group: update-local-government',
            "format('--slug {0}', matrix.batch.ocr)",
            "format('--slug {0}', matrix.batch.granicus)",
            "format('--slug {0}', matrix.batch.legistar)",
    ):
        check('workflow has %r' % needle, needle in text, True)
    # A later batch must start from the earlier batches' commits, not the sha the
    # run was dispatched at - in both jobs' checkouts that read or write data.
    check('reclassify checks out the branch tip',
          "ref: ${{ inputs.reclassify == true && github.ref || '' }}" in text, True)
    # An explicit sha detaches HEAD and the commit step cannot push.
    check('no checkout names the sha', 'github.sha }}' in text, False)


def main():
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
    if failures:
        print('FAILED %d check(s):' % len(failures))
        for f in failures:
            print('  ' + f)
        sys.exit(1)
    print('all local-government batch-planner checks passed')


if __name__ == '__main__':
    main()
