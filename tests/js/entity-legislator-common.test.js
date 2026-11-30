/*
 * entity-legislator-common.js — the helpers shared by the GA legislator, federal
 * legislator and candidate entity includes.
 */
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { loadBrowserModules } = require('./load-browser-module');

function load(extra) {
  const win = loadBrowserModules(
    'assets/scripts/html-escape.js',
    'assets/scripts/entity-legislator-common.js',
  );
  win.getBasePath = () => '/';
  Object.assign(win, extra);
  return { win, leg: win.VoteGA.entityLegislator };
}

const { leg } = load();

test('escHtml is the shared escaper', () => {
  assert.strictEqual(leg.escHtml(`<a href='x'>&"`), '&lt;a href=&#39;x&#39;&gt;&amp;&quot;');
  assert.strictEqual(leg.escHtml(null), '');
});

test('raceHref and candidateHref prefer the clean URL from the map passed in', () => {
  assert.strictEqual(leg.raceHref('r1', { r1: '/races/one/' }), '/races/one/');
  assert.strictEqual(leg.candidateHref('c1', { c1: '/candidates/one/' }), '/candidates/one/');
});

test('raceHref and candidateHref fall back to the legacy shell route', () => {
  assert.strictEqual(leg.raceHref('a b', {}), '/race.html?id=a%20b');
  assert.strictEqual(leg.candidateHref('a&b', {}), '/candidate.html?id=a%26b');
});

const FUTURE = '2999-11-03';
const LATER = '2999-12-01';
const race = (id, extra) => Object.assign({ id, cycle: 2026, phases: {} }, extra);
const on = date => ({ general: { electionDate: date } });

test('pickLiveRace drops decided races', () => {
  assert.strictEqual(leg.pickLiveRace([]), null);
  assert.strictEqual(leg.pickLiveRace([
    race('a', { status: 'certified' }), race('b', { winner: 'x' }),
  ]), null);
});

test('pickLiveRace takes the soonest upcoming election', () => {
  const picked = leg.pickLiveRace([
    race('later', { phases: on(LATER) }), race('soon', { phases: on(FUTURE) }),
  ]);
  assert.strictEqual(picked.id, 'soon');
});

test('pickLiveRace falls back to the latest cycle when nothing is upcoming', () => {
  const picked = leg.pickLiveRace([
    race('old', { cycle: 2022, phases: on('2022-11-08') }),
    race('new', { cycle: 2024, phases: on('2024-11-05') }),
  ]);
  assert.strictEqual(picked.id, 'new');
});

test('getPartyIconHtml names a disc for the two major parties only', () => {
  assert.match(leg.getPartyIconHtml('Democratic'), /src="\/assets\/img\/democratic-disc\.svg"/);
  assert.match(leg.getPartyIconHtml('Republican'), /src="\/assets\/img\/republican-disc\.svg"/);
  assert.strictEqual(leg.getPartyIconHtml('Independent'), '');
  assert.strictEqual(leg.getPartyIconHtml(''), '');
  assert.strictEqual(leg.getPartyIconHtml(undefined), '');
});

const TALLY = {
  Democratic: { yea: 1, nay: 2, other: 0 },
  Republican: { yea: 3, nay: 0, other: 1 },
};

test('buildTallyBar shows each party\'s yea share', () => {
  const html = leg.buildTallyBar(TALLY);
  assert.match(html, /1\/3 &nbsp;33%/);
  assert.match(html, /3\/4 &nbsp;75%/);
  assert.match(html, /class="tally-bar-fill-d" style="width:33%"/);
  assert.match(html, /class="tally-bar-fill-r" style="width:75%"/);
});

test('buildTallyBar is empty without a tally or without voters', () => {
  assert.strictEqual(leg.buildTallyBar(null), '');
  assert.strictEqual(leg.buildTallyBar({}), '');
});

test('buildTallyBar never states a result the caller did not pass', () => {
  assert.doesNotMatch(leg.buildTallyBar(TALLY), /Passed|Failed/);
  assert.doesNotMatch(leg.buildTallyBar(TALLY, { spaced: true }), /Passed|Failed/);
});

test('buildTallyBar captions a passed-in result', () => {
  assert.match(leg.buildTallyBar(TALLY, { result: 'Pass' }), />Yea votes by party · Passed</);
  assert.match(leg.buildTallyBar(TALLY, { result: 'Fail' }), />Yea votes by party · Failed</);
  assert.match(leg.buildTallyBar(TALLY, { result: '<Tabled>' }), />Yea votes by party · &lt;Tabled&gt;</);
});

test('buildTallyBar reads the lower-case results in the GA files', () => {
  assert.match(leg.buildTallyBar(TALLY, { result: 'pass', spaced: true }), />Yea votes by party · Passed</);
  assert.match(leg.buildTallyBar(TALLY, { result: 'fail', spaced: true }), />Yea votes by party · Failed</);
  assert.doesNotMatch(leg.buildTallyBar(TALLY, { result: '', spaced: true }), /·/);
});

test('buildTallyBar spaced option changes whitespace only', () => {
  const strip = s => s.replace(/>\s+</g, '><');
  assert.notStrictEqual(leg.buildTallyBar(TALLY, { spaced: true }), leg.buildTallyBar(TALLY));
  assert.strictEqual(strip(leg.buildTallyBar(TALLY, { spaced: true })), strip(leg.buildTallyBar(TALLY)));
});

