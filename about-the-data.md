---
layout: page
title: About The Data
subtitle: Where our information comes from and how it's kept current
share-description: "Where VoteGA.org's information comes from — the public sources and APIs behind each dataset, and how the site keeps its legislator and election data current."
---

VoteGA.org is a static website. We run automated workflows that pull data from trusted public sources and publish it as static files that power the site. A few data sources, federal executive orders and select biography data, are fetched live from public APIs when you visit a page. Here's what we use and why.

{: .box-note}
**Looking to _reuse_ our data?** Our machine-readable datasets are open for anyone to use and are catalogued on the **[Open Data](https://www.votega.org/open-data)** page.

**Discovering what a dataset repository holds.** Several of our open-data repositories carry more than one dataset, each refreshed on its own schedule — `ga-local-government` holds both agenda topic mentions (twice weekly) and property tax millage rates (annually, when the state publishes); `ga-races-elections` holds races and early-voting turnout; `ga-legislation` holds bills and ballot measures. Every dataset describes itself in a manifest at **`data/<dataset>/manifest.json`**, so listing `data/*/manifest.json` in a repository tells you what is there. Each manifest names the dataset's files, its row count, its upstream source, its licence, how often it refreshes, and `generatedAt` — when the **data** was produced, which is not the same as when we last mirrored it. A monthly dataset sitting beside a twice-weekly one is not as fresh as the job that ran most recently, and a single repository-wide timestamp would imply it was. Manifests deliberately carry no "last mirrored" clock: that would change on every run, so an unchanged dataset would republish and the repository would fill with commits recording nothing. When each file was last written is in the repository's git history.

**Federal legislator** (U.S. House & Senate) data comes from the Congress.gov API. All **Georgia legislature** data — the roster (names, parties, districts, committees), the bills, and the roll-call votes — comes from the Georgia General Assembly's own official web service at legis.ga.gov. 

Each source covers only its own level of government.

---
## Federal Legislators

**Source:** [Congress.gov API](https://api.congress.gov/) (U.S. Library of Congress)

Congress.gov is the official legislative information system of the United States Congress,
maintained by the Library of Congress. Member data including: name, party, state, chamber,
district, term dates, and official photo is pulled.

- **Contact info:** We pull in contact information and link directly to each member's official House or Senate website where contact info is maintained by the member's office.
- **Freshness:** Fetched daily

---

## Federal Legislator Voting History, GA Delegation only

**Sources:** [Congress.gov API](https://api.congress.gov/), [Clerk of the U.S. House](https://clerk.house.gov/), [U.S. Senate](https://www.senate.gov/)

Voting history is displayed on each Georgia federal legislator's profile page, showing how they voted on <u>every recorded roll call</u> their chamber held during the current Congress (119th, 2025–2027) — not just the votes on bills that became law.

**How it works:**

1. The Senate publishes a complete index of every vote it has taken in a session, so that index gives us the full list of Senate roll calls directly.
2. The Clerk of the House publishes one file per roll call but no index, so we walk the numbered files for each calendar year until they run out.
3. Roll call XML files are fetched directly from the Clerk of the House (House votes) and Senate.gov (Senate votes). These are the official government sources, and no API key is involved.
4. Georgia delegation members are identified by their state attribute in the XML. House XML includes an ID (bioguide) directly. Senate XML uses LIS Senator IDs, which are mapped to bioguide IDs via the [unitedstates/congress-legislators](https://github.com/unitedstates/congress-legislators) project.

- **Scope:** Every roll call recorded by name, including votes on measures that failed, amendments, procedural motions such as cloture and motions to adjourn, and — in the Senate — nominations. Votes on anything other than a bill or resolution are shown without a bill number. Voice votes and unanimous-consent agreements are not recorded by name and so cannot be shown.
- **Coverage:** Georgia's 2 U.S. Senators and 14 U.S. House Representatives.
- **Freshness:** Fetched weekly

---

## [GA Federal Delegation — Published for Reuse](https://github.com/Votega/ga-federal-legislators)

Georgia's federal delegation roster `data/members.json`, is filtered from the full U.S. Congress to only include Georgia's delegation. 

`current-members.json` and the GA members’ votes on every recorded roll call - `data/votes.json` - are published as an open, machine-readable dataset. 

See **[Open Data](https://www.votega.org/open-data)** for the repository, file links, and update schedule.

---

## Georgia General Assembly Legislators

**Primary source:** the [Georgia General Assembly](https://www.legis.ga.gov/)'s official web service

Member data — name, party, chamber, district, committee assignments, leadership role, contact details and official legislative page — is pulled daily from the General Assembly's own Members service. This is the legislature publishing its own roster, so there is no third party between the record and the page.

- **Names:** We publish the name a member is commonly known by, which is sometimes shorter than the formal name in the official record ("Tim Bearden" rather than "Timothy Bearden"). Changing a published name changes that member's page address, so we treat a rename as an editorial decision rather than applying it automatically.
- **Who has left:** The official roster records who holds a seat, not who has left one. Resignations, suspensions and vacancies are maintained by VoteGA on top of it; the service does supply a vacancy date, which we use as a prompt to check rather than as the record itself.
- **Which counties a district covers:** the [ga-district-information](https://github.com/Votega/ga-district-information) repository publishes, for every Senate, House and congressional district, the counties it covers with the 2020 population in each (`data/district-counties.csv`), the share of the district that lies there, the share of the county the district holds, and whether the county is wholly inside it (`full`) or split (`partial`). A district is not a county: most House districts take only part of one. The table is geography only, so a vacant or suspended seat keeps its counties; join to the roster on chamber and district. It is built from the General Assembly's 2023 Senate, House and congressional plans and 2020 Census block populations, and is rebuilt only when Georgia redraws its maps.
- **What "Suspended" means:** A suspended member keeps the title and the seat but cannot act. Under the Georgia Constitution (Article II, Section III, "Suspension and Removal of Public Officials"), no replacement is seated for a suspended General Assembly member unless the member is convicted of a felony, in which case a replacement is elected to serve only for the duration of the suspension. A suspension lasts until final disposition of the case or the end of the member's elected term, whichever comes first, and a final conviction declares the seat vacant. The legislature's service sets no vacancy date during a suspension, so these entries come from the Governor's executive order, which the `statusNote` field links. A daily check compares the Governor's orders with the roster and flags any legislator suspension we have not recorded, and any member marked Suspended who later casts a recorded vote; a person reviews each flag before the roster changes.
- **Term start dates and dates of birth:** Not available from the service — it gives the earliest session a member served, and a birthday without a year. We maintain a manual override file for known values, so coverage of these two fields decays slowly as the roster turns over.
- **Committees:** Named exactly as the General Assembly names them, so they track official renamings. The one exception is the acronym MARTOC, which we expand.
- **Identity:** A member's **primary identifier is the General Assembly's own member ID (`legisGaGovId`)** — official, collision-proof, direct from the source, and stable back to 2001. Every other identifier we carry is a cross-reference added alongside it, never a replacement: the Open States OCD person ID and the Ballotpedia page, each nullable and each with a note recording where it came from (or why it is empty). The `id` field on a roster record is an opaque handle used to join votes; do not read meaning into its shape.
- **Open States:** No longer a source for any of this. The OCD person IDs are matched from the public-domain (CC0) [`openstates/people`](https://github.com/openstates/people) repository, using the member's legis.ga.gov profile link — see the ID crosswalk below.
- **Freshness:** Fetched daily

---

## Georgia State Legislator Voting History

**Source:** [legis.ga.gov](https://www.legis.ga.gov/) — the Georgia General Assembly's official web service

Voting history is displayed on each Georgia state legislator's profile page, showing how they voted on passage votes during the current General Assembly session (2025–2026).

**How it works:**

We fetch every published roll call for the session directly from the Georgia General Assembly's official web service (`webservices.legis.ga.gov`) and keep the passage votes (final floor votes on a bill, concurrences in the other chamber's changes, and resolution adoptions). Each member's vote is keyed by the legislature's own numeric member ID — the same ID used throughout our member data — so attribution is an exact integer join with no name matching or bridging. That eliminates the surname-collision errors that name-based matching introduces (Georgia has had multiple sitting legislators who share a surname), and the official record reaches back to 2001.

- **Scope:** Passage votes only (final floor votes on a bill). Procedural motions, amendments, and committee votes are not included.
- **Coverage:** All current members of the Georgia House of Representatives and Georgia Senate.
- **Freshness:** Fetched weekly

**Voting participation:** Each profile also shows a voting participation figure, the share of recorded passage-vote roll calls in the member's chamber on which they cast a "Yea" or "Nay". 

If a member was non-voting, abstained, absent, excused, or had a vote recorded as "Other" it counts against their voting participation figure. Only the member's own chamber's votes are counted, and duplicate roll-call entries are de-duplicated by vote ID. Presiding officers (such as the Speaker of the House) vote only to break ties or on select matters by custom (watch for that to change soon), a member who almost never casts a Yea or Nay across a full slate of roll calls is will be labeled a presiding officer rather than shown a misleadingly low percentage. Participation reflects the passage votes in our data for the current session; if a weekly refresh has not finished fetching every bill, the figure is based on the votes collected so far.

**Party voting alignment:** Each profile with a known party also shows how often the member voted with their own party's majority but only on **party-line votes**, roll calls where a majority of Republicans voted opposite a majority of Democrats. Votes where both parties largely agreed are excluded, since counting those would inflate every member's score toward 100% without saying anything about partisanship (most legislation that reaches a floor vote passes with broad, often unanimous, support). This mirrors the standard "party unity score" used in political science and journalism. The party's majority position on each roll call is computed from every member's individual vote which is already collected for the voting-history feature above.

**Legislator Voting Scorecard:** These two figures are also compiled for every sitting member at once on the [Legislator Voting Scorecard](https://www.votega.org/ga-party-unity.html), which ranks the whole General Assembly by party unity, independence (the inverse), or missed-vote rate, filterable by chamber and party. Congress has had this published for decades; no one has published it for the Georgia General Assembly. The ranking is computed at build time into a canonical dataset (`assets/data/ga-party-unity.json`) so the numbers are stable and comparable, and it is published for reuse (see below).

---

## [Georgia General Assembly Bills & Resolutions](https://github.com/Votega/ga-legislation)

**Source:** [legis.ga.gov](https://www.legis.ga.gov/) — the Georgia General Assembly's official web service

The [GA Bills & Resolutions](https://github.com/Votega/ga-legislation) tracker covers all 5,480+ bills and resolutions introduced during the 2025–26 regular session of the Georgia General Assembly.

**How it works:**

Fetched weekly from the Georgia General Assembly's official web service (`webservices.legis.ga.gov`) — one call lists the session's legislation, then a detail call per bill returns its sponsors, status history, and roll calls — and written to a compact static file the browser loads directly. The script:

- Strips the full per-bill action history (too large for client-side use), leaving only the latest action as `status` / `statusDate`.
- Derives the Governor's action (signed, vetoed, or sent and still pending) as a structured `governorAction` field (see below), read from the bill's official legis.ga.gov status history rather than guessed from free text.
- Keeps passage vote counts (yes/no/not voting) and the roll call motion text (i.e., Senate Vote #148) for each chamber vote. Because bills and votes now come from the same official source, every bill's recorded votes line up exactly with the roll-call data.
- Assigns subject tags from the O.C.G.A. Code Title(s) each bill amends — the official legislative subject classification — parsed from the bill summary and named from the legislature's own title taxonomy. Bills citing no code title, predominantly county-specific local legislation, get a **"Local / Municipal"** tag when the bill title starts with a Georgia county name.

**What's included per bill:**

| Field | Description |
|---|---|
| `identifier` | Bill number (e.g. HB 112, SR 23) |
| `billType` | `bill` or `resolution` |
| `chamber` | `lower` (House) or `upper` (Senate) |
| `title` | Official bill title |
| `abstract` | Bill description (up to 500 characters) |
| `status` | Last recorded action (free text, e.g. "Effective Date") |
| `statusDate` | Date of last action |
| `subjects` | Subject tags (O.C.G.A. Code Title names the bill amends), or `["Local / Municipal"]` if auto-tagged |
| `sponsors` | Array of sponsor names; first entry is the lead/introducing legislator |
| `passageVotes` | Passage vote counts per chamber, with roll call motion text |
| `governorAction` | Governor's disposition, `null` if not yet sent to the Governor |
| `billUrl` | Link to the bill on legis.ga.gov |
| `textUrl` | Link to the bill text (PDF, where available) |

**"What it does":** The bill cards on [Georgia Bills](/ga-bills) lead with a trimmed form of the `abstract` rather than the raw field. A Georgia caption is written to a fixed shape — the Code citation first ("A BILL to be entitled an Act to amend Part 3 of Article 4 of Chapter 11 of Title 16 of the Official Code of Georgia Annotated, relating to carrying and possession of firearms, so as to…"), then what the bill does, then clauses nearly every bill repeats ("to provide for related matters; to repeal conflicting laws; and for other purposes"). We cut the citation and the boilerplate and show the middle. Nothing is added, reworded, summarized or interpreted: it is the legislature's own wording with two known-boilerplate ends removed, which is why the untouched caption stays on the same card under **Official caption**. Captions are stored up to 500 characters, so a trimmed caption that hit that limit ends in an ellipsis — the bill text itself is linked from every card.

**Governor's Action:** Georgia bills that pass both chambers are sent to the Governor, who signs, vetoes, or lets a bill become law without signature. The `governorAction` field is derived from the bill's official legis.ga.gov status history — the "Sent to Governor", "Date Signed by Governor" / "Act N", and veto status entries — plus the act/veto number.

```
{ "status": "Signed" | "Vetoed" | "Sent to Governor",
  "sentDate": "2026-04-07", "decisionDate": "2026-05-11" | null,
  "actNumber": 484 | null }
```

When a bill's status history shows both a veto and a signing entry for the same period, the veto always takes precedence.

**Status classification** Derived client-side, `governorAction` takes precedence, with the free-text `status` field as a fallback for bills not yet sent to the Governor:

- **Signed**: `governorAction.status` is `"Signed"`
- **Vetoed**: `governorAction.status` is `"Vetoed"`
- **Sent to Governor**: `governorAction.status` is `"Sent to Governor"` and awaiting a decision
- **Failed**: status contains `"Lost"` 
- **Stalled**: status contains `"Withdrawn"` or `"Recommitted"` 
- **Passed**: passage votes exist for both chambers but not yet sent to the Governor 
- **In progress**: all other bills

**Subjects:** Each bill's subject tags are the O.C.G.A. Code Title(s) it amends, parsed from the bill summary (e.g. "to amend Title 20…" or "Code Section 20-2-165…" → *Education*) and named from the legislature's official 53-title taxonomy. This captures essentially all substantive code-amending bills; county-specific local bills are tagged "Local / Municipal", and the handful citing no code title (and most resolutions) are left untagged and flagged for manual review. Historical tags for the 2025–26 session are preserved from the prior snapshot so nothing already classified regresses.

**Party-line classification:** We then join each `passageVotes` entry with individual member votes and party affiliation (from `ga-member-votes.json` and `ga-members.json`) to add a `partyTally`,the Yea/Nay count by party, to each recorded vote. VoteGA's [Bills Tracker](https://www.votega.org/ga-bills) uses this to flag **party-line votes**: roll calls where a majority of Republicans voted opposite a majority of Democrats. 

A bill is tagged "⚡ Party-line" if any of its recorded passage votes met this bar; votes where both parties largely agreed are not flagged, since most legislation that reaches a floor vote passes with broad support and labeling all of it "party-line" would be meaningless. Bills can be filtered to show only those with at least one party-line vote.

- **Scope:** All bills and resolutions from the 2025–26 regular session.
- **Freshness:** Current and periodically refreshed, given the 2025-2026 Regular Georgia Legislative Session has ended.

### AI bill summaries

Some bill cards on [Georgia Bills](/ga-bills) carry a short **Summary** above "What it does". It comes from one of two places, and the card says which:

- **Written by Votega:** a summary our editors wrote for a key bill. Where one exists, it is always the one shown.
- **AI summary:** written by AI from the official bill, then **reviewed by a person before it appears**. Drafts nobody has reviewed are never shown.

**How they are made.** A language model running on our own computer (Qwen 2.5, through Ollama) drafts a summary of each bill from its official title and caption. For key bills, and for bills whose caption is too thin to explain them, a second pass with Anthropic's Claude reads the bill text itself (from legis.ga.gov) and rewrites the draft. Nothing AI-related runs on this website or sees anything about its visitors: summaries are produced ahead of time and published as a static file.

**The rules the AI is given.** Use only the bill's own text. No opinions, predictions, or calling a bill good or bad. No mention of parties or sponsors' motives. Plain English at about an 8th-grade reading level. Never guess at text that is cut off.

**Limits.** AI summaries can leave out provisions or simplify them, and a person's review is a check, not a guarantee. The official bill, linked from every card, is the record; the untouched official caption stays on the card too. The same process suggests subject tags, which are used only for bills no official source tags, and only after review. To report a wrong summary, see [Corrections and Feedback](#corrections-and-feedback).

---

## [GA Legislators — Published for Reuse](https://github.com/Votega/ga-legislators)

Our Georgia General Assembly roster (`data/all.json`), each legislator's passage-vote history (`data/votes.json`), and the derived voting scorecard (`sessions/2025-2026/scorecard.csv` / `scorecard.json` — party unity and participation per member) are published as an open, machine-readable dataset covering the 158th (2025–2026) General Assembly. 

See **[Open Data](https://github.com/Votega/ga-legislators)** for the repository, file links, and update cadence.

{: .box-note}
**Spot an error?** A wrong phone number, a missing email, an outdated office, open an issue or pull request on the [ga-legislators repository](https://github.com/Votega/ga-legislators). Corrections are reviewed, incorporated into our manual overrides, and flow back into Votega.org on the next daily update.

---

## Federal Executive Branch

**Sources:** Manual curation, [Federal Register API](https://www.federalregister.gov/developers/api/v1), (Office of the Federal Register, National Archives)

The [Federal Executive Branch](https://www.votega.org/executive-branch) page displays the current President, Vice President, and Cabinet. Profile data (names, roles, party, term dates, confirmation dates) is manually maintained in a static data file and verified against official White House and Senate confirmation records.

**Executive Orders**  The Federal Register is the official journal of the U.S. federal government, published by the Office of the Federal Register. It is the authoritative source for presidential documents, including executive orders, presidential memoranda, and proclamations.

**How it works:**

The Federal Register API is queried at page load time, filtered to executive orders signed on or after the current administration's inauguration date. No API key is required — the Federal Register API is free and publicly accessible.

- **Scope:** Executive orders issued during the current presidential term.
- **Signed legislation:** Laws signed by the President during the current term are pulled from the Congress.gov API and stored in a prebuilt static file. Each law entry includes its public law number, bill label, title, signing date, policy area, and origin chamber. A law Congress enacted over the President's veto is listed too, labeled as such, and is not counted as signed; we identify those from the House and Senate override votes.
- **VP tie-breaking votes:** The Vice President casts a tie-breaking vote when the Senate is deadlocked 50–50. These are recorded in Senate roll call XML files under a `<tie_breaker>` element. We scan the vote list for each session, identify tied tallies, fetch the detail XML for each, and extract VP tie-breaking votes into a prebuilt static file updated weekly.
- **Cabinet data:** Names, roles, departments, and Senate confirmation dates are manually maintained.
- **Agency rules & regulations:** Each Cabinet member's profile shows recent final and proposed rules from their department, fetched live from the Federal Register API and filtered to that department's agency ID (`conditions[agency_ids][]`) and document type (`RULE` and `PRORULE`, i.e. final and proposed rules — routine notices are excluded to keep the list focused on substantive regulatory actions). Agency IDs were resolved from the Federal Register's `/agencies.json` endpoint and are hardcoded per department in `executive-member.html`, the same way executive orders are already fetched for the President. 
- **Data Quark** The Office of the Director of National Intelligence has no Federal Register agency listing. So its profile links to their official department website instead.
- **Freshness:** Executive orders and agency rules are fetched from the Federal Register API at page load time. VP tie-breaking votes, signed legislation, and cabinet membership are fetched weekly

---

## Officeholder & Candidate ID Crosswalk

**Sources:** [Open States](https://openstates.org/) (Plural Policy), [Congress.gov](https://api.congress.gov/), [unitedstates/congress-legislators](https://github.com/unitedstates/congress-legislators) (public domain), [Georgia Ethics Commission PeachFile](https://peachfile.ethics.ga.gov/public/cf/publiccandidate), [FEC](https://api.open.fec.gov/)

Five systems assign an identifier to the same Georgia officeholder or candidate, and none of them share a key: Open States issues an OCD person ID, legis.ga.gov a numeric member ID, Congress.gov a bioguide ID, the FEC a candidate ID, and the state Ethics Commission a PeachFile filer entity ID. Joining them is what lets a member page show a legislator's votes and their fundraising side by side.

Those joins already happened inside this site; they were just never written down. [`id-crosswalk.json`](/assets/data/id-crosswalk.json) records them as data — one entry per person, with every identifier we hold, how each was arrived at, and every 2026 race they appear on.

**Why it might be useful to you.** The federal half largely restates `unitedstates/congress-legislators`, which is public domain and already maps bioguide to FEC, GovTrack and OpenSecrets; we carry those so a consumer needs one file rather than two. The Georgia half has no upstream equivalent. Nothing published anywhere maps an Open States legislator — or a Georgia candidate — to their state campaign finance filing, so if you want to join legislative behavior or a ballot line to campaign money, this is the missing key.

**Every derived link carries its provenance.** Each identifier is tagged with the method that produced it:

- `authoritative` — the upstream source publishes this ID for this person directly.
- `reviewed` — a human confirmed the match, recorded in a public overrides file. This includes `confirmed-none`: someone checked and there is genuinely no filing, which is a different claim from nobody having looked.
- `seat+surname`, `name-exact`, `district+surname` — derived by matching within the person's seat, office, or district, always requiring the surname.

**Ambiguity is never resolved by guessing.** Where more than one filing matches a person, the identifier is left null and the case is listed in the file's `metadata`, because attributing one candidate's fundraising to another is the failure this join exists to prevent.

**Some people deliberately have no identifier.** An officeholder's `vgId` is minted against an ID their upstream owns — an OCD person ID or a bioguide ID — so it is stable by construction. Candidates have no such ID: the candidate IDs in our own race data are *positional*, ending in a row index into the Secretary of State's export, so they shift whenever that export is re-ordered. The Secretary of State publishes no candidate ID to use instead.

So a candidate is keyed on their **campaign filing** — a PeachFile filer entity ID or an FEC candidate ID, both assigned by the regulator and stable. A candidate with no filing on record gets **no identifier at all** rather than one derived from a row index, and the record says so in `provenance.vgId`. A visible gap is safer than an ID that quietly comes to mean someone else. That accounts for 67 of the 749 people, all of them candidates, including every local candidate — Georgia municipal filings are not in PeachFile.

Keying on the filing also dedupes correctly: three sitting statewide executives are on the 2026 governor's ballot, and their candidate rows resolve to the same filing as their officeholder record, so the candidacy attaches to the existing person instead of creating a second one.

**Committees follow the office sought, not the office held.** A campaign committee is registered against the office a candidate is seeking, and PeachFile files it that way. So a sitting State Representative running for the Senate has their committee under the Senate seat, not the House one. The crosswalk matches against the office sought first and falls back to the seat currently held.

**Where one person has two filings.** Because PeachFile registers a committee per office, someone seeking two offices in a cycle has two filer entity IDs — Georgia's 2026 ballot contains such a case. Those are merged onto one person only by an explicit, documented decision recorded in a public overrides file, never inferred from a name match.

**For state legislators the ledger is keyed on `legisGaGovId`, never on a cross-reference.** An identifier that arrives later — an OCD ID months after a member is seated, say — is added to the record and cannot create a second `vgId` for the same person.

**Identifiers are stable.** Each person's `vgId` is minted once and held in a committed, append-only ledger. A legislator who changes chamber or name, or whose Open States record is reissued, keeps the same `vgId`, and an ID published once never comes to mean a different person. The build refuses to complete if the ledger renumbers or drops an assignment, or if a positional candidate ID is ever used as a key.

**Schema version.** The file carries a `schemaVersion`, currently `2`. Version 2 turned `peachfileFilerEntityId` and `fecCandidateId` into the lists `peachfileFilerEntityIds` / `fecCandidateIds` and added a `candidacies[]` array. Check `schemaVersion` before trusting the shape.

- **Coverage:** 749 people across 716 candidacies — 264 officeholders (245 GA legislators including seats since vacated, 4 statewide executives, and Georgia's 15-member federal delegation) plus 485 further 2026 candidates. 682 carry a stable `vgId`; 661 carry at least one campaign filing. No ambiguous matches.
- **Freshness:** Rebuilt weekly, after the campaign finance, roster, and race data it reads.

---

## Supreme Court

**Sources:** [Oyez.org API](https://api.oyez.org/) (free, no key required), [CourtListener](https://www.courtlistener.com/) (Free Law Project), Manual curation

The [Supreme Court](https://www.votega.org/supreme-court) page displays current justices and recent decisions. Justice profile data (names, titles, appointing president, confirmation dates and votes, law school, home state) is manually maintained. Case decisions and per-justice vote breakdowns are fetched weekly from the Oyez API.

**How it works:**

1. The Oyez API is queried for all cases in the current and most recent SCOTUS terms.
2. Only decided cases (those with a "Decided" event in the timeline) are included.
3. For each decided case, the full case detail is fetched to retrieve the per-justice vote breakdown (majority, dissent, and concurrence) along with the case description, docket number, decision date, and vote tally.
4. CourtListener's public search API is queried to cross-reference docket numbers with opinion page URLs, where available.

**Individual justice profiles** show a voting record filtered from the decisions dataset, and a live biography tab fetched from the Oyez API at page load time.

- **Scope:** Current SCOTUS term plus the immediately preceding term.
- **Vote breakdown:** Majority, dissent, and concurrence positions for each justice on each decided case.
- **Freshness:** Justice roster is manually maintained. Decision data is fetched weekly.

---

## [Georgia Executive Orders](https://github.com/Votega/ga-executive-orders)

Georgia Governor's executive orders are fetched daily from the [Georgia Governor's website](https://gov.georgia.gov/executive-action/executive-orders). New orders are detected and added automatically. Data is organized as one JSON file per year, with each order including the date, order number, title, category, and a direct link to the official PDF.

**Coverage:** 2023–present. Earlier years (2022 and prior) used a different URL structure on gov.georgia.gov and are not included (and likely won't be).

**Categories:** Orders are automatically classified by title keyword into one of seven categories: State of Emergency, Writ of Election, Suspension, Appointment, Authorization, Flag at Half-Staff, or Other.

**Schema:**
```json
{
  "date":     "2024-09-24",
  "number":   "09.24.24.01",
  "title":    "Declaring a State of Emergency for Tropical Storm Helene",
  "category": "State of Emergency",
  "url":      "https://gov.georgia.gov/document/2024-executive-order/09242401/download"
}
```

Published for reuse — see **[Open Data](https://www.votega.org/open-data)** for the repository and downloads.

{: .box-note}
**Want to contribute?** If an order is missing or miscategorized, open an issue or pull request on the [ga-executive-orders repository](https://github.com/Votega/ga-executive-orders).

---

## Georgia Congressional Stock Trades

**Source:** [kadoa-org/congress-trading-monitor](https://github.com/kadoa-org/congress-trading-monitor) (open dataset), [House Clerk eFD system](https://disclosures-clerk.house.gov/), [Senate eFD system](https://efts.senate.gov/)

Federal lawmakers are required to disclose personal stock trades within 45 days of the transaction under the STOCK Act (Stop Trading on Congressional Knowledge Act). These disclosures, called Periodic Transaction Reports (PTRs), are filed with the House Clerk (for House members) or the Senate eFD system (for Senators).

We display stock trades filed by Georgia's Federal Congressional Delegation on the [Georgia Congressional Stock Trades](https://www.votega.org/ga-congress-trades) page.

**How it works:**

The `kadoa-org/congress-trading-monitor` open dataset aggregates STOCK Act PTR disclosures from the official House and Senate filing systems and publishes them in a structured format. We run a process weekly that pulls the latest data for Georgia's House and Senate members and processes it into our static data file. Our current-delegation roster decides who appears: filers who no longer represent Georgia are dropped automatically, split filing records for the same lawmaker are combined, and each member's district and photo come from the roster rather than the upstream feed. A newly sworn-in member appears on the page in the first weekly run after they file a disclosure, without any manual step.

**What's included:**
- Ticker symbol and asset name (with asset type: stock, crypto, government security, corporate bond, or other)
- Transaction type (Purchase or Sale)
- Transaction date and filing date
- Amount range (dollar amounts are ranges per the STOCK Act, not exact figures)
- Days to file, and a late-filing flag for disclosures filed after the 45-day window
- Ownership type where indicated (member, spouse, joint, or dependent child)

**Coverage:** All current members of Georgia's congressional delegation (House and Senate) who <u>**have filed**</u> disclosures.

- **Freshness:** Fetched weekly

{: .box-note}
Dollar amounts are self-reported ranges, not exact figures. Trades may be filed up to 45 days after the transaction date. Data is sourced from official House and Senate disclosure systems via the kadoa-org/congress-trading-monitor open dataset.

---

## [2026 Election Races & Candidates](https://github.com/Votega/ga-races-elections)

**Sources:** [Georgia Secretary of State](https://sos.ga.gov/),Manual curation

Race and candidate information for the 2026 election cycle is maintained in a curated data file (`races.json`) that powers the race pages and candidate profiles on the site.

**Georgia State Legislative Candidates** (GA House and Senate) are sourced from the Georgia Secretary of State's candidate filing system, which publishes official candidate registration data for each primary and general election. We process that data to build one race entry per district, including candidate names, party affiliation, occupation, and county of residence.

**Georgia judicial candidates** (Superior Court, Court of Appeals, and Supreme Court of Georgia) are sourced from the Georgia Secretary of State's candidate qualification data. Races are organized by court and seat. Superior Court races are grouped by judicial circuit. All judicial races in Georgia are non-partisan.

**Federal candidates** (U.S. House and Senate) are manually researched and entered. Incumbents are linked directly to their Congress.gov member record so their photo, party, and legislative history populate automatically. Challengers' bios, photos, and websites are sourced from candidates' official campaign websites and entered manually.

**Incumbent enrichment:** When a candidate is the current officeholder, their profile photo and member record link are automatically pulled from our existing legislator data (Congress.gov for Federal, legis.ga.gov for State). No duplicate data entry required. Judicial incumbents are identified from the SoS qualification data but do not link to a separate legislator profile.

**Certified results:** Vote counts for each election the Secretary of State has certified are published in the same repository under [`results/`](https://github.com/Votega/ga-races-elections/tree/main/results), one folder per election, as JSON and CSV. For each certified 2026 election they include results by county and by vote method (election day, advance voting, absentee by mail, provisional). Unofficial counts appear on the results pages only.

**Unopposed-seat count:** From this same race data we derive how many of Georgia's 236 legislative seats have no major-party opponent — a seat where at most one of the two major parties fields a candidate on the general-election ballot, so the contest is effectively decided. The figure is recomputed at build time whenever the race data changes (never hardcoded) and shown on the [Majority Tracker](https://www.votega.org/ga-majority-tracker.html). It is measured on the general-election ballot rather than primary filings, so a seat where both parties filed but only one nominee advanced is counted correctly.

- **Scope:** 2026 primary, general, runoff, and special election races for Georgia's federal delegation, all 236 Georgia General Assembly districts, and all 2026 Georgia judicial races (84 Superior Court seats across 41 circuits, 5 Court of Appeals seats, and 2 Supreme Court seats).
- **Freshness:** GA legislative and judicial candidate data is updated when the Secretary of State publishes new filing data. Federal challenger data is manually maintained.

---

## Georgia Ballot Measures

**Sources:** [Georgia Secretary of State](https://sos.ga.gov/),[Georgia General Assembly](https://www.legis.ga.gov/), Manual curation

Statewide ballot measures, constitutional amendments and statewide referendums that Georgia voters decide, are maintained in a curated data file (`assets/data/ga-ballot-measures.json`) that powers the [Ballot Measures page](https://www.votega.org/ga-ballot-measures.html).

Each measure records a plain-language summary, subject tags, and a link to the enabling legislation (the constitutional amendment resolution or referendum bill) on [legis.ga.gov](https://www.legis.ga.gov/). Measures are labeled **Certified** once the Secretary of State certifies them for the ballot, or **Potential** if the enabling legislation has passed the General Assembly but has not yet been certified (for example, a bill awaiting the Governor's signature).

- **Coverage:** Statewide measures on the ballot for the current general election. Vote results are added to each measure after the election is certified.
- **Freshness:** Manually updated as measures are certified and as results are reported.

### How we explain a ballot measure

A measure's record carries three things beyond the official summary: **why it's on the ballot**, a note on **organised opposition**, and a **reading list**. The rules we follow, so you can judge whether we followed them:

- **"Why it's on the ballot" is descriptive, never persuasive.** It comes from official material — the ballot question, the enabling legislation, and the sponsors' stated purpose — and says what a measure is *for*. It does not say how to vote.
- **We attribute arguments; we do not write them.** The reading list names a document and labels what kind it is — **Official**, **News**, **Supporting**, **Opposing**, or **Analysis** — and links to it. We do not paraphrase a position, because paraphrasing is where a nonpartisan site starts choosing words for people who can speak for themselves.
- **No manufactured balance.** Where nobody is organised against a measure, we say so explicitly — and give the date we last looked — rather than inventing a critic to fill a slot. False balance misinforms just as surely as omission.
- **Every measure on the ballot cites the state's own material.** A reading list that is only news and advocacy is not anchored.
- **Dates are shown**, because an argument from before a campaign formed is not the argument now.
- **We exclude AI-generated news sites**, including ones whose own pages flag their articles as possibly inaccurate.
- **Vote tallies are not published unless reconciled.** Trackers disagree on several 2026 roll calls, so we link the legislature's record instead of repeating a number we cannot confirm.

These rules are enforced by `scripts/validate_ballot_measures.py` in CI, not left to memory: it fails the build if a measure on the ballot cites no official source, if the opposition question is left silent, or if an excluded source appears. Our plain-language explanation of what a Yes or No vote means lives in a per-cycle explainer post, linked from every measure; the validator also fails if a reworded heading breaks one of those links.

Think we have a measure's intent wrong, or know of organised opposition we have missed? [Tell us](https://github.com/Votega/votega.org/issues) — corrections are logged in the post itself, dated.

---

## Early Voting Turnout

**Sources:** [Georgia Secretary of State](https://sos.ga.gov/) absentee ballot and voter history files, the Secretary of State's active voter registration table and certified results exports; U.S. Census Bureau American Community Survey 5-year estimates, compiled by [Georgia Civic Data](https://georgiacivicdata.org) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/))

The [Early Voting Turnout](https://www.votega.org/ga-early-vote/) page counts accepted early in-person and mail ballots for the 2026 general election by county (now an archive; early voting has closed), and compares them with past elections at the same number of days before election day. The Secretary of State's files are voter-level (names and addresses), so they are downloaded by hand and never published; only county and statewide counts are kept.

- **Turnout:** ballots cast divided by active registered voters, and separately by an estimated count of citizen adults. "Citizen adults" is residents 18 and over minus non-citizen residents of every age (the Census table has no age split), so it runs slightly low. Each past election uses the Census vintage ending in its own year; this year uses the newest available.
- **County vote tags:** the party whose candidate won more than half of the county's votes for Governor in 2022 or President in 2024, from the Secretary of State's results.
- **2022 limits:** the Secretary of State's 2022 absentee file is missing most Fulton and Gwinnett ballots after October 22, 2022, so 2022 is compared at 17 days out. The repeat-voter figure for 2022 comes from the voter history file, which is complete.
- **Provenance:** Everything here is a county-level aggregate derived from the Secretary of State's absentee-ballot and voter-history downloads, its county active/inactive voter counts and its certified results. It contains no elector-level data (no names, addresses or voter IDs), nothing below the county, and it does not use the Secretary of State's voter list products (the Voter List and Statewide Voter File ordered under O.C.G.A. § 21-2-225).
- **Freshness:** regenerated by hand whenever a new absentee file is downloaded.

---

## Voter Access & Election Calendar

**Sources:** [Georgia Secretary of State](https://sos.ga.gov/), Manual curation

The [Voter Access & Election Calendar](https://www.votega.org/ga-voter-access.html) page maintains a curated data file (`assets/data/ga-election-calendar.json`) covering each election in the current cycle: election date, early voting window, and voter registration deadline. The page also links directly to the Georgia Secretary of State's official tools for checking registration status, polling place, and ballot status (My Voter Page), and for registering to vote or updating a registration.

The "Next Election" highlight and each election's Upcoming/Completed status are computed in the browser from the visitor's current date. They are not stored in the data file, so the page stays accurate without a rebuild as elections pass.

- **Coverage:** All elections in the 2026 cycle (primary, general, runoff, and special).
- **Freshness:** Manually updated when the Secretary of State publishes or revises election dates.

---

## Campaign Finance

**Sources:** [Federal Election Commission (FEC)](https://www.fec.gov/), [Georgia Government Transparency & Campaign Finance Commission](https://ethics.ga.gov/) (PeachFile)

Campaign finance figures, total raised, total spent, and cash on hand, appear on candidate profiles and on member pages for sitting legislators. On each race page, a **Campaign Finance** tab lays every candidate in the race side by side so you can compare their fundraising and spending directly, with bars scaled to the highest figure in each column.

- **Federal candidates and members** (U.S. House and Senate): Sourced from the [FEC API](https://api.open.fec.gov/), the authoritative record for federal campaign finance disclosures. We fetch it on a schedule and publish it as a static file rather than calling the API from your browser, so no API key is ever exposed in the page. Federal profiles also show the top donors grouped by employer.
- **Georgia state candidates and legislators** (GA House, Senate, and statewide offices): Sourced from [PeachFile](https://peachfile.ethics.ga.gov/public/cf/publiccandidate), the Georgia Ethics Commission's disclosure system, using its public endpoints. Collected on a schedule and published as a static file for the same reason.

**Coverage:** 2026 election cycle.

**A note on Georgia state figures.** PeachFile is the Commission's current e-filing system and holds filings from January 1, 2026 forward. Filings from before that date remain in the Commission's separate [Records Search](https://ethics.ga.gov/records-search-all/), which we do not currently publish.

**Why a legislator may show no filing.** We match a legislator to a filing by their seat, chamber and district, and then by surname. We deliberately do not match on name alone across the whole state, because Georgia seats several unrelated legislators who share a surname, and a looser match would attribute one person's fundraising to another. 

So "no filing found" means exactly that, and usually has an ordinary explanation: the legislator is not seeking re-election, has not filed yet, or is running for a different office (in which case their committee is registered under that office instead of their current seat). When in doubt, search PeachFile directly.

A small number of candidates cannot be resolved this way. Usually because the ballot name differs from the committee's registered name (Rick for Richard, Bill for William). Those are reviewed by hand and recorded in a public overrides file alongside the data: currently 6 candidates matched manually to a specific filing, and 46 confirmed as having no filing on record.

**Why the three figures may not add up.** Raised minus spent will often not equal cash on hand, and that is how the law defines the report rather than an error. Under [O.C.G.A. § 21-5-34(b)(1)(D)](https://ethics.ga.gov/wp-content/uploads/2026/05/2026-Campaign-Finance-Act-SEC-Website-Final-2.pdf), contributions and expenditures are totaled for a single *election cycle*, while "net balance on hand" is carried forward from the previous cycle. An election cycle runs from the day after one election to the next election for that same office (§ 21-5-3(10)), so a long-serving legislator's cash on hand can reflect years of accumulated funds while the raised and spent figures cover only the current cycle.

**How current the figures are.** State disclosure reports are due January 31, April 30, July 31, and October 20, with a five-day grace period, plus additional reports before runoffs and near elections (§ 21-5-34(c)). Figures therefore reflect each committee's most recent required report and can be several months old. A candidate who raised money last week will not show it until their next report is due.

**Figures are summary totals only.** We show what each committee reported raising, spending, and holding. We do not publish individual donor records or contributor personal information from the state system.

---

## Political News in the News

**Sources:** A curated list of Georgia news outlets' public RSS feeds (maintained in [`_data/news_sources.yml`](https://github.com/Votega/votega.org/blob/main/_data/news_sources.yml)).

The [Georgia Politics in the News](/ga-news.html) page gathers recent headlines about Georgia's elected officials, candidates, and civic issues from Georgia news publishers.

**What we store, and what we don't.** We keep only a headline, a short excerpt (up to 200 characters) from the feed's own summary, the publisher's name, and a link to the original article. **VoteGA does not host or reproduce article text** — every headline links straight to the publisher's own page, where the reporting lives.

**How stories are tagged.** Each item is scanned for mentions of Georgia politicians and matched to their VoteGA profile only when the reference is unambiguous — a full "First Last" name, or a bare surname for a small set of nationally-covered figures (U.S. senators, U.S. representatives, and statewide executives). When a mention is ambiguous, we leave it untagged rather than risk attributing a story to the wrong person. Stories are also sorted into broad topics (elections, ethics, surveillance, budget, courts, education, healthcare) by keyword.

**Source selection is transparent.** The list of outlets we draw from is a published, curated file, not an open-ended crawl. National wire copy that some Georgia outlets republish is filtered out so the page stays focused on Georgia politics.

- **Freshness:** Refreshed every 3 hours; rolling 45-day window.

---

## Local Government (counties & cities)

The [Local Government hub](/local/) covers Georgia counties and cities through two kinds of data:

- **Elected officials** — city councils and county commissions. This is our **one hand-curated
  dataset**: there is **no upstream API** for local officials, so every field is entered by a
  person and verified against a **primary source** (the government's own site, a meeting agenda,
  or the Secretary of State's qualifying list), with that source URL recorded per official.
  It is maintained in [`_data/local_officials.yml`](https://github.com/Votega/votega.org/blob/main/_data/local_officials.yml)
  and guarded by an automated validator on every change. Each row is one person's hold on one
  seat, with the dates they took and left office, so departures are kept as history rather
  than deleted. The current boards and that term history are published as open data in
  [Votega/ga-local-government](https://github.com/Votega/ga-local-government/tree/main/data/officials).
  History starts when we began recording it and is not backfilled.
- **Public meetings** — agendas, minutes, and video, aggregated weekly from each government's
  official site. We store only links to the source documents, never the documents themselves.

### How agenda topic badges work
{: #agenda-topic-badges}

Some places on the hub show a small **topic badge** — *Data centers*, *Land use*, or
*ALPR / surveillance*. These come from automatically scanning the text of each government's
published agendas and minutes for a fixed list of topic keywords: data-center projects; land-use
actions (rezonings, variances, special-use permits, annexations, major developments); and
automated license plate readers / surveillance cameras, including specific vendors such as Flock,
Vigilant, and Genetec. When a topic's terms appear in a recent meeting's text, that place gets the
matching badge, and the specific meeting is recorded as a citation with a link to its source.

**A badge reflects what was on the record, not what was decided.** It tells you a subject was
*discussed or referenced* at a recent meeting — by an elected official, staff, or a member of the
public during public comment. It does **not** mean the body approved it, funded it, or plans to:
the item may have been approved, denied, tabled, or simply raised by someone in the room. Always
open the linked agenda or minutes for the full context before drawing conclusions.

Because this is automated keyword detection over scanned documents, it can miss an item (unusual
wording, or an image-only PDF our text extraction can't read) or occasionally flag a passing
mention. We tune the keyword list against real agendas to keep it accurate, but treat a badge as a
starting point for your own reading of the primary source, which we link for every flagged meeting.

**Corrections** flow the same way as everywhere else on the site — open an issue or PR. An
officials correction is verified against its primary source before it merges.

- **Freshness:** Officials are reviewed on each municipal election cycle (and on report); meetings
  refresh weekly.

---

## Data Freshness

| Data | Source | Update Schedule |
|---|---|---|
| Federal executive branch (President/VP/Cabinet) | Manual curation | Manually maintained |
| Federal executive orders | Federal Register API (live) | Real-time, fetched on page load |
| Presidential signed legislation | Congress.gov API | Weekly, Sundays 09:45 UTC |
| VP tie-breaking votes | Senate.gov roll call XML | Weekly, Sundays 09:30 UTC |
| Supreme Court justices | Manual curation | Manually maintained |
| Supreme Court decisions & votes | Oyez.org API + CourtListener | Weekly, Sundays 10:00 UTC |
| Federal Congress members | Congress.gov API | Daily, 06:00 UTC |
| Georgia state legislators | legis.ga.gov official web service | Daily, 07:00 UTC |
| GA legislators community repo | Published from above | Daily, after GA member update |
| Federal legislator voting history | Congress.gov API + Clerk/Senate XML | Weekly, Sundays 09:00 UTC |
| GA state legislator voting history | legis.ga.gov official web service | Weekly, Mondays 07:30 UTC |
| GA legislator voting scorecard (party unity + participation) | Derived from GA voting history + roster | Weekly, with the voting-history update |
| GA bills & resolutions (2025–26 session) | legis.ga.gov official web service | Weekly, Sundays 07:30 UTC |
| GA curated bills (Key Votes) | legis.ga.gov official web service | Tue & Thu, 08:00 UTC |
| GA executive orders | gov.georgia.gov (scraped) | Daily, 08:15 UTC (committed when new orders are found) |
| GA congressional stock trades | House/Senate eFD via kadoa-org/congress-trading-monitor | Weekly, Sundays 10:00 UTC |
| 2026 GA legislative candidates | GA Secretary of State | Updated when SOS publishes new filing data |
| 2026 GA judicial candidates | GA Secretary of State | Updated when SOS publishes new filing data |
| 2026 federal race/candidate data | Manual curation | Manually maintained |
| Georgia ballot measures | GA Secretary of State + legis.ga.gov | Manually maintained; results added after certification |
| Federal campaign finance | FEC API | Weekly, Sundays 08:00 UTC |
| Georgia state campaign finance | GA Ethics Commission (PeachFile) | Weekly, Sundays 08:30 UTC |
| Officeholder & candidate ID crosswalk | Derived from the rosters + finance + race data above | Weekly, Sundays 09:15 UTC |

---

## What We Don't Do

- **Only aggregate, anonymous usage metrics.** We measure which pages and tools get used so we can improve the site — never personal data, and we do not build profiles of individual visitors or sell data. When you use an address lookup (Find My Reps, Sample Ballot), your address is sent only to the U.S. Census geocoder to resolve your districts; it is never sent to our analytics or stored by us.

---

## Corrections and Feedback

See an error? Have a data question? Feature request? Reach out to us at [admin@votega.org](mailto:admin@votega.org)
or open an issue on [github.com/Votega/ga-legislators](https://github.com/Votega/ga-legislators)
for Georgia legislator corrections. 
Or [github.com/Votega/ga-executive-orders](https://github.com/Votega/ga-executive-orders) for executive order corrections.
