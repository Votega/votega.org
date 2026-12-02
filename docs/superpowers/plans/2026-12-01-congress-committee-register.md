# Congressional Committee Register Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the committee register (rosters + meetings + pages) on branch `congress-committee-register`, tested against live 119th data, dormant until merged after the 120th Congress organizes.

**Architecture:** Two generators write `assets/data/committees/` (rosters from unitedstates/congress-legislators at a pinned commit; meetings from the Congress.gov committee-meeting API, incremental and budgeted). Pure logic lives in two `scripts/lib/` modules so tests need no network. `scripts/build_entity_pages.py` gains one builder that emits the register, committee and meeting pages; their templates render detail client-side like the other entity types.

**Tech Stack:** Python 3.12 (stdlib + PyYAML, imported lazily), Jekyll, inline JS, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-01-congress-committee-register-design.md` (approved, commit 1b420715). Read it before any task.

## Global Constraints

- Never commit generated data on this branch (anything under `assets/data/committees/`); the launch backfill writes it fresh. The maintainer input `assets/data/curated-committees.json` is committed. Never print or commit `CONGRESS_API_KEY`.
- Nothing hardcodes 119 or 120: the Congress comes from `lib.congress_session.current_congress()`; ordinals from `congress_ordinal()`; start date is `date(congress_years(n)[0], 1, 3)`.
- All data writes via `lib.atomic_io.write_json_atomic`. Missing optional fields are `None`, never `""`. Every output has `metadata` with `generatedAt`, `count`, `congress`, `sources`.
- HTTP via `lib.http.fetch_json` / `fetch_bytes` (retries 429/5xx, `None` on other 4xx). Pass `redact=` the API key.
- Tests are standalone `scripts/test_*.py` using the repo's `check(label, got, want)` / `failures` pattern (see `scripts/test_freeze_congress_committees.py`), exit 1 on failure, no network, no module-level `import yaml`.
- Party, state, district always from `assets/data/current-members.json` (`partyName`, `state` full name, `district`); upstream `party` (majority/minority) is never stored as party. Georgia = `state == "Georgia"`.
- URLs: register `/us-congress/committees/`; committee `/us-congress/committees/<slug>/`; meeting `/us-congress/committees/meetings/<chamber>-<eventId>/`. Slugs come only from the curated file.
- Pages: role tokens only (`var(--color-…)`), party colors only for party, Font Awesome icons, `?v={{ site.time | date: '%s' }}` on any new first-party script/style tag, every data URL through `getBasePath()`; check at 375 and 1280 px.
- Meeting files are append-only; a run spends at most `MEETING_CALL_BUDGET = 2000` Congress.gov calls.

## Review Focus

1. A meeting held jointly by a curated and a non-curated committee (or two curated ones) — expect it on every curated committee it belongs to, once each. Test in Task 4 (`joint meeting lists both curated parents`).
2. A meeting with no `date` (TBD) — expect status `scheduled`, sorted after dated ones, no crash. Test in Task 4 (`undated meeting`).
3. A committee member upstream lists who is not yet in `current-members.json` (sworn in, not yet on Congress.gov) — expect them shown with upstream name, `party: None`, reported tier 2, not dropped. Test in Task 2 (`member missing from live roster kept`).
4. A Congress.gov detail fetch that fails mid-run — expect the event retried next run (not marked seen), other events still written, previous file for that event kept. Test in Task 5 (`failed detail not marked seen`).
5. The deploy that runs after merge but before the first workflow run (no `assets/data/committees/committees.json`) — expect the page builder to skip committees with 0 pages and NOT count as a failed category. Test in Task 7 (`no data -> zero pages, not failed`).

---

### Task 1: Curated list and role normalization

**Files:**
- Create: `assets/data/curated-committees.json`
- Create: `scripts/lib/committee_rosters.py`
- Test: `scripts/test_committee_rosters.py`

**Interfaces:**
- Produces: `load_curated(path) -> list[dict]` (raises `ValueError` on duplicate slug/code, missing field, bad `status`); `normalize_role(title: str | None) -> str`; `ROLE_ORDER = ("chair", "ranking", "vice-chair", "ex-officio", "member")`.

- [ ] **Step 1: Write `assets/data/curated-committees.json`** with the 9 entries from the spec's "Initial list", each `{"code", "thomasId", "chamber", "slug", "status": "active", "aliases": []}` (codes lower-case `hsap00`…, thomasId upper `HSAP`…), plus `metadata` `{description, schemaVersion: 1}`.
- [ ] **Step 2: Write failing tests**: `load_curated` on the real file returns 9 entries with 9 unique slugs (incl. `house-agriculture` / `hsag00` / `HSAG`); rejects a duplicate slug, a duplicate code, a missing `slug`, `status: "gone"`; accepts `status: "retired"` with `retiredAfterCongress: 119`; accepts optional `organizedCongress`. `normalize_role`: `"Chair"`, `"Chairman"`, `"Chairwoman"` → `chair`; `"Ranking Member"` → `ranking`; `"Vice Chair"`, `"Vice Chairman"` → `vice-chair`; `"Ex Officio"` → `ex-officio`; `None` → `member`; `"Co-Chair Emeritus"` → `member`.
- [ ] **Step 3: Run** `python scripts/test_committee_rosters.py` — expect FAIL (module missing).
- [ ] **Step 4: Implement** `load_curated`, `normalize_role` (case-insensitive, whitespace-trimmed).
- [ ] **Step 5: Run** the test — expect PASS.
- [ ] **Step 6: Commit** `git add assets/data/curated-committees.json scripts/lib/committee_rosters.py scripts/test_committee_rosters.py && git commit -m "Committee register: curated list and role normalization"`

### Task 2: Roster status and committee records

**Files:**
- Modify: `scripts/lib/committee_rosters.py`
- Test: `scripts/test_committee_rosters.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `roster_status(entry: dict, upstream_members: list | None, prior_members: list | None, membership_committed_at: str | None, congress: int) -> str` returning `"current" | "not-yet-organized" | "unavailable"`.
  - `build_committee_record(entry, committees_yaml_item: dict | None, membership: dict, roster_by_bioguide: dict, prior_membership: dict | None, membership_committed_at, congress) -> tuple[dict, list[str]]` — the record for `committees.json` and a list of tier-2 notes.
  - `prior_membership_path(data_dir: str, congress: int) -> str` → `<data_dir>/federal-congresses/<ordinal(congress-1)>/committees/committee-membership.json`.

