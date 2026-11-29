# Oglethorpe Meetings Implementation Plan

**Goal:** Publish Oglethorpe's 2026 agendas and minutes, each dated from its own PDF.

**Architecture:** `scripts/lib/wixbuttons.py` reads the rendered page's layout (section,
year, month, type), reads page 1 of each new PDF for the day, and publishes only when
they agree. The previous published file is the date cache.

**Tech stack:** Python, Playwright (headless Chrome), poppler, Tesseract.

**Spec:** `docs/superpowers/specs/2026-11-29-oglethorpe-meetings-design.md`. Execution:
native, in this session (the design was approved with "build it").

## Global constraints

- `since: "2026-01-01"`; body "Board of Commissioners".
- Only the first full date on page 1 counts; month, year and any weekday must agree.
- Playwright is imported lazily; tests use no browser, network or PDF tools.
- Optional fields are `None`, never empty strings.

## Review focus

- A scan with no OCR available: skipped, never dated from the button.
- A published file that now fails to download: the earlier link stays.
- A layout change: the run fails rather than publishing a short list.

## Task 1: Adapter

**Files:** create `scripts/lib/wixbuttons.py`, `scripts/test_wixbuttons.py`; modify
`scripts/lib/pdf_text.py` (`ocr_pdf(pdf_path, workdir, max_pages=_OCR_MAX_PAGES)`).

**Produces:**

- `parse_snapshot(snap, since=None) -> list[button]`; `snap` is
  `{'headings': [{'text','y'}], 'links': [{'text','href','x','y'}]}`; a button is
  `{'kind': 'agenda'|'minutes', 'month': 'YYYY-MM', 'type': str, 'href': str}`.
- `meeting_date(text) -> (iso, heading) | None`: first full date; `None` if there is
  none, it is not a real date, or a written weekday disagrees.
- `build_meetings(buttons, read_page, previous, body) -> (meetings, report)`;
  `read_page(url) -> str | None` (`None` or `''` means unreadable).
- `fetch_wixbuttons_meetings(agendas_url, body=..., since=None, previous=None,
  snapshotter=..., reader=...) -> (meetings, [body]) | (None, None)`.

- [ ] Write `test_wixbuttons.py` covering: section/year/type assignment, non-month
  labels, `since`; first-date and weekday rules; mismatch skipped; one record per
  (date, type); cached URL not read; unreadable file keeps the earlier link; shared
  file kept as the kind its heading names, else agenda; two different files in one slot
  give neither; no buttons, no meetings, or over 25% disagreement returns `(None, None)`.
- [ ] Run it; expect failure (module missing).
- [ ] Implement; run until it passes.

## Task 2: Wiring and run

**Files:** modify `scripts/generate_place_meetings.py` (import, `ADAPTER_PLATFORMS`,
`fetch_meetings`, `source_url`), `scripts/validate_place_meetings.py`
(`ADAPTER_PLATFORMS`), `scripts/enrich_ocr_meetings.py` (`OCR_PLATFORMS`),
`_data/places.yml` (oglethorpe: `platform: wixbuttons`, `since`).

- [ ] `python scripts/generate_place_meetings.py --slug oglethorpe`; expect only
  text-layer files dated here (no OCR on this machine).
- [ ] `python scripts/validate_place_meetings.py --slug oglethorpe --no-network`.
- [ ] Run every `scripts/test_*.py` and `validate_workflow_triggers.py`.
