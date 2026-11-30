'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { loadBrowserModules, REPO_ROOT } = require('./load-browser-module');

const T = loadBrowserModules('assets/scripts/theme.js').VoteGA.theme;

// The inline script in <head>, as the browser gets it.
const HEAD_SCRIPT = fs.readFileSync(path.join(REPO_ROOT, '_includes/theme-init.html'), 'utf8')
  .match(/<script>([\s\S]*?)<\/script>/)[1];

function storage(initial) {
  const data = Object.assign({}, initial);
  return {
    data,
    getItem: k => (k in data ? data[k] : null),
    setItem: (k, v) => { data[k] = String(v); },
    removeItem: k => { delete data[k]; },
  };
}

// A window whose storage throws, either on access (blocked cookies) or on use (quota).
const blockedWindow = () => Object.defineProperty({}, 'localStorage', { get() { throw new Error('blocked'); } });
const brokenWindow = () => ({ localStorage: {
  getItem() { throw new Error('x'); }, setItem() { throw new Error('x'); }, removeItem() { throw new Error('x'); },
} });

function element(attrs) {
  const a = Object.assign({}, attrs);
  return {
    attrs: a,
    getAttribute: n => (n in a ? a[n] : null),
    setAttribute: (n, v) => { a[n] = String(v); },
    removeAttribute: n => { delete a[n]; },
  };
}

function page() {
  const html = element();
  const metas = [
    element({ 'data-theme-color': 'light', 'data-color': 'L', content: 'L' }),
    element({ 'data-theme-color': 'dark', 'data-color': 'D', content: 'D' }),
  ];
  return { html, metas, doc: { documentElement: html, querySelectorAll: () => metas } };
}

test('read: a saved Light or Dark is used; anything else is Auto', () => {
  assert.strictEqual(T.read({ localStorage: storage({ 'votega-theme': 'dark' }) }), 'dark');
  assert.strictEqual(T.read({ localStorage: storage({ 'votega-theme': 'light' }) }), 'light');
  assert.strictEqual(T.read({ localStorage: storage({ 'votega-theme': 'blue' }) }), 'auto');
  assert.strictEqual(T.read({ localStorage: storage() }), 'auto');
});

test('storage that fails falls back to Auto and never throws', () => {
  for (const win of [blockedWindow(), brokenWindow()]) {
    assert.strictEqual(T.read(win), 'auto');
    T.save(win, 'dark');
    T.save(win, 'auto');
  }
});

test('save: Light and Dark are stored; Auto clears the saved choice', () => {
  const win = { localStorage: storage() };
  T.save(win, 'dark');
  assert.deepStrictEqual(win.localStorage.data, { 'votega-theme': 'dark' });
  T.save(win, 'auto');
  assert.deepStrictEqual(win.localStorage.data, {});
});

test('apply: Light and Dark set data-theme and both theme-color tags; Auto restores them', () => {
  const p = page();
  T.apply(p.doc, 'dark');
  assert.strictEqual(p.html.attrs['data-theme'], 'dark');
  assert.deepStrictEqual(p.metas.map(m => m.attrs.content), ['D', 'D']);
  T.apply(p.doc, 'light');
  assert.strictEqual(p.html.attrs['data-theme'], 'light');
  assert.deepStrictEqual(p.metas.map(m => m.attrs.content), ['L', 'L']);
  T.apply(p.doc, 'auto');
  assert.ok(!('data-theme' in p.html.attrs));
  assert.deepStrictEqual(p.metas.map(m => m.attrs.content), ['L', 'D']);
});

test('label names the current setting', () => {
  assert.strictEqual(T.label('auto'), 'Theme: Auto');
  assert.strictEqual(T.label('dark'), 'Theme: Dark');
});

function runHead(win) {
  const html = element();
  new Function('window', 'document', HEAD_SCRIPT)(win, { documentElement: html });
  return html.attrs;
}

test('head script applies only a saved Light or Dark, using the same storage key', () => {
  const win = { localStorage: storage() };
  T.save(win, 'dark');
  assert.deepStrictEqual(runHead(win), { 'data-theme': 'dark' });
  assert.deepStrictEqual(runHead({ localStorage: storage({ 'votega-theme': 'light' }) }), { 'data-theme': 'light' });
  assert.deepStrictEqual(runHead({ localStorage: storage({ 'votega-theme': 'auto' }) }), {});
  assert.deepStrictEqual(runHead({ localStorage: storage() }), {});
});

test('head script leaves Auto when storage fails', () => {
  assert.deepStrictEqual(runHead(blockedWindow()), {});
  assert.deepStrictEqual(runHead(brokenWindow()), {});
});
