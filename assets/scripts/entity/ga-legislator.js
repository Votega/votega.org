/* Page code for the ga-legislator entity page, moved out of _includes/entity/ga-legislator.html (#619).
 * Loaded as a classic script at the same position the inline block had, so run order is unchanged.
 * The id -> clean-URL maps come from entity-url-maps.js (build output); when it is absent
 * they are empty and links fall back to the ?id= shell URLs. */
  // Shared with the federal and candidate pages: assets/scripts/entity-legislator-common.js
  const ENTITY_COMMON = VoteGA.entityLegislator;
  const { escHtml, raceHref, candidateHref, pickLiveRace, getPartyIconHtml, buildTallyBar } = ENTITY_COMMON;

  // BEGIN biennium-helpers
  // Which General Assembly this page shows. 'current' = the live files; a frozen
  // tag ('2025_26') = assets/data/ga-bienniums/<tag>/, which mirrors the live names.
  function pickBiennium(available, param) {
    const list = Array.isArray(available) ? available : [];
    if (typeof param === 'string' && /^\d{4}-\d{4}$/.test(param)) {
      const tag = param.slice(0, 4) + '_' + param.slice(7);
      if (list.indexOf(tag) !== -1) return tag;
    }
    return list.length ? list[0] : 'current';
  }
  function dataRoot(b) {
    return b === 'current'
      ? getBasePath() + 'assets/data/'
      : getBasePath() + 'assets/data/ga-bienniums/' + b + '/';
  }
  // '2025_26' -> {slug: '2025-2026', label: '2025–2026'}; null if not a regular tag.
  function bienniumSpan(tag) {
    const m = /^(\d{4})_(\d{2})$/.exec(tag || '');
    if (!m) return null;
    const start = parseInt(m[1], 10);
    let end = start - (start % 100) + parseInt(m[2], 10);
    if (end < start) end += 100;
    return { slug: start + '-' + end, label: start + '–' + end };
  }
  // Contact details belong to a SITTING member's current General Assembly only.
  function showContact(isLive, former) { return !!isLive && !former; }
  // A former member's title reads "Former Senator", so an indexed page never loses it.
  function pageTitleRole(role, former) { return former ? 'Former ' + role : role; }
  // True when a roll call fell outside the member's service, so a missing vote is not an
  // absence. False whenever the record cannot show it: calling a sitting member "not in
  // office" is the worse error. termStart is the start in the CURRENT chamber and is wrong
  // or missing for some members, so termStartSession (the earliest session served in either
  // chamber) decides across bienniums, and termStart only inside that first one.
  // `bills` are the curated bills: a recorded vote in either chamber on or before the date
  // proves service.
  function notInOffice(member, voteDate, bills) {
    const date = String(voteDate || '').slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
    const left = String(member.statusDate || '').slice(0, 10);
    if (['Resigned', 'Removed', 'Deceased'].indexOf(member.status) !== -1 && left && date > left) return true;
    const first = /^(\d{4})/.exec(member.termStartSession || '');
    if (!first) return false;
    const bienniumOf = y => (y % 2 ? y : y - 1);
    const voteBiennium = bienniumOf(+date.slice(0, 4));
    const firstBiennium = bienniumOf(+first[1]);
    if (firstBiennium < voteBiennium) return false;
    const served = (bills || []).some(b => Object.keys(b.votes || {}).some(ch => {
      const v = b.votes[ch];
      return v && v.memberVotes && v.memberVotes[member.id] && String(v.date || '').slice(0, 10) <= date;
    }));
    if (served) return false;
    if (firstBiennium > voteBiennium) return true;
    const start = String(member.termStart || '').slice(0, 10);
    return !!start && date < start && bienniumOf(+start.slice(0, 4)) === voteBiennium;
  }
  // Badge text when the member has no vote on a curated bill. With no roll call for their
  // chamber nobody there could have voted, so it must not read as this member's absence.
  function noVoteLabel(member, voteData, bills) {
    if (!voteData) return `No ${member.chamber === 'Senate' ? 'Senate' : 'House'} floor vote recorded`;
    return notInOffice(member, voteData.date, bills) ? 'Not in office' : 'No vote recorded';
  }
  // The year "Years in Office" counts to: the year a departed member left, and never past
  // the end of a frozen biennium (its members' terms end the January after it). A count from
  // today would keep growing on a closed record.
  function yearsCountedTo(member, shown, thisYear) {
    const left = /^(\d{4})/.exec(member.statusDate || '');
    if (['Resigned', 'Removed', 'Deceased'].indexOf(member.status) !== -1 && left) return +left[1];
    const span = bienniumSpan(shown);
    return span ? Math.min(thisYear, +span.slug.slice(5) + 1) : thisYear;
  }
  // END biennium-helpers
  const ENTITY_BIENNIUMS = (window.VOTEGA_ENTITY && window.VOTEGA_ENTITY.bienniums) || [];
  const SELECTED_BIENNIUM = pickBiennium(ENTITY_BIENNIUMS, new URLSearchParams(window.location.search).get('biennium'));
  const IS_LIVE = SELECTED_BIENNIUM === 'current';
  const ENTITY_FORMER = (window.VOTEGA_ENTITY && window.VOTEGA_ENTITY.former) || null;
  const SHOW_CONTACT = showContact(IS_LIVE, ENTITY_FORMER);
  const DATA_URL  = dataRoot(SELECTED_BIENNIUM) + 'ga-members.json';
  const RACES_URL = getBasePath() + 'assets/data/races.json';
  // County → House/Senate district lookup: COUNTY_HOUSE_DISTRICTS, COUNTY_SENATE_DISTRICTS
  // are defined in ga-districts.js (single source of truth), loaded above.

  // OCD person id -> clean "/ga-legislators/…" URL. The delegation sidebar links
  // straight to these to skip the legacy ga-member.html?id= shell, whose
  // location.replace() to the clean URL is a second navigation the user sees as a
  // blank flash before the next profile populates.
  const GA_LEGISLATOR_URLS = (window.VotegaEntityUrls || {})['ga-legislator'] || {};
  // Same purpose for the "View race →" / "View candidate profile →" links below.
  const RACE_URLS          = (window.VotegaEntityUrls || {})['race'] || {};
  const CANDIDATE_URLS     = (window.VotegaEntityUrls || {})['candidate'] || {};

  // Where this member's page may point at the full scorecard ranking (ga-party-unity.html).
  // Scorecards are per biennium and never combined (decision D10): the live page links the
  // current ranking, plus each frozen biennium's FINAL ranking that actually exists (a
  // frozen scorecard file is probed first, so no link opens a page that quietly falls back
  // to the current ranking). A page switched to a frozen biennium links only that one.
  async function findScorecardTargets() {
    const frozenTags = ENTITY_BIENNIUMS.filter(b => b !== 'current');
    const wanted = IS_LIVE ? frozenTags : [SELECTED_BIENNIUM];
    const found = [];
    if (IS_LIVE) found.push({ tag: 'current', param: '', label: null });
    await Promise.all(wanted.map(async tag => {
      const sp = bienniumSpan(tag);
      if (!sp) return;
      try {
        const r = await fetch(dataRoot(tag) + 'ga-party-unity.json', { method: 'HEAD' });
        if (r.ok) found.push({ tag, param: '?biennium=' + sp.slug, label: sp.label });
      } catch (e) { /* no frozen scorecard: no link */ }
    }));
    // current first, then newest frozen first
    return found.sort((a, b) => (a.tag === 'current' ? -1 : b.tag === 'current' ? 1 : b.tag.localeCompare(a.tag)));
  }

  // Set once the roster resolves; read by the lazily-loaded Sponsored Legislation tab.
  let currentMember = null;

  const urlParams      = new URLSearchParams(window.location.search);
  // Clean per-entity URLs set window.VOTEGA_ENTITY; the legacy ?id= URL still works.
  const memberId       = urlParams.get('id') || (window.VOTEGA_ENTITY && window.VOTEGA_ENTITY.id);
  const selectedCounty = urlParams.get('county');

  if (!memberId) {
    document.getElementById('memberDetails').innerHTML =
      '<p>No member selected. <a href="/ga-state-reps">Go back</a></p>';
  } else {
    loadMemberDetails(memberId);
  }


  function gaMemberHref(id) {
    const clean = GA_LEGISLATOR_URLS[id];
    return clean ? getBasePath() + clean.replace(/^\//, '')
                 : `${getBasePath()}ga-member.html?id=${encodeURIComponent(id)}`;
  }

  // "Senate District 7" / "House District 177" — the roster spells the lower
  // chamber "House of Representatives", which is a mouthful mid-sentence.
  function districtLabel(member) {
    const chamber = member.chamber === 'House of Representatives' ? 'House' : member.chamber;
    return member.district != null ? `${chamber} District ${member.district}` : chamber;
  }

  // The member sitting in this seat now, for a departed member's page. Every
  // departed member in the roster today has exactly one sitting counterpart at
  // their chamber+district, because the editorial layer injects the successor
  // as soon as the seat is filled. Returning them is what lets the status
  // banner say who holds the seat instead of guessing that a special election
  // is still pending — the seat was filled months ago in every current case.
  function findSeatSuccessor(member, all) {
    if (!member.status || member.district == null) return null;
    return all.find(m =>
      m.id !== member.id &&
      m.chamber === member.chamber &&
      m.district === member.district &&
      !m.status
    ) || null;
  }

  // Roster chamber -> races.json chamber, shared by the seat and other-race lookups.
  const SEAT_CHAMBER = {
    'House of Representatives': 'Georgia House of Representatives',
    'Senate': 'Georgia State Senate',
  };

  function findSeatRace(member, races) {
    const raceChamber = SEAT_CHAMBER[member.chamber] || member.chamber;
    return pickLiveRace(races.filter(r =>
      r.level === 'state' &&
      r.chamber === raceChamber &&
      r.district === member.district
    ));
  }

  // This member's own candidate entry within one race (their current seat),
  // matched by OCD id. Returns the races.json candidate id or null — the key the
  // campaign-finance override map uses.
  function findMemberCandidateId(race, memberId) {
    if (!race) return null;
    for (const phaseName of ['primary', 'general']) {
      const phase = race.phases?.[phaseName];
      if (!phase) continue;
      const cands = phase.ballots
        ? Object.values(phase.ballots).flat()
        : (phase.candidates || []);
      const m = cands.find(
        c => c.existingMemberId === memberId && c.existingMemberSource === 'state'
      );
      if (m && m.id) return m.id;
    }
    return null;
  }

  // The candidacy whose campaign-finance override applies to this page: the
  // member's entry in the live seat race, else (a first-term member, whose race is
  // certified and whose ballot rows carry no member id) the roster's
  // electedCandidateId, but only while the finance file covers that cycle.
  function financeCandidateId(seatRace, member, cycle) {
    const live = findMemberCandidateId(seatRace, member.id);
    if (live) return live;
    const elected = member.electedCandidateId;
    return elected && cycle && elected.includes(`-${cycle}-`) ? elected : null;
  }

  // The phase whose ballot says who is STILL running: the race's active phase,
  // else the latest one present, and the previous phase when that ballot has not
  // been filled in yet. Reading every phase left "Running for ..." on the page of
  // anyone who lost the primary or withdrew, because their primary entry stays in
  // races.json as history.
  function currentBallot(race) {
    const flat = phase => phase
      ? (phase.ballots ? Object.values(phase.ballots).flat() : (phase.candidates || []))
      : [];
    const order = ['primary', 'runoff', 'general'].filter(p => race.phases?.[p]);
    const active = race.activePhase && order.includes(race.activePhase)
      ? order.indexOf(race.activePhase) : order.length - 1;
    for (let i = active; i >= 0; i--) {
      const cands = flat(race.phases[order[i]]);
      if (cands.length) return { phase: order[i], candidates: cands };
    }
    return null;
  }

  // Find any race where this member is still on the current ballot, running for a
  // different office. Two exclusions, both needed:
  //  - the member's own seat: the seat banner already covers it, and without this
  //    every incumbent seeking re-election also read "Running for <their own seat>";
  //  - a decided race (certified, or a winner recorded), the same test
  //    pickLiveRace() applies to the seat banner. Without it, after the November
  //    2026 results were certified every winner's page still said "Running for ...
  //    in 2026", linking to a candidate page that now redirects back to the member.
  function findMemberInRaces(member, races) {
    const memberId = member.id;
    const ownChamber = SEAT_CHAMBER[member.chamber] || member.chamber;
    for (const race of races) {
      if (race.status === 'certified' || race.winner) continue;
      if (race.level === 'state' && race.chamber === ownChamber && race.district === member.district) continue;
      const ballot = currentBallot(race);
      if (!ballot) continue;
      const match = ballot.candidates.find(
        c => c.existingMemberId === memberId && c.existingMemberSource === 'state' && !c.withdrawn
      );
      if (match) return { race, phase: ballot.phase, challenger: match };
    }
    return null;
  }

  async function loadMemberDetails(id) {
    const statusLine = document.getElementById('status');
    statusLine.textContent = 'Loading member details…';

    try {
      const [res, racesRes] = await Promise.all([fetch(DATA_URL), fetch(RACES_URL)]);
      // Lame-duck label (D6): only a sitting member's live page asks for it. Non-fatal.
      const labelsPromise = (IS_LIVE && !ENTITY_FORMER && window.VotegaDeparture)
        ? fetch(getBasePath() + 'assets/data/ga-departure-labels.json').then(r => r.ok ? r.json() : null).catch(() => null)
        : Promise.resolve(null);
      // Kicked off here, not awaited until just before the tab bar is built, so the
      // ~4KB sponsorship index overlaps the work below instead of costing its own
      // round trip. It cannot start any earlier: loadMemberDetails() is called at the
      // top of this script, above this loader's own const (temporal dead zone).
      loadSponsorshipIndex();
      if (!res.ok) throw new Error(`HTTP ${res.status}`);

      const data  = await res.json();
      // Provenance stamp — see CODEBASE-REVIEW-2026-08-18.md finding 4.13.
      if (window.dataStamp) {
        window.dataStamp.render('dataStamp', {
          updated: (data.metadata || {}).generatedAt,
          source:  (data.metadata || {}).source || 'legis.ga.gov official web service',
          dataset: 'ga-members',
          repo:    { url: 'https://github.com/Votega/ga-legislators' },
        });
      }
      const all   = data.members || [];
      const member = all.find(m => m.id === id);
      // The Sponsored Legislation panel loads on first tab open rather than here
      // (see loadSponsoredLegislation), so it needs the member after this returns.
      currentMember = member || null;

      if (!member) {
        statusLine.textContent = '';
        document.getElementById('memberDetails').innerHTML =
          '<p>Member not found. <a href="/ga-state-reps">Go back</a></p>';
        return;
      }

      let seatRace = null;
      let otherRaceInfo = null;
      let electionDataUnavailable = false;
      if (racesRes.ok) {
        const racesData = await racesRes.json();
        seatRace = findSeatRace(member, racesData.races || []);
        otherRaceInfo = findMemberInRaces(member, racesData.races || []);
      } else {
        console.error('ga-member.html: races fetch failed', racesRes.status);
        electionDataUnavailable = true;
      }

      // Non-fatal: without the manifest the portrait renders from its original
      // (uncached) legis.ga.gov URL, exactly as before this cache existed.
      if (window.VotegaPortraits) await VotegaPortraits.load(getBasePath());
      await loadSponsorshipIndex();   // resolved by now in practice; see above
      rosterSession = (data.metadata || {}).session || null;
      const labelsDoc = await labelsPromise;
      // A member with a status (resigned, suspended…) already has the status banner.
      const lameDuck = (!member.status && labelsDoc)
        ? VotegaDeparture.lameDuckLabel(labelsDoc, member.legisGaGovId,
            { live: IS_LIVE, former: !!ENTITY_FORMER, session: rosterSession, now: new Date() })
        : null;
      const termEnds = lameDuck ? labelsDoc.metadata.termEnds : null;
      await displayMemberDetails(member, seatRace, lameDuck ? null : otherRaceInfo, data.metadata?.committeesAvailable, electionDataUnavailable, findSeatSuccessor(member, all), lameDuck, termEnds);
      // Resigned/Removed/Deceased entries are historical records kept only so
      // ga-member-votes.json can still join their earlier votes by OCD id —
      // exclude them from the sidebar's "current occupants" peer list, but
      // keep them in `all` (passed to loadVotingHistory below) since their
      // party still needs to count toward other members' loyalty stats.
      const currentPeers = all.filter(m => !['Resigned', 'Removed', 'Deceased'].includes(m.status));
      displaySidebar(member, currentPeers);
      loadCampaignFinance(member, seatRace);
      const curatedReady = loadCuratedBills(member);
      loadVotingHistory(member, all);
      ENTITY_COMMON.loadEntityNews({ rosterId: member.id });
      // No tab is active in the markup: whether Key Votes exists is only known once
      // the (small) curated file has been read, so the first tab is chosen here,
      // after that one fetch and nowhere earlier. Choosing it before would flash the
      // wrong tab either way (Key Votes with nothing in it, or Voting History
      // swapped out for Key Votes). Voting History's own load is not waited on.
      await curatedReady.catch(e => console.warn('Key Votes failed to render:', e));
      const wanted = window.location.hash.slice(1);
      const landed = wanted ? switchTab(wanted, false) : false;   // false for a removed Key Votes
      if (!landed) switchTab(ENTITY_COMMON.defaultTab('curatedBills'), false);
      if (landed) {
        const target = document.getElementById(wanted);
        if (target) target.scrollIntoView({ behavior: 'smooth' });
      }
      statusLine.textContent = '';
    } catch (err) {
      console.error(err);
      // Voter-facing copy only: the file path and the raw exception go to the
      // console above, which is where a developer looks. Never surface either here.
      statusLine.textContent = 'Details for this member are temporarily unavailable. Please try again shortly.';
      document.getElementById('memberDetails').innerHTML =
        '<p>Error loading details. <a href="/ga-state-reps">Go back</a></p>';
    }
  }

  // Exact age from birthDate when available (accounts for whether this
  // year's birthday has passed); falls back to a birthYear-only estimate
  // that's labeled "as of <year>" rather than shown as a precise age.
  function computeAge(member) {
    if (member.birthDate) {
      const bd = new Date(member.birthDate + 'T00:00:00');
      const today = new Date();
      let age = today.getFullYear() - bd.getFullYear();
      const hadBirthdayThisYear =
        today.getMonth() > bd.getMonth() ||
        (today.getMonth() === bd.getMonth() && today.getDate() >= bd.getDate());
      if (!hadBirthdayThisYear) age--;
      return { value: age, exact: true };
    }
    if (member.birthYear) {
      return { value: new Date().getFullYear() - member.birthYear, exact: false };
    }
    return null;
  }

  // One shared formatter (assets/scripts/campaign-finance.js) so the finance panels agree.
  const fmtMoney = CampaignFinance.fmtMoney;

  // Map the member's chamber (ga-members.json vocabulary) to the race-style
  // label CampaignFinance.findGaFilers expects (see GA_CHAMBER_MAP there).
  const GA_FINANCE_CHAMBER = {
    'House of Representatives': 'Georgia House of Representatives',
    'Senate': 'Georgia State Senate',
  };

  // Resolve this legislator to their PeachFile filing using the shared matcher —
  // the single source of truth also used by candidate.html and race.html. It
  // matches on seat + surname (given name only breaks ties) and, crucially,
  // reports ambiguity rather than picking the array-first same-surname filer, so
  // two different people in one seat (e.g. David vs Joshua Clark in House 100)
  // can't have one's fundraising shown on the other's page. Returns
  // { status: 'ok' | 'ambiguous' | 'none', filer }.
  function resolveFinanceFiler(data, member) {
    const chamber = GA_FINANCE_CHAMBER[member.chamber];
    if (!chamber || !window.CampaignFinance) return { status: 'none', filer: null };
    const hits = window.CampaignFinance.findGaFilers(member.name, chamber, member.district, data);
    if (hits.length === 1) return { status: 'ok', filer: data.filers[hits[0]] };
    if (hits.length > 1)  return { status: 'ambiguous', filer: null };
    return { status: 'none', filer: null };
  }

  async function loadCampaignFinance(member, seatRace) {
    const container = document.getElementById('campaignFinance');
    if (!container || !member || !member.chamber) return;

    const FINANCE_URL = getBasePath() + 'assets/data/ga-campaign-finance.json';
    let data;
    try {
      const res = await fetch(FINANCE_URL);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = await res.json();
    } catch (err) {
      console.error('loadCampaignFinance()', err);
      return;   // leave the section collapsed rather than showing an error box
    }

    const searchUrl = data.metadata?.sourceUrl || 'https://peachfile.ethics.ga.gov/public/cf/publiccandidate';

    // A human-reviewed finance override wins over the automatic match — the same
    // decision honored on race.html/candidate.html. Those key on the races.json
    // candidate id; this page resolves that id from seatRace (the member's CURRENT
    // seat). Scoping to seatRace is deliberate: a member running for a DIFFERENT
    // seat has an override under that other race, and it must not suppress or
    // rewrite their current-seat committee (e.g. a House member seeking a Senate
    // seat keeps their House committee on their House page).
    let status, f;
    const candidateId = financeCandidateId(seatRace, member, data.metadata?.cycle);
    const override = candidateId ? data.candidateOverrides?.[candidateId] : null;
    if (override?.noFiling) {
      status = 'none'; f = null;
    } else if (override?.filerEntityId) {
      f = data.filers?.[override.filerEntityId] || null;
      status = f ? 'ok' : 'none';
    } else {
      ({ status, filer: f } = resolveFinanceFiler(data, member));
    }

    if (status === 'ambiguous') {
      container.innerHTML = `
        <h2>Campaign Finance</h2>
        <p class="finance-meta">
          More than one campaign finance filing matches this seat and name, so we
          can't attribute one to this legislator with confidence.
          <a href="${escHtml(searchUrl)}" target="_blank" rel="noopener">Search PeachFile ↗</a>
        </p>`;
      return;
    }

    if (!f) {
      container.innerHTML = `
        <h2>Campaign Finance</h2>
        <p class="finance-meta">
          No campaign finance filing found for this legislator in the ${escHtml(String(data.metadata?.cycle ?? ''))} cycle —
          they may not be seeking re-election, or may be running for another office.
          <a href="${escHtml(searchUrl)}" target="_blank" rel="noopener">Search PeachFile ↗</a>
        </p>`;
      return;
    }

    container.innerHTML = `
      <h2>Campaign Finance <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-muted);">Source: GA Ethics Commission</small></h2>
      <div class="finance-cards">
        <div class="finance-card raised">
          <div class="finance-card-label">Total Raised</div>
          <div class="finance-card-value">${fmtMoney(f.totalRaised)}</div>
        </div>
        <div class="finance-card spent">
          <div class="finance-card-label">Total Spent</div>
          <div class="finance-card-value">${fmtMoney(f.totalSpent)}</div>
        </div>
        <div class="finance-card cash">
          <div class="finance-card-label">Cash on Hand</div>
          <div class="finance-card-value">${fmtMoney(f.cashOnHand)}</div>
        </div>
      </div>
      <p class="finance-meta">${escHtml(f.electionCycle || '')}${f.office ? ` · ${escHtml(f.office)}` : ''}</p>
      ${window.CampaignFinance.terminatedNote ? window.CampaignFinance.terminatedNote(f) : ''}
      ${window.CampaignFinance.provenanceLine('the GA Ethics Commission (PeachFile)', data.metadata?.generatedAt, 'ga-campaign-finance')}
      <div class="ga-donors-slot"></div>
      <p class="finance-meta">
        <a href="${escHtml(searchUrl)}" target="_blank" rel="noopener">View filings on PeachFile ↗</a>
        &nbsp;·&nbsp; Covers filings from Jan 1, 2026 onward.
      </p>
      <!-- The three totals are not expected to net, by statute rather than by defect:
           O.C.G.A. 21-5-34(b)(1)(D) totals contributions and expenditures per ELECTION
           CYCLE while "net balance on hand" carries forward from the previous cycle.
           A cycle runs election-to-election for that office (21-5-3(10)), so this is
           permanent — not an artifact of the Jan 1 2026 PeachFile migration, which an
           earlier version of this note incorrectly blamed. Measured: only ~36% of
           filers have raised - spent == cash on hand.
           Reports are due Jan 31 / Apr 30 / Jul 31 / Oct 20 with a five-day grace
           period (21-5-34(c)), hence the staleness wording. -->
      <p class="finance-meta" style="margin-top:0.35rem;">
        These are committee totals as reported to the Commission, current as of each
        committee's most recent required report. Reports are due in January, April,
        July, and October, so figures may be several months old. Under state law
        contributions and expenditures are totaled for each election cycle while cash
        on hand carries forward from the previous cycle, so the three figures are not
        expected to net.
      </p>`;
    // Donor detail is a separate, optional file: the totals above must not wait on
    // it or fail with it.
    window.CampaignFinance.getGaDonors().then(d => {
      const slot = container.querySelector('.ga-donors-slot');
      if (slot) slot.innerHTML = window.CampaignFinance.gaDonorsHtml(f.filerEntityId, d);
    });
  }

  let rosterSession = null; // metadata.session of the roster this page loaded
  async function displayMemberDetails(member, seatRace, otherRaceInfo, committeesAvailable, electionDataUnavailable, seatSuccessor, lameDuck, termEnds) {
    const currentYear = new Date().getFullYear();
    const detailsDiv  = document.getElementById('memberDetails');
    const age = computeAge(member);
    const ageLabel = age && !age.exact ? `Age (as of ${currentYear})` : 'Age';

    // Prefer the full birth date, which the Members service cannot supply (it has a
    // birthday with no year) and which is therefore preserved from the committed
    // roster for the 185 members who have one. The remaining 62 keep the year-only
    // form, whose age is an estimate and is labeled as such.
    const bornHtml = (() => {
      if (!age || member.status === 'Deceased') return ''; // an age from today would keep counting
      if (member.birthDate) {
        const born = VoteGA.formatDate(member.birthDate) || '—';
        return `<p style="display:flex;justify-content:space-between;">
             <span><strong>Born:</strong> ${escHtml(born)}</span>
             <span><strong>Age:</strong> ${age.value}</span>
           </p>`;
      }
      if (member.birthYear) {
        return `<p style="display:flex;justify-content:space-between;">
             <span><strong>Birth Year:</strong> ${member.birthYear}</span>
             <span><strong>${escHtml(ageLabel)}:</strong> ${age.value}</span>
           </p>`;
      }
      return '';
    })();

    const name    = member.name || 'Unknown';
    document.title = `${name} — ${pageTitleRole(member.title || (member.chamber === 'Senate' ? 'State Senator' : 'State Representative'), ENTITY_FORMER)}`;
    const imageHtml = member.imageUrl
      ? `<img src="${escHtml(window.VotegaPortraits ? VotegaPortraits.src(member.imageUrl) : member.imageUrl)}" alt="${escHtml(name)}" loading="lazy" decoding="async" style="max-width:200px;margin-bottom:1rem;border-radius:8px;">`
      : '';

    // Set when this record is history: a former member's page, or a past biennium of a
    // sitting one. Dates the roles that change. Wording specific to having LEFT office keys
    // on ENTITY_FORMER, never on a departure label: lame ducks and movers carry labels too.
    const pastSpan = ENTITY_FORMER || !IS_LIVE ? bienniumSpan(rosterSession) : null;
    const PAST_LABEL = pastSpan ? pastSpan.label : '';
    const leadershipHtml = member.leadershipRole
      ? `<div style="display:inline-block;margin-bottom:0.75rem;padding:0.25rem 0.75rem;${PAST_LABEL ? 'background:var(--color-surface-tint);color:var(--color-text-secondary);border:1px solid var(--color-border);' : 'background:var(--color-accent-strong);color:var(--color-on-accent);'}border-radius:20px;font-size:0.8rem;font-weight:bold;letter-spacing:0.03em;">${escHtml(member.leadershipRole)}${PAST_LABEL ? ` (${PAST_LABEL})` : ''}</div>`
      : '';

    // Distinct from "not up for election" (the common case, no banner needed)
    // — this only shows when the races fetch itself failed, so a visitor
    // isn't left wondering whether the absence of a banner is meaningful.
    const electionDataUnavailableHtml = electionDataUnavailable
      ? `<div class="status-banner"><span class="status-label">Election status is temporarily unavailable.</span></div>`
      : '';

    const electionBannerHtml = (() => {
      if (!seatRace) return '';
      const raceUrl   = raceHref(seatRace.id, RACE_URLS);
      const distLabel = seatRace.district ? ` District ${seatRace.district}` : '';
      // See federal-legislator.html: where two races share a seat, this note is
      // what tells a voter which term the contest is for.
      const relatedHtml = seatRace.relatedNote?.text
        ? `<span class="status-note">${escHtml(seatRace.relatedNote.text)}</span>`
        : '';
      return `<div class="status-banner status-running">
        <span class="status-label">This seat is up for election in ${escHtml(seatRace.cycle)}</span>
        ${relatedHtml}
        <a href="${escHtml(raceUrl)}">View ${escHtml(seatRace.chamber)}${escHtml(distLabel)} race →</a>
      </div>`;
    })();

    const otherRaceBannerHtml = (() => {
      if (!otherRaceInfo) return '';
      const { race, challenger } = otherRaceInfo;
      const distLabel = race.district ? ` District ${race.district}` : '';
      const officeLabel = escHtml(`${race.chamber}${distLabel}`);
      const candidateUrl = candidateHref(challenger.id, CANDIDATE_URLS);
      return `<div class="status-banner status-candidacy">
        <span class="status-label">Running for ${officeLabel} in ${escHtml(race.cycle)}</span>
        <a href="${escHtml(candidateUrl)}">View candidate profile →</a>
      </div>`;
    })();

    // Replaces the "Running for…" banner, which never read results (D6, 11-23).
    const departureBannerHtml = lameDuck
      ? `<div class="status-banner status-departing">
          <span class="status-label">${escHtml(lameDuck.label)}</span>
          <span class="status-note">Their current term ends ${escHtml(VotegaDeparture.longDate(termEnds))}.</span>
        </div>`
      : '';

    const statusBannerHtml = (() => {
      if (!member.status) return '';
      // A former member's page carries a server-rendered banner that says all of this. The
      // legacy ?id= shell has none, and a suspension is not a departure.
      if (ENTITY_FORMER && ['Resigned', 'Removed', 'Deceased'].includes(member.status)) return '';
      const slug = member.status.toLowerCase().replace(/\s+/g, '-');
      const knownSlug = ['resigned','removed','suspended','deceased','vacant'].includes(slug) ? slug : 'other';
      const dateStr = VoteGA.formatDate(member.statusDate);
      const labelLine = `<span class="status-label">${escHtml(member.status)}${dateStr ? ` &nbsp;·&nbsp; ${escHtml(dateStr)}` : ''}</span>`;
      const noteText  = member.statusNote
        ? escHtml(member.statusNote).replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
        : '';
      const noteLine  = noteText ? `<span class="status-note">${noteText}</span>` : '';
      // Who holds the seat now beats a standing guess that an election is coming:
      // "This seat may be subject to a special election" was printed for every
      // departed member regardless, so it kept promising a contest that had in
      // fact been decided and sworn in months earlier. Only say it when nobody
      // is sitting in the seat, and never for a suspension (the member keeps the
      // seat through a suspension — no special election follows).
      const successorLine = seatSuccessor
        ? `<span class="status-successor">${escHtml(seatSuccessor.name)} now represents ${escHtml(districtLabel(member))}. <a href="${escHtml(gaMemberHref(seatSuccessor.id))}">View their profile →</a></span>`
        : (knownSlug === 'suspended'
            ? ''
            : `<span class="status-election">This seat may be subject to a special election.</span>`);
      return `<div class="status-banner status-${knownSlug}">${labelLine}${noteLine}${successorLine}</div>`;
    })();

    // Three fields the Members service supplies for most members but the page used to
    // drop on the floor: occupation (199 of 247), residence (247) and the chamber
    // press-office page (221). Each is omitted entirely when null - a bare
    // "Occupation:" label with nothing after it reads as missing data about the
    // member rather than data we never had.
    // Personal details that go stale are not kept for someone who has left office.
    const occupationHtml = member.occupation && !ENTITY_FORMER ? `<p><strong>Occupation:</strong> ${escHtml(member.occupation)}</p>` : '';
    const residenceHtml  = member.residence && !ENTITY_FORMER  ? `<p><strong>Residence:</strong> ${escHtml(member.residence)}</p>`  : '';
    // house-press.com / senatepress.net are the chambers' own press offices, so the
    // link is labeled by what it is rather than shown as a raw URL.
    const pressHtml = member.pressUrl && !ENTITY_FORMER
      ? `<p><strong>Press Releases:</strong> <a href="${escHtml(member.pressUrl)}" target="_blank" rel="noopener">${escHtml(member.chamber === 'Senate' ? 'Senate Press Office' : 'House Press Office')} ↗</a></p>`
      : '';

    // Committee assignments, from committeeRoles[] (243 of 247 members) so a chair,
    // vice-chair, secretary, ex-officio seat or subcommittee title shows next to the
    // committee name - 148 members hold such a role, and the flat committees[] list
    // this used to render discarded every one of them. committees[] is still the
    // fallback for the 4 members the service returns no roles for, and the
    // committeesAvailable === false branch is unchanged: that flag means the last
    // refresh could not fetch committees at all, which is a different claim from a
    // member simply having none.
    const committeesHtml = (() => {
      const roleClass = role => {
        const r = role.toLowerCase();
        if (r.startsWith('chairman')) return ' role-chair';
        if (r.startsWith('vice')) return ' role-vice';
        if (r.startsWith('ex-officio')) return ' role-exoff';
        return '';
      };
      const items = (() => {
        if (member.committeeRoles && member.committeeRoles.length) {
          return member.committeeRoles.map(cr => {
            // 'Member' is the unremarkable default; badging it would drown out the
            // roles that carry information.
            const badge = cr.role && cr.role !== 'Member'
              ? ` <span class="committee-role${roleClass(cr.role)}">${escHtml(cr.role)}</span>`
              : '';
            return `<li>${escHtml(cr.name || '')}${badge}</li>`;
          }).join('');
        }
        if (member.committees && member.committees.length) {
          return member.committees.map(c => `<li>${escHtml(c)}</li>`).join('');
        }
        return '';
      })();
      if (!items) {
        return committeesAvailable === false
          ? `<p style="margin-top:1rem;font-size:0.8rem;color:var(--color-warning);">Committee data is temporarily unavailable (the last data refresh could not fetch it).</p>`
          : '';
      }
      return `<div style="margin-top:1rem;">
             <strong>${PAST_LABEL ? `Committees (${PAST_LABEL})` : 'Committee Assignments'}:</strong>
             <ul style="margin:0.4rem 0 0 1.25rem;padding:0;">${items}</ul>
           </div>`;
    })();

    // Contact details belong to the sitting General Assembly only.
    const phoneHtml   = SHOW_CONTACT && member.phone   ? `<p><strong>Phone:</strong> ${escHtml(member.phone)}</p>`   : '';
    const addressHtml = SHOW_CONTACT && member.address ? `<p><strong>Address:</strong> ${escHtml(member.address)}</p>` : '';
    const emailHtml   = SHOW_CONTACT && member.email   ? `<p><strong>Email:</strong> <a href="mailto:${encodeURIComponent(member.email)}">${escHtml(member.email)}</a></p>` : '';
    const websiteHtml = SHOW_CONTACT && member.officialWebsiteUrl
      ? `<p><strong>Official Website:</strong> <a class="url-text" href="${escHtml(member.officialWebsiteUrl)}" target="_blank">${escHtml(member.officialWebsiteUrl)}</a></p>`
      : '';

    const bienniumNavHtml = await buildBienniumNav(rosterSession);

    detailsDiv.innerHTML = `
      ${electionDataUnavailableHtml}
      ${electionBannerHtml}
      ${statusBannerHtml}
      ${departureBannerHtml}
      ${imageHtml}
      <h1>${escHtml(name)}</h1>
      ${bienniumNavHtml}
      ${window.VotegaShare ? VotegaShare.html({type:'ga-legislator', id:(window.VOTEGA_ENTITY||{}).id}) : ''}
      ${otherRaceBannerHtml}
      ${leadershipHtml}
      ${bornHtml}
      ${member.termStartYear
        ? `<p style="display:flex;justify-content:space-between;">
             <span><strong>First Term (Current Chamber):</strong> ${member.termStartYear}</span>
             <span><strong>${ENTITY_FORMER ? 'Years Served' : 'Years in Office'}:</strong> ${yearsCountedTo(member, SELECTED_BIENNIUM, currentYear) - member.termStartYear}</span>
           </p>`
        : ''}

      <p><strong>Party:</strong> ${escHtml(member.party || 'N/A')} ${getPartyIconHtml(member.party)}</p>
      <p><strong>Chamber:</strong> ${escHtml(member.chamber || 'N/A')}</p>
      <p><strong>${ENTITY_FORMER ? 'District Represented' : 'District'}:</strong> ${member.district ?? 'N/A'}</p>
      ${residenceHtml}
      ${occupationHtml}
      ${phoneHtml}
      ${addressHtml}
      ${emailHtml}
      ${websiteHtml}
      ${pressHtml}
      ${committeesHtml}
      <p><a href="/ga-state-reps">Search for another member</a></p>
      <div id="votesTabs">
        <div class="tab-bar" role="tablist" aria-label="Voting record, sponsored legislation and campaign finance"
             data-tabs data-tab-active="tab-active">
          <button class="tab-btn" data-tab="curatedBills" onclick="switchTab('curatedBills')" hidden>Key Votes</button>
          <button class="tab-btn" data-tab="votingHistory" onclick="switchTab('votingHistory')">Voting History</button>
          ${hasSponsorships(member) ? `<button class="tab-btn" data-tab="sponsoredLegislation" onclick="switchTab('sponsoredLegislation')">Sponsored Legislation</button>` : ''}
          <button class="tab-btn" data-tab="campaignFinance" onclick="switchTab('campaignFinance')">Campaign Finance</button>
          <button class="tab-btn" data-tab="entityNews" onclick="switchTab('entityNews')" hidden>In the News</button>
        </div>
        <div id="curatedBills" class="tab-panel" style="display:none;"></div>
        <div id="votingHistory" class="tab-panel" style="display:none;"></div>
        <div id="sponsoredLegislation" class="tab-panel" style="display:none;"></div>
        <div id="campaignFinance" class="tab-panel" style="display:none;"></div>
        <div id="entityNews" class="tab-panel" style="display:none;"></div>
      </div>
    `;
    // Tab bar is built here, after load — re-run the ARIA enhancer over it.
    if (window.a11yTabs) window.a11yTabs.scan(detailsDiv);
  }

  // The General Assembly switch (plain links; navigating reloads the page) or, with
  // one biennium, a plain label. `shownSession` is the loaded roster's session tag.
  async function buildBienniumNav(shownSession) {
    if (!ENTITY_BIENNIUMS.length) return ''; // legacy ?id= shell
    const tagOf = b => b === 'current' ? shownLiveSession : b;
    let shownLiveSession = IS_LIVE ? shownSession : null;
    if (ENTITY_BIENNIUMS.length > 1 && !shownLiveSession) {
      try {
        const r = await fetch(dataRoot('current') + 'ga-members.json');
        if (r.ok) shownLiveSession = ((await r.json()).metadata || {}).session || null;
      } catch (e) { console.warn('Could not read the live session:', e); }
    }
    const spanOf = b => bienniumSpan(tagOf(b));
    if (ENTITY_BIENNIUMS.length === 1) {
      const sp = spanOf(ENTITY_BIENNIUMS[0]);
      return sp ? `<p class="biennium-label">${escHtml(sp.label)} General Assembly</p>` : '';
    }
    const here = window.location.pathname;
    const links = ENTITY_BIENNIUMS.map(b => {
      const sp = spanOf(b);
      const text = (sp ? sp.label : b.replace('_', '–')) + (b === 'current' ? ' (current)' : '');
      const href = b === 'current' ? here : `${here}?biennium=${sp ? sp.slug : ''}`;
      const cur = b === SELECTED_BIENNIUM ? ' aria-current="page"' : '';
      return `<a href="${escHtml(href)}"${cur}>${escHtml(text)}</a>`;
    }).join('');
    return `<nav class="biennium-switch" aria-label="General Assembly">${links}</nav>`;
  }

  function displaySidebar(current, all) {
    const chamber = current.chamber;
    if (!chamber) return;

    const basePath    = getBasePath();
    const countyParam = selectedCounty ? `&county=${encodeURIComponent(selectedCounty)}` : '';

    const otherChamber     = chamber === 'Senate' ? 'House of Representatives' : 'Senate';
    const primaryLabel     = chamber === 'Senate' ? 'Senate' : 'House';
    const secondaryLabel   = chamber === 'Senate' ? 'House' : 'Senate';

    let primaryPeers, secondaryPeers, titleText;

    if (selectedCounty) {
      const primaryLookup   = chamber === 'Senate' ? COUNTY_SENATE_DISTRICTS : COUNTY_HOUSE_DISTRICTS;
      const secondaryLookup = chamber === 'Senate' ? COUNTY_HOUSE_DISTRICTS  : COUNTY_SENATE_DISTRICTS;

      primaryPeers = all
        .filter(m => m.chamber === chamber && (primaryLookup[selectedCounty] || []).includes(m.district))
        .sort((a, b) => (a.district ?? 999) - (b.district ?? 999));

      secondaryPeers = all
        .filter(m => m.chamber === otherChamber && (secondaryLookup[selectedCounty] || []).includes(m.district))
        .sort((a, b) => (a.district ?? 999) - (b.district ?? 999));

      titleText = `${selectedCounty} County`;
    } else {
      // Fallback for direct links: ±5 nearby districts in same chamber, no cross-chamber
      const currentDist = current.district ?? 0;
      primaryPeers = all
        .filter(m => m.chamber === chamber && Math.abs((m.district ?? 0) - currentDist) <= 5)
        .sort((a, b) => (a.district ?? 999) - (b.district ?? 999));
      secondaryPeers = [];
      titleText = `Nearby ${primaryLabel} Districts`;
    }

    if (primaryPeers.length <= 1 && secondaryPeers.length === 0) return;

    const describe = m => {
      const clean = GA_LEGISLATOR_URLS[m.id];
      return {
        current: m.id === current.id,
        name: m.name,
        sub: `District ${m.district} · ${m.party || ''}`,
        // countyParam is "&county=…"; on the clean URL it's the only param, so it
        // leads with "?" instead.
        href: clean
          ? basePath + clean.replace(/^\//, '') + countyParam.replace(/^&/, '?')
          : `${basePath}ga-member.html?id=${encodeURIComponent(m.id)}${countyParam}`,
      };
    };

    document.getElementById('sidebarTitle').textContent = titleText;
    document.getElementById('sidebarContent').innerHTML =
      ENTITY_COMMON.renderGroup(primaryPeers,   primaryLabel,   describe) +
      ENTITY_COMMON.renderGroup(secondaryPeers, secondaryLabel, describe);
    document.getElementById('stateSidebar').style.display = 'block';
  }


  // Syncs the active tab to location.hash (pushHistory on a real user click,
  // not on hash-driven restores) so browser Back steps through tab switches
  // instead of always landing back on the default tab.
  function switchTab(tabId, pushHistory = true) {
    const btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
    const panel = document.getElementById(tabId);
    if (!btn || !panel) return false;
    document.querySelectorAll('.tab-panel').forEach(p => p.style.display = 'none');
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('tab-active'));
    panel.style.display = '';
    btn.classList.add('tab-active');
    // Deferred panels load the first time they are actually shown - whether that is a
    // click, a #hash restore or a Back step. The loader is idempotent.
    if (tabId === 'sponsoredLegislation') loadSponsoredLegislation(currentMember);
    if (pushHistory && window.location.hash.slice(1) !== tabId) {
      history.pushState(null, '', '#' + tabId);
    }
    return true;
  }

  window.addEventListener('popstate', () => {
    const wanted = window.location.hash.slice(1);
    if (!(wanted && switchTab(wanted, false))) switchTab(ENTITY_COMMON.defaultTab('curatedBills'), false);
  });

  const CURATED_BILLS_URL = dataRoot(SELECTED_BIENNIUM) + 'curated-ga-bill-votes.json';

  // The published, machine-readable home for these bills and their roll calls is the
  // ga-legislation repo, which archives them per session (bills.{json,csv} + schema)
  // and, unlike the internal asset above, is not destructively replaced at the session
  // rollover. Deliberately the repo ROOT, not a sessions/<biennium> deep link: the
  // curated set is cross-session by design (it currently spans 2023_24 and 2025_26)
  // while publish_ga_bills.py only archives the sessions of the CURRENT biennium, so
  // a slug built from an older bill's session tag would point at a directory that
  // does not exist. The root README and latest.json resolve the live session.
  const CURATED_BILLS_REPO = 'https://github.com/Votega/ga-legislation';

  async function loadCuratedBills(member) {
    const container = document.getElementById('curatedBills');
    const tabBtn = document.querySelector('.tab-btn[data-tab="curatedBills"]');
    if (!container) return;

    let data = {};
    try {
      const res = await fetch(CURATED_BILLS_URL);
      if (res.ok) data = await res.json();   // not-ok: not yet generated
    } catch (err) {
      console.warn('Could not load curated bills:', err);
    }

    const bills = (data && data.bills) || [];

    // Same pattern as In the News: the tab stays hidden until there is something to
    // show, and is removed outright when there is not, so a #curatedBills deep link
    // finds no tab and falls through to the default (see switchTab).
    if (!bills.length) {
      if (tabBtn) tabBtn.remove();
      container.remove();
      return;
    }
    if (tabBtn) tabBtn.hidden = false;

    const chamberKey = member.chamber === 'Senate' ? 'senate' : 'house';

    const VOTE_DISPLAY = {
      'yes':     { label: 'Voted Yes',   cls: 'badge-yes'   },
      'no':      { label: 'Voted No',    cls: 'badge-no'    },
      'abstain': { label: 'Present',     cls: 'badge-other' },
      'other':   { label: 'Not Voting',  cls: 'badge-other' },
    };

    const cards = bills.map(bill => {
      const voteData = (bill.votes || {})[chamberKey];
      const myOption = voteData?.memberVotes?.[member.id];
      const voteInfo = myOption ? VOTE_DISPLAY[myOption] : null;
      const voteBadge = voteInfo
        ? `<span class="bill-vote-badge ${voteInfo.cls}">${voteInfo.label}</span>`
        : `<span class="bill-vote-badge badge-other">${noVoteLabel(member, voteData, bills)}</span>`;

      const statusDate = VoteGA.formatDate(String(bill.statusDate || '').slice(0, 10), { style: 'short' });
      const statusTag = escHtml([bill.status, statusDate].filter(Boolean).join(' · '));
      // summarySource (generate_curated_ga_bills.py): "editor" = written by VoteGA,
      // "ai" = a reviewed AI summary used when no editor summary exists, "caption" =
      // the official caption. AI text is always labeled as AI, with a link to how it's made.
      const aiNote = bill.summarySource === 'ai'
        ? `<div class="bill-summary-note"><span class="summary-badge">AI summary</span> `
          + `Written by AI from the official bill and reviewed by a person. `
          + `<a href="${getBasePath()}about-the-data#ai-bill-summaries">How this works</a></div>`
        : '';
      const summaryHtml = bill.summary
        ? `<div class="bill-summary">${escHtml(bill.summary)}${aiNote}</div>`
        : '';

      // The identifier goes to OUR bill page, as it does on the Sponsored Legislation
      // rows below - the two tabs used to disagree, the same-looking link leaving the
      // site here and staying on it there. legislationId is what ga-bills.html matches
      // on: an identifier is unique only within a biennium, and two of the curated key
      // votes are 2023-24 bills whose numbers belong to different 2025-26 bills.
      // billUrl (legis.ga.gov, the official record) replaced openstatesUrl when the
      // curated data moved off Open States; the fallback keeps a cached page working
      // against either shape.
      const billHref = `${getBasePath()}ga-bills.html?bill=${encodeURIComponent(bill.identifier || '')}`
        + (bill.legislationId ? `&legislationId=${encodeURIComponent(bill.legislationId)}` : '');
      const officialUrl = bill.billUrl || bill.openstatesUrl || '';
      const officialLink = officialUrl
        ? ` <a class="bill-official-link" href="${escHtml(officialUrl)}" target="_blank" rel="noopener">legis.ga.gov &#8599;</a>`
        : '';
      // Was "Full text (PDF) →" down in the footer. Same destination, now the same
      // label and the same place as on Voting History and Sponsored Legislation —
      // three panels that each had their own wording for one link.
      const textLink = bill.fullTextUrl
        ? ` <a class="bill-text-inline" href="${escHtml(bill.fullTextUrl)}" target="_blank" rel="noopener">&#128196; text &#8599;</a>`
        : '';

      return `<div class="bill-card">
        <div class="bill-card-header">
          <span><a class="bill-identifier" href="${escHtml(billHref)}">${escHtml(bill.identifier)}</a>${officialLink}${textLink}</span>
          ${statusTag ? `<span class="bill-status-tag">${statusTag}</span>` : ''}
        </div>
        <div class="bill-title">${escHtml(bill.title)}</div>
        ${summaryHtml}
        <div class="bill-footer">
          ${voteBadge}
          ${buildTallyBar(voteData?.partyTally, { spaced: true, result: voteData?.result })}
        </div>
      </div>`;
    }).join('');

    // Per-block provenance: these bills and roll calls come from this file's own
    // metadata.generatedAt and legis.ga.gov, NOT from the roster stamp at the foot of
    // the page (which stamps the ROSTER's own generatedAt and supplies none of the
    // data in this panel). Omit the dated sentence if the timestamp is missing rather
    // than printing a bare or wrong date.
    const curatedIso  = data.metadata?.generatedAt || null;
    const curatedDate = curatedIso && window.dataStamp
      ? window.dataStamp.formatDate(curatedIso)
      : null;
    const curatedSource = `<p style="font-size:0.78rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">`
      + `Key votes are selected by VoteGA. Bill text, status, and roll calls come from legis.ga.gov`
      + (curatedDate ? `, updated ${escHtml(curatedDate)}`
        + (window.VotegaFreshness ? window.VotegaFreshness.suffix('curated-ga-bill-votes', curatedIso) : '') : '')
      + `, and are published as open data in the `
      + `<a href="${escHtml(CURATED_BILLS_REPO)}" target="_blank" rel="noopener">Votega/ga-legislation</a> repository.</p>`;

    container.innerHTML = `
      <h2>Key Votes <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-secondary);">curated list</small></h2>
      <p style="font-size:0.8rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">This member's votes on a selection of significant Georgia legislation.</p>
      ${curatedSource}
      ${cards}`;
  }

  // -- Sponsored legislation --------------------------------------------------
  // Joined at BUILD time (scripts/build_sponsorship_slices.py) on
  // sponsors[].legisGaGovId == member.legisGaGovId. That is the collision-proof
  // legis.ga.gov identity (see CLAUDE.md), so the join needs no name matching: every
  // sitting member carries one, 245 of 247 join to at least one bill, and no sponsor
  // id in ga-bills.json fails to resolve against the roster.
  //
  // This panel used to do that join here, in the browser, out of the whole 6.9MB
  // ga-bills.json - ~600x the bytes the median member's rows occupy, on a file
  // CLAUDE.md already names as a bandwidth ceiling. It now fetches the same two
  // artifacts the voting-history panel does: a small shared index and this member's
  // own ~12KB slice. ga-bills.json is untouched; ga-bills.html still needs all of it.
  const SPON_BASE  = getBasePath();
  const SPON_INDEX_URL = dataRoot(SELECTED_BIENNIUM) + 'ga-sponsorship-index.json';
  const sponSliceUrl = gid => `${dataRoot(SELECTED_BIENNIUM)}ga-sponsorship/${encodeURIComponent(gid)}.json`;

  // Positions in a slice row. Rows are positional arrays rather than objects
  // because the field names would otherwise repeat on all ~33k sponsorship records
  // the slice set covers; `statuses` is the slice's own intern table for the long,
  // recurring status strings. Keep in step with compact_row() in the build script.
  const R_ID = 0, R_TITLE = 1, R_STATUS = 2, R_DATE = 3, R_LEGIS = 4, R_DOC = 5;

  // The index is tiny (~4KB) and is wanted in two places - here, and at render time
  // to decide whether the tab appears at all - so fetch it at most once per page.
  // { "<legisGaGovId>": [nPrimary, nCoSponsor, nSenateSponsor, nHouseSponsor] }; frozen
  // indexes from before the last two carry only the first pair.
  let sponCounts = null;
  const loadSponsorshipIndex = ENTITY_COMMON.sponsorshipIndexLoader(SPON_INDEX_URL,
    idx => { sponCounts = idx?.members || null; });

  // Whether to render the Sponsored Legislation tab at all. 2 of 247 sitting members
  // sponsor nothing, and the tab used to be shown for them anyway - unavoidably, when
  // answering the question meant fetching 6.9MB we were deliberately deferring. The
  // index's count map answers it for ~4KB, before the tab bar is built, so those two
  // get no tab instead of a tab that only apologises. Fails OPEN: with no index (not
  // yet generated, fetch blocked), show the tab and let the panel speak for itself.
  function hasSponsorships(member) {
    if (!member?.legisGaGovId) return false;
    if (!sponCounts) return true;
    const c = sponCounts[String(member.legisGaGovId)];
    return Array.isArray(c) && c.some(n => n > 0);
  }

  // Same reasoning as CURATED_BILLS_REPO above: the published, archived home for
  // these bills is the sibling repo, not the build artifact we happen to fetch.
  const GA_BILLS_REPO = 'https://github.com/Votega/ga-legislation';

  // Rows shown per list before "Show all". A median member primary-sponsors 20 bills
  // and the heaviest co-sponsor lists run past 290, so an uncapped render would push
  // everything below it out of reach.
  const SPON_INITIAL = 10;

  // Even at ~12KB the slice is only fetched when someone actually opens this tab, and
  // only once: a visitor who never leaves Key Votes still pays nothing for it.
  let sponsoredLoaded = false;

  async function loadSponsoredLegislation(member) {
    const container = document.getElementById('sponsoredLegislation');
    if (!container || !member || !member.legisGaGovId || sponsoredLoaded) return;
    sponsoredLoaded = true;
    container.innerHTML = '<p style="font-size:0.875rem;color:var(--color-text-secondary);">Loading sponsored legislation…</p>';

    let data, slice;
    try {
      // In parallel: the shared index (usually already resolved - the tab-visibility
      // check above asked for it at render time) and this member's slice.
      const [idx, sliceRes] = await Promise.all([
        loadSponsorshipIndex(), fetch(sponSliceUrl(member.legisGaGovId)),
      ]);
      if (!idx) throw new Error('index unavailable');
      // The build script writes a slice only for a member who sponsors something, so
      // a 404/410 is the real "this member sponsored nothing" answer - an empty state,
      // not an error. Any other failure tells us nothing about the member.
      if (sliceRes.status === 404 || sliceRes.status === 410) {
        slice = { statuses: [], sessions: {} };
      } else if (sliceRes.ok) {
        slice = await sliceRes.json();
      } else {
        throw new Error(`HTTP ${sliceRes.status}`);
      }
      data = idx;
    } catch (err) {
      console.warn('Could not load sponsored legislation:', err);
      // A failed fetch and an empty sponsorship record are different claims, and only
      // one of them is about the member. Say which this is, and let a later tab visit
      // retry rather than leaving the panel stuck on a transient error.
      sponsoredLoaded = false;
      container.innerHTML = `<h2>Sponsored Legislation</h2>
        <p style="color:var(--color-text-secondary);font-size:0.875rem;">We couldn’t load the bill file just now — this is a temporary problem on our end, not a sign that this member has sponsored nothing. Please reload the page to try again.</p>`;
      return;
    }

    const sessionNames = {};
    const sessionDocSeg = {};
    const order = [];
    (data.metadata?.sessions || []).forEach(sn => {
      if (sn.id) {
        sessionNames[sn.id] = sn.name || sn.id;
        if (sn.docSegment) sessionDocSeg[sn.id] = sn.docSegment;
        order.push(sn.id);
      }
    });

    // The split by role (introduced it, signed on to it, or sponsored it in the other
    // chamber) and the per-session grouping are both precomputed in the slice, so this
    // is a rename rather than the old full-file scan. Keeping the roles apart still
    // matters: they say very different things about a legislator, and the co-sponsor
    // list is an order of magnitude the longer.
    const statuses = slice.statuses || [];
    const primary = {}, cosponsored = {}, senateSponsor = {}, houseSponsor = {};
    for (const [sid, buckets] of Object.entries(slice.sessions || {})) {
      if (buckets.p?.length) primary[sid] = buckets.p;
      if (buckets.c?.length) cosponsored[sid] = buckets.c;
      if (buckets.ss?.length) senateSponsor[sid] = buckets.ss;
      if (buckets.hs?.length) houseSponsor[sid] = buckets.hs;
    }

    // Most recent action first; the identifier breaks the many ties, so the order is
    // stable across refreshes instead of inheriting the file's.
    const byRecency = (a, b) =>
      String(b[R_DATE] || '').localeCompare(String(a[R_DATE] || '')) ||
      String(a[R_ID] || '').localeCompare(String(b[R_ID] || ''));

    const fmtDay = iso => VoteGA.formatDate(String(iso || '').slice(0, 10), { style: 'short' });

    function itemHtml(row, hidden, sid) {
      // ?bill=<identifier> is the deep-link form jumpToBillFromURL() on ga-bills.html
      // handles: it clears the default filters, pages to the bill and opens its card.
      // legislationId rides along so the match is on the bill's own id rather than an
      // identifier string, which is only unique within a biennium.
      const href = `${SPON_BASE}ga-bills.html?bill=${encodeURIComponent(row[R_ID] || '')}`
        + (row[R_LEGIS] ? `&legislationId=${encodeURIComponent(row[R_LEGIS])}` : '');
      const status = statuses[row[R_STATUS]] || '';
      const meta = [status, fmtDay(row[R_DATE])].filter(Boolean).join(' · ');
      // The official legis.ga.gov record stays one click away, as on the Key Votes
      // cards above. Rebuilt from legislationId - every bill's billUrl is this URL
      // with that number on the end, so the slice stores the number (see the build
      // script) instead of repeating the prefix on every row.
      const official = row[R_LEGIS]
        ? ` <a class="spon-official" href="https://www.legis.ga.gov/legislation/${encodeURIComponent(row[R_LEGIS])}" target="_blank" rel="noopener">legis.ga.gov ↗</a>`
        : '';
      // The bill text itself, direct. Without it, reading a bill this member
      // sponsored costs a hop through ga-bills.html purely to reach the same PDF.
      // Rebuilt the same way: per-session segment from the index, document id from
      // the row (see split_text_url in the build script).
      const docSeg = sessionDocSeg[sid];
      const text = (docSeg && row[R_DOC])
        ? ` <a class="spon-text" href="https://www.legis.ga.gov/api/legislation/document/${encodeURIComponent(docSeg)}/${encodeURIComponent(row[R_DOC])}" target="_blank" rel="noopener">&#128196; text &#8599;</a>`
        : '';
      return `<li class="spon-item${hidden ? ' spon-hidden' : ''}">
          <a class="spon-id" href="${escHtml(href)}">${escHtml(row[R_ID] || '')}</a>
          <span class="spon-title">${escHtml(row[R_TITLE] || '')}</span>${official}${text}
          ${meta ? `<div class="spon-meta">${escHtml(meta)}</div>` : ''}
        </li>`;
    }

    // Every row goes into the DOM up front and the ones past the cap are hidden with a
    // class, so "Show all" only has to drop the clamp: no re-render and no scroll
    // jump. The heaviest list is ~290 bills, far short of the ~5,000 nodes that forced
    // the voting table into real paging.
    let listSeq = 0;
    function listHtml(bills, sid) {
      return ENTITY_COMMON.listHtml([...bills].sort(byRecency), {
        key: 'sponList' + (++listSeq), initial: SPON_INITIAL, listClass: 'spon-list',
        renderItem: (b, hidden) => itemHtml(b, hidden, sid),
      });
    }

    function groupHtml(label, note, bucket) {
      // metadata.sessions order first, then any session tag it does not cover.
      const ids = order.filter(sid => bucket[sid]);
      Object.keys(bucket).forEach(sid => { if (!ids.includes(sid)) ids.push(sid); });
      if (!ids.length) return '';
      const total = ids.reduce((n, sid) => n + bucket[sid].length, 0);
      // The per-session heading is only worth the space once this member's bills
      // actually span more than one session of the biennium.
      const body = ids.map(sid => {
        const head = ids.length > 1
          ? `<h4 class="spon-session">${escHtml(sessionNames[sid] || sid)} <span>(${bucket[sid].length})</span></h4>`
          : '';
        return head + listHtml(bucket[sid], sid);
      }).join('');
      return `<div class="spon-group">
          <h3 class="spon-group-head">${escHtml(label)} <span>${total}</span></h3>
          <p class="spon-group-note">${escHtml(note)}</p>
          ${body}
        </div>`;
    }

    const groups =
      groupHtml('Primary sponsor', 'Bills and resolutions this member introduced.', primary) +
      groupHtml('Co-sponsor', 'Measures this member signed on to after introduction.', cosponsored) +
      groupHtml('Senate sponsor', 'House measures this member sponsored in the Senate.', senateSponsor) +
      groupHtml('House sponsor', 'Senate measures this member sponsored in the House.', houseSponsor);

    // Per-block provenance from the BILL file's own generatedAt - not the roster stamp
    // at the foot of the page, which supplies none of the data in this panel. Omit the
    // dated clause rather than printing a bare or wrong date.
    const billsIso  = data.metadata?.generatedAt || null;
    const billsDate = billsIso && window.dataStamp ? window.dataStamp.formatDate(billsIso) : null;
    const sourceLine = `<p style="font-size:0.78rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">`
      + `Sponsorship comes from legis.ga.gov`
      + (billsDate ? `, updated ${escHtml(billsDate)}`
      + (window.VotegaFreshness ? window.VotegaFreshness.suffix('ga-bills', billsIso) : '') : '')
      + `, and is published as open data in the `
      + `<a href="${escHtml(GA_BILLS_REPO)}" target="_blank" rel="noopener">Votega/ga-legislation</a> repository.</p>`;

    const biennium = data.metadata?.biennium || '';

    container.innerHTML = `
      <h2>Sponsored Legislation${biennium ? ` <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-secondary);">${escHtml(biennium)}</small>` : ''}</h2>
      ${groups
        ? `<p style="font-size:0.8rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">Bills and resolutions this member sponsored or co-sponsored in the ${escHtml(biennium || 'current')} General Assembly, including any special session.</p>
           ${sourceLine}
           ${groups}`
        : `<p style="font-size:0.875rem;color:var(--color-text-secondary);">No sponsored or co-sponsored legislation is recorded for this member in the ${escHtml(biennium || 'current')} General Assembly.</p>
           ${sourceLine}`}`;

    // Delegated so one listener covers every list, and so it survives the innerHTML
    // above (the container node itself does not change).
    container.addEventListener('click', ev => {
      const btn = ev.target.closest('[data-spon-more]');
      if (!btn) return;
      const list = document.getElementById(btn.getAttribute('data-spon-more'));
      if (list) list.querySelectorAll('.spon-hidden').forEach(li => li.classList.remove('spon-hidden'));
      btn.remove();
    });
  }

  // Chamber a passage vote belongs to, derived from its motion text.
  // SOAP voteIds are '<rollCallId>-<billId>': one floor vote on a bundled calendar
  // fans out into a record per bill with identical tallies. Score per physical roll
  // call (mirrors rollcall_key in scripts/generate_party_unity.py).
  function rollCallKey(voteId) {
    return String(voteId).split('-')[0];
  }

  // Mirrors vote_chamber() in scripts/generate_party_unity.py and event_chamber() in
  // scripts/lib/ga_voters.py — keep all three in step.
  function voteChamber(meta) {
    // Authoritative when present: generate_ga_votes_soap.py records the Branch it
    // fetched the roll call from. Only older records need the inference below.
    if (meta && meta.chamber) return meta.chamber;

    const mt = (meta && meta.motionText) || '';
    // Reading the chamber off the motion text is only possible for the "agree to"
    // family, and there it is INVERTED: the motion names whose work is being accepted,
    // so the chamber voting is the other one. "Agree to Senate Substitute" is a House
    // vote; "AGREE TO HOUSE SUBSTITUTE" is a Senate one. Taking the named chamber at
    // face value mis-filed 136 of 270 such roll calls and, being case-sensitive, left
    // the other 134 (the upper-case Senate motions) with no chamber at all.
    const m = /\b(?:agree|concur)\w*\b(.*)$/i.exec(mt);
    if (m) {
      const rest = m[1].toLowerCase();
      const h = rest.indexOf('house'), sen = rest.indexOf('senate');
      // The FIRST chamber named after "agree to" owns the text being adopted; whoever
      // amended it later ("...as Amended by House") does not change who is voting.
      if (h >= 0 && (sen < 0 || h < sen)) return 'Senate';
      if (sen >= 0) return 'House of Representatives';
    }
    // Anything else (PASSAGE, Local Calendar, ADOPT, a conference report) carries no
    // chamber signal. Return unknown rather than guessing: callers treat '' as "do not
    // filter", which keeps a real vote in the member's own-chamber stats.
    return '';
  }

  // Voting participation: share of the member's OWN-chamber passage roll calls
  // on which they cast a Yea or Nay. "Other" (absent, excused, not voting,
  // present) counts against participation. Roll calls are de-duplicated by
  // vote ID so a member with duplicated source rows is not double-counted.
  // Presiding officers (e.g. the Speaker) vote only to break ties by custom,
  // so a near-zero rate on a full slate is labeled as such rather than shown
  // as a misleadingly low percentage.
  function buildParticipationSummary(memberVotes, votesIndex, memberChamber, incomplete) {
    const seen = new Map();
    for (const { voteId, vote } of memberVotes) {
      const vc = voteChamber(votesIndex[voteId]);
      if (memberChamber && vc && vc !== memberChamber) continue; // own chamber only
      const rc = rollCallKey(voteId);
      if (!seen.has(rc)) seen.set(rc, vote);
    }

    const total = seen.size;
    if (total === 0) return '';

    let voted = 0;
    for (const v of seen.values()) if (v === 'Yea' || v === 'Nay') voted++;
    const rate = Math.round(voted / total * 100);

    const methodology = 'Share of recorded passage-vote roll calls in this member’s chamber on which they cast a Yea or Nay. “Other” which includes, absences, excused absences, and abstentions, counts against this figure. Excludes committee and procedural votes.'
      + (incomplete ? ' Based on the partial session data noted above, so this figure may shift as more bills are fetched.' : '');

    // Presiding-officer heuristic: essentially never casts a Yea/Nay despite a
    // near-full slate of roll calls (the Speaker of the House does not vote on
    // ordinary passage votes).
    if (total >= 50 && voted <= 3) {
      return `
        <div class="participation-box">
          <div class="participation-head">Voting Participation</div>
          <div class="participation-figure">Presiding officer</div>
          <div class="participation-note">By custom, a presiding officer votes only to break ties or on select matters. This member cast a recorded Yea or Nay on ${voted} of ${total} passage votes. Expected for this role, not a measure of attendance.</div>
        </div>`;
    }

    return `
      <div class="participation-box">
        <div class="participation-head">Voting Participation</div>
        <div class="participation-figure">${rate}% <span class="participation-frac">(${voted} of ${total} passage votes)</span></div>
        <div class="participation-note">${methodology}</div>
      </div>`;
  }

  // Build a per-roll-call party tally from EVERY member's votes, so we can
  // later ask "what was this member's own party's majority position on this
  // roll call?" One linear pass over the already-loaded vote data; no extra
  // fetch. De-duplicated per member as a defensive measure (the generator
  // already enforces this, so it's normally a no-op).
  // Party voting alignment: share of this member's own recorded Yea/Nay
  // votes that matched their own party's majority position on that same
  // roll call. Only counted when the party had a clear (non-tied) majority
  // and at least one OTHER same-party member also voted — otherwise a
  // lone party member would trivially "match" their own vote 100% of the
  // time. Independent of chamber control; a member can have a high loyalty
  // score whether their party holds the majority or the minority.
  // Last name of a member, folded to match scripts/lib/ga_voters.py surname_key:
  // lowercased, punctuation and a trailing generational suffix stripped, last
  // token kept. Used only to detect surname collisions within a chamber.
  function surnameKey(name) {
    const n = (name || '').toLowerCase().replace(/[.,]/g, '')
      .replace(/\b(jr|sr|ii|iii|iv|v)\b\.?\s*$/,'').trim();
    const parts = n.split(/\s+/).filter(Boolean);
    return parts.length ? parts[parts.length - 1] : '';
  }

  // Returns { html, suppressed }. `suppressed` is true when this member is a
  // surname-collision casualty whose party-alignment figure we refuse to show
  // (see the guard below) — the caller uses it to also drop the "ranks among
  // other legislators" link, since the ranking those profiles would point at is
  // built from the same broken figure.
  function buildPartyLoyaltySummary(memberVotes, votesIndex, memberChamber, member, partyVoteIndex, incomplete, allMembers) {
    if (!member.party) return { html: '', suppressed: false };

    const seen = new Map();
    for (const { voteId, vote } of memberVotes) {
      if (vote !== 'Yea' && vote !== 'Nay') continue;
      const vc = voteChamber(votesIndex[voteId]);
      if (memberChamber && vc && vc !== memberChamber) continue;
      const rc = rollCallKey(voteId);
      if (!seen.has(rc)) seen.set(rc, vote);
    }

    const otherParty = member.party === 'Democratic' ? 'Republican' : member.party === 'Republican' ? 'Democratic' : null;

    let aligned = 0, considered = 0;
    for (const [voteId, vote] of seen) {
      const entry = partyVoteIndex.get(voteId);
      const tally = entry && entry.tally;
      const own = tally && tally[member.party];
      const opp = otherParty && tally && tally[otherParty];
      if (!own || !opp) continue;
      if (own.yea + own.nay < 2 || own.yea === own.nay) continue; // no other same-party voter, or a tie
      if (opp.yea + opp.nay === 0 || opp.yea === opp.nay) continue; // opposing caucus has no clear majority
      const ownDir = own.yea > own.nay ? 'Yea' : 'Nay';
      const oppDir = opp.yea > opp.nay ? 'Yea' : 'Nay';
      if (ownDir === oppDir) continue; // both caucuses agreed — not a party-line vote, skip

      considered++;
      if (vote === ownDir) aligned++;
    }

    // Guard against a misleading figure for surname-collision members. Georgia's
    // roll calls identify a voter by bare surname with no id exactly when that
    // surname is shared by another member of the same chamber, and our matcher
    // can only attribute such a row when everyone of that surname voted alike
    // (see scripts/lib/ga_voters.py, assign_remaining_by_surname). Party-line
    // votes are, by definition, the ones where members split — so when those
    // rows arrive as bare surnames, almost every contested vote goes unmatched
    // for the whole surname group, leaving a handful that are themselves biased
    // toward the cross-party votes that happened to be unanimous within the
    // group. That produced figures like "0% (0 of 1 votes)". We only suppress
    // when BOTH signals hold: the member shares a surname with a chamber
    // colleague AND we matched only a small share of the chamber's party-line
    // calls. Surname-collision members whose rows do carry ids (or full names)
    // keep near-complete coverage and are left untouched, as are resigned or
    // partial-term members, whose smaller samples are real rather than broken.
    //
    // This runs BEFORE the considered===0 return so the worst cases — where the
    // collision has swallowed the member's entire contested record, leaving zero
    // usable party-line votes (e.g. both Andersons) — still get the note rather
    // than a silent blank.
    const chamber = memberChamber || member.chamber;
    const myKey = surnameKey(member.name);
    const hasSurnameTwin = myKey && Array.isArray(allMembers) && allMembers.some(o =>
      o && o.id !== member.id && (o.chamber || '') === (chamber || '') && surnameKey(o.name) === myKey);

    if (hasSurnameTwin) {
      let chamberPartyLine = 0;
      for (const [rc, { tally, voteId }] of partyVoteIndex) {
        const vc = voteChamber(votesIndex[voteId]);
        if (chamber && vc && vc !== chamber) continue;
        const dem = tally['Democratic'], rep = tally['Republican'];
        if (!dem || !rep) continue;
        if (dem.yea + dem.nay < 2 || dem.yea === dem.nay) continue;
        if (rep.yea + rep.nay === 0 || rep.yea === rep.nay) continue;
        if ((dem.yea > dem.nay) === (rep.yea > rep.nay)) continue; // caucuses agreed
        chamberPartyLine++;
      }
      if (chamberPartyLine > 0 && considered < chamberPartyLine * 0.5) {
        const note = `Not shown: this member shares a surname with another member of their chamber, and Georgia's roll calls identify such voters by surname alone, so our record misses most of their contested, party-line votes — too few remain to produce a meaningful figure`
          + (incomplete ? '. The partial session data noted above compounds this.' : '.');
        return { html: `
      <div class="participation-box" style="border-left-color:var(--color-text-muted);">
        <div class="participation-head">Party Voting Alignment</div>
        <div class="participation-note">${note}</div>
      </div>`, suppressed: true };
      }
    }

    if (considered === 0) return { html: '', suppressed: false };

    const rate = Math.round(aligned / considered * 100);
    const accent = member.party === 'Democratic' ? 'var(--color-party-d-text)' : member.party === 'Republican' ? 'var(--color-party-r-text)' : 'var(--color-party-i-text)';
    const methodology = `Share of this member's votes on <strong>party-line roll calls</strong>. Where a majority of ${escHtml(member.party)}s voted opposite a majority of the other party that matched their own caucus's position. Excludes votes where both parties largely agreed, so this reflects behavior specifically on contested, partisan votes.`
      + (incomplete ? ' Based on the partial session data noted above, so this figure may shift as more bills are fetched.' : '');

    return { html: `
      <div class="participation-box" style="border-left-color:${accent};">
        <div class="participation-head">Party Voting Alignment</div>
        <div class="participation-figure">${rate}% <span class="participation-frac">(${aligned} of ${considered} votes)</span></div>
        <div class="participation-note">${methodology}</div>
      </div>`, suppressed: false };
  }

  async function loadVotingHistory(member, allMembers) {
    const container = document.getElementById('votingHistory');
    if (!member.id || !container) return;

    // Per-entity data slices (build_member_votes_slices.py): a page fetches the
    // shared vote index (metadata + voteIds + votes, each with a precomputed
    // partyTally) plus just THIS member's ~14KB compact slice — instead of the
    // whole ~3.7MB ga-member-votes.json with every member's votes. The slice name
    // mirrors member_slug() in that script: id → [^a-zA-Z0-9]+ collapsed to '-'.
    const base       = getBasePath();
    const scorecardTargets = await findScorecardTargets();
    const INDEX_URL  = dataRoot(SELECTED_BIENNIUM) + 'ga-votes-index.json';
    const SLICE_URL  = dataRoot(SELECTED_BIENNIUM) + 'ga-votes/'
      + member.id.replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-+|-+$/g, '') + '.json';
    try {
      const [idxRes, sliceRes] = await Promise.all([fetch(INDEX_URL), fetch(SLICE_URL)]);
      if (!idxRes.ok) return; // silently skip if the shared index isn't generated yet

      const data = await idxRes.json();   // { metadata, voteIds, votes(+partyTally) }
      const ids  = data.voteIds || [];
      const CODE = { Y: 'Yea', N: 'Nay', NV: 'Not Voting', P: 'Present', A: 'Absent', E: 'Excused', O: 'Other' };
      // Decode only this member's compact { index: code } slice into the legacy
      // [{ voteId, vote }] shape the rest of this function expects.
      // An absent slice and a failed slice fetch mean different things, and only one
      // of them licenses the "no voting record" claim below. build_member_votes_slices.py
      // writes a file only for members who appear in memberVotes, so 404/410 really is
      // "this member has no roll calls in our data". Any other failure — a 5xx, an edge
      // hiccup, a truncated or invalid body — tells us nothing about the member, and
      // reporting it as "no voting record" asserts as fact something we don't know: a
      // legislator with a full record would render as having none. Separate the two.
      const memberVotes = [];
      let sliceFailed = false;
      if (sliceRes.ok) {
        try {
          const compact = (await sliceRes.json()).compact || {};
          for (const i in compact) memberVotes.push({ voteId: ids[+i], vote: CODE[compact[i]] || compact[i] });
        } catch (err) {
          console.warn('Could not parse vote slice:', err);
          sliceFailed = true;
        }
      } else if (sliceRes.status !== 404 && sliceRes.status !== 410) {
        console.warn('Vote slice fetch failed:', sliceRes.status, SLICE_URL);
        sliceFailed = true;
      }
      if (sliceFailed) {
        container.innerHTML = `<h2>Voting History</h2><p style="color:var(--color-text-secondary);font-size:0.875rem;">We couldn’t load this member’s voting record just now — this is a temporary problem on our end, not a sign that they have no record. Please reload the page to try again.</p>`;
        return;
      }
      if (memberVotes.length === 0) {
        container.innerHTML = '<h2>Voting History</h2><p style="color:var(--color-text-secondary);font-size:0.875rem;">No voting record found for this member in our data for this General Assembly. Our vote-matching data has known gaps for a small number of legislators — if you believe this is incorrect, check the member\'s official legis.ga.gov page.</p>';
        return;
      }

      const votesIndex = data.votes || {};
      // Prefer the biennium label (the whole General Assembly, incl. any special
      // session); fall back to the legacy single sessionName.
      const session    = data.metadata?.biennium || data.metadata?.sessionName || '';
      const sessionNames = {};
      (data.metadata?.sessions || []).forEach(s => { if (s.id) sessionNames[s.id] = s.name || s.id; });
      const activeSession = data.metadata?.activeSession || '';
      // Coverage-gap flag. The current legis.ga.gov producer fetches every published
      // roll call and sets no paginationComplete flag, so this stays false. Only the
      // archived Open States fallback (scripts/archive/generate_ga_votes_data.py) sets
      // it, to false when its quota-bounded sweep stopped short; the guard is kept so
      // that fallback still shows the caveat. See docs/data-schemas.md.
      const incomplete = data.metadata?.paginationComplete === false;
      const incompleteNote = incomplete
        ? '<p style="font-size:0.78rem;color:var(--color-warning);background:var(--color-warning-tint);border:1px solid var(--color-warning-line);border-radius:6px;padding:0.5rem 0.75rem;margin:0 0 0.75rem 0;">Note: our roll-call record covers most, but not all, of the regular session\'s bills, so some passage votes are missing. The participation, party-alignment, and chart figures below are based on the votes we have and may understate a member\'s totals.</p>'
        : '';

      // Sort most recent first
      const sorted = [...memberVotes].sort((a, b) => {
        const da = (votesIndex[a.voteId] || {}).date || '';
        const db = (votesIndex[b.voteId] || {}).date || '';
        return db.localeCompare(da);
      });


      // Party-line positions are precomputed at build time (partyTally per vote in
      // the shared index), so loyalty no longer needs every member's votes here.
      const partyVoteIndex = new Map();
      for (const vid in votesIndex) {
        const rc = rollCallKey(vid);
        if (votesIndex[vid].partyTally && !partyVoteIndex.has(rc)) partyVoteIndex.set(rc, { tally: votesIndex[vid].partyTally, voteId: vid });
      }

      // Rows, the chart, the filter row, the paging footer and the control wiring
      // all come from VotegaVotesTable (assets/scripts/votega-votes-table.js), which
      // the federal legislator page uses too — those pieces had drifted into two
      // diverging copies. What stays here is what is genuinely GA's: sessions,
      // participation, party loyalty, the scorecard link and the panel layout.
      const VT = window.VotegaVotesTable;

      // GA's per-row additions, the same pair the Key Votes and Sponsored
      // Legislation panels carry: the official record, and the bill text itself.
      //
      // This replaces a `meta.textUrl` link that could never render — the roll-call
      // index has never had that field, so the link was dead from the day it was
      // written. The document id now rides on each vote and the per-session URL
      // segment on the index metadata (see bill_text_documents in
      // build_member_votes_slices.py), which is the same shape the sponsorship
      // slices use.
      const docSegments = data.metadata?.docSegments || {};
      const billTextUrl = meta => {
        // billSession: a roll call held in a later session on an earlier bill.
        const seg = docSegments[meta.billSession || meta.session];
        return (seg && meta.doc)
          ? `https://www.legis.ga.gov/api/legislation/document/${encodeURIComponent(seg)}/${encodeURIComponent(meta.doc)}`
          : '';
      };
      // legislationId is the tail of billUrl, so the internal link needs no new
      // field. Matching on it rather than the bill number matters: an identifier
      // is unique only within a biennium.
      const legisIdOf = meta => {
        const m = /\/legislation\/(\d+)\s*$/.exec(meta.billUrl || '');
        return m ? m[1] : '';
      };
      const billLinkCell = (meta, bill) => {
        if (!meta.bill) return bill;
        const legisId = legisIdOf(meta);
        const href = `${base}ga-bills.html?bill=${encodeURIComponent(meta.bill)}`
          + (legisId ? `&legislationId=${encodeURIComponent(legisId)}` : '');
        return `<a href="${escHtml(href)}">${bill}</a>`;
      };
      const billLinksCell = meta => {
        const official = meta.billUrl
          ? ` <a class="vh-link" href="${escHtml(meta.billUrl)}" target="_blank" rel="noopener">legis.ga.gov &#8599;</a>`
          : '';
        const url = billTextUrl(meta);
        const text = url
          ? ` <a class="vh-link" href="${escHtml(url)}" target="_blank" rel="noopener">&#128196; text &#8599;</a>`
          : '';
        return official + text;
      };
      const ROW_OPTS = { showMotion: true, billLink: billLinkCell, cell: billLinksCell };
      const renderRows = list => VT.rowsHtml(list, votesIndex, ROW_OPTS);

      // Progressive disclosure: the table opens at PAGE_INITIAL rows and grows by
      // PAGE_STEP, because a member has ~1,100 roll calls in a regular session
      // (~1,350 across the biennium) and rendering all of them on tab open is
      // ~5,000 DOM nodes and an unusable scroll. Both constants, the matcher and
      // the footer markup live in the shared module.
      const PAGE_INITIAL = VT.PAGE_INITIAL;
      const PAGE_STEP    = VT.PAGE_STEP;

      // sessionId (or the selection key for an ungrouped table) -> rows shown.
      const offsets = new Map();
      let filter = { q: '', vote: 'all' };

      const filterActive = () => VT.isFiltered(filter);
      const matchesFilter = entry => VT.makeMatcher(filter, votesIndex)(entry);

      const tableFor = (list, sid) => {
        if (!list.length) return VT.noMatchHtml();
        const shown = Math.min(offsets.get(sid) || PAGE_INITIAL, list.length);
        return VT.tableHtml(list, votesIndex, Object.assign({ key: sid, shown }, ROW_OPTS))
          + VT.footHtml({ key: sid, total: list.length, shown, filtered: filterActive(), pageStep: PAGE_STEP });
      };

      // Group the member's votes by session. A biennium can hold a regular session
      // plus special sessions; when more than one is present the view is filterable
      // (and defaults to the active session, which is the record a visitor usually
      // wants and is far the smaller list — a median member has ~1,350 votes across
      // the biennium but only ~240 in the current special session).
      const bySession = {};
      for (const mv of sorted) {
        const sid = (votesIndex[mv.voteId] || {}).session || activeSession || 'unknown';
        (bySession[sid] || (bySession[sid] = [])).push(mv);
      }
      const order = (data.metadata?.sessions || []).map(s => s.id).filter(id => bySession[id]);
      Object.keys(bySession).forEach(id => { if (!order.includes(id)) order.push(id); });
      const multiSession = order.length > 1;

      // ?session=<id> deep-links a specific session; ?session=all the whole biennium.
      // An unknown or absent value falls back to the active session, then to whatever
      // single session exists. Mirrors the filter on ga-bills.html.
      const SESSION_ALL = 'all';
      let selected = activeSession;
      try {
        const q = new URLSearchParams(window.location.search).get('session');
        if (q === SESSION_ALL || (q && bySession[q])) selected = q;
      } catch (err) { /* no URLSearchParams support: keep the default */ }
      if (selected !== SESSION_ALL && !bySession[selected]) selected = order[0] || SESSION_ALL;
      if (!multiSession) selected = order[0] || SESSION_ALL;

      const listFor = sel => (sel === SESSION_ALL ? sorted : (bySession[sel] || []));

      // Everything below is recomputed per selection: a participation or alignment
      // figure describing the whole biennium, sitting directly above a table showing
      // one session, reads as that session's figure. The scorecard RANKING is
      // biennium-wide either way (ga-party-unity.json has no session dimension), so
      // its link says so when a single session is in view.
      function panelFor(sel) {
        const list = listFor(sel);
        let yeaCount = 0, nayCount = 0, otherCount = 0;
        for (const { vote } of list) {
          if (vote === 'Yea') yeaCount++;
          else if (vote === 'Nay') nayCount++;
          else otherCount++;
        }
        const chartHtml = VT.chartHtml(yeaCount, nayCount, otherCount, list.length);
        const participationHtml = buildParticipationSummary(list, votesIndex, member.chamber, incomplete);
        const partyLoyalty = buildPartyLoyaltySummary(list, votesIndex, member.chamber, member, partyVoteIndex, incomplete, allMembers);
        const partyLoyaltyHtml = partyLoyalty.html;

        // Turn this member's own alignment/participation figures into a gateway to the
        // full ranking: the scorecard opens scrolled to and highlighting this member.
        // Withheld for surname-collision members: the ranking is built from the same
        // broken party-alignment figure the note above explains we won't show, so
        // pointing there would just surface it in another place.
        const scopeNote = (multiSession && sel !== SESSION_ALL)
          ? ' <span style="color:var(--color-text-secondary);">(ranked across the full ' + escHtml(session || 'biennium') + ')</span>'
          : '';
        const scorecardLink = ((participationHtml || partyLoyaltyHtml) && !partyLoyalty.suppressed && scorecardTargets.length)
          ? `<p style="margin:0.35rem 0 1rem 0;font-size:0.85rem;">
               ${scorecardTargets.map(t => t.tag === 'current'
                   ? `<a href="${getBasePath()}ga-party-unity.html#${encodeURIComponent(member.id)}">See how this ranks among other GA legislators&nbsp;&rarr;</a>${scopeNote}`
                   : `<a href="${getBasePath()}ga-party-unity.html${t.param}#${encodeURIComponent(member.id)}">${IS_LIVE ? 'See the final ' + escHtml(t.label) + ' scorecard' : 'See how this ranked among other GA legislators in ' + escHtml(t.label)}&nbsp;&rarr;</a>`
                 ).join('<br>')}
             </p>`
          : '';

        // Filtering narrows the TABLE only. Participation, party alignment and the
        // chart above stay computed over the whole selection (`list`), because a
        // figure that silently re-based itself on "bills matching 'school'" would
        // read as this member's record. Say so on screen whenever a filter is on.
        const statScopeNote = `<p id="gaVotesScopeNote" style="display:none;font-size:0.78rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">`
          + `Figures above cover all ${list.length} vote${list.length === 1 ? '' : 's'} in this view, not the filtered list.</p>`;

        const filterRow = VT.filterRowHtml({ searchId: 'gaVoteSearch', voteId: 'gaVoteResult' });

        return `
          ${(participationHtml || partyLoyaltyHtml) ? `
          <div style="display:flex;gap:0.75rem;flex-wrap:wrap;">
            ${participationHtml ? `<div style="flex:1;min-width:240px;">${participationHtml}</div>` : ''}
            ${partyLoyaltyHtml  ? `<div style="flex:1;min-width:240px;">${partyLoyaltyHtml}</div>`  : ''}
          </div>` : ''}
          ${scorecardLink}
          ${chartHtml}
          ${statScopeNote}
          ${filterRow}
          <div id="gaVotesTables">${tablesHtml(sel)}</div>`;
      }

      // The filtered rows behind one table. Keyed the same way the table is: by
      // session id in the grouped all-sessions view, by the selection otherwise.
      function tableList(sid, sel) {
        const source = (sel === SESSION_ALL && multiSession) ? (bySession[sid] || []) : listFor(sel);
        return source.filter(matchesFilter);
      }

      function tablesHtml(sel) {
        if (sel === SESSION_ALL && multiSession) {
          return order.map(sid => {
            const shown = tableList(sid, sel);
            const total = (bySession[sid] || []).length;
            const count = filterActive()
              ? `${shown.length} of ${total} vote${total === 1 ? '' : 's'}`
              : `${total} vote${total === 1 ? '' : 's'}`;
            return `<h3 style="font-size:0.95rem;margin:1.1rem 0 0.4rem 0;">${escHtml(sessionNames[sid] || sid)}` +
              ` <span style="font-weight:normal;font-size:0.78rem;color:var(--color-text-secondary);">(${count})</span></h3>` +
              tableFor(shown, sid);
          }).join('');
        }
        return tableFor(tableList(sel, sel), sel);
      }

      // Re-renders the tables only — never the whole panel — so the search box keeps
      // focus and the caret while someone is typing in it.
      function refreshTables(sel) {
        const tables = document.getElementById('gaVotesTables');
        if (tables) tables.innerHTML = tablesHtml(sel);
        const note = document.getElementById('gaVotesScopeNote');
        if (note) note.style.display = filterActive() ? '' : 'none';
      }

      // Growing a table appends just the new rows to the existing <tbody> instead of
      // re-rendering the rows already on screen: at "Show all" on a 1,100-row session
      // that is the difference between inserting the remainder and rebuilding
      // everything above it under the reader's scroll position.
      function growTable(sid, step, sel) {
        const tables = document.getElementById('gaVotesTables');
        const table  = tables && tables.querySelector(`table[data-vote-table="${sid}"]`);
        const tbody  = table && table.querySelector('tbody');
        const foot   = tables && tables.querySelector(`[data-vote-foot="${sid}"]`);
        if (!tbody || !foot) return;
        const list = tableList(sid, sel);
        const prev = Math.min(offsets.get(sid) || PAGE_INITIAL, list.length);
        const next = VT.nextOffset(prev, list.length, step === 'all' ? 'all' : PAGE_STEP);
        offsets.set(sid, next);
        tbody.insertAdjacentHTML('beforeend', renderRows(list.slice(prev, next)));
        foot.outerHTML = VT.footHtml({ key: sid, total: list.length, shown: next, filtered: filterActive(), pageStep: PAGE_STEP });
      }

      // Wired after every full panel render (the session select rebuilds the panel,
      // which discards these nodes and their listeners). The module delegates the
      // paging/clear clicks to the tables container, so those survive a
      // refreshTables() re-render.
      function wirePanel(sel) {
        VT.mountControls({
          searchId: 'gaVoteSearch',
          voteId: 'gaVoteResult',
          tablesRoot: 'gaVotesTables',
          onFilter: next => {
            filter = next;
            offsets.clear();   // a new result set starts at the top again
            refreshTables(sel);
          },
          onClear: () => {
            filter = { q: '', vote: 'all' };
            offsets.clear();
            refreshTables(sel);
          },
          onGrow: (sid, step) => growTable(sid, step, sel),
        });
      }

      // The control is data-driven: it appears only once the biennium actually holds
      // more than one session with votes, and disappears again at a rollover.
      const selectHtml = multiSession ? `
        <div style="margin:0 0 0.75rem 0;">
          <label for="gaVoteSession" style="font-size:0.8rem;color:var(--color-text-secondary);margin-right:0.4rem;">Session</label>
          <select id="gaVoteSession" style="font-size:0.85rem;padding:0.25rem 0.4rem;">
            ${order.map(sid => `<option value="${escHtml(sid)}"${sid === selected ? ' selected' : ''}>${escHtml(sessionNames[sid] || sid)} (${bySession[sid].length})</option>`).join('')}
            <option value="${SESSION_ALL}"${selected === SESSION_ALL ? ' selected' : ''}>All sessions (${sorted.length})</option>
          </select>
        </div>` : '';

      // Per-block provenance: roll calls come from the votes file's own
      // metadata.generatedAt, not the roster stamp the page header shows.
      const votesGenIso  = data.metadata?.generatedAt || null;
      const votesGenDate = VoteGA.formatDate(votesGenIso) || null;

      container.innerHTML = `
        <h2>Voting History${session ? ` <small style="font-weight:normal;font-size:0.75rem;color:var(--color-text-secondary);">${session}</small>` : ''}</h2>
        <p style="font-size:0.8rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">Showing recorded passage votes, the final votes on whether a bill passes a chamber. Includes bills that were later signed into law, vetoed, or did not advance. Committee and procedural votes are not included.</p>
        ${votesGenDate ? `<p style="font-size:0.78rem;color:var(--color-text-secondary);margin:0 0 0.75rem 0;">Vote data from legis.ga.gov, updated ${votesGenDate}${window.VotegaFreshness ? window.VotegaFreshness.suffix('ga-member-votes', votesGenIso) : ''}.</p>` : ''}
        ${incompleteNote}
        ${selectHtml}
        <div id="gaVotesPanel">${panelFor(selected)}</div>`;

      wirePanel(selected);

      const sel = document.getElementById('gaVoteSession');
      const panel = document.getElementById('gaVotesPanel');
      if (sel && panel) {
        sel.addEventListener('change', () => {
          selected = sel.value;
          // A session change rebuilds the panel with empty controls, so the filter
          // state has to return to its default alongside them — otherwise an
          // invisible filter would keep narrowing the new session's table.
          filter = { q: '', vote: 'all' }; offsets.clear();
          panel.innerHTML = panelFor(selected);
          wirePanel(selected);
          // Keep the view shareable without adding a history entry per change.
          try {
            const url = new URL(window.location.href);
            url.searchParams.set('session', selected);
            window.history.replaceState({}, '', url);
          } catch (err) { /* non-critical */ }
        });
      }
    } catch (err) {
      console.warn('Could not load voting history:', err);
    }
  }
