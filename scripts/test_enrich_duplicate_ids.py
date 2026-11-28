#!/usr/bin/env python3
"""A meeting id repeated within one place must not make meetings share data.

CivicPlus and TeamMunicode number meetings per board, so one place's sidecar can
hold the same id twice (augusta/95 on 2026-12-01 and 2026-10-27; walton/14). The
text corpus and both enrichers' incremental cache were keyed on (slug, id), so:

  * an offline re-tag applied one document's text to both meetings;
  * an online run handed a meeting its namesake's record whenever it fell back to
    cache - a failed fetch, a shorter document read as a "regression", or a raise
    (muscogee published its City Council record twice);
  * the corpus kept only one of the two texts, so the scorer miscounted.

Ids are published and stay as they are; a meeting is told apart from its namesake
by date and body, or by the document it was read from (lib/meeting_identity.py).

Run: python scripts/test_enrich_duplicate_ids.py     (no network, no repo writes)
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import enrich_granicus_meetings as GRAN  # noqa: E402
import enrich_ocr_meetings as OCR  # noqa: E402
import score_topic_lexicon as SCORE  # noqa: E402
from lib.enrich_runner import run_meetings  # noqa: E402
from lib.text_cache import open_cache  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print('  ok   %s' % label)
    else:
        print('  FAIL %s: got %r, want %r' % (label, got, want))
        failures.append(label)


def quietly(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
        return fn(*a, **k)


# The newer meeting's document is long, the older one's short: the shape that let
# text_regressed() compare one meeting against the other.
LONG = ('Rezoning application for a data center campus. ' * 20).strip()
SHORT = 'Variance request for a side yard setback.'
NEW = {'id': '95', 'date': '2026-12-01', 'body': 'Commission', 'title': 'Regular',
       'agendaUrl': 'https://example.gov/new.pdf'}
OLD = {'id': '95', 'date': '2026-10-27', 'body': 'Safety Committee', 'title': 'Called',
       'agendaUrl': 'https://example.gov/old.pdf'}
DOCS = {NEW['agendaUrl']: LONG, OLD['agendaUrl']: SHORT}


def fake_pdf_fetch(url, **kwargs):
    return DOCS[url].encode('utf-8')


def fake_extract(path):
    with open(path, 'rb') as fh:
        return fh.read().decode('utf-8'), 'pdftotext'


def no_fetch(*a, **k):
    raise AssertionError('unexpected network fetch')


def failed_fetch(*a, **k):
    return None


tmp = tempfile.mkdtemp(prefix='votega-dupid-test-')
try:
    for name, E, fetcher, fake in (
            ('ocr', OCR, 'fetch_bytes', fake_pdf_fetch),
            ('granicus', GRAN, 'fetch_agenda_html', fake_pdf_fetch)):
        data_dir = os.path.join(tmp, name)
        os.makedirs(data_dir)
        E.DATA_DIR = data_dir
        E.extract_text = fake_extract
        setattr(E, fetcher, fake)
        root = os.path.join(data_dir, 'corpus')

        def enrich(meeting, cache, **kw):
            return quietly(E.enrich_meeting, dict(meeting), cache, slug='augusta', **kw)

        def save(records):
            path = os.path.join(data_dir, 'local-augusta-meetings-enriched.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump({'meetings': records}, fh)
            return E.load_cache('augusta')

        # A networked run fills the corpus with both documents.
        writer = open_cache(root, writable=True)
        new_rec = enrich(NEW, {}, text_cache=writer)
        old_rec = enrich(OLD, {}, text_cache=writer)
        writer.flush()
        corpus = open_cache(root)
        check('%s: the corpus keeps both texts' % name,
              sorted(len(t) for _, _, t in corpus.documents('augusta')),
              sorted([len(LONG), len(SHORT)]))
        check('%s: the two readings differ' % name,
              new_rec['tags'] != old_rec['tags'], True)

        # Offline re-tag: each meeting is classified from its own text.
        setattr(E, fetcher, no_fetch)
        cache = save([new_rec, old_rec])
        for label, m, want in (('newer', NEW, new_rec), ('older', OLD, old_rec)):
            got = enrich(m, cache, reclassify=True, text_cache=corpus,
                         from_text_cache=True)
            check('%s: offline re-tag keeps the %s meeting its own tags' % (name, label),
                  got and (got['date'], got['tags']), (want['date'], want['tags']))

        # Ordinary incremental run: both are unchanged, so neither is fetched.
        for label, m, want in (('newer', NEW, new_rec), ('older', OLD, old_rec)):
            check('%s: unchanged %s meeting reuses its own record' % (name, label),
                  enrich(m, cache), want)

        # A failed fetch falls back to this meeting's record or to nothing.
        setattr(E, fetcher, failed_fetch)
        for order in ([new_rec, old_rec], [old_rec, new_rec]):
            cache = save(order)
            for label, m, want in (('newer', NEW, new_rec), ('older', OLD, old_rec)):
                check('%s: failed fetch keeps the %s record (%s saved first)'
                      % (name, label, order[0]['date']),
                      enrich(m, cache, reclassify=True), want)
        for label, m, other in (('newer', NEW, old_rec), ('older', OLD, new_rec)):
            check('%s: failed fetch never borrows a namesake (%s)' % (name, label),
                  enrich(m, save([other])), None)

        # A short document is not a worse read of its namesake's long one.
        setattr(E, fetcher, fake)
        got = enrich(OLD, save([new_rec]))
        check('%s: a first reading is not judged against a namesake' % name,
              got and (got['date'], got['tags']), (OLD['date'], old_rec['tags']))

        # The exception fallback follows the same rule.
        def raises(meeting):
            raise ValueError('malformed document')

        cache = save([new_rec, old_rec])
        records, lost = quietly(run_meetings, 'augusta', [NEW, OLD], raises, cache=cache)
        check('%s: a raising meeting falls back to its own record' % name,
              ([r['date'] for r in records], lost), ([NEW['date'], OLD['date']], []))
        records, lost = quietly(run_meetings, 'augusta', [OLD], raises,
                                cache=save([new_rec]))
        check('%s: a raising meeting with only a namesake cached is lost' % name,
              (records, lost), ([], ['95']))

        # A corpus holding only one of the two never lends it to the other.
        solo_root = os.path.join(data_dir, 'solo')
        solo = open_cache(solo_root, writable=True)
        enrich(OLD, {}, text_cache=solo)
        solo.flush()
        setattr(E, fetcher, no_fetch)
        got = enrich(NEW, save([new_rec, old_rec]), reclassify=True,
                     text_cache=open_cache(solo_root), from_text_cache=True)
        check('%s: an uncached namesake keeps its prior record' % name, got, new_rec)

        # Existing artifacts keep their keys, and a republished or rescheduled
        # document replaces its own entry instead of adding one.
        check('%s: the first document keeps the plain key' % name,
              [k for k, _ in open_cache(solo_root).entries()], ['augusta/95'])
        setattr(E, fetcher, fake)
        before = [k for k, _ in corpus.entries()]
        writer = open_cache(root, writable=True)
        DOCS['https://example.gov/old-v2.pdf'] = SHORT + ' Amended.'
        DOCS['https://example.gov/new-v2.pdf'] = LONG + ' Amended.'
        enrich(dict(OLD, agendaUrl='https://example.gov/old-v2.pdf'), {}, text_cache=writer)
        enrich(dict(NEW, agendaUrl='https://example.gov/new-v2.pdf'), {}, text_cache=writer)
        enrich(dict(OLD, date='2026-10-28', agendaUrl='https://example.gov/old-v2.pdf'),
               {}, text_cache=writer)
        writer.flush()
        check('%s: a re-read replaces its own entry' % name,
              [k for k, _ in open_cache(root).entries()], before)

    # The scorer compares each document with its own meeting's committed tags.
    score_dir = os.path.join(tmp, 'score')
    os.makedirs(score_dir)
    with open(os.path.join(score_dir, 'local-augusta-meetings-enriched.json'),
              'w', encoding='utf-8') as fh:
        json.dump({'meetings': [
            {'id': '95', 'date': NEW['date'], 'body': NEW['body'], 'tags': ['alpr'],
             'textSourceUrl': NEW['agendaUrl']},
            {'id': '95', 'date': OLD['date'], 'body': OLD['body'], 'tags': [],
             'textSourceUrl': OLD['agendaUrl']}]}, fh)
    root = os.path.join(score_dir, 'corpus')
    writer = open_cache(root, writable=True)
    for m, text in ((NEW, 'Agreement with Flock Safety for ALPR cameras'), (OLD, SHORT)):
        writer.record('augusta', '95', text, source_url=m['agendaUrl'],
                      date=m['date'], body=m['body'])
    writer.flush()
    SCORE.DATA_DIR = score_dir
    argv, sys.argv = sys.argv, ['score_topic_lexicon.py', '--cache', root]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            SCORE.main()
    finally:
        sys.argv = argv
    report = out.getvalue()
    check('scorer: counts both documents', '2 documents (2 readable' in report, True)
    check('scorer: no verdict changes against the right rows',
          [' '.join(ln.split()[:3]) for ln in report.splitlines()
           if ln.startswith(('  newly matching', '  stopped '))],
          ['newly matching 0', 'stopped 0 (inspect'])
    baseline = SCORE.sidecar_tags()
    check('scorer: each document gets its own baseline',
          [SCORE.baseline_for(baseline, k, e)
           for k, e in open_cache(root).entries()],
          [['alpr'], []])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

if failures:
    print('\n%d check(s) failed' % len(failures))
    sys.exit(1)
print('\nAll duplicate-id checks passed.')
