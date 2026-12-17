# UI/UX code review: core voter journeys, accessibility, performance

Date: 2026-12-17. Read-only review; no site code changed.
Method: source read of `_layouts/`, `_includes/`, `assets/`, and the core pages, plus a local
`jekyll build` served statically and driven by Playwright/Chromium at 390×844 (mobile) and
1366×900 (desktop), with axe-core 4.10 (WCAG 2 A/AA rules). Screenshots are in
`docs/audits/2026-12-ui-ux-screens/` (12 JPEGs, ~0.7 MB).

Prior work checked so findings are not repeated: `docs/brand-color-map.md` and
`docs/brand-migration-plan.md` (hard-coded colours are now almost gone: only 5 hex values remain
in page templates; see C-1), and the four earlier audits in `docs/audits/` (data pipeline, session
toggle, votes producer, ALPR lexicon), none of which cover the UI.

Caveat: the local build has no `_data/entity_urls` or `assets/data/entity-urls.json` (both are
written by a pipeline script, not committed). Finding J-1 was reproduced *because* of that gap, so
it describes what happens whenever that map is missing, not necessarily what production does today.

## TL;DR (top 10)

1. **Bill cards can't be opened from the keyboard** (`ga-bills.html:1091`). The expander is a `<div onclick>` with no `tabindex`, role or key handler. axe flags 50 invalid `aria-expanded` attributes. Keyboard and switch users can't read any bill's details.
2. **The bill tracker downloads 6.2 MB of JSON before it shows anything** (`ga-bills-index.json`, about 770 KB gzipped), and only after a chain of requests: roster, entity-URL map and summaries, then the index (`ga-bills.html:1850-1884`). Total transfer is 8.3 MB on mobile.
3. **The bill list causes a large layout shift.** CLS measured 0.29 on mobile and 0.43 on desktop (the "good" threshold is 0.1). The server-rendered fallback list is swapped for the JS list with no reserved height (`ga-bills.html:451`, `:1556`).
4. **Find My Reps and the Sample Ballot download every member of Congress** (`current-members.json`, 1.5 MB, 538 members with sponsored legislation) to show 16 Georgia members. Find My Reps transfers 3.9 MB and the Sample Ballot 4.8 MB, and the Sample Ballot starts these downloads before the voter has typed anything.
5. **A raw JavaScript error is shown to voters.** On a ZIP lookup, the status line printed `Cannot read properties of null (reading 'O000174')` (screenshot `find-my-reps-mobile.jpg`). Two problems: `fedHref`/`gaHref` don't check for a null URL map (`find-my-reps.html:216-227`), and `.catch` shows `err.message` to the user verbatim (`:307`).
6. **On the Sample Ballot, the county `<select>` has no label** (`sample-ballot.html:31`, axe *critical*). Find My Reps uses `aria-label` for the same control; the Sample Ballot has neither.
7. **Links inside body text fail WCAG 1.4.1.** `--color-link` #9a4214 has only 2.37:1 contrast against body text #2b2118, and links have no underline. axe flags this on every page checked (`assets/css/beautifuljekyll.css:300`, plus the theme's `a` rules).
8. **Footer sitemap headings fail contrast**: 4.09:1 (#6b7280 on #f4ebe0, 12.8px) on every page (`assets/css/beautifuljekyll.css:481`).
9. **The bill status filter pills don't expose their state**: the "active" state is shown only with a CSS class, with no `aria-pressed` (`ga-bills.html:504-513`; only the party-line toggle at `:514` has it). The pager links on the home page also have no accessible name on mobile (`_layouts/home.html:107-118`).
10. **Every page loads 4 blocking scripts in `<head>` plus 594 KB of gtag.** And every asset URL ends in `?v={{site.time}}`, so each deploy invalidates every cached CSS and JS file (`_includes/head.html:107-241`).

## Findings

Severity: **H** blocks a task or a group of users · **M** clear friction, or a WCAG AA failure with a workaround · **L** polish.
Effort: **S** < 1 h · **M** half a day · **L** more than a day.

### Core journeys (J)

| ID | Sev | Where | Issue | User impact | Suggested fix | Effort |
|---|---|---|---|---|---|---|
| J-1 | H | `find-my-reps.html:216-227`, `:306-308` | `FED_URLS[m.bioguideId]` throws when the Liquid map renders `null`, and the catch shows `err.message` to the voter | The lookup dies and the voter sees developer text. Reproduced locally with ZIP 30303 | Default the maps to `{}` (`\|\| {}`). Show a fixed friendly message, log `err` to the console, and point to the county picker | S |
| J-2 | M | `ga-bills.html:1882-1906` | Until the 6 MB index parses, the only feedback is the loading div. On a slow 3G connection that can take many seconds, with no progress indicator or way to cancel | Voters on mobile data may give up | Ship a paged or search-first index (for example, the first 100 bills plus lazy search). At minimum, keep the server-rendered list interactive and say "loading full list…" | L |
| J-3 | M | `_config.yml:26-58` (nav) | 7 top-level items and 6 dropdowns. "Bill Tracker" sits under *State of Georgia*, and *Election Results* under *Elections*. Two of the four core journeys are two taps deep on mobile, inside a long collapsed menu | People who know what they want have to hunt for it | Promote "My Ballot" and "Bills" to the top level, or add a 4-tile task bar below the hero on the home page | S |
| J-4 | M | `index.html:16-56` | The home page cards go to `/federal-reps` and `/ga-state-reps` (browse lists), not to the address lookup. The page has no address or ZIP box | The most common task ("who represents me?") takes an extra page and an extra decision | Add the Find My Reps address/ZIP input, or one primary CTA, above the cards | M |
| J-5 | M | `search.html:67-70` | Both index fetches `.catch(() => [])`, so a network failure looks the same as "no results" | Voters conclude the item doesn't exist | When both loads fail, show "Search is unavailable" | S |
| J-6 | L | `find-my-reps.html:274`, `sample-ballot.html:261` | Results are injected below the fold on mobile and focus stays on the button. The `aria-live` status is cleared on success (`:276`) | Screen-reader users hear nothing when results arrive, and sighted mobile users have to scroll to find them | On success, put a count in the status ("Found 6 representatives") and `scrollIntoView`/focus the results heading | S |
| J-7 | L | `/results/` | The built page requests `/results/pygment_highlights.css?v=…`, which returns 404 (the reference is relative; source not traced) | Wasted request and console noise | Find the relative CSS reference and make it root-relative | S |

### Accessibility (A)

| ID | Sev | Where | Issue | User impact | Suggested fix | Effort |
|---|---|---|---|---|---|---|
| A-1 | H | `ga-bills.html:1091`, `:1124` | `<div class="bill-card-header" onclick=… aria-expanded>`: not focusable, no role, no Enter/Space handling. axe reports `aria-allowed-attr` ×50 | Keyboard users can't expand bills (WCAG 2.1.1, 4.1.2) | Render a `<button type="button" aria-expanded aria-controls>` inside the header, or use `<details>/<summary>` | S |
| A-2 | H | `sample-ballot.html:31` | `#countySelect` has no label (axe critical) | Screen readers announce an unnamed combo box | Add `<label for="countySelect">` (visually hidden is fine) or `aria-label`, to match `find-my-reps.html:93` | S |
| A-3 | M | `assets/css/beautifuljekyll.css` link rules; tokens `--color-link` | Links in text blocks are told apart by colour only, at 2.37:1 against body text | Low-vision and colour-blind users miss links (1.4.1) | Underline links in `main p, main li` (`text-decoration: underline; text-underline-offset: .15em`). Keep nav and cards as they are | S |
| A-4 | M | `assets/css/beautifuljekyll.css:481` | `.footer-sitemap-head` is #6b7280 on chrome #f4ebe0, giving 4.09:1 | Fails 1.4.3 on every page | Use `--color-text-secondary` (or darker) on chrome surfaces. Add a token rule: muted text must not sit on `--color-surface-chrome` | S |
| A-5 | M | `ga-bills.html:504-513` | The status filter pills toggle `.active` with no `aria-pressed` (unlike `#partyLineToggle`) | Screen-reader users can't tell which filter is applied | Set `aria-pressed` in the handler at `:1444-1460` and at the reset (`:1665`) | S |
| A-6 | M | `_includes/nav.html:19-20` | Every dropdown gets `id="navbarDropdown"`, and every menu points to it with `aria-labelledby` | Duplicate IDs: all 6 menus are announced with the first menu's name | Use `id="navbarDropdown-{{ forloop.index }}"` | S |
| A-7 | M | `_layouts/home.html:107-118` | Pager links contain `<i alt=…>` (`alt` is not valid on `<i>`) plus text hidden with `d-none` on mobile | The links have no accessible name on mobile (axe `link-name`) | Add `aria-label="Newer posts"`/`"Older posts"` to the `<a>` and `aria-hidden="true"` to the icon | S |
| A-8 | L | `ga-bills.html:495-500` | Uses `role="tablist"` on a container of plain buttons. It depends on `a11y-tabs.js` (deferred) to add `role="tab"`/`aria-selected`; before that runs, the ARIA is invalid | Brief mis-announcement; fragile if the script fails | Render `role="tab"` and `aria-selected` in the HTML | S |
| A-9 | L | `ga-bills.html` (25 inline `style=`), `_includes/entity/ga-legislator.html` (10) | Inline styles such as `display:none` on `<select>`s (`:482`, `:484`) and `margin-left:auto` on pills | Theme and dark mode can't reach them; this also blocks a future CSP | Move them to classes; use `hidden` for visibility | M |

### Mobile, responsive and performance (P)

Measured locally (uncompressed bytes, so gzip on the wire is about 5-8× smaller). There was no horizontal overflow at 390 px on any page tested.

| Page | Transfer (raw) | Largest | CLS mobile / desktop |
|---|---|---|---|
| Home | 1.4 MB | gtag 594 KB | 0 / 0.001 |
| Find My Reps (after a ZIP lookup) | 3.9 MB | current-members 1.5 MB, ga-members 687 KB, zip-districts 287 KB | 0.01 / 0.001 |
| Sample Ballot (no input) | 4.8 MB | current-members 1.5 MB, races 1.2 MB, ga-members 687 KB | 0.028 / 0.002 |
| Bill tracker | 8.3 MB | ga-bills-index 6.2 MB | **0.287 / 0.426** |
| Elections hub | 1.4 MB | gtag | 0 / 0.005 |

| ID | Sev | Where | Issue | User impact | Suggested fix | Effort |
|---|---|---|---|---|---|---|
| P-1 | H | `ga-bills.html:545`, `:1870-1884` | The 6.2 MB index (770 KB gzipped) is parsed on the main thread | Slow first interaction on mid-range phones; costly on metered data | Split the index into a compact list (id, title, status, chamber, ~10 fields) with full text search in a lazy file, or paginate by session | L |
| P-2 | H | `ga-bills.html:1850-1884` | The waterfall: the index fetch waits on `Promise.all([linkDataReady, summariesReady])` (roster 687 KB + entity-URL map + summaries) | Adds a full extra round trip and about 700 KB before the bills even start downloading | Start `loadLive()` at the same time and apply sponsor links and summaries when they arrive | S |
| P-3 | H | `ga-bills.html:451`, `:1556` | The fallback list is swapped out and filters appear, with no reserved space (CLS 0.29/0.43) | Content jumps and taps land on the wrong thing | Keep the fallback list's container and replace its rows in place, or set `min-height` on `#billsList` | S |
| P-4 | M | `find-my-reps.html:193`, `sample-ballot.html:358` | Both load all 538 members of Congress, with sponsored legislation, to show GA members | 1.5 MB (125 KB gzipped) per lookup | Publish `ga-federal-members.json` (GA only, card fields only) from the existing pipeline | S |
| P-5 | M | `sample-ballot.html:355-390` | Roster, races, measures and calendar are fetched on page load, before any input | 4.8 MB for visitors who only glance at the page | Fetch on the first lookup (or on focus of the input), as Find My Reps does | S |
| P-6 | M | `_includes/head.html:226-239` | `format-date.js`, `freshness.js`, `votega-core.js` and `entity-urls.js` are synchronous in `<head>` on every page | Render-blocking requests before first paint | Add `defer` and move the page scripts that depend on them to `DOMContentLoaded`, or inline the tiny `format-date` | M |
| P-7 | M | `_includes/head.html:107-241` and every `<script src>` | `?v={{ site.time }}` changes on every build | No long-term caching: every deploy re-downloads all CSS and JS | Use a content hash (for example, a Liquid `sha` of the file or a build step) | M |
| P-8 | L | `_includes/google_analytics.html` | gtag (594 KB raw) is loaded alongside Cloudflare analytics | The largest single asset on most pages | Load it after `load`/idle, or keep only one analytics product | S |

### Consistency (C)

| ID | Sev | Where | Issue | Suggested fix | Effort |
|---|---|---|---|---|---|
| C-1 | L | `ga-bills.html` (2 hex), `_layouts/election_results.html` (1), `_includes/google_analytics.html` (2) | The brand migration is nearly complete; these are the remaining hard-coded hex values in templates | Map them per `brand-color-map.md` | S |
| C-2 | L | `index.html:16-56` and `find-my-reps.html:113-145` | The same three `rep-card` blocks are copied by hand. The copy has already drifted (index says "foreign policy... issues", find-my-reps "foreign policy — issues") | Move them to `_includes/rep-cards.html` | S |
| C-3 | L | `find-my-reps.html` `.fmr-*` vs `sample-ballot.html` `.lookup-*` | Two CSS sets for the same lookup box (label, input row, privacy note, "OR county" row) | Use one `lookup` component in `cards.css` | M |
| C-4 | L | `_includes/entity/federal-executive.html` (e.g. `:530`, `:572`, `:594`) | Empty and error states are inline `<p style="color:…">` strings, repeated about 10 times | Use a shared `.state-empty` / `.state-error` class (with the icon and label the brand guide asks for) | S |

### Front-end JS (S)

| ID | Sev | Where | Issue | Suggested fix | Effort |
|---|---|---|---|---|---|
| S-1 | M | `find-my-reps.html:307` (also see J-1) | Exception messages reach the UI | Map them to user copy; keep the detail in `console.error` | S |
| S-2 | L | `ga-bills.html:1091` | Inline `onclick="toggleBill('…')"` with an id built from data. The id is safe today (`billAnchorId`), but the pattern relies on that staying true | Use event delegation on `#billsList` (this also fixes A-1) | S |
| S-3 | info | `assets/scripts/html-escape.js`, entity includes | Escaping discipline is good: a shared escaper plus `safeUrl()` for hrefs. The spot-check found no unescaped data in `innerHTML` | Consider an ESLint rule (`no-unsanitized`) to keep it that way | S |

## Quick wins (each under an hour, in this order)

1. A-1 + S-2: make bill headers `<button>`s with delegated click handling.
2. J-1 + S-1: guard the URL maps with `|| {}` and replace raw error text with friendly copy.
3. A-2: label `#countySelect` on the Sample Ballot.
4. P-2: start the bill index fetch in parallel with its enrichments.
5. P-3: `min-height` on `#billsList` / replace the fallback rows in place.
6. A-3 + A-4: underline in-text links; darken the footer headings.
7. A-5 + A-6 + A-7: `aria-pressed` on the pills, unique dropdown ids, pager `aria-label`s.
8. J-5: a "Search unavailable" state.
9. P-5: lazy-load the Sample Ballot data on first lookup.
10. P-4: a GA-only federal roster file (one pipeline change, two pages faster).

## Not covered

- **Entity pages** (`/ga-legislators/…`, `/races/…`, `/us-congress/…`, place pages): these are generated by `scripts/build_entity_pages.py` and were not in the local build. `_includes/entity/*.html` was only spot-checked for `innerHTML` and escaping.
- **`local.html`, `elections-hub.html`, the results layout's interactive filters, maps** (`county-map.html`, `precinct-map.html`): screenshotted or axe-checked only at page load, with no interaction tested.
- **Real address geocoding**: the Census geocoder was not called. Only the ZIP path was exercised.
- **Dark theme**: not tested (light only).
- **Screen-reader testing** (NVDA/VoiceOver), zoom to 200%/400%, and reduced motion: not done. axe catches only about 30-40% of WCAG issues.
- **Real network throttling and Lighthouse/CWV field data**: sizes are raw bytes from a local server. Gzip sizes were computed for a few files only.
- **Copy and readability review**, Spanish or other language support, and the 41 other top-level pages.
