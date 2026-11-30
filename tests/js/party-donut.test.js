'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { loadBrowserModules } = require('./load-browser-module');

const win = loadBrowserModules('assets/scripts/html-escape.js', 'assets/scripts/party-donut.js');
const D = win.VoteGA.partyDonut;

test('segments: Democratic, Republican, third parties, then Vacant', () => {
  const segs = D.segments([
    { party: 'Republican' }, { party: 'Republican' }, { party: 'Democratic' },
    { party: 'Libertarian' }, { party: 'Independent' }, { party: 'Independent' },
    { party: 'Republican', status: 'Vacant' },
  ]);
  assert.deepStrictEqual(segs.map(s => [s.label, s.count]), [
    ['Democratic', 1], ['Republican', 2], ['Independent', 2], ['Libertarian', 1], ['Vacant', 1],
  ]);
});

test('every third party shares one color; vacant is gray, never a party color', () => {
  const segs = D.segments([{ party: 'Green' }, { party: 'Libertarian' }, { vacant: true }]);
  const third = segs.filter(s => s.key === 'third');
  assert.strictEqual(third.length, 2);
  assert.ok(third.every(s => s.color === 'var(--color-party-i)'));
  assert.strictEqual(segs.find(s => s.key === 'vacant').color, 'var(--color-party-vacant)');
});

test('party names normalize to the design system labels', () => {
  assert.strictEqual(D.partyName('Democrat'), 'Democratic');
  assert.strictEqual(D.partyName('DEM'), 'Democratic');
  assert.strictEqual(D.partyName('Republican Party'), 'Republican');
  assert.strictEqual(D.partyName('independent'), 'Independent');
  assert.strictEqual(D.partyName('Green'), 'Green');
  assert.strictEqual(D.partyName(''), 'No party listed');
});

test('empty segments are dropped and an empty list draws nothing', () => {
  assert.deepStrictEqual(D.segments([{ party: 'Republican' }]).map(s => s.label), ['Republican']);
  assert.deepStrictEqual(D.segments([]), []);
});

test('legend shows every count and share as text', () => {
  const html = D.legendMarkup(D.segments([
    { party: 'Republican' }, { party: 'Republican' }, { party: 'Republican' }, { party: 'Democrat' },
  ]));
  assert.ok(html.includes('Democratic 1 · 25%'));
  assert.ok(html.includes('Republican 3 · 75%'));
});

test('svg uses tokens, carries a text alternative and the total', () => {
  const svg = D.svgMarkup(D.segments([
    { party: 'Republican' }, { party: 'Democratic' }, { party: 'Libertarian' }, { vacant: true },
  ]));
  assert.ok(svg.includes('role="img"'));
  assert.ok(svg.includes('aria-label="Party breakdown: Democratic 1, Republican 1, Libertarian 1, Vacant 1 of 4"'));
  assert.ok(svg.includes('stroke:var(--color-party-d)'));
  assert.ok(svg.includes('stroke:var(--color-party-i)'));
  assert.ok(svg.includes('font-family:var(--font-sans)'));
  assert.ok(/>4<\/text>/.test(svg));
  assert.ok(!/#[0-9a-f]{3,6}\b|rgb\(/i.test(svg), 'no literal colors');
});

test('segments leave a 2px gap, and a single segment is a full ring', () => {
  const circ = 2 * Math.PI * 40;
  const two = D.svgMarkup(D.segments([{ party: 'Republican' }, { party: 'Democratic' }]));
  const dashes = [...two.matchAll(/stroke-dasharray="([\d.]+) /g)].map(m => Number(m[1]));
  assert.deepStrictEqual(dashes.map(d => d.toFixed(1)), [(circ / 2 - 2).toFixed(1), (circ / 2 - 2).toFixed(1)]);
  const one = D.svgMarkup(D.segments([{ party: 'Republican' }]));
  assert.ok(one.includes(`stroke-dasharray="${circ.toFixed(2)} 0.00"`));
});

test('labels are escaped', () => {
  const html = D.legendMarkup(D.segments([{ party: '<b>Party</b>' }]));
  assert.ok(html.includes('&lt;b&gt;Party&lt;/b&gt;'));
});
