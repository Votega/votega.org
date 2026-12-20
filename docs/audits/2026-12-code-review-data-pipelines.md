# Code Review — Data Pipelines (2026-12-17)

Read-only review of the votega.org data pipelines: `scripts/` producers, `scripts/lib/`,
`.github/workflows/`, the sibling-repo publish path, and tests. No code was changed.
Every finding below was checked against the code at the cited line on `main` (at review time).
It follows up on [`2026-10-13-data-pipeline-audit.md`](2026-10-13-data-pipeline-audit.md).

**Tests run:** all 212 `scripts/test_*.py` suites, the same loop `run-script-tests.yml` runs.
**All pass** (about 40 s, stdlib only).

## TL;DR (top 10)

1. **[High, time-sensitive] `ACTIVE_SESSION` is still `"2026_ss"`, and nothing checks it against
   legis.ga.gov** (`scripts/lib/ga_sessions.py:54`). The 2027–28 General Assembly convenes in about four
   weeks. The daily January–April bills job fetches only `ACTIVE_SESSION`, so until someone edits the
   constant by hand it keeps re-fetching the closed special session and publishes no 2027 bills. The
   validator reports this as tier-2 information and commits anyway.
2. **[High] Party-tally enrichment re-tallies every session against the live roster**
   (`scripts/enrich_bills_with_party_votes.py:67,121`). Only the order of the rollover steps keeps it
   safe. If the roster rolls over before the bills file does, the 2025–26 tallies silently undercount
   members who left. No validator checks that the tallies add up to yea + nay.
3. **[Medium] The executive-order job never goes back to the previous year after 1 January**
   (`scripts/fetch_ga_executive_orders.py:29,471`). Orders signed in late December and posted in
   January are missed until someone runs a manual backfill.
4. **[Medium] Retry loops do not recover from a rebase conflict.** 34 workflows retry
   `git pull --rebase && git push`, and only 2 run `git rebase --abort`. After one conflict, every
   later attempt fails at once. `ga-bills.json` is written by two workflows in different concurrency
   groups.
5. **[Medium] Sibling-repo publishing is not atomic across files** (`scripts/lib/sibling_publish.py:472-478`).
   Each file is its own Contents-API commit, so a failure partway through leaves the published JSON,
   CSV, schema and manifest out of step. `ga-legislation` also has two publish paths.
6. **[Medium, security] All 172 `uses:` references are mutable tags.** None is pinned to a SHA, there is
   no `dependabot.yml`, and those actions run in jobs that hold classic repo-scope PATs.
7. **[Low] The bills file is enriched after it is validated, and the enriched file is what gets
   committed** (`update-ga-bills.yml`: the validate step comes before the enrich step and the commit).
8. **[Low] The push-triggered publish workflow's tier-2 check compares a commit with itself**
   (`--baseline-ref HEAD` on a `push` event). It also never fires for bot commits (2026-10-13 audit §2.2,
   still open).
9. **[Low, security] `workflow_dispatch` inputs are interpolated straight into `run:` shell**
   (`backfill-ga-executive-orders.yml:56,69,114`, `freeze-ga-roster.yml:46,51`).
10. **[Low] Maintainability and cost:** 15 producers have no test; 34 copies of the push loop are
    pasted inline; the news job runs 8 times a day for 2 deploys; `docs/data-schemas.md` is
    missing some fields.

### Progress since the 2026-10-13 audit (verified)

| 10-13 finding | Now |
|---|---|
| `timeout-minutes` on 2 of 46 workflows | 66 of 67 |
| `concurrency` on 4 of 46 | 38 of 67. Every group is per-workflow; there is no shared `main`-writer group |
| `python-version: '3.x'` | `'3.12'` everywhere |
| Nothing runs the tests | `run-script-tests.yml` runs all 212 suites |
| Bills producer not incremental | Fixed: only the active session is fetched, with `FULL_REFRESH` as an escape hatch |
| Hand-pinned validator floors (finance, EO, search corpus, finance history) | Replaced by tier-1 and tier-2 validators |
| Unchanged-output commits | `only_keys_changed.py` used in 11 workflows; sibling PUT skips identical blobs (`sibling_publish.py:445`) |
| No SHA pinning, no Dependabot | **Still open** (finding 6) |
| `publish-*` `on: push` cannot fire for bot commits | **Still open.** Worked around with inline publishes (finding 5) |
| News cadence 8×/day | **Still open** (`update-ga-news.yml`, `0 */3 * * *`) |

## Findings

