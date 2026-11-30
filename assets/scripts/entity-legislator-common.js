/*
 * entity-legislator-common.js — helpers shared by the legislator entity pages:
 * _includes/entity/ga-legislator.html and federal-legislator.html, plus the link
 * and escape helpers in candidate.html.
 *
 * Nothing here reads a page's globals. URL maps, ids, tab names and per-page
 * markup differences are passed in.
 *
 * Needs html-escape.js (VoteGA.escapeHtml) and votega-core.js (getBasePath).
 * loadEntityNews() also needs entity-news.js.
 *
 * Usage:
 *   const { escHtml, raceHref } = VoteGA.entityLegislator;
 *   raceHref(id, RACE_URLS);
 *
 * Must not touch `document` at load time (tests evaluate it under node).
 */
(function (global) {
  'use strict';
  const VoteGA = global.VoteGA = global.VoteGA || {};

  function escHtml(value) { return VoteGA.escapeHtml(value); }

  // Race / candidate id -> clean entity URL from `urls`, falling back to the
  // legacy shell route.
  function entityHref(id, urls, shell) {
    const clean = urls[id];
    return clean ? global.getBasePath() + clean.replace(/^\//, '')
                 : `${global.getBasePath()}${shell}?id=${encodeURIComponent(id)}`;
  }
  function raceHref(id, urls) { return entityHref(id, urls, 'race.html'); }
  function candidateHref(id, urls) { return entityHref(id, urls, 'candidate.html'); }

  // A seat can carry more than one race in the same cycle — a special election
  // for the remainder of a term alongside the general for the next full one
  // (GA-13 in 2026 had both). Matching on chamber+district alone returned
  // whichever came first in races.json, so a profile could advertise a contest
  // that was already decided: the member who WON the special was told their seat
  // was "up for election". Decided races are dropped; of what remains the soonest
  // election still ahead wins.
  function pickLiveRace(matches) {
    const live = matches.filter(r => r.status !== 'certified' && !r.winner);
    if (!live.length) return null;
    const today = new Date().toISOString().slice(0, 10);
    const dateOf = r => {
      const dates = Object.values(r.phases || {})
        .map(p => p && p.electionDate)
        .filter(d => d && d >= today)
        .sort();
      return dates[0] || null;
    };
    const upcoming = live
      .map(r => ({ r, d: dateOf(r) }))
      .filter(x => x.d)
      .sort((a, b) => (a.d < b.d ? -1 : a.d > b.d ? 1 : 0));
    if (upcoming.length) return upcoming[0].r;
    // Nothing ahead on the calendar: fall back to the latest cycle on file so a
    // between-cycles visit still points at the most recent contest for the seat.
    return live.slice().sort((a, b) => (b.cycle || 0) - (a.cycle || 0))[0];
  }

  function getPartyIconHtml(party) {
    if (!party) return '';
    const p = party.toLowerCase();
    const base = global.getBasePath();
    if (p.includes('democrat')) {
      return `<img width="22" alt="Donkey logo of the Democratic party." src="${base}assets/img/democratic-disc.svg" style="vertical-align:middle;">`;
    }
    if (p.includes('republican')) {
      return `<img width="22" alt="Elephant logo of the Republican Party." src="${base}assets/img/republican-disc.svg" style="vertical-align:middle;">`;
    }
    return '';
  }

  // Reveal the "In the News" tab only if this legislator has tagged news items;
  // otherwise remove the tab + panel entirely (no empty box). `ids` is what
  // EntityNews.load() takes ({ rosterId } or { bioguideId }). See entity-news.js.
  async function loadEntityNews(ids) {
    const btn = global.document.querySelector('.tab-btn[data-tab="entityNews"]');
    const panel = global.document.getElementById('entityNews');
    const news = global.EntityNews;
    if (!btn || !panel || !news || !ids) return;
    try {
      const { vgId, name, items } = await news.load(ids);
      if (!vgId || !items.length) { btn.remove(); panel.remove(); return; }
      panel.innerHTML = news.renderCards(items, {
        limit: 8, name: name, hubHref: news.hubHref(global.getBasePath(), vgId),
      });
      btn.hidden = false;
    } catch (e) {
      btn.remove(); panel.remove();
      console.warn('entity-news:', e);
    }
  }

  // Dem/Rep "Yea by party" bars from a roll call's partyTally.
  //   opts.result  adds "· Passed" / "· Failed" to the caption ('Pass'/'Fail' in
  //                any case; other wording is shown as given). This never derives
  //                one from the bars: a GA result needs 91 House / 29 Senate votes
  //                (more for some measures), so yea > nay does not decide it. The
  //                GA page passes the result lib/ga_vote_rules.py stored, which
  //                test_ga_vote_status_offline.py checks against the official
  //                status history; the federal page passes the roll call's own.
  //   opts.spaced  puts each element on its own line (the GA page's markup).
  function buildTallyBar(partyTally, opts) {
    if (!partyTally) return '';
    const { result, spaced } = opts || {};
    const d = partyTally['Democratic'] || {}, r = partyTally['Republican'] || {};
    const dYea = d.yea || 0, dTotal = (d.yea || 0) + (d.nay || 0) + (d.other || 0);
    const rYea = r.yea || 0, rTotal = (r.yea || 0) + (r.nay || 0) + (r.other || 0);
    if (dTotal + rTotal === 0) return '';
    const dPct = dTotal ? Math.round((dYea / dTotal) * 100) : 0;
    const rPct = rTotal ? Math.round((rYea / rTotal) * 100) : 0;
    const word = String(result || '').toLowerCase();
    const label = word === 'pass' ? 'Passed' : word === 'fail' ? 'Failed' : result;
    const caption = 'Yea votes by party' + (result ? ` · ${escHtml(label)}` : '');
    const inRow = spaced ? '\n          ' : '';
    const endRow = spaced ? '\n        ' : '';
    const row = (key, label, yea, total, pct) => '<div class="tally-row">'
      + `${inRow}<span class="tally-label" style="color:var(--color-party-${key}-text);">${label}</span>`
      + `${inRow}<div class="tally-bar-track"><div class="tally-bar-fill-${key}" style="width:${pct}%"></div></div>`
      + `${inRow}<span class="tally-count">${yea}/${total} &nbsp;${pct}%</span>`
      + `${endRow}</div>`;
    return `<div class="party-tally">
        <div style="font-size:0.72rem;color:var(--color-text-secondary);margin-bottom:0.3rem;">${caption}</div>
        ${row('d', 'Dem', dYea, dTotal, dPct)}
        ${row('r', 'Rep', rYea, rTotal, rPct)}
      </div>`;
  }

  // One labelled group in the delegation sidebar. `describe(member)` returns
  // { current, name, sub, href }; name and sub are escaped here, href is not
  // used for the current member.
  function renderGroup(members, label, describe) {
    if (!members.length) return '';
    const items = members.map(m => {
      const { current, name, sub, href } = describe(m);
      const body = `${escHtml(name)}<br><span class="sidebar-member-sub">${escHtml(sub)}</span>`;
      return current
        ? `<span class="sidebar-member current">${body}</span>`
        : `<a class="sidebar-member" href="${href}">${body}</a>`;
    }).join('');
    return `<div class="sidebar-group-label">${escHtml(label)}</div>${items}`;
  }

  // A sponsored-bill list: the first `initial` rows show, the rest are rendered
  // hidden behind a "Show all" button. The caller sorts `rows` and keeps `key`
  // unique on the page; renderItem(row, hidden) returns one <li>.
  function listHtml(rows, { key, initial, listClass, renderItem }) {
    const items = rows.map((row, i) => renderItem(row, i >= initial)).join('');
    const more = rows.length > initial
      ? `<button type="button" class="spon-more" data-spon-more="${key}">Show all ${rows.length} bills</button>`
      : '';
    return `<ul class="${listClass}" id="${key}">${items}</ul>${more}`;
  }

  // Returns a function that fetches `url` once and resolves to the parsed index,
  // or null if it could not be loaded. onLoad(index) runs once, on success.
  function sponsorshipIndexLoader(url, onLoad) {
    let promise = null;
    return function loadSponsorshipIndex() {
      if (!promise) {
        promise = global.fetch(url)
          .then(res => res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`)))
          .then(idx => { if (onLoad) onLoad(idx); return idx; })
          .catch(err => { console.warn('Could not load sponsorship index:', err); return null; });
      }
      return promise;
    };
  }

  // `preferred` (the Key Votes tab) is the default while its button exists. Pages
  // remove it when the curated list is empty, and Voting History is the default.
  function defaultTab(preferred) {
    return global.document.querySelector(`.tab-btn[data-tab="${preferred}"]`) ? preferred : 'votingHistory';
  }

  VoteGA.entityLegislator = {
    escHtml,
    raceHref,
    candidateHref,
    pickLiveRace,
    getPartyIconHtml,
    loadEntityNews,
    buildTallyBar,
    renderGroup,
    listHtml,
    sponsorshipIndexLoader,
    defaultTab,
  };
})(window);
