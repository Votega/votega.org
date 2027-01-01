'use strict';

const test = require('node:test');
const assert = require('node:assert');
const { loadBrowserModules } = require('./load-browser-module');

const { VoteQuiz } = loadBrowserModules('assets/scripts/html-escape.js', 'assets/scripts/vote-quiz.js');

const ids = ['a', 'b', 'c', 'd', 'e', 'f'];
const bills = ids.map((id) => ({ id, identifier: id.toUpperCase(), title: '<' + id }));
const rc = (members) => ({ yea: 3, nay: 1, members, party: { D: [0, 1], R: [3, 0] } });
const doc = {
  bills: ids.map((id) => ({ id, votes: {
    house: rc({ rep: 'yes', moved: 'no' }),
    senate: rc(id === 'f' ? {} : { sen: 'no' }),
  } })),
};
const allYes = Object.fromEntries(ids.map((id) => [id, 'yes']));

test('agreement counts only bills both voted yes or no on', () => {
  const r = VoteQuiz.compare(bills, doc, { ...allYes, a: 'skip' }, 'sen', 'senate');
  assert.deepStrictEqual([r.agreed, r.compared, r.hasRecord], [0, 4, true]);
  assert.match(VoteQuiz.headline(r), /Not enough votes/);
});

test('a score appears at five comparable bills', () => {
  const r = VoteQuiz.compare(bills, doc, allYes, 'rep', 'house');
  assert.strictEqual(VoteQuiz.headline(r), 'Agreed with you on 6 of 6');
});

test('a member with no votes has no record', () => {
  const r = VoteQuiz.compare(bills, doc, allYes, 'newcomer', 'house');
  assert.strictEqual(VoteQuiz.headline(r), 'No record yet on these bills');
});

test('a member who changed chambers keeps their votes, labelled', () => {
  const r = VoteQuiz.compare(bills, doc, allYes, 'moved', 'senate');
  assert.strictEqual(r.compared, 6);
  const html = VoteQuiz.renderBills(bills, doc, allYes, [{ label: 'Sen. M', chamber: 'senate', result: r }]);
  assert.match(html, /as a House member/);
  assert.match(html, /Republicans 3–0/);
  assert.doesNotMatch(html, /<a: /);
});

test('suspended and departed members leave the seat vacant', () => {
  const roster = [
    { id: '1', chamber: 'House of Representatives', district: 1, status: 'Resigned' },
    { id: '2', chamber: 'House of Representatives', district: 1, status: null },
    { id: '3', chamber: 'Senate', district: 1, status: 'Suspended' },
  ];
  assert.strictEqual(VoteQuiz.findMember(roster, 'house', 1).id, '2');
  assert.strictEqual(VoteQuiz.findMember(roster, 'senate', 1), null);
});