| # | Sev | File:line | Issue | Failure scenario | Suggested fix | Effort |
|---|---|---|---|---|---|---|
| 1 | High | `scripts/lib/ga_sessions.py:46-54`; `.github/workflows/update-ga-bills.yml:20` (daily Jan–Apr cron) | `ACTIVE_SESSION = "2026_ss"` and `SESSION_NAMES` are set by hand. `generate_legis_sessions.py:60` calls `ACTIVE_SESSION` "editorial". `watch_ga_soap_rollover.py` only appends to a log. No validator compares the active session with SOAP's `IsDefault` regular session. | From January 2027 the daily run fetches the closed special session again, carries the 2025–26 bills forward, and passes tier 1. The 2027 bills never appear and the run stays green. | Add a tier-1 check (or a failing step in `update-ga-bills.yml` / `update-legis-sessions.yml`): if `ga-legis-sessions.json` has an `IsDefault` regular session newer than every key in `SESSION_NAMES`, fail with "flip ACTIVE_SESSION, see RECURRING-TASKS §3". | S |
| 2 | High | `scripts/enrich_bills_with_party_votes.py:67` (`party_map` from the live `ga-members.json`), `:121` (loops over all bills, no session filter); called from `update-ga-bills.yml` and `update-ga-votes.yml:188` | Tallies are recomputed for every session against today's roster. `docs/ga-biennium-rollover-decisions.md:56` says this is safe only because the two files roll over together. Nothing enforces that, and `validate_ga_bills.py` / `validate_ga_votes.py` never check `partyTally`. | `update-ga-members --new-biennium` lands before the bills file resets. The next daily bills run re-tallies 2025–26 votes against the 2027 roster. Departed members disappear from the tallies and party switchers move. The change is silent and is published to `ga-legislation`. | Re-tally only bills in `fetchedSessions` and keep the existing `partyTally` for preserved sessions. Add a tier-1 check that the counted party votes equal yea + nay, with a small tolerance for members without a party. | M |
| 3 | Medium | `scripts/fetch_ga_executive_orders.py:29` (`YEAR = datetime.now().year`), `:471` | With no arguments the daily job fetches only the current year, using the runner's UTC clock. | An order signed on 30 December and posted on 3 January is never fetched. Its year file is frozen once the calendar turns. | From January to roughly mid-February, default to `[YEAR-1, YEAR]`. | S |
| 4 | Medium | 34 workflows, e.g. `update-ga-bills.yml:205-209`, `scripts/commit_freshness.sh:15-20`; separate groups `update-ga-bills` and `update-ga-votes` both write `ga-bills.json` (`update-ga-votes.yml:188-200`) | The loop is `for 1..3: git pull --rebase origin main && git push`. Only 2 files call `git rebase --abort`. | A content conflict, for example two jobs overlapping on `ga-bills.json` (90-minute timeout), leaves the tree mid-rebase. Attempts 2 and 3 fail immediately and the run's data is discarded (loudly). | Write one `scripts/push_with_retry.sh` that runs `git rebase --abort`, `git reset --hard origin/main` and regenerates, as the sibling publish loop does. Or put every workflow that writes the same file in one shared `concurrency` group. Replace the 34 copies with the script. | M |
| 5 | Medium | `scripts/lib/sibling_publish.py:472-478`; two writers to `Votega/ga-legislation`: the inline Contents-API publish (`update-ga-bills.yml:224-227`, `update-ga-votes.yml:250-254`) and the git-push workflow `publish-ga-bills-to-ga-legislation.yml` | Each artifact is its own PUT and its own commit. Retries are per file. | A 5xx or timeout after `ga-bills.json` is published but before the CSV, schema or manifest leaves consumers with a mismatched set. Two publish mechanisms for one repo also double the code to keep in step. | Publish one commit through the Git Data API (blobs, then a tree, then a commit, then a ref update), or at least write the manifest last. Remove one of the two ga-legislation paths. | M |
| 6 | Medium | `.github/workflows/*.yml`: 172 `uses:` references, 0 SHA-pinned; no `.github/dependabot.yml`; `publish-results-to-ga-races-elections.yml:3-4` documents a classic PAT with `repo` scope | Actions on mutable tags run in jobs that hold cross-repo PATs. | A compromised or re-pointed tag (`actions/checkout@v4`) can read `GA_*_PUSH_TOKEN`, and a classic `repo` scope reaches every repository the owner has. | Pin to full SHAs and add Dependabot for `github-actions`. Use fine-grained PATs limited to one repository each, or a GitHub App. | S/M |
| 7 | Low | `.github/workflows/update-ga-bills.yml` (validate step, then the `check_ga_vote_status` and `enrich_bills_with_party_votes` steps, then the commit) | Tier-1 validation runs before enrichment changes the file. | An enricher bug that corrupts `ga-bills.json` (for example a crash after a partial in-memory change, then an atomic write) is committed and published without validation. | Run `validate_ga_bills.py` again, tier 1 only, after enrichment. | S |
| 8 | Low | `publish-ga-bills-to-ga-legislation.yml` (validate step `--baseline-ref HEAD`) | On a `push` event, `HEAD` is the commit that contains the file, so the tier-2 diff is always empty. | A regression introduced by a human push is not reported. | Use `--baseline-ref HEAD~1`, or `github.event.before`. | S |
| 9 | Low | `backfill-ga-executive-orders.yml:56,69,114` (`${{ inputs.years }}`, a free string); `freeze-ga-roster.yml:46,51` (`"${{ inputs.session_slug }}"`) | Expressions are expanded straight into shell. | Only users with write access can dispatch these, so the risk is low. A crafted input such as `2024; curl …` would still run with `contents: write`. | Pass inputs through `env:` and validate them with a regex. | S |
| 10 | Low | `scripts/generate_ga_millage.py:319-324`, `scripts/build_millage_places.py:101-102` | Direct `open(…,'w')` writes; about 90 other producers use `lib/atomic_io`. | A crash mid-write truncates the file. The step fails, so it is not committed, but a later step in the same job could read the truncated file. | Switch to `write_json_atomic` / `atomic_write`. | S |
| 11 | Low | `update-georgia-commons-links.yml:34-60` | The generator uses `continue-on-error`, and the job commits whatever file is present, with no validator. The job does fail afterwards, which is good. | A partly failed run commits a payload whose shape was never checked. | Add a minimal tier-1 shape check before `git add`. | S |
| 12 | Low | `update-ga-news.yml` (`0 */3 * * *`) | 8 runs a day against 2 deploys a day (10-13 audit §2.3, still open). | About 2,900 runs a year for 2 useful refreshes a day. | Run at the deploy cadence, or dispatch the deploy from the job. | S |
| 13 | Low | No test references: `generate_ga_campaign_finance_history`, `generate_legis_sessions`, `generate_scotus_decisions`, `generate_unopposed_seats`, `fetch_candidate_images`, `fetch_ga_members_by_session`, `build_candidate_claim_links`, `build_ga_county_context`, `build_ga_county_shapes`, `build_ga_members_elect`, `build_ga_tract_district_table`, `build_local_results_review`, `build_race_results_index`, `build_usps_ga_zips`, `enrich_laws_with_govinfo` | Untested producers. `generate_legis_sessions` feeds the session resolver behind finding 1, and `build_ga_members_elect` is on the January rollover path. | A parser regression is caught only by a validator, if one exists. | Prioritise `generate_legis_sessions` and `build_ga_members_elect` with fixture tests before the rollover. | M |
| 14 | Low | `docs/data-schemas.md:84-85` (the `ga-members.json` field list); `:217-221` (ga-bills) | Schema drift. Live members carry `votegaUrl`, which the field list leaves out. `ga-bills.json` metadata keys (`updateMode`, `fetchedSessions`, `preservedSessions`, `subjectsOverlay`, `legislativeCalendar`, `partyTallyEnrichedAt`) are not documented. | Consumers and reviewers rely on keys the docs do not describe, and `fetchedSessions` / `preservedSessions` are needed to understand finding 2. | Add the keys to the docs. Consider a test that diffs the documented keys against a fixture. | S |
| 15 | Low | `date.today()` / `datetime.now()` in 34 non-test files (e.g. `lib/iqm2.py:93`, `lib/gwinnett.py:98`, `build_entity_pages.py:89`) | Naive dates on UTC runners. Most crons run between 08:00 and 22:00 UTC, when the UTC date matches the Eastern date, so the practical impact is small. | A run between 00:00 and 05:00 UTC labels an Eastern-time evening meeting as past, or stamps tomorrow's date. | Add `lib/clock.today_et()` (`zoneinfo("America/New_York")`) and use it in the local-meeting libs first. | S |

## Not covered

- I did not read most of the 390 scripts. I sampled `ga_sessions`, `enrich_bills_with_party_votes`,
  `fetch_ga_executive_orders`, `sibling_publish`, `atomic_io`, `http`, `commit_freshness.sh`, and
  workflow-wide greps. I did not review the local-government scrapers in `scripts/lib/` (Legistar, IQM2,
  CivicClerk, Granicus and the others) for parsing correctness.
- Jekyll `_data/` generation beyond `_data/freshness/`. `data-inputs/` holds only a README.
- `docs/data-catalog.md` and `docs/conventions-publishing.md` were not checked end to end against each
  publisher. Only the ga-bills and ga-legislation path was traced.
- The election-night path (`publish-results.yml`, `build_results_json.py`) and the races producers beyond
  their trigger wiring.
- MCP deployment (`deploy-mcp.yml`, `mcp/`), the JS tests (`tests/js`), and front-end consumers.
- No live runs against upstream APIs, and no measurement of git or Actions cost.
- `scripts/archive/` and `not in use/`.
