/*
 * findMemberCandidateId (_includes/entity/ga-legislator.html) — which races.json
 * candidate a legislator page reads campaign-finance overrides for. A first-term
 * member's ballot rows carry no existingMemberId, so it also follows the
 * roster's electedCandidateId, stamped at the biennium rollover.
 */
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { REPO_ROOT } = require('./load-browser-module');

const include = fs.readFileSync(
  path.join(REPO_ROOT, '_includes/entity/ga-legislator.html'), 'utf8');
const source = include.match(/  function findMemberCandidateId\([\s\S]*?\n  }\r?\n/);
assert.ok(source, 'findMemberCandidateId not found in the include');
const find = new Function(`${source[0]}; return findMemberCandidateId;`)();

const race = {
  phases: {
    primary: { ballots: { Democrat: [{ id: 'new-1', name: 'New Member' }] } },
    general: { ballots: { all: [
      { id: 'new-1', name: 'New Member' },
      { id: 'inc-1', existingMemberId: 'ocd-1', existingMemberSource: 'state' },
    ] } },
  },
};

test('an incumbent is found by member id', () => {
  assert.strictEqual(find(race, { id: 'ocd-1' }), 'inc-1');
});

test('a first-term member is found by electedCandidateId', () => {
  assert.strictEqual(find(race, { id: 'legis-5', electedCandidateId: 'new-1' }), 'new-1');
});

test('electedCandidateId only applies to a race that lists it', () => {
  assert.strictEqual(find(race, { id: 'legis-5', electedCandidateId: 'other-race-1' }), null);
});

test('the member-id link wins over the elected candidacy', () => {
  assert.strictEqual(find(race, { id: 'ocd-1', electedCandidateId: 'new-1' }), 'inc-1');
});

test('no race, or no link at all', () => {
  assert.strictEqual(find(null, { id: 'ocd-1' }), null);
  assert.strictEqual(find(race, { id: 'legis-9' }), null);
});
