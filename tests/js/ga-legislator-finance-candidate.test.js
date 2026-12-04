/*
 * financeCandidateId (assets/scripts/entity/ga-legislator.js) — which races.json
 * candidate a legislator page reads campaign-finance overrides for. A first-term
 * member's ballot rows carry no existingMemberId, and once their race is certified
 * there is no live seat race at all, so it also follows the roster's
 * electedCandidateId, stamped at the biennium rollover.
 */
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { REPO_ROOT } = require('./load-browser-module');

const include = fs.readFileSync(
  path.join(REPO_ROOT, 'assets/scripts/entity/ga-legislator.js'), 'utf8');
const take = name => {
  const found = include.match(new RegExp(`  function ${name}\\([\\s\\S]*?\\n  }\\r?\\n`));
  assert.ok(found, `${name} not found in the include`);
  return found[0];
};
const pick = new Function(
  `${take('findMemberCandidateId')}${take('financeCandidateId')}; return financeCandidateId;`)();

const race = {
  phases: {
    general: { ballots: { all: [
      { id: 'ga-house-1-2026-r-1', name: 'New Member' },
      { id: 'ga-house-1-2026-d-1', existingMemberId: 'ocd-1', existingMemberSource: 'state' },
    ] } },
  },
};
const newcomer = { id: 'legis-5', electedCandidateId: 'ga-house-1-2026-r-1' };

test('an incumbent is found by member id in the seat race', () => {
  assert.strictEqual(pick(race, { id: 'ocd-1' }, 2026), 'ga-house-1-2026-d-1');
});

test('a first-term member is found by electedCandidateId with no live race', () => {
  assert.strictEqual(pick(null, newcomer, 2026), 'ga-house-1-2026-r-1');
});

test('the member-id link in the live race wins', () => {
  assert.strictEqual(pick(race, Object.assign({}, newcomer, { id: 'ocd-1' }), 2026),
    'ga-house-1-2026-d-1');
});

test('an earlier cycle\'s candidacy says nothing about this cycle\'s filings', () => {
  assert.strictEqual(pick(null, newcomer, 2028), null);
});

test('no link, or no cycle to compare', () => {
  assert.strictEqual(pick(null, { id: 'legis-9' }, 2026), null);
  assert.strictEqual(pick(null, newcomer, undefined), null);
});
