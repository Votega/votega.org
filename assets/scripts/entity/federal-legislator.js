/* Page code for the federal-legislator entity page, moved out of _includes/entity/federal-legislator.html (#619).
 * Loaded as a classic script at the same position the inline block had, so run order is unchanged.
 * The id -> clean-URL maps come from entity-url-maps.js (build output); when it is absent
 * they are empty and links fall back to the ?id= shell URLs. */
  const DEBUG = false;

  // Shared with the GA and candidate pages: assets/scripts/entity-legislator-common.js
  const ENTITY_COMMON = VoteGA.entityLegislator;
  const { escHtml, raceHref, candidateHref, pickLiveRace, getPartyIconHtml, buildTallyBar } = ENTITY_COMMON;

  // bioguideId -> clean "/us-congress/…" URL. Linking straight to these (below, in
  // the delegation sidebar) avoids the legacy member.html?bioguideId= shell, whose
  // location.replace() to the clean URL is a second navigation the user sees as a
  // blank flash before the next profile populates.
  // 'us-congress-former' holds the pages of members who have left office (D12); they are a
  // separate key so the race/candidate pages, which read 'us-congress' to find a SITTING
  // member, are unaffected. Object.assign skips a null source.
  const US_CONGRESS_URLS = Object.assign({}, (window.VotegaEntityUrls || {})['us-congress'] || {},
                                           (window.VotegaEntityUrls || {})['us-congress-former'] || {});
  // Same purpose for the "View race →" / "View candidate profile →" links below.
  const RACE_URLS        = (window.VotegaEntityUrls || {})['race'] || {};
  const CANDIDATE_URLS   = (window.VotegaEntityUrls || {})['candidate'] || {};

  const urlParams = new URLSearchParams(window.location.search);
  // Clean per-entity URLs set window.VOTEGA_ENTITY; the legacy ?bioguideId= URL still works.
  const bioguideId = urlParams.get('bioguideId') || (window.VOTEGA_ENTITY && window.VOTEGA_ENTITY.id);

  // A former member's page (D12) is built from the frozen copy of the delegation's record,
  // assets/data/federal-congresses/<congress>/, whose file names mirror the live ones:
  // the live files describe the CURRENT Congress and no longer carry the member. Every
  // data URL below goes through dataUrl(), never a literal 'assets/data/…' path, so a
  // frozen page cannot silently mix in the next Congress's data.
  // A member who left mid-term reads a snapshot of their own instead,
  // federal-congresses/<congress>/departed/<bioguideId>/ (`frozenRoot`); FROZEN_CONGRESS
  // still names the Congress in the page's labels.
  const FROZEN_CONGRESS = (window.VOTEGA_ENTITY && window.VOTEGA_ENTITY.frozen) || null;
  const FROZEN_ROOT = (FROZEN_CONGRESS && window.VOTEGA_ENTITY.frozenRoot) || FROZEN_CONGRESS;
  const FORMER = (FROZEN_CONGRESS && window.VOTEGA_ENTITY.former) || null;
  function dataUrl(name) {
    return getBasePath() + 'assets/data/' + (FROZEN_ROOT ? 'federal-congresses/' + FROZEN_ROOT + '/' : '') + name;
  }

  if (!bioguideId) {
    document.getElementById('memberDetails').innerHTML = `<p>No member selected. <a href="${getBasePath()}federal-reps">Go back</a></p>`;
  } else {
    loadMemberDetails(bioguideId);
  }

  async function loadMemberDetails(bioguideId) {
    const DATA_URL = dataUrl('current-members.json');
    const RACES_URL = dataUrl('races.json');  // never fetched on a frozen page (no live race data)
    const statusLine = document.getElementById('status');
    statusLine.textContent = 'Loading member details…';

    try {
      // A former member is not on any ballot this cycle: no race data, no election framing.
      const [membersRes, racesRes] = await Promise.all([
        fetch(DATA_URL),
        FROZEN_CONGRESS ? Promise.resolve({ ok: false }) : fetch(RACES_URL)
      ]);
      // Lame-duck label (D6/D12): only a sitting member's live page asks for it. Non-fatal.
      const labelsPromise = (!FROZEN_CONGRESS && !FORMER && window.VotegaDeparture)
        ? fetch(dataUrl('federal-departure-labels.json')).then(r => r.ok ? r.json() : null).catch(() => null)
        : Promise.resolve(null);
      if (!membersRes.ok) throw new Error(`HTTP ${membersRes.status}`);

      const data = await membersRes.json();
      // Provenance stamp — see CODEBASE-REVIEW-2026-08-18.md finding 4.13.
      if (window.dataStamp) {
        window.dataStamp.render('dataStamp', {
          updated: (data.metadata || {}).generatedAt,
          source:  (data.metadata || {}).source || 'Congress.gov API',
          // A frozen record is not stale by age, so it opts out of the "older than usual" rule.
          dataset: FROZEN_CONGRESS ? undefined : 'current-members',
          // A mid-term snapshot is on this site only until its Congress is frozen there.
          repo:    { url: 'https://github.com/Votega/ga-federal-legislators' +
                          (FROZEN_CONGRESS && FROZEN_ROOT === FROZEN_CONGRESS
                            ? '/tree/main/sessions/' + FROZEN_CONGRESS : '') },
        });
      }
      const allMembers = data.members || [];
      const member = allMembers.find(m => m.bioguideId === bioguideId);

      if (!member) {
        statusLine.textContent = '';
        document.getElementById('memberDetails').innerHTML =
          `<p>Member not found. <a href="${getBasePath()}federal-reps">Go back</a></p>`;
        return;
      }

      let electionInfo = null;
      let seatRace = null;
      if (racesRes.ok) {
        const racesData = await racesRes.json();
        electionInfo = findMemberInRaces(bioguideId, racesData.races || []);
        if (!electionInfo) seatRace = findSeatRace(member, racesData.races || []);
      }

      if (DEBUG) {
        console.log('Member data:', member);
        console.log('Election info:', electionInfo);
      }

      if (window.VotegaPortraits) await VotegaPortraits.load(getBasePath());
      const labelsDoc = await labelsPromise;
      const lameDuck = labelsDoc
        ? VotegaDeparture.lameDuckLabel(labelsDoc, member.bioguideId,
            { live: !FROZEN_CONGRESS, former: !!FORMER, session: null, now: new Date() })
        : null;
      displayMemberDetails(member, lameDuck ? null : electionInfo, lameDuck ? null : seatRace,
                           lameDuck, lameDuck ? labelsDoc.metadata.termEnds : null);
      displaySidebar(member, allMembers);
      // Neither Sponsored Legislation nor Voting History is loaded eagerly. The
      // sponsorship slice can run to six figures of bytes for a heavy cosponsor
      // list, and Voting History's shared index is 55 KB gzip for all ~1,591 roll
      // calls of the Congress; a visitor who never leaves Key Votes should pay for
      // neither. activateTab loads each on first open — which includes the call
      // initTabs() makes for a #votingHistory or #sponsoredLegislation deep link,
      // so currentMember has to be set BEFORE initTabs(): set after, the
      // deep-linked panel never loads at all.
      currentMember = member;
      initTabs();
      loadCampaignFinance(member);
      loadKeyVotes(member);
      ENTITY_COMMON.loadEntityNews({ bioguideId: member.bioguideId });
      const landed = await chooseInitialTab(settleKeyVotesTab());
      if (landed) {
        const target = document.getElementById(window.location.hash.slice(1));
        if (target) target.scrollIntoView({ behavior: 'smooth' });
      }
      statusLine.textContent = '';
    } catch (err) {
      console.error('loadMemberDetails()', err);
      // Voter-facing copy only: the file path and the raw exception go to the
      // console above, which is where a developer looks. Never surface either here.
      statusLine.textContent = 'Details for this member are temporarily unavailable. Please try again shortly.';
      document.getElementById('memberDetails').innerHTML = `<p>Error loading details. <a href="${getBasePath()}federal-reps">Go back</a></p>`;
    }
  }

  function findSeatRace(member, races) {
    if (member.state !== 'Georgia') return null;
    const currentTerm = member.terms?.item?.slice(-1)[0] || {};
    const chamber = currentTerm.chamber || '';
    const isHouse  = chamber.includes('House');
    const isSenate = chamber.includes('Senate');
    return pickLiveRace(races.filter(r => {
      if (r.level !== 'federal') return false;
      if (isHouse) return r.chamber === 'U.S. House' && r.district === member.district;
      if (isSenate) {
        if (r.chamber !== 'U.S. Senate') return false;
        // Georgia has two Senate seats in different cycles. Match if this member
        // is the listed incumbent in the race, OR is the seat holder (open seat case
        // where the senator isn't running but their seat is still on the ballot).
        if (r.incumbentBioguideId === member.bioguideId) return true;
        return ['primary', 'general'].some(phase => {
          const p = r.phases?.[phase];
          if (!p) return false;
          const candidates = p.ballots ? Object.values(p.ballots).flat() : (p.candidates || []);
          return candidates.some(c => c.type === 'incumbent' && c.memberId === member.bioguideId);
        });
      }
      return false;
    }));
  }

  function findMemberInRaces(bioguideId, races) {
    for (const race of races) {
      // A decided race (certified, or a winner recorded) is not one anyone is still
      // running in; the same test pickLiveRace() applies to the seat badge. Without
      // it every member stayed "Running for Re-election" after November 2026 was
      // certified.
      if (race.status === 'certified' || race.winner) continue;
      // Only the current ballot says who is still running: the race's active
      // phase, else the latest present, falling back to the previous phase while
      // that ballot is empty. Reading every phase kept "Running for ..." on the
      // page of anyone who lost the primary or withdrew.
      const order = ['primary', 'runoff', 'general'].filter(p => race.phases?.[p]);
      const flat = phase => phase.ballots ? Object.values(phase.ballots).flat() : (phase.candidates || []);
      let phaseName = null, allCandidates = [];
      for (let i = (race.activePhase && order.includes(race.activePhase) ? order.indexOf(race.activePhase) : order.length - 1); i >= 0; i--) {
        const cands = flat(race.phases[order[i]]);
        if (cands.length) { phaseName = order[i]; allCandidates = cands; break; }
      }
      if (!phaseName) continue;
      {
        // Reelection: member is listed as incumbent in this race
        const asIncumbent = allCandidates.find(
          c => c.type === 'incumbent' && c.memberId === bioguideId && c.memberSource === 'congress' && !c.withdrawn
        );
        if (asIncumbent) return { type: 'reelection', race, phase: phaseName };

        // Different office: member's bioguideId appears as existingMemberId on a challenger entry
        const asChallenger = allCandidates.find(
          c => c.type === 'challenger' && c.existingMemberId === bioguideId && c.existingMemberSource === 'congress' && !c.withdrawn
        );
        if (asChallenger) return { type: 'different-office', race, phase: phaseName, challenger: asChallenger };
      }
    }
    return null;
  }

  // The calendar date as written: slicing drops any time, so it cannot move the day.
  function fmtDate(iso) {
    return VoteGA.formatDate(String(iso || '').slice(0, 10), { style: 'short' }) || '—';
  }

  // Became-law connector: presidential-laws.json is the index of every law
  // enacted this term (keyed by bill type+number), already carrying GovInfo
  // (GPO) authenticated-text fields. Both the sponsored-legislation and
  // voting-history sections join their bills against it at runtime. Fetched
  // once and cached; a missing/failed file just yields no connectors.
  let _enactedLawsPromise = null;
  function getEnactedLaws() {
    if (!_enactedLawsPromise && FROZEN_CONGRESS) {
      // presidential-laws.json indexes the CURRENT Congress's laws by bill type+number, and
      // numbers restart each Congress, so joining a frozen Congress's bills to it would mark
      // the 119th's H.R. 1 as the 120th's law. No connector beats a wrong one.
      _enactedLawsPromise = Promise.resolve(new Map());
    }
    if (!_enactedLawsPromise) {
      _enactedLawsPromise = fetch(`${getBasePath()}assets/data/presidential-laws.json`)
        .then(r => (r.ok ? r.json() : null))
        .then(data => {
          const idx = new Map();
          for (const law of (data && data.laws) || []) {
            const key = lawKey(law.type, law.number);
            if (key) idx.set(key, law);
          }
          return idx;
        })
        .catch(() => new Map());
    }
    return _enactedLawsPromise;
  }

  // Canonical join key from a bill's type+number ("HR","8322" -> "hr8322") or
  // from a combined label ("S. 2" -> "s2"), so both sides normalize alike.
  function lawKey(type, number) {
    return String((type || '') + (number || '')).replace(/[.\s]/g, '').toLowerCase();
  }

  // Provenance a matched law contributes to a member's bill row.
  function lawConnector(law) {
    if (!law) return null;
    let pl = null, isPrivate = false;
    const pkg = (law.govinfoPackageId || '').match(/^PLAW-(\d+)(publ|pvtl)(\d+)$/);
    if (pkg) { pl = `${pkg[1]}-${pkg[3]}`; isPrivate = pkg[2] === 'pvtl'; }
    if (!pl) {
      const m = (law.actionText || '').match(/Became (Public|Private) Law No[:.]?\s*(\d+-\d+)/i);
      if (m) { pl = m[2]; isPrivate = /private/i.test(m[1]); }
    }
    return {
      plNumber: pl,
      isPrivate,
      overVeto: law.enactedOverVeto === true,
      signedDate: law.signingDate || law.lawDateIssued || null,
      officialPdfUrl: (law.gpoAuthenticated && law.officialPdfUrl) ? law.officialPdfUrl : null,
    };
  }

  // Stock-trade disclosures: ga-congress-trades.json lists only the GA members
  // who have actually filed any, each tagged with a bioguideId. Cached; used to
  // show the "View stock trades" link only for members who appear there.
  let _tradeMemberIdsPromise = null;
  function getTradeMemberIds() {
    if (!_tradeMemberIdsPromise) {
      _tradeMemberIdsPromise = fetch(`${getBasePath()}assets/data/ga-congress-trades.json`)
        .then(r => (r.ok ? r.json() : null))
        .then(data => {
          const ids = new Set();
          for (const entry of Object.values((data && data.byMember) || {})) {
            if (entry && entry.bioguideId) ids.add(entry.bioguideId);
          }
          return ids;
        })
        .catch(() => new Set());
    }
    return _tradeMemberIdsPromise;
  }

  async function gateStockTradesLink(member) {
    const el = document.getElementById('stockTradesLink');
    if (!el || !member || !member.bioguideId) return;
    const ids = await getTradeMemberIds();
    if (ids.has(member.bioguideId)) el.hidden = false;
  }

  function getMemberName(m) {
    const honorific = m.honorificName || '';
    const first = m.firstName || '';
    const last = m.lastName || '';
    const fallback = m.name || 'Unknown';
    return (first && last) ? `${honorific} ${first} ${last}`.trim() : (honorific ? `${honorific} ${fallback}` : fallback);
  }

  function displaySidebar(currentMember, allMembers) {
    const state = currentMember.state || currentMember.stateName;
    if (!state) return;

    const statemates = allMembers.filter(m =>
      (m.state === state || m.stateName === state) && m.currentMember !== false
    );

    if (statemates.length <= 1) return;

    // Only the most recent term counts — a member who switched chambers
    // (e.g. House then Senate) should only appear under their current chamber.
    function latestChamber(m) {
      const terms = m.terms?.item || m.terms || [];
      const arr = Array.isArray(terms) ? terms : [terms];
      return arr[arr.length - 1]?.chamber;
    }

    const senators = statemates
      .filter(m => latestChamber(m) === 'Senate')
      .sort((a, b) => getMemberName(a).localeCompare(getMemberName(b)));

    const reps = statemates
      .filter(m => latestChamber(m) === 'House of Representatives')
      .sort((a, b) => (a.district ?? 999) - (b.district ?? 999));

    const basePath = getBasePath();

    const describe = m => {
      const clean = US_CONGRESS_URLS[m.bioguideId];
      return {
        current: m.bioguideId === currentMember.bioguideId,
        name: getMemberName(m),
        sub: m.district != null ? `District ${m.district} · ${m.partyName || ''}` : (m.partyName || ''),
        href: clean
          ? basePath + clean.replace(/^\//, '')
          : `${basePath}member.html?bioguideId=${encodeURIComponent(m.bioguideId)}`,
      };
    };

    document.getElementById('sidebarTitle').textContent =
      FROZEN_CONGRESS ? `${state} Delegation, ${FROZEN_CONGRESS} Congress` : `${state} Delegation`;
    document.getElementById('sidebarContent').innerHTML =
      ENTITY_COMMON.renderGroup(senators, 'Senate', describe) +
      ENTITY_COMMON.renderGroup(reps, 'House', describe);
    document.getElementById('stateSidebar').style.display = 'block';
  }


  // Set once the roster resolves, so the lazy tab loaders below have the member
  // without re-reading current-members.json.
  let currentMember = null;

  // Syncs the active tab to location.hash (pushHistory on a real user click,
  // not on hash-driven restores) so browser Back steps through tab switches
  // instead of always landing back on the default tab.
  function activateTab(tabId, pushHistory) {
    const btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
    const panel = document.getElementById(tabId);
    if (!btn || !panel) return false;
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    panel.classList.add('active');
    // Lazy panels. Each loader is idempotent and no-ops once it has run.
    if (tabId === 'sponsoredLegislation') loadSponsoredLegislation(currentMember);
    if (tabId === 'votingHistory') loadVotingHistory(currentMember);
    if (pushHistory && window.location.hash.slice(1) !== tabId) {
      history.pushState(null, '', '#' + tabId);
    }
    return true;
  }

  function initTabs() {
    document.querySelectorAll('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => activateTab(btn.dataset.tab, true));
    });
    window.addEventListener('popstate', () => {
      const wanted = window.location.hash.slice(1);
      if (!(wanted && activateTab(wanted, false))) activateTab(ENTITY_COMMON.defaultTab('keyVotes'), false);
    });
  }

  // Chooses the first tab. No tab is active in the markup: whether Key Votes exists
  // is only known once the small curated file has been read, so deciding earlier
  // would flash the wrong tab either way. Waits on that file alone, not on the
  // vote index/slice (loadKeyVotes owns those), so it costs one tiny fetch.
  // currentMember must already be set: a #votingHistory deep link loads here.
  async function chooseInitialTab(curatedReady) {
    await curatedReady.catch(e => console.warn('Key Votes failed to render:', e));
    const wanted = window.location.hash.slice(1);
    const landed = wanted ? activateTab(wanted, false) : false;  // false for a removed Key Votes
    if (!landed) activateTab(ENTITY_COMMON.defaultTab('keyVotes'), false);
    return landed;
  }

  // One shared formatter (assets/scripts/campaign-finance.js) so the finance panels agree.
  const fmtMoney = CampaignFinance.fmtMoney;

  function memberLastName(member) {
    const raw = member.lastName || (member.name || '').split(',')[0] || '';
    return raw.toLowerCase().replace(/[^a-z]/g, '');
  }

  function findFecEntry(fecData, member) {
    // Same three-tier ladder as findFecId() in candidate.html.
    // 1. Bioguide ID — most reliable, but only present on enriched incumbents.
    const byBio = fecData.byBioguideId?.[member.bioguideId];
    if (byBio) return fecData.candidates?.[byBio] || null;

    // 2. District + last name — handles formal vs. nickname mismatches ("Michael" vs "Mike").
    const terms = Array.isArray(member.terms?.item) ? member.terms.item : [];
    const chamber = (terms.length ? terms[terms.length - 1].chamber : '') || '';
    let distKey = null;
    if (/senate/i.test(chamber))        distKey = 'S';
    else if (member.district != null)   distKey = `H${member.district}`;
    if (distKey && fecData.byDistrict?.[distKey]) {
      const last = memberLastName(member);
      const hits = fecData.byDistrict[distKey].filter(
        cid => fecData.candidates?.[cid]?.lastName === last
      );
      // Collect every hit and let the shared rule pick — .find() took the first,
      // resolving a same-surname collision by array order. Currently unreachable
      // (all 15 GA members resolve at step 1), but it is the same defect that put
      // another man's money on a candidate page.
      // See CODEBASE-REVIEW-2026-08-18.md finding 1.2.
      const narrowed = window.CampaignFinance?.narrowFecMatches
        ? window.CampaignFinance.narrowFecMatches(fecData, hits, member.name || '')
        : { id: hits.length === 1 ? hits[0] : null };
      if (narrowed.id) return fecData.candidates[narrowed.id];
    }
    return null;
  }

  async function loadCampaignFinance(member) {
    const container = document.getElementById('campaignFinance');
    if (!container || !member.bioguideId) return;

    // ga-fec-data.json only covers the Georgia delegation. For members of other
    // states there is nothing to show, so leave the section out entirely rather
    // than rendering a misleading "no filing found" message.
    if (member.state !== 'Georgia' && member.state !== 'GA') return;

    const FEC_DATA_URL = getBasePath() + 'assets/data/ga-fec-data.json';
    let fecData;
    try {
      const res = await fetch(FEC_DATA_URL);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      fecData = await res.json();
    } catch (err) {
      console.error('loadCampaignFinance()', err);
      return;
    }

    const fecCycle = fecData.metadata?.cycle ?? null;
    const entry = findFecEntry(fecData, member);
    if (!entry || entry.totalRaised == null) {
      // Not a dead end: noFilingHtml() links the member's own FEC candidate page,
      // and the committee FEC does link them to when that committee is not a
      // campaign committee (a re-designated one, a leadership PAC).
      container.innerHTML = `
        <h2>Campaign Finance</h2>
        ${CampaignFinance.noFilingHtml(entry, fecCycle)}`;
      return;
    }

    const cycleLabel = CampaignFinance.cycleLabelFor(fecCycle) || 'election cycle';
    const coverageNote = entry.coverageEndDate
      ? `${cycleLabel} · Through ${fmtDate(entry.coverageEndDate)}`
      : cycleLabel;
    // Per-block provenance: these figures come from ga-fec-data.json, not the roster
    // file the page-level stamp describes, so give the panel its own dated line from
    // the finance data's own metadata.generatedAt. Omit it when the timestamp is absent.
    const finGenIso  = fecData.metadata?.generatedAt || null;
    const finGenDate = VoteGA.formatDate(finGenIso) || null;

    const employersHtml = (entry.topEmployers || []).length ? `
      <h3 style="font-size:0.88rem;margin:1.25rem 0 0.25rem 0;color:var(--color-text);">Top Donors by Employer</h3>
      <table class="employers-table">
        <thead><tr><th>Employer</th><th>Donors</th><th>Total</th></tr></thead>
        <tbody>
          ${entry.topEmployers.map(e => `
            <tr>
              <td>${escHtml(e.employer)}</td>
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
      ${finGenDate ? `<p class="finance-meta">Finance data from the FEC, updated ${finGenDate}${window.VotegaFreshness ? window.VotegaFreshness.suffix('ga-fec-data', finGenIso) : ''}.</p>` : ''}
      ${CampaignFinance.fundingBreakdownHtml(entry)}
      ${employersHtml}`;
  }

  // -- Roll-call votes: one shared index + this member's slice ----------------
  // generate_federal_votes_data.py no longer drives off enacted public laws, so
  // the file now holds EVERY roll call of the Congress (~1,591, against the 216
  // the enacted-law frame could see) and the monolith is ~1.2 MB — far too much
  // to put on the wire for one member's panel, and it was being fetched twice.
  // build_federal_votes_slices.py derives three artifacts instead: a shared index
  // of every vote, a small sidecar holding only the curated key votes, and each
  // member's own compact {index: code} map. Each is fetched once and cached here.
  //
  // Key Votes is the DEFAULT tab, so what it fetches is what every page load costs.
  // It needs metadata for the ~15 roll calls curated-federal-bills.json names, and
  // reading those out of the full index meant 55 KB gzip on every page load for a
  // visitor who never opened Voting History. The sidecar is 1.4 KB gzip in the same
  // row format, and carries each included vote's position in the FULL voteIds list
  // (`indices`) so a member's slice — which is keyed on that position — can still be
  // decoded without it. The full index is now paid for only by a reader who opens
  // Voting History, which activateTab() loads lazily.
  const FED_VOTES_INDEX_URL    = dataUrl('federal-votes-index.json');
  const FED_KEYVOTES_INDEX_URL = dataUrl('federal-votes-keyvotes.json');
  const fedVoteSliceUrl = bioguide =>
    dataUrl(`federal-votes/${encodeURIComponent(bioguide)}.json`);

  // Positions in an index row. Rows are positional arrays because the field names
  // would otherwise repeat on all ~1,591 records (~140 KB of key names alone).
  // Mirrors ROW_FIELDS in scripts/build_federal_votes_slices.py;
  // scripts/test_federal_votes_slices.py fails if the two drift. The FV_ prefix
  // keeps them clear of the sponsorship panel's own R_* row positions above.
  const FV_CHAMBER = 0, FV_DATE = 1, FV_BILLTYPE = 2, FV_BILLNUM = 3, FV_TITLE = 4,
        FV_MOTION = 5, FV_RESULT = 6, FV_YEA = 7, FV_NAY = 8, FV_TALLY = 9,
        FV_CATEGORY = 10, FV_NOMINEES = 11;

  // Bill type -> display prefix. Mirrors TYPE_LABEL in
  // scripts/generate_federal_votes_data.py. Both the label and the congress.gov
  // permalink are rebuilt from billType + billNumber (the slug via BILL_TYPE_SLUG
  // above) rather than stored on every row.
  const FED_BILL_LABEL = {
    hr: 'H.R.', s: 'S.',
    hjres: 'H.J.Res.', sjres: 'S.J.Res.',
    hconres: 'H.Con.Res.', sconres: 'S.Con.Res.',
    hres: 'H.Res.', sres: 'S.Res.',
  };

  // Compact vote codes -> labels, matching VOTE_CODES in scripts/lib/votes_schema.py.
  const FED_VOTE_CODE = {
    Y: 'Yea', N: 'Nay', NV: 'Not Voting',
    P: 'Present', A: 'Absent', E: 'Excused', O: 'Other',
  };

  // Positional rows -> the { voteId: meta } shape VotegaVotesTable and the Key
  // Votes cards already expect, so neither had to learn the compact format.
  function hydrateVoteIndex(idx) {
    const congress = (idx && idx.metadata && idx.metadata.congress) || '';
    const motions  = (idx && idx.motions) || [];
    const ids      = (idx && idx.voteIds) || [];
    const rows     = (idx && idx.rows) || [];
    const out = {};
    ids.forEach((voteId, i) => {
      const row = rows[i];
      if (!row) return;
      const type = row[FV_BILLTYPE], num = row[FV_BILLNUM];
      // A motion to adjourn, a quorum call and a Senate nomination are associated
      // with no measure at all — now that the frame is every roll call rather than
      // only enacted bills, that is a large and normal share of the record. Both
      // bill and billUrl stay null, and the table renders its em dash rather than
      // an empty link.
      const slug = type ? (BILL_TYPE_SLUG[String(type).toUpperCase()] || String(type)) : '';
      const t = row[FV_TALLY];
      out[voteId] = {
        chamber:    row[FV_CHAMBER] === 'H' ? 'House' : 'Senate',
        date:       row[FV_DATE] || '',
        bill:       (type && num) ? `${FED_BILL_LABEL[type] || String(type).toUpperCase()} ${num}` : null,
        billUrl:    (type && num)
          ? `https://www.congress.gov/bill/${encodeURIComponent(ordinal(congress))}-congress/${encodeURIComponent(slug)}/${encodeURIComponent(num)}`
          : null,
        title:      row[FV_TITLE] || null,
        motionText: motions[row[FV_MOTION]] || '',
        // Three-way, not two: a roll call that answers no pass/fail question — the
        // election of a Speaker records the winner's NAME — carries its own wording
        // through, which is what the callers already fall back to printing.
        result:     row[FV_RESULT] === 'P' ? 'Pass' : row[FV_RESULT] === 'F' ? 'Fail' : row[FV_RESULT],
        yea:        row[FV_YEA],
        nay:        row[FV_NAY],
        // Senate only. "C" confirmation vote, "N" any other vote about nominations.
        // Both are absent from a frozen index written before the fields existed.
        category:     row[FV_CATEGORY] || null,
        nomineeCount: row[FV_NOMINEES] || null,
        // Six flat ints in the index (Dem then Rep), expanded to the shape
        // buildTallyBar() reads. Independents are deliberately not carried here —
        // the panel draws Dem and Rep bars only, and the full per-party tally
        // stays in the monolith for the server-side consumers.
        partyTally: t ? {
          Democratic: { yea: t[0], nay: t[1], other: t[2] },
          Republican: { yea: t[3], nay: t[4], other: t[5] },
        } : null,
      };
    });
    return out;
  }

  // { metadata, voteIds, indices, votes } or null. Each URL is fetched once per page.
  function fetchVoteIndex(url, label) {
    return fetch(url)
      .then(r => (r.ok ? r.json() : null))
      .then(idx => (idx ? {
        metadata: idx.metadata || {},
        voteIds:  idx.voteIds || [],
        // Only the sidecar carries this: voteIds[i]'s position in the full index,
        // which is the key a member's slice uses.
        indices:  idx.indices || null,
        votes:    hydrateVoteIndex(idx),
      } : null))
      .catch(err => { console.warn('Could not load the ' + label + ':', err); return null; });
  }

  // -- Party-unity scorecard --------------------------------------------------
  // Computed at build time by scripts/generate_federal_party_unity.py, never here.
  // The delegation ranks need all 16 members' votes, and this page deliberately
  // fetches only this member's slice — recomputing client-side would mean 16 slice
  // fetches or re-shipping the 1.2 MB monolith. The file is ~8 KB.
  const FED_SCORECARD_URL = dataUrl('federal-party-unity.json');

  // Mirrors RANK_MIN_COHORT in scripts/generate_federal_party_unity.py. Georgia
  // has two senators, and "2nd of 2" is noise where naming the other senator's
  // figure is informative, so below this the panel shows a peer comparison.
  const RANK_MIN_COHORT = 5;

  let _fedScorecardPromise = null;
  function getFederalScorecard() {
    if (!_fedScorecardPromise) {
      _fedScorecardPromise = fetch(FED_SCORECARD_URL)
        .then(r => (r.ok ? r.json() : null))
        .catch(err => { console.warn('Could not load the party-unity scorecard:', err); return null; });
    }
    return _fedScorecardPromise;
  }

  const pct = rate => `${(rate * 100).toFixed(1)}%`;

  // One figure as a card: the number, what it means, and the comparison — a rank
  // where the cohort is big enough for one, a named peer where it is not.
  function scoreCardHtml(label, value, detail, context) {
    return `<div class="finance-card" style="background:var(--color-surface-sunken);border:1px solid var(--color-border);">
          <div class="finance-card-label">${escHtml(label)}</div>
          <div class="finance-card-value">${escHtml(value)}</div>
          <div style="font-size:0.7rem;color:var(--color-text-muted);margin-top:0.15rem;">${escHtml(detail)}</div>
          ${context ? `<div style="font-size:0.7rem;color:var(--color-text-secondary);margin-top:0.2rem;">${escHtml(context)}</div>` : ''}
        </div>`;
  }

  function scorecardHtml(doc, bioguideId) {
    const entry = doc && doc.members && doc.members[bioguideId];
    if (!entry) return '';   // no entry is "we can't say", not a zero
    const cohort = entry.cohortSize || 0;
    const ranked = cohort >= RANK_MIN_COHORT;
    const chamberLabel = entry.chamber === 'Senate' ? 'senators' : 'representatives';

    // Below the rank threshold the comparison is the other member of the cohort,
    // named. With two senators that is the whole delegation.
    const peers = Object.values((doc && doc.members) || {})
      .filter(m => m.chamber === entry.chamber && m !== entry);
    const peerFor = key => {
      const peer = peers.find(m => m[key] != null);
      return peer ? `${peer.name ? peer.name.split(',')[0] : 'the other member'}: ${pct(peer[key])}` : '';
    };

    // A member sworn in since their chamber last voted has an empty record. Null
    // here must never reach pct(): `null * 100` is 0, so the panel would print a
    // confident "0.0%" participation for someone who has had nothing to attend.
    // Loose `== null` on purpose — an absent field has to take this branch too.
    if (entry.participationRate == null || !entry.totalRollCalls) {
      return `
        <div class="finance-cards" style="margin-bottom:0.5rem;">
          <div class="finance-card" style="background:var(--color-surface-sunken);border:1px solid var(--color-border);">
            <div class="finance-card-label">Voting Record</div>
            <div style="font-size:0.78rem;color:var(--color-text-muted);margin-top:0.25rem;">No roll calls have been held in this chamber since this member was sworn in, so there is nothing to score yet.</div>
          </div>
        </div>`;
    }

    const unityCard = entry.partyUnity == null
      // A member with no party-line votes has no unity score. Printing 0% here
      // would read as total disloyalty, which is the opposite of what we know.
      ? `<div class="finance-card" style="background:var(--color-surface-sunken);border:1px solid var(--color-border);">
          <div class="finance-card-label">Party Unity</div>
          <div style="font-size:0.78rem;color:var(--color-text-muted);margin-top:0.25rem;">No party-line votes yet, so there is nothing to measure.</div>
        </div>`
      : scoreCardHtml('Party Unity', pct(entry.partyUnity),
          `on ${entry.partyLineVotes} party-line vote${entry.partyLineVotes === 1 ? '' : 's'}`,
          ranked ? `${ordinal(entry.unityRank)} of ${cohort} Georgia ${chamberLabel}`
                 : peerFor('partyUnity'));

    const participationCard = scoreCardHtml('Participation', pct(entry.participationRate),
      `voted on ${entry.cast} of ${entry.totalRollCalls} roll calls`,
      ranked ? `${ordinal(entry.participationRank)} of ${cohort} Georgia ${chamberLabel}`
             : peerFor('participationRate'));

    const stamp = doc.metadata && doc.metadata.generatedAt;
    return `
        <div class="finance-cards" style="margin-bottom:0.5rem;">
          ${unityCard}
          ${participationCard}
        </div>
        <p style="font-size:0.72rem;color:var(--color-text-muted);margin:0 0 1rem 0;max-width:36rem;">
          Party unity counts only the roll calls where most of one party voted against most of the other, so lopsided and bipartisan votes are left out. Participation counts the roll calls held while this member was seated${stamp ? `. Calculated ${escHtml(fmtDate(stamp))}` : ''}.
        </p>`;
  }

  // 1 -> "1st". Used for ranks and Congress numbers (the 121st, 122nd and 123rd are not "th").
  function ordinal(n) {
    if (n === null || n === undefined) return '';
    const mod100 = n % 100;
    if (mod100 >= 11 && mod100 <= 13) return `${n}th`;
    return `${n}${({ 1: 'st', 2: 'nd', 3: 'rd' })[n % 10] || 'th'}`;
  }

  let _fedVoteIndexPromise = null;
  function getFederalVoteIndex() {
    if (!_fedVoteIndexPromise) {
      _fedVoteIndexPromise = fetchVoteIndex(FED_VOTES_INDEX_URL, 'federal vote index');
    }
    return _fedVoteIndexPromise;
  }

  let _fedKeyVotesPromise = null;
  function getFederalKeyVoteIndex() {
    if (!_fedKeyVotesPromise) {
      _fedKeyVotesPromise = fetchVoteIndex(FED_KEYVOTES_INDEX_URL, 'federal key-vote index');
    }
    return _fedKeyVotesPromise;
  }

  // This member's compact {index: code} map, as written by the builder. An ABSENT
  // slice and a FAILED slice fetch are different claims and only one of them
  // licenses a "no voting record" message: the builder writes a file for every
  // member who appears in memberVotes, so a 404/410 really does mean "no roll calls
  // in our data", while a 5xx or an unparseable body tells us nothing about the
  // member — reporting that as "no record" would assert as fact something we do not
  // know. Returns { compact, failed }.
  //
  // The index is deliberately NOT awaited here: Key Votes decodes this map against
  // the sidecar's `indices` and Voting History against the full index's voteIds, so
  // tying the fetch to either would put the other panel's artifact on the wire.
  // Keyed by bioguide, not a bare singleton: both panels on a page ask for the
  // same member, but a cache that ignored the argument would hand a second
  // member's panel the first member's record rather than fetching theirs.
  const _fedVoteSlicePromises = new Map();
  function getFederalVoteSlice(bioguide) {
    if (!_fedVoteSlicePromises.has(bioguide)) {
      _fedVoteSlicePromises.set(bioguide, fetch(fedVoteSliceUrl(bioguide))
        .catch(() => null)
        .then(async res => {
          if (!res || !res.ok) {
            const absent = !!res && (res.status === 404 || res.status === 410);
            if (!absent) console.warn('Vote slice fetch failed:', res && res.status);
            return { compact: {}, failed: !absent };
          }
          try {
            return { compact: (await res.json()).compact || {}, failed: false };
          } catch (err) {
            console.warn('Could not parse the vote slice:', err);
            return { compact: {}, failed: true };
          }
        }));
    }
    return _fedVoteSlicePromises.get(bioguide);
  }

  // A compact map -> the legacy [{ voteId, vote }] list both panels read, resolving
  // each key through `ids` (the full index's voteIds, or the sidecar's `indices`
  // mapped back to them). A map with entries that resolve to nothing means the
  // slice and the index are out of step — a build fault, not a member who cast no
  // votes; reporting it as the latter would render a full record as an empty one.
  // Returns { votes, misaligned }.
  function decodeVoteSlice(compact, idForIndex) {
    const votes = [];
    let seen = 0;
    for (const i in compact) {
      seen++;
      const voteId = idForIndex(+i);
      if (voteId) votes.push({ voteId, vote: FED_VOTE_CODE[compact[i]] || compact[i] });
    }
    return { votes, misaligned: seen > 0 && votes.length === 0 };
  }

  // The curated list's bills, read once and shared by the tab chooser and the panel.
  // [] when the file is empty, missing or unreadable - all three mean "no Key Votes".
  let curatedFederalPromise = null;
  function getCuratedFederal() {
    if (!curatedFederalPromise) {
      curatedFederalPromise = fetch(dataUrl('curated-federal-bills.json'))
        .then(r => r.ok ? r.json() : null)
        .then(d => (d && Array.isArray(d.bills)) ? d.bills : [])
        .catch(err => { console.warn('Could not load curated federal bills:', err); return []; });
    }
    return curatedFederalPromise;
  }

  // Same pattern as In the News: the Key Votes tab stays hidden until there is
  // something to show, and is removed when there is not, so a #keyVotes deep link
  // finds no tab and falls through to the default (see activateTab).
  async function settleKeyVotesTab() {
    const bills = await getCuratedFederal();
    const btn = document.querySelector('.tab-btn[data-tab="keyVotes"]');
    const panel = document.getElementById('keyVotes');
    if (!bills.length) {
      if (btn) btn.remove();
      if (panel) panel.remove();
      return;
    }
    if (btn) btn.hidden = false;
  }

  async function loadKeyVotes(member) {
    const container = document.getElementById('keyVotes');
    if (!container || !member.bioguideId) return;

    // Empty list: nothing to fetch or render (the tab is removed by settleKeyVotesTab).
    const bills = await getCuratedFederal();
    if (!bills.length) return;

    let voteIdx, slice;
    try {
      // The sidecar, not the full index: this panel needs ~15 roll calls and runs
      // on every page load. See FED_KEYVOTES_INDEX_URL above.
      const [idx, sl] = await Promise.all([
        getFederalKeyVoteIndex(), getFederalVoteSlice(member.bioguideId),
      ]);
      if (!idx) return;
      voteIdx = idx;
      slice = sl;
    } catch (err) {
      console.warn('Could not load key votes:', err);
      return;
    }

    const votesIndex   = voteIdx.votes || {};
    // The member's slice is keyed on each vote's position in the FULL index, so the
    // sidecar's `indices` is what maps those keys onto the votes it carries. Any
    // key outside that set belongs to a roll call this panel does not show.
    const sideIds = voteIdx.voteIds || [];
    const sidePos = new Map((voteIdx.indices || []).map((full, i) => [full, sideIds[i]]));
    const decoded = decodeVoteSlice(slice.compact || {}, i => sidePos.get(i));
    const lawIdx  = await getEnactedLaws();  // enacted key votes -> GPO law PDF
    // Build quick lookup: voteId -> member's vote string
    const myVoteMap = {};
    for (const { voteId, vote } of decoded.votes) myVoteMap[voteId] = vote;

    // Determine member chamber key
    const termsArr   = member.terms?.item || [];
    const latestTerm = (Array.isArray(termsArr) ? termsArr : [termsArr]).slice(-1)[0] || {};
    const chamberKey = (latestTerm.chamber || '').includes('House') ? 'House' : 'Senate';

    const VOTE_DISPLAY = {
      'Yea':        { label: 'Voted Yea',      cls: 'kv-badge-yea'   },
      'Aye':        { label: 'Voted Yea',      cls: 'kv-badge-yea'   },
      'Nay':        { label: 'Voted Nay',      cls: 'kv-badge-nay'   },
      'No':         { label: 'Voted Nay',      cls: 'kv-badge-nay'   },
      'Not Voting': { label: 'Not Voting',     cls: 'kv-badge-other' },
      'Present':    { label: 'Voted Present',  cls: 'kv-badge-other' },
    };

    const cards = bills.map(bill => {
      const voteId   = (bill.voteIds || {})[chamberKey];
      const myVote   = voteId ? myVoteMap[voteId] : undefined;
      const voteInfo = myVote ? (VOTE_DISPLAY[myVote] || { label: myVote, cls: 'kv-badge-other' }) : null;
      const voteMeta = voteId ? votesIndex[voteId] : null;

      const voteBadge = voteInfo
        ? `<span class="kv-badge ${voteInfo.cls}">${voteInfo.label}</span>`
        : `<span class="kv-badge kv-badge-other">${voteId ? 'No record' : `${chamberKey === 'House' ? 'Senate' : 'House'} vote only`}</span>`;

      // Party breakdown: prefer the roll call's partyTally; fall back to the
      // overall Yea/Nay line when a tally isn't present yet (pre-regeneration).
      // "Passed" would not say that this was the vote on a veto.
      const veto   = voteMeta && window.VotegaVotesTable.vetoOutcome(voteMeta);
      const result = voteMeta && (veto || voteMeta.result);
      let tallyHtml = buildTallyBar(voteMeta && voteMeta.partyTally, { result });
      if (!tallyHtml && voteMeta && (voteMeta.yea || voteMeta.nay)) {
        tallyHtml = `<span class="kv-tally"><strong>${voteMeta.yea}</strong> Yea · <strong>${voteMeta.nay}</strong> Nay · ${escHtml(result || '')}</span>`;
      }

      // Full text: enacted key votes -> the GPO-authenticated law PDF (via the
      // enacted-law index); otherwise the curated bill PDF (GovInfo), when set.
      const conn   = lawConnector(lawIdx.get(lawKey(bill.bill, '')));
      const pdfUrl = (conn && conn.officialPdfUrl) || bill.fullTextUrl || '';
      const textLink = pdfUrl
        ? `<a class="kv-text-link" href="${escHtml(pdfUrl)}" target="_blank" rel="noopener">Full text (PDF) →</a>`
        : '';

      return `<div class="kv-card">
        <div class="kv-card-header">
          <a class="kv-bill-id" href="${escHtml(bill.billUrl)}" target="_blank" rel="noopener">${escHtml(bill.bill)}</a>
          <span class="kv-bill-title">${escHtml(bill.title)}</span>
        </div>
        <div class="kv-summary">${escHtml(bill.summary)}</div>
        <div class="kv-footer">
          ${voteBadge}
          ${tallyHtml}
          ${textLink}
        </div>
      </div>`;
    }).join('');

    container.innerHTML = `
      <h2>Key Votes <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-secondary);">curated${voteIdx.metadata?.sessionName ? ` · ${escHtml(voteIdx.metadata.sessionName)}` : ''}</small></h2>
      <p style="font-size:0.8rem;color:var(--color-text-secondary);margin:0 0 1rem 0;">This member's votes on a selection of significant federal legislation.</p>
      ${cards}`;
  }

  // -- Sponsored legislation --------------------------------------------------
  // Joined at BUILD time (scripts/lib/federal_sponsorship.py, called from
  // generate_current_members_data.py) by walking
  // /member/{bioguide}/sponsored-legislation and .../cosponsored-legislation to
  // their last page and filtering to the current Congress.
  //
  // This panel used to render member.recentSponsored - ONE unpaginated limit=20
  // page, filtered to the current Congress only after the fact, so a prolific
  // member's record was both cut off and arbitrarily sampled (Sen. Warnock showed
  // 3 bills off the same 20-row page that gave Sen. Ossoff 14). Cosponsorship,
  // which federally is the main alignment signal, was not fetched at all.
  //
  // The complete record does not live in current-members.json: that file is
  // fetched by federal-reps, find-my-reps, my-representatives AND every
  // /us-congress/<slug>/ page, so the delegation's ~27k sponsorship rows there
  // would be paid for by every visitor to read one member's panel. Same two
  // artifacts the GA panel uses instead: a small shared index and this member's
  // own slice, fetched only when the tab is opened.
  const SPON_INDEX_URL = dataUrl('federal-sponsorship-index.json');
  const sponSliceUrl   = bioguide =>
    dataUrl(`federal-sponsorship/${encodeURIComponent(bioguide)}.json`);

  // Bill type -> congress.gov URL slug. Mirrors BILL_TYPE_SLUG in
  // scripts/lib/federal_sponsorship.py; the slice stores congress + type + number
  // and the permalink is rebuilt here, rather than repeating the prefix on every
  // one of thousands of rows.
  const BILL_TYPE_SLUG = {
    HR: 'house-bill', S: 'senate-bill',
    HRES: 'house-resolution', SRES: 'senate-resolution',
    HJRES: 'house-joint-resolution', SJRES: 'senate-joint-resolution',
    HCONRES: 'house-concurrent-resolution', SCONRES: 'senate-concurrent-resolution',
  };

  // Positions in a slice row. Rows are positional arrays rather than objects
  // because the field names would otherwise repeat on every one of the thousands
  // of records a heavy cosponsor list carries; `actions` and `policyAreas` are the
  // slice's own intern tables for the long, recurring latest-action and
  // policy-area strings. Keep in step with compact_row() in the build library.
  const R_TYPE = 0, R_NUM = 1, R_TITLE = 2, R_INTRO = 3, R_ACTION_DATE = 4,
        R_ACTION = 5, R_POLICY = 6;

  // Rows shown per list before "Show all". Federal cosponsorship runs to the
  // hundreds per member, so an uncapped render would push everything below it out
  // of reach. Matches SPON_INITIAL on the GA legislator panel.
  const SPON_INITIAL = 10;

  // The index is tiny and wanted in two places - here, and at render time to decide
  // whether the tab appears at all - so fetch it at most once per page.
  const loadSponsorshipIndex = ENTITY_COMMON.sponsorshipIndexLoader(SPON_INDEX_URL);

  // Whether to render the Sponsored Legislation tab at all. Answered from the
  // member's own inline `sponsorship` counts, which is why those two integers stay
  // in current-members.json: the tab bar is built before anything is fetched, and
  // sponsorship is Georgia-only enrichment, so a member of another state has no
  // record to show. Fails OPEN - a roster predating this field shows the tab and
  // lets the panel speak for itself.
  function hasSponsorship(member) {
    if (!member || member.state !== 'Georgia') return false;
    const s = member.sponsorship;
    if (s === undefined) return true;   // roster written before this field existed
    if (!s) return false;               // null = that run's fetch failed for them
    return (s.sponsored || 0) + (s.cosponsored || 0) > 0;
  }

  // Even a heavy slice is only fetched when someone opens this tab, and only once.
  let sponsoredLoaded = false;

  async function loadSponsoredLegislation(member) {
    const container = document.getElementById('sponsoredLegislation');
    if (!container || !member || !member.bioguideId || sponsoredLoaded) return;
    if (!hasSponsorship(member)) return;
    sponsoredLoaded = true;
    container.innerHTML = '<p style="font-size:0.875rem;color:var(--color-text-secondary);">Loading sponsored legislation&hellip;</p>';

    // Counts the roster already told us. Used below to tell "this member sponsored
    // nothing" apart from "the slice did not arrive" - a distinction the GA panel
    // cannot draw, because there a missing slice IS the empty answer.
    const expected = (member.sponsorship?.sponsored || 0)
                   + (member.sponsorship?.cosponsored || 0);

    let index, slice, lawIdx;
    try {
      const [idx, sliceRes, laws] = await Promise.all([
        loadSponsorshipIndex(), fetch(sponSliceUrl(member.bioguideId)), getEnactedLaws(),
      ]);
      if (sliceRes.ok) {
        slice = await sliceRes.json();
      } else if (sliceRes.status === 404 || sliceRes.status === 410) {
        // The writer emits a slice for every member whose fetch succeeded, so what
        // a missing one means depends on what the roster says to expect:
        //   counts present and zero  -> the genuine empty record
        //   counts absent            -> a roster written before the slices existed
        //                               (the window between a deploy and the next
        //                               daily run), which is NOT "sponsored nothing"
        //   counts non-zero          -> something is wrong; fall through to error
        if (member.sponsorship && expected === 0) {
          slice = { actions: [], policyAreas: [], primary: [], cosponsored: [] };
        } else if (member.sponsorship === undefined) {
          sponsoredLoaded = false;
          container.innerHTML = `<h2>Sponsored Legislation</h2>
            <p style="color:var(--color-text-secondary);font-size:0.875rem;">This member&rsquo;s full sponsorship record is still being built and will appear after the next daily data refresh.</p>`;
          return;
        } else {
          throw new Error(`HTTP ${sliceRes.status}`);
        }
      } else {
        throw new Error(`HTTP ${sliceRes.status}`);
      }
      index = idx;
      lawIdx = laws;
    } catch (err) {
      console.warn('Could not load sponsored legislation:', err);
      // A failed fetch and an empty sponsorship record are different claims, and
      // only one of them is about the member. Say which this is, and let a later
      // tab visit retry rather than leaving the panel stuck on a transient error.
      sponsoredLoaded = false;
      container.innerHTML = `<h2>Sponsored Legislation</h2>
        <p style="color:var(--color-text-secondary);font-size:0.875rem;">We couldn&rsquo;t load this member&rsquo;s bill record just now &mdash; this is a temporary problem on our end, not a sign that they have sponsored nothing. Please reload the page to try again.</p>`;
      return;
    }

    const congress = slice.congress || index?.metadata?.congress || null;
    const actions  = slice.actions || [];
    const policies = slice.policyAreas || [];

    function itemHtml(row, hidden) {
      const type = row[R_TYPE] || '', number = String(row[R_NUM] || '');
      const slug = BILL_TYPE_SLUG[type] || type.toLowerCase();
      const href = `https://www.congress.gov/bill/${encodeURIComponent(ordinal(congress))}-congress/`
        + `${encodeURIComponent(slug)}/${encodeURIComponent(number)}`;
      const policy = policies[row[R_POLICY]] || '';
      const policyBadge = policy
        ? `<span class="bill-policy-area">${escHtml(policy)}</span>`
        : '';

      // If this bill became law, promote the enactment from buried meta text to a
      // badge and link the GPO-authenticated text. Same presidential-laws.json
      // index the voting-history panel joins against (getEnactedLaws above), so
      // enactment is read from the law record rather than re-derived from the
      // action text.
      const conn = lawConnector(lawIdx.get(lawKey(type, number)));
      let badge = '', metaTail;
      if (conn) {
        const label = `Became ${conn.isPrivate ? 'Private' : 'Public'} Law${conn.plNumber ? ` ${conn.plNumber}` : ''}`;
        badge = `<span class="law-became-badge" title="${conn.overVeto ? 'Enacted over the President&rsquo;s veto' : 'Signed into law'} &mdash; text authenticated by the U.S. Government Publishing Office">&#10003; ${escHtml(label)}</span>`;
        const how = conn.overVeto ? 'enacted over the President’s veto' : 'signed into law';
        const signed = conn.signedDate ? `${how} ${escHtml(fmtDate(conn.signedDate))}` : how;
        const link = conn.officialPdfUrl
          ? ` &middot; <a class="law-official-link" href="${escHtml(conn.officialPdfUrl)}" target="_blank" rel="noopener">Read the authenticated law (GPO PDF)</a>`
          : '';
        metaTail = `${signed}${link}`;
      } else {
        const action = actions[row[R_ACTION]] || '';
        metaTail = action ? `<span style="color:var(--color-text-secondary);">${escHtml(action)}</span>` : '';
      }

      return `<li class="bill-item${hidden ? ' spon-hidden' : ''}">
        <a class="bill-id" href="${escHtml(href)}" target="_blank" rel="noopener">${escHtml(type)} ${escHtml(number)}</a>
        <span class="bill-title">${escHtml(row[R_TITLE] || '')}</span>${policyBadge}${badge}
        <div class="bill-meta">Introduced ${escHtml(fmtDate(row[R_INTRO]))}${metaTail ? ' &middot; ' : ''}${metaTail}</div>
      </li>`;
    }

    // Every row goes into the DOM up front and the ones past the cap are hidden
    // with a class, so "Show all" only has to drop the clamp: no re-render and no
    // scroll jump. The slices arrive sorted newest-introduced-first from the build
    // library, so there is no sort here to disagree with it.
    let listSeq = 0;
    function listHtml(rows) {
      return ENTITY_COMMON.listHtml(rows, {
        key: 'sponList' + (++listSeq), initial: SPON_INITIAL, listClass: 'bill-list',
        renderItem: itemHtml,
      });
    }

    function groupHtml(label, note, rows) {
      if (!rows.length) return '';
      return `<div class="spon-group">
          <h3 class="spon-group-head">${escHtml(label)} <span>${rows.length}</span></h3>
          <p class="spon-group-note">${escHtml(note)}</p>
          ${listHtml(rows)}
        </div>`;
    }

    // Primary sponsorship (the member introduced the measure) and cosponsorship
    // (they signed on afterwards) say very different things about a legislator, and
    // federally the second list is an order of magnitude the longer - so they are
    // split here as they are on the GA panel, not merged into one count.
    const groups =
      groupHtml('Primary sponsor', 'Bills and resolutions this member introduced.',
                slice.primary || []) +
      groupHtml('Cosponsor', 'Measures this member signed on to after introduction.',
                slice.cosponsored || []);

    // Per-block provenance from THIS dataset's own generatedAt - not the roster
    // stamp at the foot of the page, which supplies none of the rows in this panel.
    // Omit the dated clause rather than printing a bare or wrong date.
    // A member whose fetch failed this run has their previous complete record
    // republished (metadata.carriedForward, scripts/lib/federal_sponsorship.py);
    // stamp it with the date it was really fetched, not this run's.
    const carriedIso = index?.metadata?.carriedForward?.[member.bioguideId] || null;
    const sponIso  = carriedIso || index?.metadata?.generatedAt || null;
    const sponDate = sponIso && window.dataStamp ? window.dataStamp.formatDate(sponIso) : null;
    // The published, archived home for this dataset is the sibling repo, not the
    // build artifact we happen to fetch (CLAUDE.md on linking published datasets).
    const sourceLine = `<p style="font-size:0.78rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">`
      + `Sponsorship comes from the Congress.gov API`
      + (sponDate ? `, updated ${escHtml(sponDate)}`
      + (window.VotegaFreshness ? window.VotegaFreshness.suffix('federal-sponsorship-index', sponIso) : '') : '')
      + `, and is published as open data in the `
      + `<a href="https://github.com/Votega/ga-federal-legislators" target="_blank" rel="noopener">Votega/ga-federal-legislators</a> repository.</p>`;

    const congressLabel = congress ? `${ordinal(congress)} Congress` : 'current Congress';

    container.innerHTML = `
      <h2>Sponsored Legislation${congress ? ` <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-secondary);">${escHtml(congressLabel)}</small>` : ''}</h2>
      ${groups
        ? `<p style="font-size:0.8rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">Every bill and resolution this member sponsored or cosponsored in the ${escHtml(congressLabel)}.</p>
           ${sourceLine}
           ${groups}`
        : `<p style="font-size:0.875rem;color:var(--color-text-secondary);">No sponsored or cosponsored legislation is recorded for this member in the ${escHtml(congressLabel)}.</p>
           ${sourceLine}`}`;

    // Delegated so one listener covers every list, and so it survives the
    // innerHTML above (the container node itself does not change).
    container.addEventListener('click', ev => {
      const btn = ev.target.closest('[data-spon-more]');
      if (!btn) return;
      const list = document.getElementById(btn.getAttribute('data-spon-more'));
      if (list) list.querySelectorAll('.spon-hidden').forEach(li => li.classList.remove('spon-hidden'));
      btn.remove();
    });
  }

  // The shared index is 55 KB gzip, so it is only fetched when someone opens this
  // tab, and only once.
  let votingHistoryLoaded = false;

  async function loadVotingHistory(member) {
    const container = document.getElementById('votingHistory');
    if (!container || !member || !member.bioguideId || votingHistoryLoaded) return;
    votingHistoryLoaded = true;
    container.innerHTML = '<p style="font-size:0.875rem;color:var(--color-text-secondary);">Loading voting history&hellip;</p>';

    try {
      const [voteIdx, slice, scorecard] = await Promise.all([
        getFederalVoteIndex(), getFederalVoteSlice(member.bioguideId), getFederalScorecard(),
      ]);
      // No index generated yet: say nothing rather than leaving the loading line up.
      if (!voteIdx) { container.innerHTML = ''; return; }

      const ids = voteIdx.voteIds || [];
      const decoded = decodeVoteSlice(slice.compact || {}, i => ids[i]);
      if (decoded.misaligned) {
        console.warn('Vote slice does not align with the shared index:', member.bioguideId);
      }

      // A failed slice fetch is not evidence about the member — say so rather than
      // rendering a full record as an empty one. See getFederalVoteSlice().
      if (slice.failed || decoded.misaligned) {
        container.innerHTML = `<h2>Voting History</h2><p style="color:var(--color-text-secondary);font-size:0.875rem;">We couldn&rsquo;t load this member&rsquo;s voting record just now &mdash; this is a temporary problem on our end, not a sign that they have no record. Please reload the page to try again.</p>`;
        return;
      }

      const memberVotes = decoded.votes;
      if (!memberVotes || memberVotes.length === 0) {
        container.innerHTML = '<h2>Voting History</h2><p style="color:var(--color-text-secondary);font-size:0.875rem;">No votes recorded for this session.</p>';
        return;
      }

      const votesIndex = voteIdx.votes || {};
      const session    = voteIdx.metadata?.sessionName || '';
      const lawIdx     = await getEnactedLaws();  // joins the subset that became law

      // Determine member chamber to conditionally show Motion column
      const termsArr  = member.terms?.item || [];
      const latestTerm = (Array.isArray(termsArr) ? termsArr : [termsArr]).slice(-1)[0] || {};
      const isHouse   = (latestTerm.chamber || '').includes('House');

      // Sort most recent first
      const sorted = [...memberVotes].sort((a, b) => {
        const da = (votesIndex[a.voteId] || {}).date || '';
        const db = (votesIndex[b.voteId] || {}).date || '';
        return db.localeCompare(da);
      });

      // Rows and the chart come from VotegaVotesTable
      // (assets/scripts/votega-votes-table.js), shared with the GA legislator page —
      // the two pages had grown diverging copies of both. What stays here is this
      // page's own: the enacted-law connector and the chamber-dependent columns.
      const VT = window.VotegaVotesTable;

      // Nomination filter (votega-nominations.js). Offered only when this record
      // holds a nomination vote, so a representative's panel is unchanged.
      const NOM = window.VotegaNominations;
      const types = (NOM && NOM.hasNominations(sorted, votesIndex))
        ? NOM.typeOptions(sorted, votesIndex) : null;
      // The nominee names are a separate file, fetched only when a reader opens an
      // en bloc list or searches. dataUrl() keeps a former member on the frozen copy.
      const nomLoader = (types && sorted.some(e => NOM.isEnBloc(votesIndex[e.voteId])))
        ? NOM.createLoader(dataUrl('federal-en-bloc-nominees.json')) : null;
      const matchOpts = nomLoader ? { extraMatch: NOM.extraMatcher(nomLoader, votesIndex) } : null;
      const ofType = type => sorted.filter(VT.makeMatcher({ type }, votesIndex));

      // This page's own wording of the caption, kept verbatim through the
      // extraction; the GA page uses the module's default.
      // Reworded with the scope: the frame is no longer "bills that became law"
      // but every question the chamber put to a recorded vote, most of which —
      // suspensions, rules, cloture, nominations — carry a majority by design.
      const CHART_CAPTION = "Most questions that reach a recorded vote carry, so a chart weighted toward “Yea” is typical here and on other members' pages. It reflects what the chamber chose to put to a vote, not this member's overall independence or party loyalty.";

      // Vote breakdown chart for the selected Type; Search and Vote leave it alone.
      function chartFor(type) {
        const list = ofType(type);
        let yeaCount = 0, nayCount = 0, otherCount = 0;
        for (const { vote } of list) {
          if (vote === 'Yea') yeaCount++;
          else if (vote === 'Nay') nayCount++;
          else otherCount++;
        }
        return VT.chartHtml(yeaCount, nayCount, otherCount, list.length, {
          caption: (types && NOM.chartCaption(type)) || CHART_CAPTION,
        });
      }

      // The enacted-law line sits below the title, so it uses the cellAfter slot.
      const lawCell = meta => {
        // Only a measure can have become law, and most roll calls now in scope are
        // not attached to one at all (a quorum call, a nomination, a procedural
        // motion), so the connector is skipped rather than joined on an empty key.
        if (!meta.bill) return '';
        const conn = lawConnector(lawIdx.get(lawKey(meta.bill, '')));
        return (conn && conn.officialPdfUrl)
          ? `<span class="vote-law-cell">${conn.plNumber ? `P.L. ${escHtml(conn.plNumber)} · ` : ''}<a href="${escHtml(conn.officialPdfUrl)}" target="_blank" rel="noopener">Official text (GPO) →</a></span>`
          : '';
      };

      // An en bloc row's list takes a full-width line under it: the Bill column is
      // too narrow on a phone for dozens of names. `filter` is declared below; rows
      // are only rendered after it is.
      const enBlocRow = (meta, entry) =>
        (types ? NOM.rowHtml(entry.voteId, meta, nomLoader, filter.q) : '');

      const ROW_OPTS = { showMotion: !isHouse, cellAfter: lawCell, rowAfter: enBlocRow };
      const TABLE_KEY = 'federal';
      const renderRows = list => VT.rowsHtml(list, votesIndex, ROW_OPTS);

      // Progressive disclosure, as on the GA panel. This table used to render the
      // whole list unpaged, which was right when the enacted-law frame gave a House
      // member ~75 roll calls. Enumerating the chambers' own indexes gives them the
      // chamber's full record — ~676 for a representative, ~915 for a senator — so
      // an unpaged render is thousands of DOM nodes and an unusable scroll. Both
      // constants and the footer markup live in the shared module.
      const PAGE_INITIAL = VT.PAGE_INITIAL;
      const PAGE_STEP    = VT.PAGE_STEP;
      let shownCount = PAGE_INITIAL;
      let filter = { q: '', vote: 'all' };

      const matchedList = () => sorted.filter(VT.makeMatcher(filter, votesIndex, matchOpts));

      function tablesHtml() {
        const list = matchedList();
        if (!list.length) return VT.noMatchHtml();
        const shown = Math.min(shownCount, list.length);
        return VT.tableHtml(list, votesIndex, Object.assign({ key: TABLE_KEY, shown }, ROW_OPTS))
          + VT.footHtml({ key: TABLE_KEY, total: list.length, shown,
                          filtered: VT.isFiltered(filter), pageStep: PAGE_STEP });
      }

      // Appends to the existing tbody rather than re-rendering the panel, so the
      // reader's scroll position survives a "Load more".
      function growTable(step) {
        const host  = document.getElementById('fedVotesTables');
        const tbody = host && host.querySelector(`table[data-vote-table="${TABLE_KEY}"] tbody`);
        const foot  = host && host.querySelector(`[data-vote-foot="${TABLE_KEY}"]`);
        if (!tbody || !foot) return;
        const list = matchedList();
        const prev = Math.min(shownCount, list.length);
        const next = VT.nextOffset(prev, list.length, step === 'all' ? 'all' : PAGE_STEP);
        shownCount = next;
        tbody.insertAdjacentHTML('beforeend', renderRows(list.slice(prev, next)));
        foot.outerHTML = VT.footHtml({ key: TABLE_KEY, total: list.length, shown: next,
                                       filtered: VT.isFiltered(filter), pageStep: PAGE_STEP });
      }

      // The chart describes the member's whole record (or the whole selected Type),
      // and the figures above it the whole record, never the filtered rows, so say
      // so while a filter is engaged rather than letting the two read as one number.
      // This panel's own dated provenance. The page's bottom stamp names
      // Congress.gov, which is where the ROSTER comes from — these roll calls come
      // from the two chambers directly and are refreshed on their own schedule, so
      // borrowing that stamp would name the wrong source and the wrong date
      // (CLAUDE.md: each rendered dataset carries its own). Links the published
      // sibling repo rather than the build artifact we happen to fetch.
      const voteGen = voteIdx.metadata?.generatedAt;
      const voteSourceLine = `<p style="font-size:0.78rem;color:var(--color-text-secondary);margin:0.75rem 0 0 0;">`
        + `Roll calls come from the Clerk of the U.S. House and Senate.gov`
        + (voteGen ? `, updated ${escHtml(fmtDate(voteGen))}`
        + (window.VotegaFreshness ? window.VotegaFreshness.suffix('federal-member-votes', voteGen) : '') : '')
        + `, and are published as open data in the `
        + `<a href="https://github.com/Votega/ga-federal-legislators" target="_blank" rel="noopener">Votega/ga-federal-legislators</a> repository.</p>`;

      const scopeNote = `<p id="fedVotesScopeNote" style="display:none;font-size:0.78rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">`
        + `The breakdown above covers all ${sorted.length} vote${sorted.length === 1 ? '' : 's'}, not the filtered list.</p>`;

      container.innerHTML = `
        <h2>Voting History${session ? ` <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-secondary);">${session}</small>` : ''}</h2>
        <p style="font-size:0.8rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">Every recorded roll call this member's chamber has held in the ${escHtml(session || 'current Congress')} &mdash; including measures that failed, amendments, procedural motions, and, in the Senate, nominations. Rows with no bill number are votes on something other than a measure. Voice votes and unanimous-consent agreements are not recorded by name and so cannot appear here.</p>
        ${scorecardHtml(scorecard, member.bioguideId)}
        <div id="fedVotesChart">${chartFor('all')}</div>
        ${scopeNote}
        ${VT.filterRowHtml(Object.assign({ searchId: 'fedVoteSearch', voteId: 'fedVoteResult' },
          types ? { types, typeId: 'fedVoteType', typeNoteId: 'fedVoteTypeNote',
                    placeholder: 'Bill number, title or nominee' } : null))}
        ${types ? NOM.legendHtml(sorted, votesIndex) : ''}
        ${nomLoader ? '<p id="fedVoteNomineeStatus" class="vote-nominee-status" role="status"></p>' : ''}
        <div id="fedVotesTables">${tablesHtml()}</div>
        ${voteSourceLine}`;

      let chartType = 'all';
      function refreshTables() {
        const host = document.getElementById('fedVotesTables');
        if (host) host.innerHTML = tablesHtml();
        const type = filter.type || 'all';
        if (type !== chartType) {
          chartType = type;
          const chart = document.getElementById('fedVotesChart');
          if (chart) chart.innerHTML = chartFor(type);
        }
        const note = document.getElementById('fedVotesScopeNote');
        if (note) {
          const narrowed = VT.isFiltered({ q: filter.q, vote: filter.vote });
          if (types) note.textContent = NOM.scopeNote(type, ofType(type).length, narrowed);
          note.style.display = VT.isFiltered(filter) ? '' : 'none';
        }
        const status = document.getElementById('fedVoteNomineeStatus');
        if (status) status.textContent = NOM.searchStatus(nomLoader, sorted, votesIndex, filter.q);
      }

      // A search starts the nominee file, then repeats itself once the names are in.
      // A failed load is retried by the next change to the search.
      let awaitingNames = false;
      function searchNominees() {
        if (!nomLoader || !filter.q || nomLoader.doc() || awaitingNames) return;
        awaitingNames = true;
        nomLoader.load().then(() => { awaitingNames = false; if (filter.q) refreshTables(); });
      }

      // `toggle` does not bubble, so it is caught on the way down. The listener sits
      // on the container, which outlives every re-render of the rows.
      if (nomLoader) {
        document.getElementById('fedVotesTables').addEventListener('toggle', ev => {
          const list = ev.target;
          if (!list.open || !list.matches('details[data-nominees]')) return;
          const voteId = list.getAttribute('data-nominees');
          const body = list.querySelector('.vote-nominees-body');
          const show = doc => { body.innerHTML = NOM.listBodyHtml(voteId, votesIndex[voteId], doc); };
          if (nomLoader.doc()) { show(nomLoader.doc()); return; }
          body.innerHTML = '<p>Loading nominees&hellip;</p>';
          nomLoader.load().then(show);
        }, true);
      }

      VT.mountControls(Object.assign({
        searchId: 'fedVoteSearch',
        voteId: 'fedVoteResult',
        tablesRoot: 'fedVotesTables',
        // A new result set starts at the top again, so the offset resets with it.
        onFilter: next => { filter = next; shownCount = PAGE_INITIAL; searchNominees(); refreshTables(); },
        onClear: () => { filter = { q: '', vote: 'all' }; shownCount = PAGE_INITIAL; refreshTables(); },
        onGrow: (_sid, step) => growTable(step),
      }, types ? { typeId: 'fedVoteType', typeNoteId: 'fedVoteTypeNote', types } : null));
    } catch (err) {
      console.warn('Could not load voting history:', err);
      // The panel is now lazy, so the loading line is on screen when this fires —
      // leaving it up would read as a load that never finishes.
      container.innerHTML = `<h2>Voting History</h2><p style="color:var(--color-text-secondary);font-size:0.875rem;">We couldn&rsquo;t load this member&rsquo;s voting record just now. Please reload the page to try again.</p>`;
    }
  }

  function displayMemberDetails(member, electionInfo, seatRace, lameDuck, termEnds) {
    const detailsDiv = document.getElementById('memberDetails');

    const honorific = member.honorificName || '';
    const firstName = member.firstName || '';
    const lastName = member.lastName || '';
    const fallbackName = member.name || 'Unknown';
    const fullName = (firstName && lastName)
      ? `${honorific} ${firstName} ${lastName}`.trim()
      : (honorific ? `${honorific} ${fallbackName}` : fallbackName);

    const party = member.partyName || (member.partyHistory && member.partyHistory.item ? member.partyHistory.item[0]?.partyName : 'N/A');
    const state = member.state || member.stateName || 'N/A';

    const currentTerm = member.terms?.item?.slice(-1)[0] || {};
    const chamber = currentTerm.chamber || 'N/A';

    document.title = `${fullName} — ${FORMER ? 'Former ' : ''}${chamber === 'Senate' ? 'U.S. Senator' : 'U.S. Representative'}`;
    const district = (member.district !== null && member.district !== undefined)
      ? `District ${member.district}`
      : (chamber === 'Senate' ? 'U.S. Senator' : chamber === 'House of Representatives' ? 'At-Large' : 'N/A');

    const termsArr = member.terms?.item || [];
    const terms = Array.isArray(termsArr) ? termsArr : [termsArr];
    const startYears = terms.map(t => t.startYear).filter(y => typeof y === 'number');
    const startYear = startYears.length ? Math.max(...startYears) : 'N/A';
    const currentYear = new Date().getFullYear();
    const yearsInOffice = typeof startYear === 'number' ? (currentYear - startYear) : 'N/A';
    // The last column of the term line: years served so far for a sitting member, the date the
    // term ended for a former one (a count from today would keep growing on a closed record).
    const termLineEnd = FORMER
      ? `<strong>Left Office:</strong> ${escHtml(FORMER.leftOffice)}`
      : `<strong>Years in Office:</strong> ${yearsInOffice}`;

    const imageUrl = member.depiction?.imageUrl;
    const imageHtml = imageUrl ? `<img src="${escHtml(window.VotegaPortraits ? VotegaPortraits.src(imageUrl) : imageUrl)}" alt="${escHtml(fullName)}" loading="lazy" decoding="async" style="max-width: 200px; margin-bottom: 1rem; border-radius: 8px;">` : '';

    // Leadership positions
    const leadership = member.leadership || [];
    let leadershipHtml = '';
    if (leadership.length > 0) {
      const leadershipTitles = leadership.map(l => {
        const title = l.title || l.type || 'Unknown Position';
        const congress = l.congress ? ` (${l.congress}${l.current === true && !FORMER ? ', Current' : ''})` : '';
        return escHtml(`${title}${congress}`);
      }).join(', ');
      leadershipHtml = `<p><strong>Leadership Position(s):</strong> ${leadershipTitles}</p>`;
    }

    // Committees
    const committees = member.committees || [];
    let committeesHtml = '';
    if (committees.length > 0) {
      const committeeItems = committees.map(c => `<li>${escHtml(c)}</li>`).join('');
      committeesHtml = `<p><strong>Committees${FORMER ? ` (${escHtml(FROZEN_CONGRESS)} Congress)` : ''}:</strong></p><ul>${committeeItems}</ul>`;
    }

    // Contact information
    const contactInfo = member.contactInfo || {};
    let contactHtml = '';
    // A former member's office is closed and their site may be reassigned: no contact details (D5).
    if (!FORMER && (contactInfo.phoneNumber || contactInfo.officeAddress)) {
      const phone = contactInfo.phoneNumber ? `<br><i class="fa-solid fa-phone" aria-hidden="true"></i> ${escHtml(contactInfo.phoneNumber)}` : '';
      let addressStr = contactInfo.officeAddress || '';
      if (addressStr) {
        const zip = contactInfo.zipCode ? String(contactInfo.zipCode) : '';
        if (zip && !addressStr.includes(zip)) {
          const city = contactInfo.city || '';
          const region = contactInfo.district || '';
          addressStr = [addressStr, city, region, zip].filter(Boolean).join(', ').replace(/, (\d{5})$/, ' $1');
        }
      }
      const address = addressStr ? `<br><i class="fa-solid fa-location-dot" aria-hidden="true"></i> ${escHtml(addressStr)}` : '';
      contactHtml = `<p><strong>Office Contact:</strong>${address}${phone}</p>`;
    }

    // Official website
    const websiteHtml = (!FORMER && member.officialWebsiteUrl) ?
      `<p><strong>Official Website:</strong> <a class="url-text" href="${escHtml(member.officialWebsiteUrl)}" target="_blank">${escHtml(member.officialWebsiteUrl)}</a></p>` : '';

    // Running for office badge
    let runningBadgeHtml = '';
    if (lameDuck) {
      // Replaces the election badge for a member leaving at the Jan 3 turnover (D6, 11-23).
      runningBadgeHtml = `
        <div class="running-badge departing">
          <strong>${escHtml(lameDuck.label)}</strong>
          Their current term ends ${escHtml(VotegaDeparture.longDate(termEnds))}.
        </div>`;
    } else if (electionInfo) {
      const race = electionInfo.race;
      const distLabel = race.district ? ` District ${race.district}` : '';
      const raceLabel = escHtml(`${race.chamber}${distLabel}`);
      const raceUrl = raceHref(race.id, RACE_URLS);

      if (electionInfo.type === 'reelection') {
        runningBadgeHtml = `
          <div class="running-badge reelection">
            <strong>Running for Re-election</strong>
            This member is seeking re-election to their current seat.
            <a href="${escHtml(raceUrl)}">View ${raceLabel} race →</a>
          </div>`;
      } else if (electionInfo.type === 'different-office') {
        const candidateUrl = candidateHref(electionInfo.challenger.id, CANDIDATE_URLS);
        runningBadgeHtml = `
          <div class="running-badge different-office">
            <strong>Running for a Different Office</strong>
            This member is seeking election to <strong>${raceLabel}</strong>.
            <a href="${escHtml(candidateUrl)}">View candidate profile →</a>
          </div>`;
      }
    } else if (seatRace) {
      const distLabel = seatRace.district ? ` District ${seatRace.district}` : '';
      const raceUrl   = raceHref(seatRace.id, RACE_URLS);
      // Where two races share the seat, the race carries a note explaining which
      // term each one is for. Without it the badge reads as the member's own
      // re-election fight when it may be a separate contest for a later term.
      const relatedHtml = seatRace.relatedNote?.text
        ? `<span class="running-badge-note">${escHtml(seatRace.relatedNote.text)}</span>`
        : '';
      runningBadgeHtml = `
        <div class="running-badge seat-election">
          <strong>This seat is up for election in ${escHtml(seatRace.cycle)}</strong>
          ${relatedHtml}
          <a href="${escHtml(raceUrl)}">View ${escHtml(seatRace.chamber)}${escHtml(distLabel)} race →</a>
        </div>`;
    }

    // Prefer the full birth date from congress-legislators; fall back to the
    // Congress.gov birth year. Age is computed from the actual date when known.
    let bornHtml = '';
    if (member.birthday) {
      const bd = new Date(member.birthday + 'T00:00:00');
      const now = new Date();
      let age = now.getFullYear() - bd.getFullYear();
      const m = now.getMonth() - bd.getMonth();
      if (m < 0 || (m === 0 && now.getDate() < bd.getDate())) age--;
      const fmt = VoteGA.formatDate(member.birthday) || '—';
      bornHtml = `<p style="display:flex;justify-content:space-between;"><span><strong>Born:</strong> ${escHtml(fmt)}</span><span><strong>Age:</strong> ${age}</span></p>`;
    } else if (member.birthYear) {
      bornHtml = `<p style="display:flex;justify-content:space-between;"><span><strong>Birth Year:</strong> ${member.birthYear}</span><span><strong>Age (as of ${currentYear}):</strong> ${currentYear - member.birthYear}</span></p>`;
    }

    // Reference-site profiles and official social accounts (from congress-legislators).
    const linkList = (items) => items.map(l =>
      `<a href="${escHtml(l.url)}" target="_blank" rel="noopener">${escHtml(l.label)} ↗</a>`).join(' &nbsp;·&nbsp; ');
    const extLinks = member.externalLinks || [];
    const externalLinksHtml = extLinks.length
      ? `<p><strong>Learn more:</strong> ${linkList(extLinks)}</p>` : '';
    const socLinks = member.socialLinks || [];
    const socialLinksHtml = !FORMER && socLinks.length // official accounts close or change hands
      ? `<p><strong>Social media:</strong> ${linkList(socLinks)}</p>` : '';

    const html = `
      ${imageHtml}
      <h1>${escHtml(fullName)}</h1>
      ${window.VotegaShare ? VotegaShare.html({type:'federal-legislator', id:(window.VOTEGA_ENTITY||{}).id}) : ''}
      ${runningBadgeHtml}
      ${bornHtml}
      <p style="display:flex;justify-content:space-between;"><span><strong>First Term (Current Chamber):</strong> ${startYear}</span><span>${termLineEnd}</span></p>
      <p><strong>Party:</strong> ${escHtml(party)} ${getPartyIconHtml(party)}</p>
      <p><strong>State:</strong> ${escHtml(state)}</p>
      <p><strong>${FORMER && chamber !== 'Senate' ? 'District Represented' : 'District'}:</strong> ${escHtml(district)}</p>
      <p><strong>Chamber:</strong> ${escHtml(chamber)}</p>
      ${leadershipHtml}
      ${committeesHtml}
      ${contactHtml}
      ${websiteHtml}
      ${externalLinksHtml}
      ${socialLinksHtml}

      <p><a href="${getBasePath()}federal-reps">Search for another member</a></p>
      ${state === 'Georgia' ? `<p id="stockTradesLink" hidden><a href="${getBasePath()}ga-congress-trades.html?member=${encodeURIComponent((firstName && lastName) ? `${firstName} ${lastName}` : fallbackName)}">View stock trades by ${escHtml(fullName)} →</a></p>` : ''}
      <div class="tab-container">
        <div class="tab-nav" role="tablist" aria-label="Voting record and campaign finance" data-tabs>
          <button class="tab-btn" data-tab="keyVotes" hidden>Key Votes</button>
          <button class="tab-btn" data-tab="votingHistory">Voting History</button>
          ${hasSponsorship(member) ? `<button class="tab-btn" data-tab="sponsoredLegislation">Sponsored Legislation</button>` : ''}
          ${(state === 'Georgia' && !FORMER) ? `<button class="tab-btn" data-tab="campaignFinance">Campaign Finance</button>` : ''}
          <button class="tab-btn" data-tab="entityNews" hidden>In the News</button>
        </div>
        <div id="keyVotes" class="tab-panel"></div>
        <div id="votingHistory" class="tab-panel"></div>
        <div id="sponsoredLegislation" class="tab-panel"></div>
        ${(state === 'Georgia' && !FORMER) ? `<div id="campaignFinance" class="tab-panel"></div>` : ''}
        <div id="entityNews" class="tab-panel"></div>
      </div>
    `;
    detailsDiv.innerHTML = html;
    // Tab bar is built here, after load — re-run the ARIA enhancer over it.
    if (window.a11yTabs) window.a11yTabs.scan(detailsDiv);
    // Reveal the stock-trades link only if this member has filed disclosures.
    gateStockTradesLink(member);
  }
