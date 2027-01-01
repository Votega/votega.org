/*
 * vote-quiz.js — matching and markup for compare-votes.html ("How did your rep vote?").
 *
 * Pure: no `document`, no storage, no network. The page passes data in, so this
 * is tested by tests/js/vote-quiz.test.js. Answers are 'yes', 'no' or 'skip'.
 */
'use strict';

(function () {
  // A score over fewer bills than this says too little: the votes are listed instead.
  var MIN_COMPARABLE = 5;
  // A suspended member is shown as a vacant seat, as Find My Reps does.
  var NOT_SEATED = { Resigned: 1, Removed: 1, Deceased: 1, Suspended: 1 };

  function esc(value) { return window.VoteGA.escapeHtml(value); }

  function chamberKey(chamber) { return /house/i.test(chamber || '') ? 'house' : 'senate'; }

  function findMember(roster, chamber, district) {
    for (var i = 0; i < roster.length; i++) {
      var m = roster[i];
      if (chamberKey(m.chamber) === chamber && Number(m.district) === Number(district)
          && !NOT_SEATED[m.status]) return m;
    }
    return null;
  }

  /**
   * One member against the visitor's answers.
   *   rows    one per bill: { id, answer, vote, chamber, same }. `vote` is
   *           'yes', 'no' or null; `same` is null unless both are yes/no.
   *   hasRecord  false when the member voted on none of the listed bills.
   */
  function compare(bills, voteDoc, answers, memberId, seatChamber) {
    var byId = {};
    voteDoc.bills.forEach(function (b) { byId[b.id] = b.votes; });
    var other = seatChamber === 'house' ? 'senate' : 'house';
    var agreed = 0, compared = 0, hasRecord = false;
    var rows = bills.map(function (bill) {
      var votes = byId[bill.id] || {};
      var vote = null, chamber = seatChamber;
      // A member who changed chambers has votes in the one they used to sit in.
      [seatChamber, other].some(function (c) {
        var v = votes[c] && votes[c].members[memberId];
        if (v) { vote = v; chamber = c; }
        return !!v;
      });
      var answer = answers[bill.id] || 'skip';
      var same = null;
      if (vote) {
        hasRecord = true;
        if (answer === 'yes' || answer === 'no') {
          same = vote === answer;
          compared++;
          if (same) agreed++;
        }
      }
      return { id: bill.id, answer: answer, vote: vote, chamber: chamber, same: same };
    });
    return { rows: rows, agreed: agreed, compared: compared, hasRecord: hasRecord };
  }

  function headline(result) {
    if (!result.hasRecord) return 'No record yet on these bills';
    if (result.compared < MIN_COMPARABLE) {
      return 'Not enough votes to score (' + result.compared + ' to compare, '
        + MIN_COMPARABLE + ' needed)';
    }
    return 'Agreed with you on ' + result.agreed + ' of ' + result.compared;
  }

  var WORD = { yes: 'Yes', no: 'No', skip: 'Skipped' };

  function memberVote(row, result, seatChamber) {
    if (!row.vote) return result.hasRecord ? 'No vote recorded' : 'No record';
    var moved = row.chamber !== seatChamber
      ? ' (as a ' + (row.chamber === 'house' ? 'House' : 'Senate') + ' member)' : '';
    return WORD[row.vote] + moved;
  }

  function mark(same) {
    if (same === null) return '';
    return same
      ? ' <span class="vq-mark"><i class="fa-solid fa-equals" aria-hidden="true"></i> Same as you</span>'
      : ' <span class="vq-mark"><i class="fa-solid fa-not-equal" aria-hidden="true"></i> Different</span>';
  }

  function billAnchor(id) { return 'vq-bill-' + id; }

  function differing(result) {
    return result.rows.filter(function (r) { return r.same === false; });
  }

  /**
   * The summary above the results: for each member, the bills where they voted
   * the other way, as jump links. Empty when nothing can be compared.
   *   seats  as renderBills takes
   */
  function renderDifferences(bills, seats) {
    var names = {};
    bills.forEach(function (b) { names[b.id] = b.identifier; });
    var lines = seats.filter(function (s) { return s.result.compared; }).map(function (s) {
      var rows = differing(s.result);
      if (!rows.length) return '<li>' + esc(s.label) + ' voted the same way you did on every bill compared.</li>';
      return '<li>' + esc(s.label) + ' voted differently on ' + rows.length + ': '
        + rows.map(function (r) {
          return '<a href="#' + esc(billAnchor(r.id)) + '">' + esc(names[r.id]) + '</a>';
        }).join(', ') + '</li>';
    });
    return lines.length ? '<ul>' + lines.join('') + '</ul>' : '';
  }

  /** How to reach a member who voted differently; empty if they never did. */
  function contactPrompt(result, member) {
    if (!differing(result).length) return '';
    var ways = [];
    if (member.phone) {
      ways.push('<a href="tel:' + esc(String(member.phone).replace(/[^0-9+]/g, '')) + '">' + esc(member.phone) + '</a>');
    }
    if (member.email) ways.push('<a href="mailto:' + esc(member.email) + '">' + esc(member.email) + '</a>');
    if (!ways.length) return '';
    return '<p class="vq-contact"><strong>Voted differently? Tell them.</strong> ' + ways.join(' · ') + '</p>';
  }

  var PARTY = { D: 'Democrats', R: 'Republicans', I: 'Independents' };

  function chamberTally(label, rc) {
    var split = Object.keys(rc.party || {}).map(function (p) {
      return PARTY[p] + ' ' + rc.party[p][0] + '–' + rc.party[p][1];
    }).join(', ');
    return label + ' ' + rc.yea + '–' + rc.nay + (split ? ' (' + split + ')' : '');
  }

  /** Why the bill is on the list, from its own final votes. */
  function whyListed(votes) {
    var best = null;
    ['house', 'senate'].forEach(function (c) {
      var rc = votes[c];
      if (!rc) return;
      var share = Math.min(rc.yea, rc.nay) / (rc.yea + rc.nay);
      if (!best || share > best.share) best = { share: share, chamber: c };
    });
    return 'Passed both chambers and was signed into law. The losing side had '
      + Math.round(best.share * 100) + '% of the votes cast in the '
      + (best.chamber === 'house' ? 'House' : 'Senate') + '.';
  }

  /**
   * The results below the member cards: one entry per bill.
   *   seats  [{ label, chamber, result }] for the members with a roster entry
   */
  function renderBills(bills, voteDoc, answers, seats) {
    var byId = {};
    voteDoc.bills.forEach(function (b) { byId[b.id] = b.votes; });
    return bills.map(function (bill, i) {
      var votes = byId[bill.id] || {};
      var lines = seats.map(function (seat) {
        var row = seat.result.rows[i];
        return '<li><span>' + esc(seat.label) + '</span>: <strong>'
          + esc(memberVote(row, seat.result, seat.chamber)) + '</strong>' + mark(row.same) + '</li>';
      }).join('');
      return '<article class="vq-bill" id="' + esc(billAnchor(bill.id)) + '"><h3>' + esc(bill.identifier) + ': ' + esc(bill.title) + '</h3>'
        + '<ul><li><span>You</span>: <strong>' + WORD[answers[bill.id] || 'skip'] + '</strong></li>'
        + lines + '</ul>'
        + '<p class="vq-meta">Final votes, yes–no: '
        + [['House', votes.house], ['Senate', votes.senate]]
          .filter(function (p) { return p[1]; })
          .map(function (p) { return esc(chamberTally(p[0], p[1])); }).join('. ')
        + '. ' + esc(whyListed(votes)) + '</p></article>';
    }).join('');
  }

  window.VoteQuiz = {
    MIN_COMPARABLE: MIN_COMPARABLE,
    chamberKey: chamberKey,
    findMember: findMember,
    compare: compare,
    headline: headline,
    whyListed: whyListed,
    renderBills: renderBills,
    renderDifferences: renderDifferences,
    contactPrompt: contactPrompt,
  };
})();
