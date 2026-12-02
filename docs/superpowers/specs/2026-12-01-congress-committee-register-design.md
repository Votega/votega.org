# Congressional Committee Register — Design

Date: 2026-12-01 · Branch: `congress-committee-register` · Status: design approved 2026-12-01
Source spec: `congress-committee-register-spec-2026-11.md` (maintainer's handoff, Nov 24 2026). This
document supersedes it where they differ; differences are called out.

## Intent

A curated register of 9 high-impact congressional committees, to start (expandable to all
committees in 2027 if there is demand) (not limited to Georgia's
delegation): who sits on each and in what role, subcommittee rosters, and the committee's hearings
and markups (schedule, witnesses, documents, video, related bills). Georgia members are highlighted
where they serve.

**Why build it now but launch later.** The 119th Congress ends 3 Jan 2027. Committee assignments for
the 120th are made over January–February, and the upstream membership files lag that. A register
launched now is stale within weeks. So the whole feature is built and tested now, against live
119th data, on a branch, and launched as a new feature once the 120th's committees are organized.
Launch should be "merge and run", not new code.

## Goals

- Rosters (members, party, state, role, rank) for each curated committee and its subcommittees.
- Meetings for each curated committee: upcoming and recent, with type, status, witnesses, witness
  and meeting documents, video links, and related bills where they can be identified.
- Clean, permanent, indexable URLs that survive renames, majority flips and Congress turnover.
- Congress-aware from day one: nothing hardcodes 119 or 120.
- A "Committees" section on member pages driven by the same data.

## Non-goals (this build)

- Committee votes, hearing transcripts (GovInfo), AI hearing summaries, weekly digest — spec v3.
  A transcript link may be shown when Congress.gov provides one; nothing else.
- Subcommittee pages. Subcommittee meetings roll up to the parent committee.
- Georgia General Assembly committees.
- Publishing to a `Votega/*` sibling repo.
- Per-Congress archive pages (`.../<slug>/119th/`). The URL space is reserved (below); building them
  is a later step.
- Merging House RSS / senate.gov XML into the schedule (spec "faster schedule" sources). Congress.gov
  showed same-day updates when probed on 2026-12-01; revisit only if Senate meetings prove late.

## Anti-goals (would be a failure even if it works)

- A roster that shows the previous Congress's members as current (the rollover gap).
- Any published URL that 404s after a rename, a retired committee, or a new Congress.
- A rollover step that only works if someone remembers it — every rollover behavior is derived
  from data and the date, or is a checklist line in `docs/RECURRING-TASKS.md`.
- "Held" or pass/fail-style facts read from a field that does not mean that (see Status, below).

## Approaches considered

**Dormancy.** (a) Running but hidden on the live site (noindex, no nav); (b) built on a branch,
nothing scheduled, launched after the rollover; (c) data job live now, pages later.
**Chosen: (b)** — maintainer's call. Note: GitHub only fires `schedule:` triggers on the default
branch, so the workflow can carry its real schedule on the branch and still cannot run until merge.

**Page URLs.** (a) Clean generated entity pages; (b) query-string pages (`/committee.html?code=`) as
in the spec — all-new files, easiest to rebase, but one self-canonical URL for every committee
(not indexable) and moving URLs later breaks the permanence rule.
**Chosen: (a)** — maintainer's call. Cost: small edits to the shared `scripts/build_entity_pages.py`,
so the branch may need a minor rebase fix at launch.

**Rebase strategy (my call).** Keep the branch almost entirely new files. Edits to shared files are
limited to: one builder registered in `build_entity_pages.py`, the member-page section in
`_includes/entity/federal-legislator.html`, `notify-workflow-failure.yml`, `_data/data_freshness.yml`,
`docs/data-catalog.md`, `docs/RECURRING-TASKS.md`. Rebase onto `main` at least once mid-way
(early January) and again at launch.

## URLs

| Page | URL |
|---|---|
| Register | `/us-congress/committees/` |
| Committee | `/us-congress/committees/<slug>/` e.g. `/us-congress/committees/house-ways-and-means/` |
| Meeting | `/us-congress/committees/meetings/<chamber>-<eventId>/` e.g. `.../meetings/house-119575/` |
| Reserved (not built) | `/us-congress/committees/<slug>/<congress-slug>/` e.g. `.../119th/` |

- No Congress number in the committee URL: the committee persists across Congresses, as member pages
  (`/us-congress/<slug>/`) do. The page always shows the current Congress.
- `committees` cannot collide with a member slug (member slugs end in `-ga-N` / `-senate`).
- **Slugs are short, hand-chosen, stored once in the curated file, never derived from the name.**
  Names change on day 1 of a Congress (Oversight was "Oversight and Accountability" in the 118th,
  renamed back for the 119th). The displayed name always comes from the data.
- Meeting URLs include the chamber because House and Senate event IDs are separate number spaces.

## Curated list — `assets/data/curated-committees.json` (maintainer input)

```json
{
  "metadata": {"description": "...", "schemaVersion": 1},
  "committees": [
    {"code": "hswm00", "thomasId": "HSWM", "chamber": "house", "slug": "house-ways-and-means",
     "status": "active", "aliases": []}
  ]
}
```

Initial list (maintainer's choice, 2026-12-01: the committees with the most direct effect on
voters, plus House Agriculture for Georgia — SNAP, the farm bill, and a Georgia chair in the 119th):
`house-appropriations` (HSAP), `house-ways-and-means` (HSWM), `house-energy-commerce` (HSIF),
`house-judiciary` (HSJU), `house-agriculture` (HSAG), `senate-appropriations` (SSAP),
`senate-finance` (SSFI), `senate-judiciary` (SSJU), `senate-help` (SSHR).
Dropped from the 11-24 spec's 12: House Rules, House Oversight, Senate Armed Services, Senate
Foreign Relations. All nine thomas IDs are present upstream; the eight from the original list were
verified on Congress.gov on 2026-12-01, and `hsag00` is checked on the first live run (Task 11).

**Rosters for every committee (11-25 decision).** The register shows pages for the curated list
only. Rosters for every committee are already kept: `freeze_congress_committees.py` saves all of
them (49 committees, 181 subcommittees for the 119th) per Congress, and the member pages list every
assignment. Expanding the register is adding lines to the curated file.

Rules:
- An entry is **never removed**. A committee that disappears gets `"status": "retired"` and
  `"retiredAfterCongress": N`; its page stays and says it no longer exists as of the (N+1)th Congress.
- `aliases`: earlier codes, in case a committee's code ever changes (none have; nothing guarantees it).
- Congress.gov `systemCode` (`hswm00`) and unitedstates `thomas_id` (`HSWM`) are both stored; the
  generator does not derive one from the other.

## Data

### Rosters

Source: unitedstates/congress-legislators `committee-membership-current.yaml` +
`committees-current.yaml`, read from **raw `main` at one pinned commit**, the same way
`freeze_congress_committees.py` does — not the unitedstates.github.io JSON mirror the spec names
(it was two months behind in Nov 2026). Party, state and district come from the live roster
`assets/data/current-members.json` (nationwide, 540 members), never from upstream's `party`, which
means majority/minority and flips meaning when the majority changes.

Roles: upstream titles vary ("Chair", "Chairman", "Vice Chair", "Ranking Member", "Ex Officio", …).
Store both `title` (verbatim, displayed) and `role` (normalized enum: `chair`, `ranking`,
`vice-chair`, `ex-officio`, `member`) for logic. Unknown titles map to `member` and are reported
by validation, not dropped.

Subcommittees exist only inside one Congress's roster. Their codes are reused for different
subcommittees across Congresses, so **nothing permanent is keyed on a subcommittee code** (no URLs,
no cross-Congress joins).

**Rollover-gap detection (the critical rule; my call, revised after review).** The upstream files
do not say which Congress they describe, and an "unseated members" count alone cannot tell a stale
roster from a fresh one: most of a stale 119th roster is still seated in the 120th (two-thirds of
senators are not up; most House incumbents win), and `current-members.json` may itself lag in early
January. So the rule is a positive signal, never an absence of red flags. For the current Congress N
(`lib/congress_session.current_congress()`), a committee's roster is `"rosterStatus": "current"`
only when **both** hold:
1. the upstream membership file has a commit dated on or after Congress N's start (3 Jan), read from
   the GitHub commits API exactly as `freeze_congress_committees.py` reads `membershipLastUpdated`; and
2. that committee's full-committee member list differs from the frozen Congress N-1 roster in
   `assets/data/federal-congresses/<N-1 slug>/committees/committee-membership.json` (committees are
   reconstituted every Congress; a byte-identical list means upstream has not touched it yet).
Otherwise `"rosterStatus": "not-yet-organized"`. If the N-1 freeze is missing, condition 2 cannot
be checked: the committee stays `not-yet-organized` and validation reports the missing freeze
(tier 2). In the rare case a committee's roster really is unchanged across Congresses, it stays
`not-yet-organized` and validation reports it after 1 March; the fix is a one-line
`"organizedCongress": N` on its curated entry. The seated-roster comparison still runs as a tier-2
report (listed members not seated), never as the deciding signal.
- `current`: member list shown, with `membershipAsOf` = upstream's last commit date, shown on the page.
- `not-yet-organized`: the page says "Committee assignments for the 120th Congress haven't been made
  yet" and shows the frozen previous Congress's roster below it, labeled "119th Congress (final)"
  (my call: the frozen roster already exists as data, so this costs only template work and avoids an
  empty page; dedicated archive pages remain a non-goal).
- `unavailable`: a committee in the curated list but absent upstream; reported by validation; the
  page stays.

Archive: `freeze_congress_committees.py` already freezes every committee's roster per Congress
(`assets/data/federal-congresses/<slug>/committees/`). The register reads frozen rosters from there
for "previous Congress" context; no new freeze is needed for rosters.

### Meetings

Source: Congress.gov API `/committee-meeting/{congress}/{chamber}` (list; `fromDateTime`/`toDateTime`
filter on update time) → `/committee-meeting/{congress}/{chamber}/{eventId}` (detail). Key:
`CONGRESS_API_KEY` secret. Volumes on 2026-12-01: 1,649 House + 1,176 Senate meetings in the 119th
(~2,800 detail calls for a full backfill, within the 5,000/hr limit).

Detail fields seen live: `type` (Hearing / Markup / Meeting), `meetingStatus`, `date`, `title`,
`location`, `committees[].systemCode`, `witnesses[]` (name, organization, position),
`witnessDocuments[]` and `meetingDocuments[]` (documentType, format, url, description),
`videos[]` (Congress.gov event page + YouTube), `hearingTranscript` (absent on both samples),
`relatedItems` (absent on a 7-bill markup).

Rules:
- **"Held" is derived, never read.** Congress.gov leaves past meetings at `Scheduled`. Status =
  `canceled` / `postponed` as reported; otherwise `held` if the date is past, else `scheduled`.
- **Related bills** come from `relatedItems` when present, else are parsed from `meetingDocuments`
  of type "Bills and Resolutions" and from the title (`H.R. 1234`, `S. 56`, `H.J.Res.`, …). Each bill
  links to Congress.gov; to our own page only where one exists. Parsed bills are marked
  `"source": "parsed"`.
- Keep a meeting if any of its `committees[].systemCode` is a curated code, or a subcommittee of
  one (subcommittee codes share the parent's first four characters, e.g. `hswm01` → `hswm00`).
- Every record carries `congress`. After 3 Jan, "Recent meetings" shows the previous Congress's
  meetings, labeled with that Congress, until the new Congress has its own.
- Incremental: each run lists updates since the last run's `updatedAt` and fetches detail only for
  new or changed event IDs. The first run backfills; the generator must be resumable across runs if
  a backfill is cut short.
- Backfill scope (maintainer's call, 2026-12-01): the scheduled run covers the current Congress
  only. The 119th is used as live test data on the branch; its meetings are backfilled as archive
  history in a separate dispatched run after launch (workflow input `congress`), not at launch.
- **Budget (my call).** `CONGRESS_API_KEY` is shared with other workflows (5,000 req/hr). A run
  spends at most 2,000 calls, then stops cleanly and records where it got to; the next run (or a
  re-dispatch) resumes. A full Congress backfill (~2,800 calls) therefore takes about two runs.
- **Append-only (my call).** A meeting file, once written, is never deleted: a meeting that later
  disappears from Congress.gov keeps its page, marked `"sourceRemoved": true`. Volume for 12
  committees is roughly 1,000 meetings per Congress (a third of ~2,800), a few KB each — small next
  to the site's existing per-entity data; revisit in `docs/scaling-and-limits.md` terms if the
  curated list grows a lot.

### Output files (all under `assets/data/committees/`, written with `lib/atomic_io.py`)

- `committees.json` — per curated committee: code, thomasId, chamber, slug, status, current name,
  url, `rosterStatus`, `membershipAsOf`, chair and ranking member, `members[]` `{bioguideId, name,
  party, state, district, title, role, rank, isGeorgia}`, `subcommittees[]` `{code, name, members[]}`.
- `meetings-index.json` — light list for schedule/recent views: `{id: "<chamber>-<eventId>",
  congress, committeeCode, subcommitteeCode, type, title, date, status, hasWitnesses, hasVideo,
  hasTranscript}`.
- `meetings/<chamber>-<eventId>.json` — full detail.
- Every file: `metadata` with `generatedAt`, `count`, `congress`, `sources`; `null` for missing
  optional fields, never empty strings.

Georgia membership is derived from the live roster's `state`, never a hardcoded list.

## Pages

Generated by a new builder registered in `CATEGORY_BUILDERS` in `scripts/build_entity_pages.py`,
reading `committees.json` / `meetings-index.json` (a new source for that script; it currently reads
`search-entities.json`). Server-rendered summary plus client JS for the detail, as the other entity
types do. Template in `_includes/entity/committee.html` and `_includes/entity/committee-meeting.html`.

- **Register** — one card per curated committee: chamber, current name, chair / ranking member, next meeting, meetings this
  Congress. Georgia members shown on the card.
- **Committee** — members grouped by party with roles; Georgia members highlighted; subcommittees as
  collapsible rosters; upcoming meetings; recent meetings with a hearings/markups filter; data date;
  "not yet organized" and "retired" states.
- **Meeting** — title, date and status, committee/subcommittee, location, witnesses, documents,
  related bills, video, transcript link if any.
- **Member pages** — the existing "Committees" list in `federal-legislator.html` gains roles and
  links to the register for curated committees. Non-curated committees stay plain text.
- Roster links: Georgia members → their `/us-congress/<slug>/` page. Other members have no page of
  their own on the site → link to Congress.gov (builder to confirm whether `member.html?id=` renders
  non-Georgia members acceptably; if not, Congress.gov).
- Gap messages in the UI: "Transcripts are usually published months after a hearing"; related bills
  "identified from the meeting's documents" when parsed.
- Design-system rules apply: role tokens only, party colors only for party, Font Awesome icons,
  `?v=` cache-busting, `getBasePath()` for every data URL (pages live under a clean path), checked
  at 375 and 1280 px.

## Workflow — `.github/workflows/update-congress-committees.yml`

Daily schedule, `workflow_dispatch` with `budget` and `congress` inputs (default: current Congress). Runs the roster and meetings generators,
validates, commits generated JSON, dispatches the deploy (bot commits fire no `on: push`). Follows the
tier-1/tier-2 validator split: tier 1 fails only on self-contradiction (counts vs `metadata.count`,
required fields, every curated code present, no meeting without a curated committee); tier 2
reports world changes (roster not yet organized, committee missing upstream, unknown title) and the
commit proceeds. Per-source quarantine: a failing committee or source keeps its last good data and
the job fails at the end. Any floor also enforced in a generator is changed in both places.

Same commit: `notify-workflow-failure.yml` entry, `_data/data_freshness.yml` stale-stamp window and
recorder call, `docs/data-catalog.md` rows. `python scripts/validate_workflow_triggers.py` passes.

## Testing (on the branch, against live 119th data)

- `scripts/test_committee_register.py` (standalone, offline, no pip packages at module import —
  YAML parsing imported lazily): fixtures for (1) a current 119th roster, (2) a current 120th
  roster, (3) the gap: date in the 120th, upstream still listing the 119th → `not-yet-organized`,
  (4) a renamed committee (slug unchanged), (5) a retired committee (page still built),
  (6) majority flip (party from roster, not upstream), (7) a 7-bill markup with no `relatedItems`
  (bills parsed), (8) a past meeting left at `Scheduled` → `held`.
- Negative control: break each guard and confirm the test fails.
- Local `jekyll serve` check of register, a House and a Senate committee, a hearing and a markup,
  and a member page, at 375 and 1280 px, on the clean URLs.

## Launch checklist (in `docs/RECURRING-TASKS.md` §3b once merged; a pointer on the branch until then)

1. Wait until the 120th's committees are organized (House and Senate organizing resolutions adopted
   and upstream membership updated); the gap detector reports `current` for every curated committee.
2. Check the curated list against the 120th's committees: renamed (slug stays), retired, new.
3. Rebase onto `main`, run tests, merge.
4. Dispatch the workflow for the current Congress (its first run backfills it; expect ~1–2 runs at
   the 2,000-call budget); confirm counts; deploy; purge Cloudflare.
5. After launch: dispatch with `congress: 119` (~2 runs) to backfill the 119th's meetings as history.
6. Add nav/hub links and the sitemap entry.

## Left to the builder

- The gap-detection threshold and its exact form.
- Bill-number regex coverage and how parsed bills map to Congress.gov URLs.
- Page copy beyond the gap messages above; card and roster layout within the design system.
- Whether the backfill is chunked by date or by page.
