// Appearance: theme, accent color and effects, saved in localStorage.
//
// A classic script loaded synchronously in <head>, so the saved look is on the
// page before the first paint (no flash of the default theme). It exposes
// window.Appearance for the "Personalizar" page and the terminal.
(function () {
  const KEY = 'appearance';

  const THEMES = [
    { id: 'neon', name: 'Neon Noir', desc: 'Violeta-noite com ciano e magenta, cantos chanfrados.',
      effects: { glow: true, scan: true, shape: true } },
    { id: 'escuro', name: 'Escuro', desc: 'Grafite sóbrio com azul suave. Sem brilho, cantos arredondados.',
      effects: { glow: false, scan: false, shape: false } },
    { id: 'ambar', name: 'Âmbar CRT', desc: 'Fósforo âmbar de monitor antigo, com fonte mono.',
      effects: { glow: true, scan: true, shape: false } },
    { id: 'synthwave', name: 'Synthwave', desc: 'Roxo profundo com pôr do sol laranja e rosa.',
      effects: { glow: true, scan: true, shape: true } },
    { id: 'claro', name: 'Claro', desc: 'Fundo claro e limpo. O terminal continua escuro.', light: true,
      effects: { glow: false, scan: false, shape: false } },
  ];

  const ACCENTS = [
    { color: '#00e5ff', name: 'Ciano' },
    { color: '#5b8cff', name: 'Azul' },
    { color: '#a78bfa', name: 'Violeta' },
    { color: '#ff2bd6', name: 'Magenta' },
    { color: '#ff4d6d', name: 'Vermelho' },
    { color: '#ff9e3d', name: 'Laranja' },
    { color: '#ffcc33', name: 'Amarelo' },
    { color: '#3dffb0', name: 'Verde' },
  ];

  const EFFECTS = ['glow', 'scan', 'shape'];

  // null = use the theme's own default.
  const DEFAULTS = { theme: 'neon', accent: null, glow: null, scan: null, shape: null, motion: true, glitch: false };

  const isHex = v => typeof v === 'string' && /^#[0-9a-f]{6}$/i.test(v);
  const theme = id => THEMES.find(t => t.id === id) || THEMES[0];

  function load() {
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch { /* broken or blocked */ }
    const p = { ...DEFAULTS };
    if (THEMES.some(t => t.id === saved.theme)) p.theme = saved.theme;
    if (isHex(saved.accent)) p.accent = saved.accent.toLowerCase();
    for (const k of EFFECTS) if (typeof saved[k] === 'boolean') p[k] = saved[k];
    if (saved.motion === false) p.motion = false;
    if (saved.glitch === true) p.glitch = true;
    return p;
  }

  function save(p) {
    try { localStorage.setItem(KEY, JSON.stringify(p)); } catch { /* storage off: still applies for this visit */ }
  }

  /** Effect as it ends up on screen: the user's choice, else the theme default. */
  function effective(p, k) {
    return p[k] ?? theme(p.theme).effects[k];
  }

  function luminance(hex) {
    const [r, g, b] = [1, 3, 5].map(i => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function apply(p) {
    const root = document.documentElement;
    root.dataset.theme = p.theme;
    for (const k of EFFECTS) {
      if (p[k] === null || p[k] === undefined) delete root.dataset[k];
      else root.dataset[k] = p[k] ? 'on' : 'off';
    }
    if (p.motion === false) root.dataset.motion = 'off';
    else delete root.dataset.motion;
    // Cyberpunk Glitch modal style, independent of the theme.
    if (p.glitch) root.dataset.modal = 'glitch';
    else delete root.dataset.modal;

    if (p.accent) {
      const light = theme(p.theme).light;
      root.style.setProperty('--accent', p.accent);
      root.style.setProperty('--accent-hi', light
        ? `color-mix(in srgb, ${p.accent} 75%, black)`
        : `color-mix(in srgb, ${p.accent} 55%, white)`);
      root.style.setProperty('--on-accent', luminance(p.accent) > 0.4 ? '#0b0a14' : '#ffffff');
    } else {
      for (const v of ['--accent', '--accent-hi', '--on-accent']) root.style.removeProperty(v);
    }
    window.dispatchEvent(new CustomEvent('appearancechange', { detail: p }));
  }

  function set(changes) {
    const p = { ...load(), ...changes };
    save(p);
    apply(p);
    return p;
  }

  window.Appearance = { THEMES, ACCENTS, EFFECTS, DEFAULTS, load, save, apply, set, effective, theme };
  apply(load());
})();
