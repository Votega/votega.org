/* Page code for the race entity page, moved out of _includes/entity/race.html (#619).
 * Loaded as a classic script at the same position the inline block had, so run order is unchanged.
 * The id -> clean-URL maps come from entity-url-maps.js (build output); when it is absent
 * they are empty and links fall back to the ?id= shell URLs. */
  const RACES_URL       = getBasePath() + 'assets/data/races.json';
  const GA_MEMBERS_URL  = getBasePath() + 'assets/data/ga-members.json';
  const CONGRESS_URL    = getBasePath() + 'assets/data/current-members.json';
  const PRIOR_URL       = getBasePath() + 'assets/data/race-results-index.json';
  // Built by Jekyll on every deploy from the results pages' front matter, so it
  // is current even when the baked index above isn't. See the comment in
  // assets/data/election-status.json.
  const STATUS_URL      = getBasePath() + 'assets/data/election-status.json';

  // Results carry candidate names straight from the SoS export, so escape them
  // rather than interpolating source data into markup verbatim.
  function escapeHtml(value) { return VoteGA.escapeHtml(value); }

  // race id -> earlier elections this cycle; filled by init(), empty if the
  // index is missing so the tab simply doesn't appear.
  let PRIOR_RESULTS = {};

  // results_data key -> live certification status, overlaid on the statuses
  // baked into PRIOR_RESULTS. Empty if the fetch fails, in which case the baked
  // status is used as-is.
  let ELECTION_STATUS = {};

  // The site-wide vocabulary. Mirrors _includes/result-status-badge.html —
  // /results/ and the results pages render the same three words from Liquid.
  const STATUS_LABELS = {
    certified:  'Certified',
    unofficial: 'Unofficial',
    upcoming:   'Upcoming',
  };

  function statusBadge(status) {
    const label = STATUS_LABELS[status];
    return label
      ? `<span class="result-status ${status}">${label}</span>`
      : `<span class="result-status">${escapeHtml(status)}</span>`;
  }

  // Set when the member-data fetch itself fails (network/HTTP error), as
  // opposed to a memberId that's simply missing from a successfully-loaded
  // dataset — the two need different messaging on the incumbent card.
  let membersFetchFailed = false;

  // Campaign-submitted content, keyed by candidate_key. Loaded in init(); read
  // by the card renderers to badge candidates who have claimed their profile.
  let CLAIMS = {};

  // ── Campaign Finance comparison tab ─────────────────────────────────────────
  // Gather every active candidate in the active phase (across party ballots or
  // the flat list), resolving incumbent names from member data, into a shape the
  // shared CampaignFinance module can look up.
  function collectFinanceCandidates(race, members) {
    const phase = race.phases[race.activePhase];
    const raw = phase?.ballots ? Object.values(phase.ballots).flat() : (phase?.candidates || []);
    return raw
      .filter(c => !c.withdrawn && !c.disqualified)
      .map(c => {
        let displayName = c.name, party = c.party;
        if (c.type === 'incumbent' && (c.memberId || c.existingMemberId)) {
          const mid = c.existingMemberId || c.memberId;
          const m = race.level === 'federal'
            ? members.find(mb => mb.bioguideId === mid)
            : members.find(mb => mb.id === mid);
          if (m) {
            displayName = (m.firstName && m.lastName) ? `${m.firstName} ${m.lastName}`.trim() : (m.name || displayName);
            party = party || m.party || m.partyName;
          }
        }
        return {
          displayName,
          party,
          // For a federal incumbent the bioguide sits in memberId; findFecId and
          // the GA override key both read existingMemberId, so normalize it.
          lookup: { ...c, name: displayName, existingMemberId: c.existingMemberId || c.memberId },
        };
      });
  }

  // Build one horizontal comparison bar cell scaled to the column max.
  function finBarCell(value, max, cls) {
    if (value == null) return `<td class="fin-cell fin-empty">—</td>`;
    const pct = max > 0 ? Math.max(2, Math.round((value / max) * 100)) : 0;
    return `<td class="fin-cell">
      <div class="fin-bar-track"><div class="fin-bar ${cls}" style="width:${pct}%"></div></div>
      <span class="fin-bar-value">${CampaignFinance.fmtMoney(value)}</span>
    </td>`;
  }

  function finNoteRow(cand, s, span) {
    const msg = s.status === 'ambiguous'
      ? `Multiple filings match — <a href="${s.searchUrl}" target="_blank" rel="noopener">search ${s.sourceShort} ↗</a>`
      : s.status === 'unavailable'
        ? 'Finance data unavailable'
        : `No ${s.sourceShort} filing on record — <a href="${s.searchUrl}" target="_blank" rel="noopener">search ↗</a>`;
    return `<td class="fin-cell fin-note" colspan="${span}">${msg}</td>`;
  }

  async function buildFinanceTable(race, members, container) {
    const cands = collectFinanceCandidates(race, members);
    if (!cands.length) {
      container.innerHTML = `<p class="no-candidates">No candidates to compare yet for this phase.</p>`;
      return;
    }

    // Resolve every candidate's finance summary in parallel.
    const rows = await Promise.all(cands.map(async c => ({ ...c, s: await CampaignFinance.summary(c.lookup, race) })));

    // One shared scale across every candidate AND all three metrics, so a bar's
    // width always means the same number of dollars — a wider bar is always more
    // money, whether it's in the Raised, Spent, or Cash column. (Per-column
    // scaling made a small Cash bar look wider than a larger Raised bar.)
    const maxAll = Math.max(0, ...rows.flatMap(r => [r.s.raised || 0, r.s.spent || 0, r.s.cashOnHand || 0]));

    // Sort by raised desc; candidates with no figures sink to the bottom. A filer who
    // raised $0 has a filing on record and ranks above one with none, so test for
    // null rather than falsy (0 || -1 would tie them).
    const raisedKey = r => (r.s.raised == null ? -1 : r.s.raised);
    rows.sort((a, b) => raisedKey(b) - raisedKey(a));

    const sourceName = race.level === 'federal' ? 'the Federal Election Commission (FEC)' : 'the Georgia Ethics Commission (PeachFile)';

    // The finance figures come from ga-fec-data.json / ga-campaign-finance.json,
    // not races.json, so the page-level "curated race data" stamp doesn't describe
    // them. Give this panel its own dated provenance line from the finance data's
    // own metadata.generatedAt (both loaders are cached, so this is a free read).
    const finData   = race.level === 'federal' ? await CampaignFinance.getFecData() : await CampaignFinance.getGaFinanceData();
    const finGenIso = finData?.metadata?.generatedAt || null;
    const finGenDate = VoteGA.formatDate(finGenIso) || null;
    const sourceShort = race.level === 'federal' ? 'the FEC' : 'the GA Ethics Commission (PeachFile)';

    const bodyRows = rows.map(r => {
      const pc = partyClass(r.party);
      const asOf = r.s.asOf ? `as of ${r.s.asOf}` : (r.s.status === 'ok' ? 'latest report' : '');
      const nameCell = `<th scope="row" class="fin-name">
          <span class="fin-name-main">${r.displayName || 'Unknown'}</span>
          <span class="party-badge ${pc}">${r.party || '—'}</span>
          ${asOf ? `<span class="fin-asof">${asOf}</span>` : ''}
        </th>`;
      if (r.s.status === 'ok') {
        return `<tr>${nameCell}
          ${finBarCell(r.s.raised, maxAll, 'fin-bar-raised')}
          ${finBarCell(r.s.spent, maxAll, 'fin-bar-spent')}
          ${finBarCell(r.s.cashOnHand, maxAll, 'fin-bar-cash')}
        </tr>`;
      }
      return `<tr class="fin-row-none">${nameCell}${finNoteRow(r, r.s, 3)}</tr>`;
    }).join('');

    container.innerHTML = `
      <div class="finance-table-wrap">
        <table class="finance-compare">
          <thead>
            <tr>
              <th scope="col">Candidate</th>
              <th scope="col">Raised</th>
              <th scope="col">Spent</th>
              <th scope="col">Cash on Hand</th>
            </tr>
          </thead>
          <tbody>${bodyRows}</tbody>
        </table>
      </div>
      <p class="finance-disclaimer">
        Figures come from ${sourceName} and reflect each committee's most recent required report, so they may be several months old. All bars share one scale (the largest single figure in the table) so a wider bar always means more dollars. <strong>“No filing on record” means no report has been filed, not $0</strong>, and often reflects a candidate who hasn't begun formal fundraising${race.level === 'federal' ? '' : ' or filed before the ' + (race.cycle || '') + ' PeachFile records begin'}.
      </p>
      ${finGenDate ? `<p class="finance-disclaimer finance-provenance">Finance data from ${sourceShort}, updated ${finGenDate}${window.VotegaFreshness ? window.VotegaFreshness.suffix(race.level === 'federal' ? 'ga-fec-data' : 'ga-campaign-finance', finGenIso) : ''}.</p>` : ''}`;
  }

  // Clean per-entity URLs set window.VOTEGA_ENTITY; the legacy ?id= URL still works.
  const raceId = new URLSearchParams(window.location.search).get('id') || (window.VOTEGA_ENTITY && window.VOTEGA_ENTITY.id);


  // Clean entity-URL maps (bioguideId / OCD id -> "/us-congress/…", "/ga-legislators/…").
  // Linking straight to these skips the legacy member.html?bioguideId= / ga-member.html?id=
  // shells, whose client-side location.replace() to the clean URL is a second navigation
  // the user sees as a blank flash before the profile populates.
  const US_CONGRESS_URLS   = (window.VotegaEntityUrls || {})['us-congress'] || {};
  const GA_LEGISLATOR_URLS = (window.VotegaEntityUrls || {})['ga-legislator'] || {};
  const CANDIDATE_URLS     = (window.VotegaEntityUrls || {})['candidate'] || {};

  // Resolve a sitting member's profile to the clean entity URL, falling back to the
  // legacy query-string shell if the id isn't in the map yet. State members key on
  // OCD id (ga-legislator map); federal members on bioguideId (us-congress map).
  function memberProfileUrl(id, isState, anchor) {
    const hash = anchor || '';
    const clean = (isState ? GA_LEGISLATOR_URLS : US_CONGRESS_URLS)[id];
    if (clean) return getBasePath() + clean.replace(/^\//, '') + hash;
    return isState
      ? `${getBasePath()}ga-member.html?id=${encodeURIComponent(id)}${hash}`
      : `${getBasePath()}member.html?bioguideId=${encodeURIComponent(id)}${hash}`;
  }

  // Candidate id -> clean profile URL, falling back to the legacy candidate.html?id= shell.
  function candidateHref(id) {
    const clean = CANDIDATE_URLS[id];
    return clean
      ? getBasePath() + clean.replace(/^\//, '')
      : `${getBasePath()}candidate.html?id=${encodeURIComponent(id)}`;
  }

  // Shared with candidate.html via assets/scripts/format-date.js (loaded by head.html).
  const formatDate = VoteGA.formatDate;

  function partyClass(party) {
    if (!party) return 'party-other';
    const p = party.toLowerCase();
    if (p.includes('republican')) return 'party-R';
    if (p.includes('democrat'))   return 'party-D';
    return 'party-other';
  }

  function photoEl(url, name) {
    if (url) {
      // Guarded: a stale/failed votega-core.js must not blank the page — fall
      // back to the original (uncached) URL rather than throwing.
      const src = window.VotegaPortraits ? VotegaPortraits.src(url) : url;
      return `<img class="candidate-photo" src="${src}" alt="${name}" ` +
             `loading="lazy" decoding="async" width="120" height="120" ` +
             `onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'candidate-photo-placeholder',innerHTML:'<i class=&quot;fa-solid fa-user&quot; aria-hidden=&quot;true&quot;></i>'}))">`;
    }
    return `<div class="candidate-photo-placeholder"><i class="fa-solid fa-user" aria-hidden="true"></i></div>`;
  }

  function renderIncumbentCard(candidate, member, race) {
    const basePath = getBasePath();
    const isState  = race.level === 'state';

    if (!member) {
      const message = membersFetchFailed
        ? 'Officeholder details are temporarily unavailable.'
        : 'Officeholder details are not available for this candidate.';
      return `
        <div class="candidate-card incumbent">
          <span class="role-badge role-incumbent">&#9733; Current Officeholder</span>
          <p><em>${message}</em></p>
        </div>`;
    }

    const name    = (member.firstName && member.lastName)
      ? `${member.firstName} ${member.lastName}`.trim()
      : (member.name || 'Unknown');
    const party   = member.party || member.partyName || '';
    const photo   = member.imageUrl || member.depiction?.imageUrl || '';
    const chamber = member.chamber || '';
    const district = member.district ?? '';

    const memberUrl = memberProfileUrl(
      isState ? member.id : member.bioguideId, isState, '#votingHistory');

    const subtitle = [chamber, district ? `District ${district}` : ''].filter(Boolean).join(' · ');

    const claimKey = candidate.memberId || candidate.existingMemberId;
    const claimBadge = CandidateClaims.badgeHtml(CandidateClaims.getClaim(CLAIMS, claimKey));

    // The incumbent's candidate profile has no candidate.id of its own — it's a
    // memberId projection the legacy shell redirects to the member's clean page.
    // Resolve that clean URL directly (CANDIDATE_URLS is keyed by memberId for
    // incumbents), falling back to the synthetic shell URL when it isn't mapped.
    const incMemberId = candidate.existingMemberId || candidate.memberId;
    const incMemberSrc = candidate.existingMemberSource || candidate.memberSource || 'congress';
    const incProfileUrl = CANDIDATE_URLS[incMemberId]
      ? getBasePath() + CANDIDATE_URLS[incMemberId].replace(/^\//, '')
      : `${basePath}candidate.html?raceId=${encodeURIComponent(race.id)}&memberId=${encodeURIComponent(incMemberId)}&memberSource=${encodeURIComponent(incMemberSrc)}`;

    return `
      <div class="candidate-card incumbent">
        <span class="role-badge role-incumbent">&#9733; Current Officeholder</span>
        ${claimBadge}
        ${photoEl(photo, name)}
        <p class="candidate-name">${name}</p>
        <span class="party-badge ${partyClass(party)}">${party || 'Unknown party'}</span>
        ${subtitle ? `<p style="font-size:0.85rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">${subtitle}</p>` : ''}
        ${candidate.bio ? `<p class="candidate-bio">${candidate.bio}</p>` : ''}
        <div class="candidate-links">
          <a href="${memberUrl}">View legislative record →</a>
          <a href="${incProfileUrl}">View candidate profile →</a>
        </div>
      </div>`;
  }

  function renderChallengerCard(candidate) {
    if (candidate.disqualified) {
      return `
        <div class="candidate-card challenger disqualified">
          <span class="role-badge role-disqualified">Disqualified</span>
          <p class="candidate-name">${candidate.name}</p>
          <span class="party-badge ${partyClass(candidate.party)}">${candidate.party || ''}</span>
        </div>`;
    }
    if (candidate.withdrawn) {
      return `
        <div class="candidate-card challenger withdrawn">
          <span class="role-badge role-withdrawn">Withdrawn</span>
          <p class="candidate-name">${candidate.name}</p>
          <span class="party-badge ${partyClass(candidate.party)}">${candidate.party || ''}</span>
        </div>`;
    }

    const isIncumbent  = !!candidate.isIncumbent;
    const cardClass    = isIncumbent ? 'candidate-card incumbent' : 'candidate-card challenger';
    const badgeClass   = isIncumbent ? 'role-badge role-incumbent' : 'role-badge role-challenger';
    const badgeLabel   = isIncumbent ? '&#9733; Current Officeholder' : 'Candidate';

    const profileUrl = candidateHref(candidate.id);
    // Only linkify http(s) URLs — guards the href against javascript:/data: schemes,
    // and prefixes a scheme-less value (e.g. "example.com") so it isn't treated as a
    // relative path. races.json is editorial, so this is defense-in-depth.
    const rawSite  = (candidate.website || '').trim();
    const safeSite = /^https?:\/\//i.test(rawSite)
      ? rawSite
      : (rawSite && !/^[a-z][a-z0-9+.-]*:/i.test(rawSite) ? 'https://' + rawSite.replace(/^\/+/, '') : '');
    const websiteHtml = safeSite
      ? `<a href="${escapeHtml(safeSite)}" target="_blank" rel="noopener">Campaign website ↗</a>`
      : '';

    const claimBadge = CandidateClaims.badgeHtml(CandidateClaims.getClaim(CLAIMS, candidate.id));

    return `
      <div class="${cardClass}">
        <span class="${badgeClass}">${badgeLabel}</span>
        ${claimBadge}
        ${photoEl(candidate.imageUrl, candidate.name)}
        <p class="candidate-name">${candidate.name}</p>
        <span class="party-badge ${partyClass(candidate.party)}">${candidate.party || 'Unknown party'}</span>
        ${candidate.bio ? `<p class="candidate-bio">${candidate.bio}</p>` : ''}
        <div class="candidate-links">
          ${websiteHtml}
          <a href="${profileUrl}">View candidate profile →</a>
        </div>
      </div>`;
  }

  function candidateLastName(c, members, race) {
    if (c.type === 'incumbent') {
      const memberId = c.existingMemberId || c.memberId;
      const m = race.level === 'federal'
        ? members.find(mb => mb.bioguideId === memberId)
        : members.find(mb => mb.id === memberId);
      return m?.lastName || (m?.name || '').split(' ').pop() || '';
    }
    return (c.name || '').split(' ').pop();
  }

  // Active candidates across the whole phase (every party ballot, or the flat
  // list). "Unopposed" in a general is a claim about the entire contest, not about
  // one party's ballot, so it needs this rather than a single section's count.
  function phaseActiveCount(phase) {
    const raw = phase?.ballots ? Object.values(phase.ballots).flat()
                               : (phase?.candidates || []);
    return raw.filter(c => !c.withdrawn && !c.disqualified).length;
  }

  function renderBallotSection(partyName, candidates, members, race) {
    const active    = candidates.filter(c => !c.withdrawn && !c.disqualified)
                                .sort((a, b) => candidateLastName(a, members, race)
                                                  .localeCompare(candidateLastName(b, members, race)));
    const withdrawn = candidates.filter(c => c.withdrawn || c.disqualified);

    const ballotClass = partyName.toLowerCase().includes('democrat')   ? 'ballot-D'
                      : partyName.toLowerCase().includes('republican') ? 'ballot-R'
                      : 'ballot-other';

    const cardsHtml = [...active, ...withdrawn].map(c => {
      const cMemberId = c.existingMemberId || c.memberId;
      if (c.type === 'incumbent' && cMemberId) {
        const member = race.level === 'federal'
          ? members.find(m => m.bioguideId === cMemberId)
          : members.find(m => m.id === cMemberId);
        return renderIncumbentCard(c, member, race);
      }
      return renderChallengerCard(c);
    }).join('');

    const emptyHtml    = !active.length && !withdrawn.length
      ? '<p class="no-candidates">No candidates listed yet for this ballot.</p>' : '';
    // "Unopposed" is a claim about a contest, and what counts as the contest depends
    // on the phase. In a primary it is this party's own ballot -- a lone name in the
    // Republican primary is unopposed whatever the Democrats are doing. In the general
    // every party shares one ballot, so the claim needs the phase-wide count: a sole
    // Republican is unopposed only if nobody else is running at all. A lone name on a
    // runoff ballot (an opponent withdrew) is neither, so it stays unlabelled.
    //
    // Nonpartisan judicial races are excluded. Georgia decides Supreme Court, Court of
    // Appeals and Superior Court contests at the May general primary, and the SoS
    // "November 2026 Federal and State Candidates" list carries none of them (only the
    // partisan District Attorney races), so "in the general election" would be wrong
    // for the 91 judicial races that nonetheless carry a Nov 3 general phase.
    const unopposedHtml =
        race.activePhase === 'primary' && active.length === 1
          ? '<p class="ballot-unopposed">Running unopposed in this primary</p>'
      : race.activePhase === 'general' && race.level !== 'state-judicial'
          && phaseActiveCount(race.phases[race.activePhase]) === 1
          ? '<p class="ballot-unopposed">Running unopposed in the general election</p>'
      : '';

    return `
      <div class="ballot-section">
        <span class="ballot-header ${ballotClass}">${partyName} Ballot</span>
        <div class="candidates-grid">${cardsHtml}</div>
        ${emptyHtml}${unopposedHtml}
      </div>`;
  }

  // ── Earlier-this-cycle results ──────────────────────────────────────────────
  // Rendered from assets/data/race-results-index.json. Percentages are computed
  // here rather than stored so they always agree with the vote counts shown.
  // A general-election contest holds both parties under one contest id, with the
  // party in the ballot name's "(Dem)" / "(Rep)" suffix; a bar class comes from that.
  function candidateParty(name) {
    const m = /\((Dem|Rep)\)\s*$/.exec(name || '');
    return m ? (m[1] === 'Dem' ? 'dem' : 'rep') : '';
  }
  // The suffix is how the Secretary of State prints the ballot name; the row shows the name only.
  function displayName(name) {
    return String(name || '').replace(/\s*\((Dem|Rep)\)\s*$/, '');
  }

  function renderPriorResults(rounds) {
    const partyLabel = ResultsContest.partyLabel;

    return rounds.map(round => {
      // The index bakes in whatever the status was when it was last generated.
      // Certifying an election is often a status flip with byte-identical
      // numbers, so nothing forces a rebuild and the baked value goes stale —
      // this panel showed the certified June 16 primary runoff as "Unofficial".
      // ELECTION_STATUS is rebuilt on every deploy, so it wins where it has an
      // entry.
      const live = ELECTION_STATUS[round.key];
      const statusNote = statusBadge((live && live.status) || round.status);

      // How this round should be read — leader-wins, or top-N advance to a
      // runoff. Live from election-status.json where available, falling back to
      // the value baked into the index. Without it this panel marked a single
      // leader in a primary while the results page marked both runoff-bound
      // finishers, for the same contest.
      const cfg = {
        mode:     (live && live.mode) || round.mode || 'round',
        advances: (live && live.advances) || round.advances || 2,
      };

      const contests = round.contests.map(contest => {
        const total = contest.totalVotes || 0;
        const contestStatus = ResultsContest.status(contest, cfg);
        const uncontested = contestStatus === 'uncontested';
        const marks = ResultsContest.advanceCount(contestStatus, cfg);
        const advanceTip = ResultsContest.advanceTitle(contestStatus, cfg);
        const rows = contest.candidates.map((c, i) => {
          // A row with no `votes` used to throw on .toLocaleString() and blank
          // the entire "Earlier This Cycle" panel. See CODEBASE-REVIEW-2026-08-18.md 4.15.
          const votes = Number(c.votes) || 0;
          return `
            <div class="prior-cand">
              <div class="prior-cand-top">
                <span class="prior-name">${i < marks ? `<span class="prior-lead" title="${escapeHtml(advanceTip)}">✓</span>` : ''}${escapeHtml(contest.multiParty ? displayName(c.name) : c.name)}${contest.multiParty && candidateParty(c.name) ? ` <span class="prior-inc">(${candidateParty(c.name) === 'dem' ? 'D' : 'R'})</span>` : ''}${c.incumbent ? ' <span class="prior-inc">(I)</span>' : ''}</span>
                <span class="prior-figures">
                  <span class="prior-votes">${votes.toLocaleString()}</span>
                  <span class="prior-pct">${ResultsContest.percentText(contest, c, contestStatus)}</span>
                </span>
              </div>
              <div class="prior-bar"><div class="prior-bar-fill ${contest.multiParty ? candidateParty(c.name) : contest.party}" style="width:${ResultsContest.barWidth(contest, c, contestStatus)}%"></div></div>
            </div>`;
        }).join('');

        return `
          <div class="prior-contest">
            <div class="prior-contest-head">
              ${contest.multiParty ? '' : `<span class="party-pill ${contest.party}">${partyLabel(contest.party)}</span>`}
              ${uncontested ? '<span class="prior-uncontested">Unopposed</span>' : ''}
              <span class="prior-total">${total.toLocaleString()} votes</span>
            </div>
            ${rows}
          </div>`;
      }).join('');

      const dateStr = round.date ? formatDate(round.date) : '';
      return `
        <section class="prior-round">
          <div class="prior-round-head">
            <h2>${escapeHtml(round.label)}</h2>
            <div class="prior-round-meta">${dateStr}${dateStr ? ' &nbsp;·&nbsp; ' : ''}${statusNote}</div>
          </div>
          ${contests}
          ${round.url ? `<div class="prior-link"><a href="${round.url}">Full results for this election →</a></div>` : ''}
        </section>`;
    }).join('');
  }

  function renderRace(race, members) {
    const basePath   = getBasePath();
    const phase      = race.phases[race.activePhase];
    // "Runoff" stays generic — Georgia holds primary, general, and special-election
    // runoffs, and all three use the same `runoff` phase key. Labeling it
    // "Primary Runoff" mislabeled the GA-13 special-election runoff. Matches the
    // PHASE_META convention in elections.html.
    const phaseLabel = race.activePhase === 'primary' ? 'Primary'
                     : race.activePhase === 'runoff'  ? 'Runoff'
                     : 'General Election';
    const phaseClass = race.activePhase === 'primary' ? 'phase-primary'
                     : race.activePhase === 'runoff'  ? 'phase-runoff'
                     : 'phase-general';
    const distLabel  = race.district ? ` — District ${race.district}` : '';
    const raceTitle  = race.displayTitle || `${race.chamber}${distLabel}`;
    const dateStr    = phase ? formatDate(phase.electionDate) : '';

    // Open seat banner (shown when the previous officeholder is not running).
    // `_note` is a free-text field and does not always describe an open seat --
    // ga-14-2026's note says the opposite ("...is the incumbent running for a full
    // term"). Match the same prefix test elections.html uses so the two pages agree,
    // and render any other note as a neutral aside rather than mislabelling it.
    // See CODEBASE-REVIEW-2026-08-18.md finding 4.5.
    const rawNote    = race._note || '';
    const isOpenSeat = rawNote.toLowerCase().startsWith('open seat');
    const noteText   = rawNote.replace(/^open seat\s*[—–-]+\s*/i, '');
    const openSeatHtml = !noteText ? ''
      : isOpenSeat
        ? `<div class="open-seat-banner">
           <span class="open-seat-label">Open Seat</span>
           <span>${noteText}</span>
         </div>`
        : `<div class="race-note">${noteText}</div>`;

    // Related-contest cross-link (e.g. a concurrent special election for the same seat)
    const rel = race.relatedNote;
    const relatedHtml = rel && rel.text
      ? `<div class="race-related">
           <span>${rel.text}</span>${rel.url
             ? ` <a class="race-related-link" href="${rel.url}">${rel.label || 'Learn more'} &rarr;</a>`
             : ''}
         </div>`
      : '';

    // Build the tab panels. For an open primary these are the party ballots
    // (Democrat, Republican, …); otherwise a single "Candidates" list. The
    // Campaign Finance comparison is appended as one more peer tab — a single
    // unified tab bar, never a bar stacked on another bar.
    const panels = [];
    if (phase?.ballots) {
      const partyOrder = p => p.toLowerCase().includes('democrat') ? 0 : p.toLowerCase().includes('republican') ? 1 : 2;
      const sortedBallots = Object.entries(phase.ballots).sort((a, b) => partyOrder(a[0]) - partyOrder(b[0]));
      if (sortedBallots.length > 1) {
        sortedBallots.forEach(([partyName, candidates], i) => {
          const label = partyName.toLowerCase().includes('democrat')   ? 'Democrat'
                      : partyName.toLowerCase().includes('republican') ? 'Republican'
                      : partyName;
          panels.push({ id: `panel-p${i}`, label, html: renderBallotSection(partyName, candidates, members, race) });
        });
      } else {
        const [partyName, candidates] = sortedBallots[0] || ['', []];
        panels.push({ id: 'panel-cands', label: 'Candidates', html: renderBallotSection(partyName, candidates, members, race) });
      }
    } else {
      const candidates = phase?.candidates || [];
      const active     = candidates.filter(c => !c.withdrawn && !c.disqualified);
      const withdrawn  = candidates.filter(c => c.withdrawn || c.disqualified);
      const gridHtml = (!active.length && !withdrawn.length)
        ? '<p class="no-candidates">Candidate information not yet available for this phase.</p>'
        : `<div class="candidates-grid">` +
            [...active, ...withdrawn].map(c => {
              const cMemberId = c.existingMemberId || c.memberId;
              if (c.type === 'incumbent' && cMemberId) {
                const member = race.level === 'federal'
                  ? members.find(m => m.bioguideId === cMemberId)
                  : members.find(m => m.id === cMemberId);
                return renderIncumbentCard(c, member, race);
              }
              return renderChallengerCard(c);
            }).join('') + `</div>`;
      panels.push({ id: 'panel-cands', label: 'Candidates', html: gridHtml });
    }

    // Campaign Finance as a peer tab, lazily built on first open.
    if (collectFinanceCandidates(race, members).length) {
      panels.push({ id: 'panel-finance', label: 'Campaign Finance', kind: 'finance',
        html: '<p class="cand-finance-load">Loading campaign finance…</p>' });
    }

    // How this race got here: results from earlier elections this cycle. The
    // race→contest join is done at build time by scripts/build_race_results_index.py,
    // so a race with no reliable match simply has no entry and no tab.
    const priorRounds = PRIOR_RESULTS[race.id];
    if (priorRounds && priorRounds.length) {
      // Once the election this page is about has counted votes, its round leads
      // the panel and the tab is named for what it now holds. Matching is on the
      // election DATE, never a results key, so the next cycle needs no change. The
      // panel id stays `panel-prior` so existing #panel-prior links keep working.
      const currentDate = phase && phase.electionDate;
      const isCurrent = r => currentDate && r.date === currentDate;
      const ordered = [...priorRounds.filter(isCurrent), ...priorRounds.filter(r => !isCurrent(r))];
      panels.push({ id: 'panel-prior', label: priorRounds.some(isCurrent) ? 'Results' : 'Earlier This Cycle',
        html: renderPriorResults(ordered) });
    }

    document.title = `${raceTitle} — ${race.cycle} Elections`;

    const tabBar = panels.length > 1
      ? `<div class="race-tab-bar" role="tablist" aria-label="Race details"
              data-tabs data-tab-attr="data-panel">` + panels.map((p, i) =>
          `<button class="race-tab-btn${i === 0 ? ' active' : ''}" data-panel="${p.id}"${p.kind ? ` data-kind="${p.kind}"` : ''}>${p.label}</button>`
        ).join('') + `</div>`
      : '';
    const panelsHtml = panels.map((p, i) =>
      `<div class="race-panel" id="${p.id}"${i === 0 ? '' : ' hidden'}>${p.html}</div>`
    ).join('');

    document.getElementById('raceContent').innerHTML = `
      <div class="race-header">
        <h1>${raceTitle}</h1>
        ${window.VotegaShare ? VotegaShare.html({type:'race', id:(window.VOTEGA_ENTITY||{}).id}) : ''}
        <div class="meta">
          <span class="phase-badge ${phaseClass}">${phaseLabel}</span>
          ${dateStr ? `Election date: ${dateStr}` : ''}
          &nbsp;·&nbsp; ${race.cycle} Election Cycle
        </div>
      </div>
      ${openSeatHtml}
      ${relatedHtml}
      ${tabBar}
      ${panelsHtml}
      <div class="back-link"><a href="${basePath}elections/candidates/">← Back to Elections</a></div>`;

    // One unified tab handler for party ballots and Campaign Finance alike.
    // Syncs the active panel to location.hash (pushHistory on a real user
    // click, not on hash-driven restores) so browser Back steps through tab
    // switches instead of always landing back on the first panel.
    // Tab bar is built above, after the race data loads — wire its ARIA now.
    if (window.a11yTabs) window.a11yTabs.scan(document.getElementById('raceContent'));

    if (panels.length > 1) {
      let financeBuilt = false;
      const defaultPanelId = panels[0].id;

      const activatePanel = (panelId, pushHistory) => {
        const btn = document.querySelector(`.race-tab-btn[data-panel="${panelId}"]`);
        if (!btn) return false;
        document.querySelectorAll('.race-tab-btn').forEach(b => b.classList.toggle('active', b === btn));
        document.querySelectorAll('.race-panel').forEach(p => { p.hidden = p.id !== panelId; });
        if (btn.dataset.kind === 'finance' && !financeBuilt) {
          financeBuilt = true;
          buildFinanceTable(race, members, document.getElementById('panel-finance'));
        }
        if (pushHistory && window.location.hash.slice(1) !== panelId) {
          history.pushState(null, '', '#' + panelId);
        }
        return true;
      };

      document.querySelector('.race-tab-bar').addEventListener('click', e => {
        const btn = e.target.closest('.race-tab-btn');
        if (!btn) return;
        activatePanel(btn.dataset.panel, true);
        // Which race tab people open — finance vs a party ballot. No PII.
        window.vgTrack && window.vgTrack('race_tab', { tab: btn.dataset.kind || 'ballot' });
      });

      window.addEventListener('popstate', () => {
        activatePanel(window.location.hash.slice(1) || defaultPanelId, false);
      });

      if (window.location.hash) activatePanel(window.location.hash.slice(1), false);
    }
  }

  async function init() {
    if (!raceId) {
      document.getElementById('raceContent').innerHTML =
        '<p>No race specified. <a href="/elections/candidates/">View all races</a></p>';
      return;
    }

    try {
      const racesRes = await fetch(RACES_URL);
      if (!racesRes.ok) throw new Error(`HTTP ${racesRes.status}`);
      const racesData = await racesRes.json();
      // Provenance stamp. races.json keeps its timestamp at the top level as
      // `updatedAt`, not under `metadata`. See CODEBASE-REVIEW-2026-08-18.md 4.13.
      if (window.dataStamp) {
        window.dataStamp.render('dataStamp', {
          updated: racesData.updatedAt, source: 'VoteGA curated race data',
          repo: { url: 'https://github.com/Votega/ga-races-elections' },
        });
      }
      const race = (racesData.races || []).find(r => r.id === raceId);

      if (!race) {
        document.getElementById('raceContent').innerHTML =
          '<p>Race not found. <a href="/elections/candidates/">View all races</a></p>';
        return;
      }

      // Load member data only if this race has incumbents in the active phase
      const phase = race.phases[race.activePhase];
      const allPhaseCandidates = phase?.ballots
        ? Object.values(phase.ballots).flat()
        : (phase?.candidates || []);
      const hasIncumbent = allPhaseCandidates.some(c => c.type === 'incumbent' && (c.memberId || c.existingMemberId));

      let members = [];
      if (hasIncumbent) {
        const memberUrl = race.level === 'federal' ? CONGRESS_URL : GA_MEMBERS_URL;
        try {
          const mRes = await fetch(memberUrl);
          if (mRes.ok) {
            const mData = await mRes.json();
            members = mData.members || [];
          } else {
            membersFetchFailed = true;
          }
        } catch (mErr) {
          console.error('race.html: member fetch failed', mErr);
          membersFetchFailed = true;
        }
      }

      // Non-fatal: a missing or stale index just means no "Earlier This Cycle" tab.
      try {
        const pRes = await fetch(PRIOR_URL);
        if (pRes.ok) PRIOR_RESULTS = (await pRes.json()).races || {};
      } catch (pErr) {
        console.error('race.html: prior-results index unavailable', pErr);
      }

      // Also non-fatal: without it the panel falls back to the index's own
      // statuses, which is what it used before this overlay existed.
      try {
        const sRes = await fetch(STATUS_URL);
        if (sRes.ok) ELECTION_STATUS = (await sRes.json()).elections || {};
      } catch (sErr) {
        console.error('race.html: election status overlay unavailable', sErr);
      }

      CLAIMS = await CandidateClaims.fetchClaims(getBasePath());

      // Non-fatal: without the manifest, portraits render from their original
      // (uncached) URLs, exactly as before this cache existed.
      if (window.VotegaPortraits) await VotegaPortraits.load(getBasePath());

      renderRace(race, members);
    } catch (err) {
      console.error(err);
      document.getElementById('raceContent').innerHTML =
        `<p>Error loading race: ${err.message}. <a href="/elections/candidates/">Go back</a></p>`;
    }
  }

  init();