Rules for `roster_status` (spec "Rollover-gap detection"): `unavailable` if `upstream_members is None`; `current` if `entry.get("organizedCongress") == congress`; else `current` only if `membership_committed_at` (ISO) is on/after `date(congress_years(congress)[0], 1, 3)` AND `prior_members is not None` AND the set of `(bioguide, title, rank)` differs between upstream and prior; otherwise `not-yet-organized`.

Record shape: `{code, thomasId, chamber, slug, status, name, url, rosterStatus, membershipAsOf, chair, ranking, members[], subcommittees[], georgiaMembers}`; `members[]` items `{bioguideId, name, party, state, district, title, role, rank, isGeorgia}` sorted by role order then rank; `chair`/`ranking` are `{bioguideId, name}` or `None`; subcommittee items `{code, name, members[]}` with code `thomasId + sub thomas_id`; when `rosterStatus != "current"`, `members` and `subcommittees` are `[]` and the record carries `previousCongress: {congress, members[]}` built from the prior freeze (or `None`).

- [ ] **Step 1: Write failing tests** with in-memory fixtures (no files): (1) 119th, commit 2026-11-04, list differs from a fake 118th prior → `current`; (2) congress 120, commit 2026-11-04 → `not-yet-organized`; (3) congress 120, commit 2027-01-20, list identical to 119th prior → `not-yet-organized`; (4) same as 3 but list changed → `current`; (5) prior `None` → `not-yet-organized`; (6) `organizedCongress: 120` with identical list → `current`; (7) upstream missing → `unavailable`; (8) majority flip: upstream `party: "majority"` for a Democrat → record `party == "Democratic"`; (9) `member missing from live roster kept`: name from upstream, `party is None`, a note mentions the bioguide; (10) `not-yet-organized` record has `members == []` and `previousCongress.members` non-empty; (11) GA member `isGeorgia True`, listed in `georgiaMembers`; (12) renamed committee: name comes from YAML, slug unchanged.
- [ ] **Step 2: Run** — expect FAIL.
- [ ] **Step 3: Implement** the three functions. Display name from the roster via `lib.federal_pages.member_name`, else upstream `name`.
- [ ] **Step 4: Run** — expect PASS.
- [ ] **Step 5: Commit** "Committee register: rollover-aware roster status and records".

