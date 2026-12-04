/* Page code for the candidate entity page, moved out of _includes/entity/candidate.html (#619).
 * Loaded as a classic script at the same position the inline block had, so run order is unchanged.
 * The id -> clean-URL maps come from entity-url-maps.js (build output); when it is absent
 * they are empty and links fall back to the ?id= shell URLs. */
  // Shared with the legislator pages: assets/scripts/entity-legislator-common.js.
  // escHtmlGa: this page renders most values unescaped via template literals; the
  // finance strings come from an external API, so escape them at the point of use.
  const { escHtml: escHtmlGa, raceHref, candidateHref } = VoteGA.entityLegislator;

  const RACES_URL       = 'assets/data/races.json';
  const CONGRESS_URL    = 'assets/data/current-members.json';
  const GA_MEMBERS_URL  = 'assets/data/ga-members.json';

  // Clean entity-URL maps (bioguideId / OCD id -> "/us-congress/…", "/ga-legislators/…").
  // Linking straight to these skips the legacy member.html?bioguideId= / ga-member.html?id=
  // shells, whose client-side location.replace() to the clean URL is a second navigation
  // the user sees as a blank flash before the profile populates.
  const US_CONGRESS_URLS   = (window.VotegaEntityUrls || {})['us-congress'] || {};
  const GA_LEGISLATOR_URLS = (window.VotegaEntityUrls || {})['ga-legislator'] || {};
  const RACE_URLS          = (window.VotegaEntityUrls || {})['race'] || {};
  const CANDIDATE_URLS     = (window.VotegaEntityUrls || {})['candidate'] || {};

  const _params              = new URLSearchParams(window.location.search);
  // On a clean /candidates/<slug>/ entity page the id is injected via
  // window.VOTEGA_ENTITY (build_entity_pages.py); the ?id= param is the legacy
  // /candidate.html shell route. Accept either.
  const candidateId          = _params.get('id') || (window.VOTEGA_ENTITY && window.VOTEGA_ENTITY.id) || null;
  const incumbentMemberId    = _params.get('memberId');
  const incumbentMemberSource = _params.get('memberSource') || 'congress';
  const incumbentRaceId      = _params.get('raceId');

  // Resolve a sitting member's profile to the clean entity URL, falling back to the
  // legacy query-string shell if the id isn't in the map yet. `source === 'congress'`
  // keys on bioguideId (us-congress map); otherwise on OCD id (ga-legislator map).
  function memberProfileUrl(id, source, anchor) {
    const hash = anchor || '';
    if (source === 'congress') {
      const clean = US_CONGRESS_URLS[id];
      return clean
        ? getBasePath() + clean.replace(/^\//, '') + hash
        : `${getBasePath()}member.html?bioguideId=${encodeURIComponent(id)}${hash}`;
    }
    const clean = GA_LEGISLATOR_URLS[id];
    return clean
      ? getBasePath() + clean.replace(/^\//, '') + hash
      : `${getBasePath()}ga-member.html?id=${encodeURIComponent(id)}${hash}`;
  }

  // Shared with race.html via assets/scripts/format-date.js (loaded by head.html).
  const formatDate = VoteGA.formatDate;

  function partyClass(party) {
    if (!party) return 'party-other';
    const p = party.toLowerCase();
    if (p.includes('republican')) return 'party-R';
    if (p.includes('democrat'))   return 'party-D';
    return 'party-other';
  }

  // Everyone still on this phase's ballot except the person whose page this is.
  // A phase exposes either `ballots` (keyed by party, so the values need
  // flattening) or a flat `candidates` array — same shape race.html's
  // phaseActiveCount() handles, and both forms occur in races.json.
  function phaseRivals(phase, self) {
    const raw = phase?.ballots ? Object.values(phase.ballots).flat()
                               : (phase?.candidates || []);
    const selfKey = (self && (self.id || self.name)) || '';
    return raw.filter(c => c && !c.withdrawn && !c.disqualified
                           && (c.id || c.name) !== selfKey);
  }

  // Names and party labels are external data (races.json), so escape them
  // rather than interpolating raw values into the template literal.
  function rivalsHtml(rivals) {
    if (!rivals.length) return '';
    const items = rivals.map(c => {
      const name  = c.name || c._name;
      const party = c.party || c._party;
      // A federal incumbent is stored as {type, memberId} with no name; if the
      // roster lookup failed there is nothing honest to print, so omit the row
      // rather than show a bare "— incumbent".
      if (!name) return '';
      const label = escHtmlGa(name)
        + (party ? ` (${escHtmlGa(party)})` : '')
        + (c.isIncumbent || c.type === 'incumbent' ? ' — incumbent' : '');
      const href = c.id ? candidateHref(c.id, CANDIDATE_URLS) : c._href;
      return href
        ? `<li><a href="${escHtmlGa(href)}">${label}</a></li>`
        : `<li>${label}</li>`;
    }).join('');
    if (!items) return '';
    return `<div class="candidate-rivals">
        <h2>Also on the ballot</h2>
        <ul>${items}</ul>
      </div>`;
  }

  // Incumbents are curated in races.json as {type:'incumbent', memberId} with no
  // name or party — those come from the member roster. Fill them in (as _name /
  // _party / _href, leaving the race data untouched) so the "Also on the ballot"
  // list can name them; without this the row printed as a bare "— incumbent".
  async function hydrateRivalIncumbents(phase, self) {
    const nameless = phaseRivals(phase, self).filter(c => !c.name && (c.memberId || c.existingMemberId));
    if (!nameless.length) return;
    const rosters = {};
    for (const c of nameless) {
      const source = c.memberSource || c.existingMemberSource || 'congress';
      if (!(source in rosters)) {
        try {
          const res = await fetch(getBasePath() + (source === 'congress' ? CONGRESS_URL : GA_MEMBERS_URL));
          rosters[source] = res.ok ? ((await res.json()).members || []) : [];
        } catch (e) { rosters[source] = []; }
      }
      const mid = c.existingMemberId || c.memberId;
      const m = rosters[source].find(x => (source === 'congress' ? x.bioguideId : x.id) === mid);
      if (!m) continue;
      c._name = source === 'congress'
        ? ([m.firstName, m.lastName].filter(Boolean).join(' ').trim() || m.name)
        : m.name;
      c._party = m.partyName || m.party || '';
      c._href = CANDIDATE_URLS[mid]
        ? getBasePath() + CANDIDATE_URLS[mid].replace(/^\//, '')
        : memberProfileUrl(mid, source);
    }
  }

  function renderCandidate(candidate, race, phaseName) {
    const claim      = candidate._claim || null;
    // Campaign-submitted photo supersedes the placeholder/bioguide fallback.
    if (claim && claim.imageUrl && !candidate.imageUrl) candidate.imageUrl = claim.imageUrl;
    const distLabel  = race.district ? ` District ${race.district}` : '';
    // Phase names are data, so map them rather than assuming anything that isn't
    // a primary is the general — that mislabeled runoff and special-election
    // candidates. Unknown phases fall back to a capitalized form of their key.
    const PHASE_LABELS = { primary: 'Primary', runoff: 'Runoff', general: 'General Election', special: 'Special Election' };
    const phaseLabel = PHASE_LABELS[phaseName]
      || (phaseName ? phaseName[0].toUpperCase() + phaseName.slice(1) : 'Election');
    const raceLabel  = `${race.displayTitle || (race.chamber + distLabel)} — ${race.cycle} ${phaseLabel}`;
    const raceUrl    = raceHref(race.id, RACE_URLS);
    // When the election is, and who else is on the ballot. Both were previously
    // absent from this page: the date was never rendered at all, and the rivals
    // row existed only in the Liquid fallback above, which this innerHTML
    // assignment destroys. On a page whose whole purpose is helping a voter
    // choose, the alternatives are not optional.
    const phase      = race.phases?.[phaseName] || null;
    const dateStr    = formatDate(phase && phase.electionDate);
    const rivals     = phaseRivals(phase, candidate);
    const isFederal  = race.level === 'federal';
    const isIncumbent = candidate.isIncumbent || candidate.type === 'incumbent';
    const isWithdrawn     = !!candidate.withdrawn;
    const isDisqualified  = !!candidate.disqualified;

    // Link to member profile page when this candidate has a legislative record
    const existingMemberId = candidate.existingMemberId || '';
    const memberSource     = candidate.existingMemberSource || '';
    const memberUrl = existingMemberId
      ? memberProfileUrl(existingMemberId, memberSource, '#votingHistory')
      : null;
    const memberRecordLabel = memberSource === 'congress' ? 'View Congressional record' : 'View legislative record';

    // Photo: use candidate image if available; fall back to bioguide photo for known members
    const photoSrc = candidate.imageUrl || (existingMemberId
      ? `https://bioguide.congress.gov/bioguide/photo/${existingMemberId[0]}/${existingMemberId}.jpg`
      : '');
    const photoHtml = photoSrc
      ? `<img class="candidate-photo" src="${escHtmlGa(window.VotegaPortraits ? VotegaPortraits.src(photoSrc) : photoSrc)}" alt="${escHtmlGa(candidate.name)}" loading="lazy" decoding="async" width="120" height="120" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'candidate-photo-placeholder',textContent:'👤'}))">`
      : `<div class="candidate-photo-placeholder"><i class="fa-solid fa-user" aria-hidden="true"></i></div>`;

    // Role and party badges
    const roleBadge = isDisqualified
      ? `<span class="role-badge role-disqualified">Disqualified</span>`
      : isWithdrawn
        ? `<span class="role-badge role-withdrawn">Withdrawn</span>`
        : isIncumbent
          ? `<span class="role-badge role-incumbent">Incumbent</span>`
          : '';

    // Detail fields
    const rows = [];
    if (candidate.occupation) rows.push(['Occupation', escHtmlGa(candidate.occupation)]);
    if (candidate.county)     rows.push(['County', escHtmlGa(candidate.county)]);
    if (candidate.party)      rows.push(['Party', escHtmlGa(candidate.party)]);
    if (candidate.email)      rows.push(['Email', `<a href="mailto:${escHtmlGa(candidate.email)}">${escHtmlGa(candidate.email)}</a>`]);
    if (candidate.website)    rows.push(['Website', `<a href="${escHtmlGa(candidate.website)}" target="_blank" rel="noopener">${escHtmlGa(candidate.website)} ↗</a>`]);

    const detailsHtml = rows.length ? `
      <div class="profile-details">
        <dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>
      </div>` : '';

    // Suppress the public-record bio when the campaign has submitted its own —
    // the claimed bio renders in the labeled block below to avoid duplication.
    const bioHtml = (candidate.bio && !(claim && claim.bio))
      ? `<div class="bio-section"><p>${escHtmlGa(candidate.bio)}</p></div>` : '';

    // Campaign-submitted content block, or the claim CTA when unclaimed.
    const claimBlockHtml = claim ? CandidateClaims.profileBlockHtml(claim) : '';
    const claimCtaHtml = (!claim && !isWithdrawn && !isDisqualified && candidate._claimKey)
      ? CandidateClaims.claimCtaHtml({
          key: candidate._claimKey,
          keyType: candidate._claimKeyType,
          memberSource: candidate.existingMemberSource || candidate._claimMemberSource || '',
          raceId: race.id,
          name: candidate.name,
          raceLabel: race.chamber || '',
          level: race.level,
          email: candidate._claimEmail || '',
          src: 'candidate_page',
        })
      : '';

    // Link to legislative record when candidate has a member profile
    const memberRecordHtml = memberUrl
      ? `<a class="member-record-link" href="${memberUrl}">${memberRecordLabel} →</a>`
      : '';

    const serviceHtml = candidate.serviceHistory ? serviceHistoryHtml(candidate.serviceHistory) : '';

    // For federal candidates with no prior record (and not a known member), show a contextual note
    const noRecordHtml = isFederal && !candidate.bio && !memberUrl ? `
      <div class="no-record-note">
        This candidate has no prior U.S. Congressional record on file, or they are running for a different chamber.
      </div>` : '';

    // Set by build_entity_pages.py for someone off the race's current ballot. Say so first:
    // the header below still names the phase they appeared in ("Running for: … Primary").
    // `retired` is the reason ("off-ballot" or "lost"); `won` marks a certified winner whose
    // officeholder page does not exist yet (once it does, the page redirects instead).
    const _ent = window.VOTEGA_ENTITY || {};
    const retiredReason = _ent.retired || null;
    const isRetired = !!retiredReason;
    const isWon = !!_ent.won;
    // A new member, until the convening date (build_entity_pages.py stops setting it then;
    // the date check also covers a page built before that day and served after it).
    const took = _ent.takesOffice && new Date().toISOString().slice(0, 10) < _ent.takesOffice.date
      ? ` Takes office ${escHtmlGa(_ent.takesOffice.dateLabel)} as ${escHtmlGa(_ent.takesOffice.office)}.` : '';
    const noteBody = retiredReason === 'lost'
      ? `<strong>Election decided.</strong> ${escHtmlGa(candidate.name)} did not win this race. This page is kept so existing links still work.
         <a href="${escHtmlGa(raceUrl)}">See the race</a>.`
      : retiredReason
        ? `<strong>No longer on the ballot.</strong> ${escHtmlGa(candidate.name)} is not on the current ballot for this race. This page is kept so existing links still work.
           <a href="${escHtmlGa(raceUrl)}">See who is running</a>.`
        : isWon
          ? `<strong>Won this election.</strong> ${escHtmlGa(candidate.name)} won this race; the results are certified.${took}
             <a href="${escHtmlGa(raceUrl)}">See the race</a>.`
          : '';
    const retiredHtml = noteBody
      ? `<p class="retired-note" role="note"><i class="fa-solid fa-circle-info" aria-hidden="true"></i>${noteBody}</p>` : '';

    document.title = `${candidate.name} — Candidate Profile`;

    document.getElementById('candidateContent').innerHTML = `
      ${retiredHtml}
      <div class="candidate-header">
        ${photoHtml}
        <div class="candidate-header-info">
          <h1>${escHtmlGa(candidate.name)}</h1>
          ${window.VotegaShare ? VotegaShare.html({type:'candidate', id:(window.VOTEGA_ENTITY||{}).id}) : ''}
          ${roleBadge}
          <span class="party-badge ${partyClass(candidate.party)}">${escHtmlGa(candidate.party || 'Unknown party')}</span>
          <div class="race-context">${isRetired ? 'Was on the ballot for' : isWon ? 'Won the race for' : 'Running for'}: <a href="${escHtmlGa(raceUrl)}">${escHtmlGa(raceLabel)}</a></div>
          ${dateStr ? `<div class="race-context">Election date: ${escHtmlGa(dateStr)}</div>` : ''}
        </div>
      </div>

      ${rivalsHtml(rivals)}
      ${detailsHtml}
      ${memberRecordHtml}
      ${serviceHtml}
      ${noRecordHtml}
      ${bioHtml}
      ${claimBlockHtml}

      <div id="campaignFinance" class="finance-section"></div>

      <section id="entityNews" class="finance-section" hidden>
        <h2>In the News</h2>
        <div id="entityNewsBody"></div>
      </section>

      ${claimCtaHtml}

      <div class="back-link"><a href="${escHtmlGa(raceUrl)}">← Back to ${escHtmlGa(race.displayTitle || (race.chamber + distLabel))} race</a></div>`;
  }

  // Money formatting and all FEC/PeachFile candidate matching live in the shared
  // assets/scripts/campaign-finance.js module (also used by race.html).
  const fmtMoney = CampaignFinance.fmtMoney;

  // Reveal the "In the News" section only if this candidate has tagged news
  // items; otherwise leave it hidden (no empty box). See entity-news.js. This page
  // has no tabs, so news is a stacked section like Campaign Finance.
  async function loadEntityNews(candidate) {
    const section = document.getElementById('entityNews');
    const body = document.getElementById('entityNewsBody');
    if (!section || !body || !window.EntityNews || !candidate) return;
    try {
      const { vgId, name, items } = await EntityNews.load({
        candidateId: candidate.id,
        bioguideId: candidate.existingMemberId || candidate.bioguideId,
      });
      if (!vgId || !items.length) return;  // stays hidden
      body.innerHTML = EntityNews.renderCards(items, {
        limit: 8, name: name, hubHref: EntityNews.hubHref(EntityNews.basePath(), vgId),
      });
      section.hidden = false;
    } catch (e) {
      if (window.console) console.warn('entity-news:', e);
    }
  }

  async function loadCampaignFinance(candidate, race) {
    const container = document.getElementById('campaignFinance');
    if (!container) return;

    const isFederal = (race.level || '') === 'federal';

    if (!isFederal) {
      // State candidates: figures come from the Georgia Ethics Commission's PeachFile
      // system, collected at build time (the API is CORS origin-locked). PeachFile
      // replaced the old eFile system on Jan 1, 2026 and holds only records from that
      // date forward — anything earlier stays on the legacy records search.
      const searchLink = `<a href="https://peachfile.ethics.ga.gov/public/cf/publiccandidate" target="_blank" rel="noopener">Search PeachFile ↗</a>`;
      const footer = `
        <p class="finance-meta">
          Source: <a href="https://peachfile.ethics.ga.gov/public/cf/publiccandidate" target="_blank" rel="noopener">Georgia Ethics Commission ↗</a>
          &nbsp;·&nbsp; Covers filings from Jan 1, 2026 onward; for earlier records use the
          <a href="https://ethics.ga.gov/records-search-all/" target="_blank" rel="noopener">legacy records search ↗</a>.
        </p>`;
      // Shown only alongside actual figures. The three totals are not expected to net,
      // and that is by statute rather than a data problem: O.C.G.A. 21-5-34(b)(1)(D)
      // totals contributions and expenditures per ELECTION CYCLE, while "net balance on
      // hand" is carried forward from the previous cycle. An election cycle runs from
      // the day after one election to the next election for that same office
      // (21-5-3(10)) — so this is permanent, not an artifact of the Jan 1 2026 PeachFile
      // migration, which is what an earlier version of this note incorrectly blamed.
      // Measured: only ~36% of filers have raised - spent == cash on hand.
      //
      // The staleness line matters too: 21-5-34(c) sets reports at Jan 31 / Apr 30 /
      // Jul 31 / Oct 20 with a five-day grace period, so figures can be ~3 months old.
      // Without saying so, a stale $0 next to a fundraising story reads as a site bug.
      const reconcileNote = `
        <p class="finance-meta" style="margin-top:0.35rem;">
          These are committee totals as reported to the Commission, current as of each
          committee's most recent required report — reports are due in January, April,
          July, and October, so figures may be several months old. Under state law
          contributions and expenditures are totaled for each election cycle while cash
          on hand carries forward from the previous cycle, so the three figures are not
          expected to net.
        </p>`;

      const data = await CampaignFinance.getGaFinanceData();
      if (!data) {
        container.innerHTML = `
          <h2>Campaign Finance</h2>
          <p class="finance-meta">Finance data unavailable. ${searchLink}</p>`;
        return;
      }

      // A reviewed decision always wins over the automatic match.
      const key = candidate.id || candidate.existingMemberId || '';
      const override = data.candidateOverrides?.[key];

      let filer = null, ambiguous = false;
      if (override?.noFiling) {
        filer = null;
      } else if (override?.filerEntityId) {
        filer = data.filers?.[override.filerEntityId] || null;
      } else {
        const hits = CampaignFinance.findGaFilers(candidate.name, race.chamber, race.district, data);
        if (hits.length === 1) filer = data.filers[hits[0]];
        else if (hits.length > 1) ambiguous = true;
      }

      if (ambiguous) {
        // Several filings match and no one has picked between them. Showing one would
        // risk understating a candidate whose money sits in another committee.
        container.innerHTML = `
          <h2>Campaign Finance</h2>
          <p class="finance-meta">
            More than one campaign filing matches this candidate, so no totals are shown
            here. ${searchLink} to view them.
          </p>${footer}`;
        return;
      }

      if (!filer) {
        container.innerHTML = `
          <h2>Campaign Finance</h2>
          <p class="finance-meta">
            No campaign finance filing found for this candidate in the
            ${escHtmlGa(String(data.metadata?.cycle ?? ''))} cycle — they may not have filed,
            or may be running for another office. ${searchLink}
          </p>${footer}`;
        return;
      }

      container.innerHTML = `
        <h2>Campaign Finance <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-muted);">Source: GA Ethics Commission</small></h2>
        <div class="finance-cards">
          <div class="finance-card raised">
            <div class="finance-card-label">Total Raised</div>
            <div class="finance-card-value">${fmtMoney(filer.totalRaised)}</div>
          </div>
          <div class="finance-card spent">
            <div class="finance-card-label">Total Spent</div>
            <div class="finance-card-value">${fmtMoney(filer.totalSpent)}</div>
          </div>
          <div class="finance-card cash">
            <div class="finance-card-label">Cash on Hand</div>
            <div class="finance-card-value">${fmtMoney(filer.cashOnHand)}</div>
          </div>
        </div>
        <p class="finance-meta">${escHtmlGa(filer.electionCycle || '')}${filer.office ? ' · ' + escHtmlGa(filer.office) : ''}</p>
        ${CampaignFinance.terminatedNote ? CampaignFinance.terminatedNote(filer) : ''}
        ${CampaignFinance.provenanceLine('the GA Ethics Commission (PeachFile)', data.metadata?.generatedAt, 'ga-campaign-finance')}
        <div class="ga-donors-slot"></div>
        ${footer}${reconcileNote}`;
      // Donor detail is a separate, optional file: the totals above must not wait on
      // it or fail with it.
      CampaignFinance.getGaDonors().then(d => {
        const slot = container.querySelector('.ga-donors-slot');
        if (slot) slot.innerHTML = CampaignFinance.gaDonorsHtml(filer.filerEntityId, d);
      });
      return;
    }

    // Federal: read from pre-fetched static file
    const fecData = await CampaignFinance.getFecData();
    if (!fecData) {
      container.innerHTML = `
        <h2>Campaign Finance</h2>
        <p style="font-size:0.875rem;color:var(--color-text-secondary);">
          Finance data unavailable.
          <a href="${CampaignFinance.fecSearchUrl()}" target="_blank" rel="noopener">Search FEC.gov ↗</a>
        </p>`;
      return;
    }

    const fecCycle = fecData.metadata?.cycle ?? null;
    const fecMatch = CampaignFinance.findFecMatch(fecData, candidate, race);

    const entry = fecMatch.id ? fecData.candidates?.[fecMatch.id] : null;
    if (!entry) {
      // Several filings share this candidate's surname and district and none could
      // be told apart — say so, rather than claiming no filing exists or, worse,
      // showing one of them. Matches how race.html words the same case.
      const msg = fecMatch.status === 'ambiguous'
        ? 'Multiple FEC filings match this name — we can’t tell which is this candidate.'
        : 'No FEC filing found for this candidate.';
      container.innerHTML = `
        <h2>Campaign Finance</h2>
        <p style="font-size:0.875rem;color:var(--color-text-secondary);">
          ${msg}
          <a href="${CampaignFinance.fecSearchUrl(fecCycle)}" target="_blank" rel="noopener">Search FEC.gov ↗</a>
        </p>`;
      return;
    }

    // An entry with no totals used to fall through and render cards of "—".
    // Same empty state as the legislator panel, and for the same reason.
    if (entry.totalRaised == null) {
      container.innerHTML = `
        <h2>Campaign Finance</h2>
        ${CampaignFinance.noFilingHtml(entry, fecCycle)}`;
      return;
    }

    const cycleLabel = CampaignFinance.cycleLabelFor(fecCycle) || 'election cycle';
    const coverageNote = entry.coverageEndDate
      ? `${cycleLabel} · Through ${VoteGA.formatDate(String(entry.coverageEndDate).slice(0, 10), { style: 'short' }) || '—'}`
      : cycleLabel;

    const employersHtml = (entry.topEmployers || []).length ? `
      <h3 style="font-size:0.88rem;margin:1.25rem 0 0.25rem 0;color:var(--color-text);">Top Donors by Employer</h3>
      <table class="employers-table">
        <thead><tr><th>Employer</th><th>Donors</th><th>Total</th></tr></thead>
        <tbody>
          ${entry.topEmployers.map(e => `
            <tr>
              <td>${escHtmlGa(e.employer)}</td>
              <td>${e.count}</td>
              <td>${fmtMoney(e.total)}</td>
            </tr>`).join('')}
        </tbody>
      </table>` : '';


    container.innerHTML = `
      <h2>Campaign Finance <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-muted);">Source: FEC</small></h2>
      <div class="finance-cards">
        <div class="finance-card raised">
          <div class="finance-card-label">Total Raised</div>
          <div class="finance-card-value">${fmtMoney(entry.totalRaised)}</div>
        </div>
        <div class="finance-card spent">
          <div class="finance-card-label">Total Spent</div>
          <div class="finance-card-value">${fmtMoney(entry.totalSpent)}</div>
        </div>
        <div class="finance-card cash">
          <div class="finance-card-label">Cash on Hand</div>
          <div class="finance-card-value">${fmtMoney(entry.cashOnHand)}</div>
        </div>
        ${entry.totalIndividual != null ? `
        <div class="finance-card" style="background:var(--color-surface-tint);border:1px solid var(--color-border);">
          <div class="finance-card-label" style="color:var(--color-link);">From Individuals</div>
          <div class="finance-card-value" style="color:var(--color-link);">${fmtMoney(entry.totalIndividual)}</div>
        </div>` : ''}
      </div>
      <p class="finance-meta">${coverageNote}</p>
      ${CampaignFinance.filingCommitteeNote(entry)}
      ${CampaignFinance.contributingCommitteesHtml(entry)}
      <p class="finance-meta"><a href="${entry.fecUrl}" target="_blank" rel="noopener">View full FEC filing ↗</a></p>
      ${CampaignFinance.provenanceLine('the FEC', fecData.metadata?.generatedAt, 'ga-fec-data')}
      ${CampaignFinance.fundingBreakdownHtml(entry)}
      ${employersHtml}`;
  }

  function buildServiceHistory(member, memberSource) {
    const currentYear = new Date().getFullYear();

    if (memberSource === 'congress') {
      const raw = member.terms?.item;
      const termsArr = Array.isArray(raw) ? raw : (raw ? [raw] : []);
      if (!termsArr.length) return null;

      const sorted = [...termsArr].sort((a, b) => (a.startYear || 0) - (b.startYear || 0));
      const currentTerm = sorted[sorted.length - 1];
      const currentChamber = currentTerm.chamber || '';
      const currentSince   = currentTerm.startYear;

      // Consolidate prior stints by chamber (terms predating current chamber entry)
      const priorMap = {};
      for (const t of sorted.slice(0, -1)) {
        if (!t.chamber || t.chamber === currentChamber) continue;
        const ch = t.chamber;
        if (!priorMap[ch]) {
          priorMap[ch] = { startYear: t.startYear, endYear: t.endYear || null };
        } else {
          if (t.startYear < priorMap[ch].startYear) priorMap[ch].startYear = t.startYear;
          if (t.endYear && (!priorMap[ch].endYear || t.endYear > priorMap[ch].endYear)) priorMap[ch].endYear = t.endYear;
        }
      }
      const priorStints = Object.entries(priorMap).map(([chamber, r]) => ({ chamber, ...r }));
      const leadership  = (member.leadership || []).map(l => l.title).filter(Boolean);

      return { source: 'congress', currentChamber, currentSince, priorStints, leadership };
    }

    if (memberSource === 'state') {
      if (!member.termStartYear) return null;
      return {
        source: 'state',
        currentChamber: member.chamber || '',
        currentSince: member.termStartYear,
        priorStints: [],
        leadership: [],
      };
    }

    return null;
  }

  function serviceHistoryHtml(sh) {
    if (!sh) return '';
    const currentYear = new Date().getFullYear();

    const chamberLabel = ch => {
      if (!ch) return ch;
      if (sh.source === 'congress') {
        if (ch.includes('Senate')) return 'U.S. Senate';
        if (ch.includes('House'))  return 'U.S. House of Representatives';
      }
      return ch;
    };

    const yearsIn = since => {
      const n = currentYear - since;
      return n === 1 ? '1 year' : `${n} years`;
    };

    const rows = [];
    rows.push([chamberLabel(sh.currentChamber) || 'Current office',
               `Since ${sh.currentSince} (${yearsIn(sh.currentSince)})`]);

    for (const p of sh.priorStints) {
      const range = p.endYear ? `${p.startYear}–${p.endYear}` : `since ${p.startYear}`;
      rows.push([chamberLabel(p.chamber), range]);
    }

    if (sh.leadership.length) {
      rows.push(['Leadership', sh.leadership.join(', ')]);
    }

    return `
      <div class="service-section">
        <h2>Service History</h2>
        <dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>
      </div>`;
  }

  async function initIncumbent(raceId, memberId, memberSource) {
    try {
      const membersUrl = memberSource === 'congress' ? CONGRESS_URL : GA_MEMBERS_URL;
      const [racesRes, membersRes] = await Promise.all([fetch(getBasePath() + RACES_URL), fetch(getBasePath() + membersUrl)]);
      if (!racesRes.ok) throw new Error(`HTTP ${racesRes.status}`);

      const racesData = await racesRes.json();
      const race = (racesData.races || []).find(r => r.id === raceId);
      if (!race) {
        document.getElementById('candidateContent').innerHTML =
          `<p>Race not found. <a href="${getBasePath()}elections/candidates/">View all races</a></p>`;
        return;
      }

      let member = null;
      if (membersRes.ok) {
        const membersData = await membersRes.json();
        const members = membersData.members || [];
        member = memberSource === 'congress'
          ? members.find(m => m.bioguideId === memberId)
          : members.find(m => m.id === memberId);
      }

      if (!member) {
        document.getElementById('candidateContent').innerHTML =
          `<p>Member not found. <a href="${getBasePath()}elections/candidates/">View all races</a></p>`;
        return;
      }

      // Find the incumbent's ballot entry in races.json for manually-curated fields (bio, website)
      let incumbentEntry = null;
      for (const phase of Object.values(race.phases || {})) {
        for (const candidates of Object.values(phase.ballots || {})) {
          const match = candidates.find(c => c.memberId === memberId || c.existingMemberId === memberId);
          if (match) { incumbentEntry = match; break; }
        }
        if (incumbentEntry) break;
      }

      // Build a candidate-like object from member data
      const name = memberSource === 'congress'
        ? [member.firstName, member.lastName].filter(Boolean).join(' ').trim() || member.name || ''
        : (member.name || '');
      const candidate = {
        name,
        party: member.partyName || member.party || '',
        imageUrl: member.depiction?.imageUrl || member.imageUrl || '',
        bio: incumbentEntry?.bio || '',
        website: incumbentEntry?.website || '',
        isIncumbent: true,
        existingMemberId: memberId,
        existingMemberSource: memberSource,
        serviceHistory: buildServiceHistory(member, memberSource),
      };

      // Merge campaign-submitted content (keyed by the incumbent's memberId).
      const claims = await CandidateClaims.fetchClaims(getBasePath());
      candidate._claim = CandidateClaims.getClaim(claims, memberId);
      candidate._claimKey = memberId;
      candidate._claimKeyType = 'memberId';
      candidate._claimMemberSource = memberSource;
      candidate._claimEmail = incumbentEntry?.email || '';

      if (window.VotegaPortraits) await VotegaPortraits.load(getBasePath());
      await hydrateRivalIncumbents(race.phases?.[race.activePhase], candidate);
      renderCandidate(candidate, race, race.activePhase);
      loadCampaignFinance(candidate, race);
      loadEntityNews(candidate);
    } catch (err) {
      console.error(err);
      document.getElementById('candidateContent').innerHTML =
        `<p>Error loading profile: ${err.message}. <a href="${getBasePath()}elections/candidates/">Go back</a></p>`;
    }
  }

  async function init() {
    // Incumbent route: ?raceId=...&memberId=...
    if (incumbentMemberId && incumbentRaceId) {
      initIncumbent(incumbentRaceId, incumbentMemberId, incumbentMemberSource);
      return;
    }

    // Challenger route: ?id=...
    if (!candidateId) {
      document.getElementById('candidateContent').innerHTML =
        `<p>No candidate specified. <a href="${getBasePath()}elections/candidates/">View all races</a></p>`;
      return;
    }

    try {
      const res = await fetch(getBasePath() + RACES_URL);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      // Provenance stamp. races.json keeps its timestamp at the top level as
      // `updatedAt`, not under `metadata`. See CODEBASE-REVIEW-2026-08-18.md 4.13.
      if (window.dataStamp) {
        window.dataStamp.render('dataStamp', {
          updated: data.updatedAt, source: 'VoteGA curated race data',
          repo: { url: 'https://github.com/Votega/ga-races-elections' },
        });
      }
      const races = data.races || [];

      let found = null, foundRace = null, foundPhase = null;

      // Search every phase the race actually declares, not a fixed list. A
      // hardcoded ['primary','general'] stranded anyone who appears only in a
      // `runoff` or `special` phase — e.g. the GA-13 special-election runoff
      // candidates, who are on no primary or general ballot. Phase names are
      // data, so enumerate them rather than predicting them; the race's own
      // activePhase is tried first so a candidate in several phases resolves
      // to the contest they are currently running in.
      outer: for (const race of races) {
        const phaseNames = Object.keys(race.phases || {})
          .sort((a, b) => (a === race.activePhase ? -1 : b === race.activePhase ? 1 : 0));
        for (const phaseName of phaseNames) {
          const phase = race.phases?.[phaseName];
          if (!phase) continue;

          // Match on id alone. Requiring type === 'challenger' made every incumbent
          // that carries an `id` instead of a `memberId` unreachable — 213 of them,
          // all state and state-executive seats. race.html links those through
          // renderChallengerCard() (it falls back whenever an incumbent has no
          // memberId), so the link existed and the profile always said "not found".
          // `id` is unique per candidate, so the type filter only ever excluded.
          let match = (phase.candidates || []).find(c => c.id === candidateId);

          if (!match && phase.ballots) {
            for (const ballotCandidates of Object.values(phase.ballots)) {
              match = ballotCandidates.find(c => c.id === candidateId);
              if (match) break;
            }
          }

          if (match) { found = match; foundRace = race; foundPhase = phaseName; break outer; }
        }
      }

      if (!found) {
        document.getElementById('candidateContent').innerHTML =
          `<p>Candidate not found. <a href="${getBasePath()}elections/candidates/">View all races</a></p>`;
        return;
      }

      // If challenger has prior congressional/state service, fetch member data for service history
      if (found.existingMemberId) {
        try {
          const membersUrl = found.existingMemberSource === 'state' ? GA_MEMBERS_URL : CONGRESS_URL;
          const membersRes = await fetch(getBasePath() + membersUrl);
          if (membersRes.ok) {
            const membersData = await membersRes.json();
            const members = membersData.members || [];
            const member = found.existingMemberSource === 'state'
              ? members.find(m => m.id === found.existingMemberId)
              : members.find(m => m.bioguideId === found.existingMemberId);
            if (member) found.serviceHistory = buildServiceHistory(member, found.existingMemberSource || 'congress');
          }
        } catch (e) { /* non-fatal — render without service history */ }
      }

      // Merge campaign-submitted content (keyed by the challenger's id).
      const claims = await CandidateClaims.fetchClaims(getBasePath());
      found._claim = CandidateClaims.getClaim(claims, found.id);
      found._claimKey = found.id;
      found._claimKeyType = 'id';
      found._claimEmail = found.email || '';

      if (window.VotegaPortraits) await VotegaPortraits.load(getBasePath());
      await hydrateRivalIncumbents(foundRace.phases?.[foundPhase], found);
      renderCandidate(found, foundRace, foundPhase);
      loadCampaignFinance(found, foundRace);
      loadEntityNews(found);
    } catch (err) {
      console.error(err);
      document.getElementById('candidateContent').innerHTML =
        `<p>Error loading candidate: ${err.message}. <a href="${getBasePath()}elections/candidates/">Go back</a></p>`;
    }
  }

  init();
