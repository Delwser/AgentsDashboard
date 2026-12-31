/**
 * The top bar tightens by itself. The number of tabs changes with the modules and their width with the theme,
 * so instead of fixed screen widths it measures: data-fit goes from 0 (everything) up to LEVELS (tabs scroll),
 * and css/modules.css says what each level takes away.
 */
export const LEVELS = 6;

export function fitLevel(fits) {
  for (let level = 0; level < LEVELS; level++) if (fits(level)) return level;
  return LEVELS;
}

export function mountTopbar(bar) {
  const last = bar.querySelector('.conn');
  const fits = level => {
    bar.dataset.fit = level;
    return last.getBoundingClientRect().right <= bar.getBoundingClientRect().right - parseFloat(getComputedStyle(bar).paddingRight) + 1;
  };
  let before = '';
  const fit = () => {
    // Measuring changes the layout: only when something that matters did.
    const now = JSON.stringify([bar.clientWidth, document.documentElement.className, document.documentElement.dataset,
      ...[...bar.querySelectorAll('.nav-link, .chip, .voice-ctl, .conn-label, .nav-badge')].map(e => (e.hidden ? '' : e.textContent.trim()))]);
    if (now === before) return;
    before = now;
    bar.dataset.fit = fitLevel(fits);
  };
  const again = () => { before = ''; fit(); };
  new ResizeObserver(fit).observe(bar);
  new MutationObserver(fit).observe(bar, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden'] });
  window.addEventListener('appearancechange', () => requestAnimationFrame(again));
  document.fonts?.ready.then(again);
  document.fonts?.addEventListener('loadingdone', again); // another theme, another font
  fit();
}
