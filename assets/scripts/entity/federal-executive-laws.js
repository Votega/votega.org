/* The "Signed Legislation" tab of the President's page, moved out of
 * _includes/entity/federal-executive.html. Loaded as a classic script before that page's
 * inline block, whose esc(), fmt() and safeUrl() it uses at call time. */
  async function loadSignedLegislation(official) {
    const container = document.getElementById('signedLegislation');
    if (!container) return;

    const LAWS_URL  = 'assets/data/presidential-laws.json';
    const PAGE_SIZE = 25;
    let   offset    = 0;
    let   allLaws   = [];

    try {
      const res = await fetch(getBasePath() + LAWS_URL);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();

      allLaws = data.laws || [];
      const meta = data.metadata || {};

      if (!allLaws.length) {
        container.innerHTML = `<p style="color:var(--color-text-muted);font-size:0.875rem;">No signed legislation found for this term.</p>`;
        return;
      }

      // A law Congress enacted over a veto is listed, but the President did not sign it.
      const overVeto    = allLaws.filter(l => l.enactedOverVeto === true).length;
      const signedCount = allLaws.length - overVeto;

      // Update tab label with the count of laws signed
      const tabBtn = document.querySelector('[data-tab="signedLegislation"]');
      if (tabBtn) tabBtn.textContent = `Signed Legislation (${signedCount})`;

      function renderPage() {
        const slice   = allLaws.slice(0, offset + PAGE_SIZE);
        const hasMore = slice.length < allLaws.length;

        const items = slice.map(law => {
          // Prefer an explicit public-law number; fall back to the one GovInfo
          // confirms via the package id (Congress.gov often lags on this field).
          let plNum = law.publicLawNumber;
          if (!plNum && law.govinfoPackageId) {
            const m = law.govinfoPackageId.match(/^PLAW-(\d+)publ(\d+)$/);
            if (m) plNum = `${m[1]}-${m[2]}`;
          }
          const lawNum   = plNum ? `P.L. ${esc(plNum)}` : esc(law.billLabel);
          const billId   = plNum ? esc(law.billLabel) : '';
          const date     = law.signingDate ? fmt(law.signingDate) : '—';
          const policy   = law.policyArea
            ? `<span class="law-policy">${esc(law.policyArea)}</span>`
            : '';
          const metaParts = [date];
          if (billId) metaParts.push(billId);

          // GovInfo (GPO) provenance — only when the enrichment fields are present.
          const authed = law.gpoAuthenticated && law.officialPdfUrl;
          const badge  = authed
            ? `<span class="law-badge" title="Authenticated by the U.S. Government Publishing Office">✓ GPO authenticated</span>`
            : '';
          const links = authed
            ? `<div class="law-links">
                 <a href="${safeUrl(law.officialPdfUrl)}" target="_blank" rel="noopener">Official law text (GPO PDF)</a>
               </div>`
            : '';
          const shaRow = law.sha256Pdf
            ? `<div class="lv-row"><span class="lv-k">PDF SHA-256</span><span class="lv-v lv-mono">${esc(law.sha256Pdf)}</span></div>`
            : '';
          const verify = authed
            ? `<details class="law-verify">
                 <summary>Verify integrity</summary>
                 <div class="law-verify-body">
                   <div class="lv-row"><span class="lv-k">Source</span><span class="lv-v">GovInfo · <a href="${safeUrl(law.officialTextUrl)}" target="_blank" rel="noopener">${esc(law.govinfoPackageId)}</a></span></div>
                   <div class="lv-row"><span class="lv-k">Signed by</span><span class="lv-v">U.S. Government Publishing Office</span></div>
                   ${shaRow}
                 </div>
               </details>`
            : '';

          return `<li class="law-item">
            <div class="law-header">
              <span class="law-id">${lawNum}</span>${badge}
              <a class="law-title" href="${safeUrl(law.congressUrl)}" target="_blank" rel="noopener">${esc(law.title)}</a>${policy}
            </div>
            <div class="law-meta">${law.enactedOverVeto === true ? 'Enacted over the President’s veto' : 'Signed'} ${metaParts.join(' · ')}</div>
            ${links}${verify}
          </li>`;
        }).join('');

        const termStart = meta.termStart || official.termStart || '2025-01-20';
        const metaBar = `<p class="law-meta-bar">
          ${signedCount} laws signed this term (since ${fmt(termStart)})${overVeto ? ` · ${overVeto} enacted over a veto` : ''} ·
          <a href="https://www.congress.gov/public-laws/${meta.congress || 119}" target="_blank" rel="noopener">View all on Congress.gov →</a>
        </p>`;

        const loadMoreBtn = hasMore
          ? `<button class="law-load-more" id="lawLoadMore">Load more (${allLaws.length - slice.length} remaining)</button>`
          : '';

        container.innerHTML = `${metaBar}<ul class="law-list">${items}</ul>${loadMoreBtn}`;

        const btn = document.getElementById('lawLoadMore');
        if (btn) {
          btn.addEventListener('click', () => {
            offset += PAGE_SIZE;
            renderPage();
          });
        }
      }

      renderPage();

    } catch (err) {
      console.error('loadSignedLegislation()', err);
      container.innerHTML = `<p style="color:var(--color-warning);font-size:0.875rem;">Signed legislation is temporarily unavailable. <a href="https://www.congress.gov/public-laws/119" target="_blank" rel="noopener">View public laws on Congress.gov →</a></p>`;
    }
  }
