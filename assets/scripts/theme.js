/*
 * theme.js — the Auto / Light / Dark control in the navbar (VoteGA.theme).
 *
 * Auto is the default: no data-theme attribute and nothing saved, so tokens.css follows
 * the system setting. Light or Dark sets data-theme on <html> and is saved in this
 * browser. _includes/theme-init.html applies a saved choice before first paint; it
 * reads the same key. If storage is blocked, the site stays on Auto.
 */
(function () {
  var KEY = 'votega-theme';
  var LABELS = { auto: 'Auto', light: 'Light', dark: 'Dark' };
  var ICONS = { auto: 'fa-circle-half-stroke', light: 'fa-sun', dark: 'fa-moon' };

  function valid(value) {
    return value === 'light' || value === 'dark' ? value : 'auto';
  }

  function read(win) {
    try { return valid(win.localStorage.getItem(KEY)); } catch (e) { return 'auto'; }
  }

  function save(win, choice) {
    try {
      if (valid(choice) === 'auto') win.localStorage.removeItem(KEY);
      else win.localStorage.setItem(KEY, choice);
    } catch (e) { /* The choice lasts for this page only. */ }
  }

  // Sets the theme on the page. The two theme-color tags are chosen by media query, so an
  // explicit choice gives both the same color.
  function apply(doc, choice) {
    var theme = valid(choice);
    if (theme === 'auto') doc.documentElement.removeAttribute('data-theme');
    else doc.documentElement.setAttribute('data-theme', theme);

    var metas = Array.prototype.slice.call(doc.querySelectorAll('meta[data-theme-color]'));
    var chosen = metas.filter(function (m) { return m.getAttribute('data-theme-color') === theme; })[0];
    metas.forEach(function (m) { m.setAttribute('content', (chosen || m).getAttribute('data-color')); });
  }

  function label(choice) {
    return 'Theme: ' + LABELS[valid(choice)];
  }

  function init(win, doc) {
    var control = doc.getElementById('themeControl');
    var toggle = doc.getElementById('themeToggle');

    function show(choice) {
      apply(doc, choice);
      if (!control || !toggle) return;
      toggle.setAttribute('aria-label', label(choice));
      toggle.setAttribute('title', label(choice));
      toggle.querySelector('.theme-control-icon').className =
        'theme-control-icon fa-solid ' + ICONS[choice];
      toggle.querySelector('.theme-control-text').textContent = label(choice);
      Array.prototype.forEach.call(control.querySelectorAll('[data-theme-choice]'), function (item) {
        item.setAttribute('aria-checked', String(item.getAttribute('data-theme-choice') === choice));
      });
    }

    show(read(win));
    if (control) {
      control.hidden = false;
      control.addEventListener('click', function (event) {
        var item = event.target.closest('[data-theme-choice]');
        if (!item) return;
        var choice = valid(item.getAttribute('data-theme-choice'));
        save(win, choice);
        show(choice);
        // The menu closes; return focus to the button, whose name now says the setting.
        toggle.focus();
      });
    }

    // Changed in another tab, or this page came back from the back/forward cache.
    win.addEventListener('storage', function (event) {
      if (event.key === KEY || event.key === null) show(read(win));
    });
    win.addEventListener('pageshow', function (event) {
      if (event.persisted) show(read(win));
    });
  }

  window.VoteGA = window.VoteGA || {};
  window.VoteGA.theme = { read: read, save: save, apply: apply, label: label };

  // Loaded with defer, so the navbar exists. Absent under node --test.
  if (window.document) init(window, window.document);
})();
