# Oglethorpe County meetings: design

**Date:** 2026-11-29. **Size:** small change.

## Intent

Publish Oglethorpe's Board of Commissioners agendas and minutes on its county page,
tagged by topic like other counties.

**Goals:** meetings from 2026-01-01; a date is published only when it is certain.
**Not goals:** years before 2026, recorded votes, other Wix counties.
**Failure even if it runs:** a meeting shown under the wrong date, or a run that
silently drops meetings published earlier.

## What the source looks like (checked 2026-11-29)

- `/minutes-agendas` is a Wix page: "Agendas" and "Minutes" headings, a heading per
  year, then buttons labelled with a month ("June Called Mtg"). The day is only in
  the PDF. The page's markup order does not match the on-screen year groups.
- 2026: 27 buttons, 26 files. 10 files have a text layer; 16 are scans (15 of the 16
  agendas). The scans looked at (3) are clean, with the date in the heading.
- Every text file's first full date on page 1 is the meeting date. Later dates on that
  page are other meetings ("Minutes - December 1, 2025").
- The July Work Session "minutes" button links the same file as the agenda button.

## Approaches

| | Trade-off |
|---|---|
| **A. Layout plus PDF** (chosen) | Needs headless Chrome, but a mistyped year in a PDF is caught. |
| B. PDF text only | Simpler; a wrong year in a document would be published. |
| C. Hand-kept date list | No code risk; someone must update it every month. |

## Design

New adapter, platform `wixbuttons`, in `scripts/lib/wixbuttons.py`.

1. **Layout (headless Chrome, as `lib/wixtable`).** Collect section headings, year
   headings and document links with their positions. A link takes the nearest section
   and year heading above it. Its label must start with a month name; others are
   ignored. The rest of the label gives the type: regular, called meeting, work session.
2. **Day (the PDF).** Read page 1 only (`lib/pdf_text`: text layer, else OCR). Take the **first** full date. It must match the button's month and year, and
   a written weekday must match the date. Otherwise the file is skipped and counted.
   Later dates on the page are never tried.
3. **Read once.** A URL already in the previous published file keeps its date, with no
   download, as long as it still matches the button's month and year.
4. **Records.** One per (date, type): `agendaUrl`, `minutesUrl`, title such as
   "Called Meeting", body "Board of Commissioners".
5. **Same file in both sections.** Published only as the kind its heading text names
   ("Agenda" or "Minutes"); if it names neither, only the agenda link is kept.
6. **Safety.** Fail the run if the page yields no month buttons or no dated meeting. A
   file that cannot be downloaded this run never removes a meeting published earlier.
7. **Politeness.** Downloads are a minute apart; a refused one is retried once, two
   minutes later; 3 failures in a row stop the run. (First built at 2 seconds apart:
   the CI runs of 2026-11-29 got two files each and then `429`.)
8. **Tagging** reuses `enrich_ocr_meetings.py`. The scrape leaves each document's full
   text in `MEETING_TEXT_HANDOFF` (a runner temp folder, never committed), so the
   enricher does not download it again. A file it still needs is fetched at the same
   pace.

Wiring: `places.yml` (`platform: wixbuttons`, `since: "2026-01-01"`), the generator,
validator and enricher platform lists, and offline tests against a page snapshot and
extracted text.

## Limits

This computer has no OCR, so a local run dates only the 10 text files. Scanned files
are first read by the CI run after merge, which must be checked.

On 2026-11-29 the site answered `429 Too Many Requests` to the Python downloader on this
computer (curl was served). The adapter was not changed to get around it. Whether CI is
served is unknown until that run; Baker County, also on Wix, is read from CI.

## Left to the builder

Function names, the snapshot format, and log wording.