test('renderGroup links every member but the current one, escaping name and sub', () => {
  const html = leg.renderGroup(['me', 'them'], 'A & B', m => ({
    current: m === 'me', name: `<${m}>`, sub: 'x & y', href: `/p/${m}/`,
  }));
  assert.strictEqual(html,
    '<div class="sidebar-group-label">A &amp; B</div>'
    + '<span class="sidebar-member current">&lt;me&gt;<br><span class="sidebar-member-sub">x &amp; y</span></span>'
    + '<a class="sidebar-member" href="/p/them/">&lt;them&gt;<br><span class="sidebar-member-sub">x &amp; y</span></a>');
  assert.strictEqual(leg.renderGroup([], 'Empty', () => ({})), '');
});

const listOpts = {
  key: 'sponList1', initial: 2, listClass: 'bill-list',
  renderItem: (row, hidden) => `<li${hidden ? ' hidden' : ''}>${row}</li>`,
};

test('listHtml hides rows past the first page and offers the rest', () => {
  assert.strictEqual(leg.listHtml(['a', 'b', 'c'], listOpts),
    '<ul class="bill-list" id="sponList1"><li>a</li><li>b</li><li hidden>c</li></ul>'
    + '<button type="button" class="spon-more" data-spon-more="sponList1">Show all 3 bills</button>');
});

test('listHtml has no button when everything fits', () => {
  assert.strictEqual(leg.listHtml(['a', 'b'], listOpts),
    '<ul class="bill-list" id="sponList1"><li>a</li><li>b</li></ul>');
});

test('sponsorshipIndexLoader fetches once and reports the loaded index', async () => {
  let calls = 0;
  const seen = [];
  const { leg: l } = load({
    fetch: async url => { calls++; return { ok: true, json: async () => ({ url }) }; },
  });
  const loader = l.sponsorshipIndexLoader('/idx.json', idx => seen.push(idx));
  const [a, b] = await Promise.all([loader(), loader()]);
  assert.deepStrictEqual(a, { url: '/idx.json' });
  assert.strictEqual(a, b);
  assert.strictEqual(calls, 1);
  assert.deepStrictEqual(seen, [a]);
});

test('sponsorshipIndexLoader resolves null on an HTTP error', async (t) => {
  t.mock.method(console, 'warn', () => {});
  const { leg: l } = load({ fetch: async () => ({ ok: false, status: 404 }) });
  assert.strictEqual(await l.sponsorshipIndexLoader('/idx.json')(), null);
});

test('defaultTab is the preferred tab only while its button exists', () => {
  const asked = [];
  const { leg: l } = load({
    document: { querySelector: sel => { asked.push(sel); return sel.includes('keyVotes') ? {} : null; } },
  });
  assert.strictEqual(l.defaultTab('keyVotes'), 'keyVotes');
  assert.strictEqual(l.defaultTab('curatedBills'), 'votingHistory');
  assert.strictEqual(asked[0], '.tab-btn[data-tab="keyVotes"]');
});

function newsPage(items, over) {
  const removed = [];
  const el = name => ({ hidden: true, innerHTML: '', remove: () => removed.push(name) });
  const btn = el('btn');
  const panel = el('panel');
  const loaded = [];
  const { leg: l } = load(Object.assign({
    document: {
      querySelector: () => btn,
      getElementById: () => panel,
    },
    EntityNews: {
      load: async ids => { loaded.push(ids); return { vgId: 'vg1', name: 'N', items }; },
      renderCards: (list, opts) => `cards:${list.length}:${opts.limit}:${opts.hubHref}`,
      hubHref: (base, id) => `${base}news#${id}`,
    },
  }, over));
  return { l, btn, panel, removed, loaded };
}

test('loadEntityNews reveals the tab when there are items', async () => {
  const p = newsPage([1, 2]);
  await p.l.loadEntityNews({ rosterId: 'm1' });
  assert.deepStrictEqual(p.loaded, [{ rosterId: 'm1' }]);
  assert.strictEqual(p.panel.innerHTML, 'cards:2:8:/news#vg1');
  assert.strictEqual(p.btn.hidden, false);
  assert.deepStrictEqual(p.removed, []);
});

test('loadEntityNews removes the tab and panel when there are none', async () => {
  const p = newsPage([]);
  await p.l.loadEntityNews({ bioguideId: 'B1' });
  assert.deepStrictEqual(p.removed, ['btn', 'panel']);
});

test('loadEntityNews removes the tab and panel when loading fails', async (t) => {
  t.mock.method(console, 'warn', () => {});
  const p = newsPage([], {
    EntityNews: { load: async () => { throw new Error('boom'); } },
  });
  await p.l.loadEntityNews({ rosterId: 'm1' });
  assert.deepStrictEqual(p.removed, ['btn', 'panel']);
});

test('loadEntityNews does nothing without a member', async () => {
  const p = newsPage([1]);
  await p.l.loadEntityNews(undefined);
  assert.deepStrictEqual(p.loaded, []);
  assert.deepStrictEqual(p.removed, []);
});