### Task 3: Roster generator

**Files:**
- Create: `scripts/generate_committee_rosters.py`
- Test: `scripts/test_generate_committee_rosters.py`

**Interfaces:**
- Consumes: Task 2; from `freeze_congress_committees`: `HEAD`, `LAST_CHANGE`, `RAW`, `SOURCES`, `parse_yaml` (import, don't copy).
- Produces: `generate(data_dir: str, out_path: str, *, congress: int | None = None, fetch=fetch_bytes, fetch_meta=fetch_json, parse=parse_yaml) -> dict` writing `assets/data/committees/committees.json`: `{metadata: {generatedAt, count, congress, sources: {membership: url, committees: url, membershipCommittedAt}, notes: [...]}, committees: [...]}`. CLI: `python scripts/generate_committee_rosters.py [--data-dir assets/data]`; exits 1 if upstream HEAD or either YAML cannot be fetched (writes nothing).

- [ ] **Step 1: Write failing tests** with fake fetchers and a temp data dir holding a minimal `current-members.json`, `curated-committees.json` (2 entries) and a prior freeze: writes 2 records; `metadata.count == 2`; source URLs contain the pinned sha; a fetch returning `None` raises/exit 1 and leaves no file; `LAST_CHANGE` failing → `membershipCommittedAt None` → every record `not-yet-organized` (never `current` on missing evidence).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** "Committee register: roster generator".

### Task 4: Meeting shaping (pure)

**Files:**
- Create: `scripts/lib/committee_meetings.py`
- Test: `scripts/test_committee_meetings.py`

**Interfaces:**
- Produces:
  - `meeting_id(chamber: str, event_id: str) -> str` → `"house-119575"`.
  - `parent_code(system_code: str) -> str` → `"hswm01"` → `"hswm00"`.
  - `derive_status(meeting_status: str | None, date_iso: str | None, now: datetime) -> str` → `canceled | postponed | held | scheduled`.
  - `parse_bill_refs(text: str, congress: int) -> list[dict]` → `[{"type": "hr", "number": 6130, "congress": 119, "url": "https://www.congress.gov/bill/119th-congress/house-bill/6130", "source": "parsed"}]`, deduped, order of first appearance. Types and congress.gov path segments: `hr` house-bill, `hres` house-resolution, `hjres` house-joint-resolution, `hconres` house-concurrent-resolution, `s` senate-bill, `sres` senate-resolution, `sjres` senate-joint-resolution, `sconres` senate-concurrent-resolution.
  - `shape_meeting(detail: dict, curated_codes: set[str], now: datetime) -> dict | None` — `None` if no committee/subcommittee maps to a curated code; else the full record `{id, eventId, chamber, congress, type, title, date, status, rawStatus, location, committeeCodes[], subcommitteeCodes[], witnesses[], witnessDocuments[], meetingDocuments[], videos[], transcript, relatedBills[], updateDate, sourceRemoved: False}`.
  - `index_entry(record: dict) -> dict` → `{id, congress, committeeCodes, subcommitteeCodes, type, title, date, status, hasWitnesses, hasVideo, hasTranscript}`.
  - `sort_key(entry) -> tuple` — dated before undated, then date.

`relatedBills`: `relatedItems` bills if present (`source: "congress.gov"`), else `parse_bill_refs` over the title plus `meetingDocuments` of `documentType == "Bills and Resolutions"`.

- [ ] **Step 1: Write failing tests** using the two live samples recorded during scoping as fixtures (hearing 119575: 4 witnesses, 2 videos, `meetingStatus "Scheduled"`, date 2026-10-06 → with `now` 2026-12-01 status `held`; markup 119574: no `relatedItems`, title `"H.R. 10357, H.R. 10334, H.R. 6130, H.R. 5439, H.R. 4093, H.R. 10346, and H.R. 10356"` → 7 parsed bills, `source "parsed"`). Plus: `"Canceled"`/`"Cancelled"` → `canceled`; future date → `scheduled`; `undated meeting` → `scheduled` and sorts last; `joint meeting lists both curated parents` (`hswm00` + `hsif02` → `committeeCodes == ["hsif00", "hswm00"]` sorted, `subcommitteeCodes == ["hsif02"]`); non-curated only → `None`; `S. 56` and `S.J.Res. 3` parse; `"PN 1273"` does not.
- [ ] **Step 2–4:** run FAIL, implement, run PASS.
- [ ] **Step 5: Commit** "Committee register: meeting shaping".

### Task 5: Meetings generator (incremental, budgeted, append-only)

**Files:**
- Create: `scripts/generate_committee_meetings.py`
- Test: `scripts/test_generate_committee_meetings.py`

**Interfaces:**
- Consumes: Task 4, `load_curated` (Task 1).
- Produces: `run(data_dir: str, *, congresses: list[int], api_key: str, budget: int = 2000, now=None, fetch=fetch_json) -> dict` (summary `{calls, written, skipped, failed, complete: {"<congress>-<chamber>": bool}}`). Files: `assets/data/committees/meetings/<id>.json`, `assets/data/committees/meetings-index.json` (all Congresses, `metadata.congresses`), `assets/data/committees/meetings-state.json` `{"<congress>-<chamber>": {"watermark": iso | null, "backfill": {"offset": int, "done": bool}, "seen": {eventId: updateDate}}}`. CLI: `--data-dir`, `--congress N` (repeatable; default the current Congress only), `--budget`; key from env `CONGRESS_API_KEY` (exit 1 if unset).

Behavior: list endpoint `https://api.congress.gov/v3/committee-meeting/{congress}/{chamber}?format=json&limit=250&offset=…` (backfill, until `pagination.next` is absent → `done`), then incremental with `fromDateTime=<watermark>`. Fetch detail only when `seen[eventId] != updateDate`. Non-curated details are recorded in `seen` only. Stop when `calls == budget`, saving state; watermark advances only to the oldest `updateDate` not yet processed. A detail fetch returning `None` is not marked seen. Existing meeting files are never deleted; an event whose detail returns a not-found error body is rewritten with `sourceRemoved: True`.

- [ ] **Step 1: Write failing tests** with a fake `fetch` keyed by URL: backfill of 3 list items (2 curated) writes 2 files + index count 2; second run with nothing new makes 1 list call and 0 detail calls; changed `updateDate` refetches one; budget 2 stops with `complete False` and resumes next run to the same final state; `failed detail not marked seen`; an existing file absent from upstream is kept; the key never appears in any written file.
- [ ] **Step 2–4:** FAIL, implement, PASS.
- [ ] **Step 5: Commit** "Committee register: meetings generator".

### Task 6: Validator (tier 1 / tier 2)

**Files:**
- Create: `scripts/validate_committee_register.py`
- Test: `scripts/test_validate_committee_register.py`

**Interfaces:**
- Produces: `tier1(data_dir) -> list[str]` (errors), `tier2(data_dir, baseline: dict | None) -> list[str]` (report lines). CLI `--data-dir`, `--baseline-ref HEAD`, `--report-out PATH`; exit 1 only on tier-1 errors.

Tier 1: `metadata.count` matches lists; required fields present; every curated code has a record; every slug matches the curated file; every index entry has a file and every `committeeCodes` value is curated; no duplicate ids. Tier 2: committees not `current`; notes from the roster generator (unseated members, unknown titles); any committee `not-yet-organized` after 1 March of an odd year; missing prior freeze; meetings backfill incomplete; count drops vs baseline.

- [ ] **Step 1: Write failing tests** for each tier-1 rule (one broken fixture each) and a clean fixture passing; tier-2 lines for a `not-yet-organized` committee dated 2027-03-02.
- [ ] **Step 2–4:** FAIL, implement, PASS. Negative control: revert one rule's check and confirm its test fails, then restore.
- [ ] **Step 5: Commit** "Committee register: validator".

### Task 7: Page builder

**Files:**
- Modify: `scripts/build_entity_pages.py` (add `build_committees`; register `("Committees", build_committees)` at the end of `CATEGORY_BUILDERS`)
- Test: `scripts/test_committee_pages.py`

**Interfaces:**
- Consumes: `committees.json`, `meetings-index.json` (shapes from Tasks 2 and 5); existing `write_page`, `breadcrumbs`, `json_ld`, `resolve_lastmod`, `yaml_quote`, `_date_only`.
- Produces: `build_committees(records, urls, prior, new_state) -> int` writing `_entities/us-congress-committees/index.html` (permalink `/us-congress/committees/`), `_entities/us-congress-committees/<slug>.html`, `_entities/us-congress-committee-meetings/<id>.html`; `urls["us-congress-committees"] = {code: permalink}`. Each page body sets `window.VOTEGA_ENTITY = {"id": …}` and includes `entity/committee-register.html`, `entity/committee.html` or `entity/committee-meeting.html`. Breadcrumbs: Home → U.S. Congress (`/federal-reps`) → Committees → page. Server-rendered summary per committee page: name, chamber, chair and ranking member (or the not-yet-organized sentence), Georgia members.

- [ ] **Step 1: Write failing tests** (monkeypatch `SRC_DIR`/`ENTITIES_DIR` to temp dirs): 9 committee pages with the curated permalinks; a `retired` entry still gets a page whose summary says it no longer exists as of the `retiredAfterCongress + 1` Congress (ordinal); a `not-yet-organized` record's summary contains "haven't been made yet"; 2 index entries → 2 meeting pages at `/us-congress/committees/meetings/house-119575/`; `no data -> zero pages, not failed` (no `committees.json` → returns 0, raises nothing).
- [ ] **Step 2–4:** FAIL, implement, PASS. Also run `python scripts/test_build_entity_pages*.py` if present — expect PASS (no regressions).
- [ ] **Step 5: Commit** "Committee register: entity pages".

### Task 8: Page templates

**Files:**
- Create: `_includes/entity/committee-register.html`, `_includes/entity/committee.html`, `_includes/entity/committee-meeting.html`

Content per the spec's Pages section. Data: `getBasePath() + 'assets/data/committees/…'`. Committee page: members grouped by party with role labels (verbatim `title`), Georgia members highlighted (icon + label, not color alone), subcommittees in `<details>`, upcoming then recent meetings with a Hearings / Markups / All filter, `membershipAsOf` stamp, not-yet-organized state showing `previousCongress` labeled "<ordinal> Congress (final)", retired state. Roster links: Georgia → `urls` permalink; others → `https://www.congress.gov/member/<bioguideId>` (decide after checking whether `member.html?id=` renders non-Georgia members properly; record the choice in the commit message). Meeting page: title, date in Eastern time, status, committee links, location, witnesses, documents, related bills ("identified from the meeting's documents" when `source == "parsed"`), videos, transcript or "Transcripts are usually published months after a hearing." Loading and empty states.

- [ ] **Step 1:** Generate local data: with your `CONGRESS_API_KEY` set in your shell, `python scripts/generate_committee_rosters.py` and `python scripts/generate_committee_meetings.py --budget 300`; then `python scripts/build_entity_pages.py`.
- [ ] **Step 2:** Implement the three includes.
- [ ] **Step 3: Verify** with `bundle exec jekyll serve --port 4000` (launch config "jekyll"): `/us-congress/committees/`, `/us-congress/committees/house-ways-and-means/`, `/us-congress/committees/senate-foreign-relations/`, one hearing and one markup page; no console errors; at 375 and 1280 px no content leaves its card; dark theme readable. `python scripts/test_color_tokens.py` — PASS.
- [ ] **Step 4: Commit** the includes only (`git status` must show no `assets/data/committees/` files staged) — "Committee register: page templates".

### Task 9: Member-page Committees section

**Files:**
- Modify: `_includes/entity/federal-legislator.html:1899-1903`

The existing list (names only, from `current-members.json`) stays; for a member found in `committees.json`, each curated committee becomes a link to its register page with the member's `title` beside it. Load `committees.json` lazily; failure leaves the plain list (no error shown).

- [ ] **Step 1:** Implement. **Step 2: Verify** on `/us-congress/<a GA member on Appropriations or Ways and Means>/` locally, and on a former-member page (unchanged). **Step 3: Commit** "Committee register: link member committees".

### Task 10: Workflow and project wiring

**Files:**
- Create: `.github/workflows/update-congress-committees.yml`
- Modify: `.github/workflows/notify-workflow-failure.yml`, `_data/data_freshness.yml`, `docs/data-catalog.md`, `docs/RECURRING-TASKS.md` (§3b launch/rollover checklist from the spec), `scripts/run-script-tests` wiring only if tests are not auto-discovered

Workflow (`name: Update congressional committees (daily, 07:30 UTC)`): `schedule` cron `30 7 * * *`, `workflow_dispatch` inputs `budget` (default 2000) and `congress` (blank = current; `119` backfills the 119th after launch); `concurrency: update-congress-committees`; `ubuntu-24.04`, `timeout-minutes: 60`; install `pyyaml`; run the two tests from Tasks 2 and 4, both generators (`CONGRESS_API_KEY: ${{ secrets.CONGRESS_API_KEY }}`), each with `continue-on-error` and its outcome re-raised after commit (per-source quarantine), the validator with `--report-out`, commit `assets/data/committees` with `git add -f`, `python scripts/record_data_checked.py congress-committees` + `bash scripts/commit_freshness.sh "Record congress-committees check date"`, dispatch `deploy-pages.yml`. Freshness: `congress-committees: { window_days: 3, cadence: "daily 07:30 UTC" }`.

- [ ] **Step 1:** Implement. **Step 2: Run** `python scripts/validate_workflow_triggers.py` — PASS; run every `scripts/test_committee*.py` and `scripts/test_*validate_committee*` — PASS. **Step 3: Commit** "Committee register: workflow, freshness, catalog, runbook".

### Task 11: Live 119th check (no commit of data)

- [ ] **Step 1:** With the key in your shell, run the meetings generator with `--congress 119` repeatedly until `complete` is true for both chambers (≈2 runs at budget 2000); run the roster generator; run the validator — expect tier 1 clean, tier 2 listing nothing unexpected for the 119th.
- [ ] **Step 1b:** Confirm `hsag00` resolves on Congress.gov (`/committee/house/hsag00`) and House Agriculture meetings appear.
- [ ] **Step 2:** Spot-check five meetings against congress.gov (status, witnesses, bills) and three rosters against the committee websites (chair, ranking member, count).
- [ ] **Step 3:** Rebuild pages and re-check Task 8's URLs on full data.
- [ ] **Step 4:** Record the counts and any surprises in `docs/RECURRING-TASKS.md` §3b's committee section (expected sizes at launch); commit that doc change only. Delete or leave untracked the generated data (`git status` clean of `assets/data/committees/`).
