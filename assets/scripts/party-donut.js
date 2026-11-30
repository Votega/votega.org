/*
 * party-donut.js — the party breakdown donut on GA State Reps and GA Executive.
 *
 * One drawing for both pages, in inline SVG rather than <canvas>, so colors are
 * the party tokens themselves (a dark theme restyles it with no redraw), it stays
 * sharp at any pixel density, and it carries a text alternative.
 *
 * Design-system rules it follows:
 *   - party colors mean party: Democratic, Republican, and one third-party color
 *     (--color-party-i) for every other party, each named in the legend;
 *   - gray (--color-party-vacant) is a vacant seat, never a party;
 *   - a 2px page-color gap between segments;
 *   - every number is visible as text: counts and shares in the legend, the total
 *     in the center, in --font-sans.
 *
 * Usage: VoteGA.partyDonut.render(people, 'partyChart', 'chartLegend')
 *   people: [{ party: 'Republican', status: 'Vacant' | ..., vacant: bool }]
 *
 * Must not touch `document` at load time (tests evaluate it under node).
 */
(function (global) {
  'use strict';
  var VoteGA = global.VoteGA = global.VoteGA || {};

  var SIZE = 110;            // viewBox and rendered size, px
  var RADIUS = 40;           // stroke center line
  var STROKE = 22;           // ring thickness: outer 51, hole ~29 (about half)
  var GAP = 2;               // page-color gap between segments, px along the ring

  function esc(v) {
    if (VoteGA.escapeHtml) return VoteGA.escapeHtml(v);
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function isVacant(p) {
    return !!(p && (p.vacant || p.status === 'Vacant'));
  }

  // Normalizes a party string to a display name. Democratic and Republican get
  // the design system's labels; anything else keeps its own name.
  function partyName(raw) {
    var s = String(raw || '').trim();
    if (/^dem/i.test(s)) return 'Democratic';
    if (/^rep/i.test(s)) return 'Republican';
    if (/^ind/i.test(s)) return 'Independent';
    if (/^lib/i.test(s)) return 'Libertarian';
    return s || 'No party listed';
  }

  // Ordered segments: Democratic, Republican, third parties (largest first, then
  // by name), Vacant. Empty segments are dropped.
  function segments(people) {
    var d = 0, r = 0, vacant = 0, third = {};
    (people || []).forEach(function (p) {
      if (isVacant(p)) { vacant++; return; }
      var name = partyName(p && p.party);
      if (name === 'Democratic') d++;
      else if (name === 'Republican') r++;
      else third[name] = (third[name] || 0) + 1;
    });
    var out = [
      { key: 'D', label: 'Democratic', count: d, color: 'var(--color-party-d)' },
      { key: 'R', label: 'Republican', count: r, color: 'var(--color-party-r)' },
    ];
    Object.keys(third)
      .sort(function (a, b) { return third[b] - third[a] || a.localeCompare(b); })
      .forEach(function (name) {
        out.push({ key: 'third', label: name, count: third[name], color: 'var(--color-party-i)' });
      });
    out.push({ key: 'vacant', label: 'Vacant', count: vacant, color: 'var(--color-party-vacant)' });
    return out.filter(function (s) { return s.count > 0; });
  }

  function pct(count, total) {
    return total ? Math.round(count / total * 100) : 0;
  }

  // "Republican 11, Democratic 2 of 13" — the chart's text alternative.
  function summary(segs) {
    var total = segs.reduce(function (n, s) { return n + s.count; }, 0);
    return 'Party breakdown: ' + segs.map(function (s) { return s.label + ' ' + s.count; }).join(', ') +
      ' of ' + total;
  }

  function svgMarkup(segs) {
    var total = segs.reduce(function (n, s) { return n + s.count; }, 0);
    var c = SIZE / 2;
    var circ = 2 * Math.PI * RADIUS;
    var gap = segs.length > 1 ? GAP : 0;
    var offset = 0;
    var rings = segs.map(function (s) {
      var len = s.count / total * circ;
      var dash = Math.max(len - gap, 0);
      var ring = '<circle cx="' + c + '" cy="' + c + '" r="' + RADIUS + '" fill="none"' +
        ' style="stroke:' + s.color + ';stroke-width:' + STROKE + '"' +
        ' stroke-dasharray="' + dash.toFixed(2) + ' ' + (circ - dash).toFixed(2) + '"' +
        ' stroke-dashoffset="' + (-(offset + gap / 2)).toFixed(2) + '"/>';
      offset += len;
      return ring;
    }).join('');
    var label = esc(summary(segs));
    return '<svg class="party-donut" width="' + SIZE + '" height="' + SIZE + '" viewBox="0 0 ' + SIZE + ' ' + SIZE + '"' +
      ' role="img" aria-label="' + label + '"><title>' + label + '</title>' +
      '<g transform="rotate(-90 ' + c + ' ' + c + ')">' + rings + '</g>' +
      '<text x="' + c + '" y="' + c + '" text-anchor="middle" dominant-baseline="central"' +
      ' style="font-family:var(--font-sans);font-weight:700;font-size:' + Math.round(RADIUS * 0.75) + 'px;fill:var(--color-text)">' +
      total + '</text></svg>';
  }

  function legendMarkup(segs) {
    var total = segs.reduce(function (n, s) { return n + s.count; }, 0);
    return segs.map(function (s) {
      return '<span><span class="legend-dot" style="background:' + s.color + '"></span>' +
        esc(s.label) + ' ' + s.count + ' · ' + pct(s.count, total) + '%</span>';
    }).join('');
  }

  function render(people, chartId, legendId) {
    var chart = global.document && global.document.getElementById(chartId);
    var legend = global.document && global.document.getElementById(legendId);
    if (!chart || !legend) return;
    var segs = segments(people);
    if (!segs.length) { chart.innerHTML = ''; legend.innerHTML = ''; return; }
    chart.innerHTML = svgMarkup(segs);
    legend.innerHTML = legendMarkup(segs);
  }

  VoteGA.partyDonut = {
    segments: segments,
    partyName: partyName,
    summary: summary,
    svgMarkup: svgMarkup,
    legendMarkup: legendMarkup,
    render: render,
  };
})(window);
