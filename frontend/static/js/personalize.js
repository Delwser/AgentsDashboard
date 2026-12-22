// "Personalizar" page: pick a theme, an accent color and the visual effects.
// Every change applies right away and is saved by window.Appearance.
import { icon, hydrateIcons } from './icons.js';
import { esc } from './util.js';
import { mountProgramPanel, programReady } from './program.js';

const A = window.Appearance;

const EFFECT_ROWS = [
  { key: 'glow', title: 'Brilho neon', text: 'Halo luminoso em botões, indicadores e títulos.' },
  { key: 'scan', title: 'Linhas de varredura', text: 'Listras finas sobre a tela, como num monitor antigo.' },
  { key: 'shape', title: 'Cantos chanfrados', text: 'Cantos cortados na diagonal. Desligado, ficam arredondados.' },
];

function previewHTML(t) {
  // A tiny mock of the dashboard, painted with the theme's own variables.
  return `<div class="theme-preview" data-theme="${t.id}" aria-hidden="true">
    <div class="tp-top"><i class="tp-logo"></i><span class="tp-name">Agents</span><i class="tp-tab"></i></div>
    <div class="tp-body">
      <div class="tp-side"><i class="tp-btn"></i><i class="tp-row active"></i><i class="tp-row"></i><i class="tp-row"></i></div>
      <div class="tp-main">
        <span class="tp-title">Visão geral</span>
        <div class="tp-cards"><i class="tp-card ok"></i><i class="tp-card"></i><i class="tp-card err"></i></div>
      </div>
    </div>
  </div>`;
}

export class PersonalizePage {
  constructor(root) {
    this.root = root;
    this.root.innerHTML = this._html();
    this.el = this.root.querySelector('.page-personalize');
    hydrateIcons(this.el);
    this.el.addEventListener('click', e => this._onClick(e));
    this.el.addEventListener('change', e => this._onChange(e));
    this.el.addEventListener('input', e => {
      if (e.target.matches('[data-accent-custom]')) this._set({ accent: e.target.value.toLowerCase() });
    });
    this._sync();
    programReady.then(info => mountProgramPanel(this.el.querySelector('[data-program]'), info));
  }

  _html() {
    const themes = A.THEMES.map(t => `
      <button type="button" class="theme-card" role="radio" data-pick-theme="${t.id}">
        ${previewHTML(t)}
        <span class="theme-card-text">
          <strong>${esc(t.name)}</strong>
          <span>${esc(t.desc)}</span>
        </span>
        <span class="theme-check">${icon('check', 14)}</span>
      </button>`).join('');

    const swatches = A.ACCENTS.map(a => `
      <button type="button" class="swatch" role="radio" data-pick-accent="${a.color}"
        style="--sw: ${a.color}" title="${esc(a.name)}" aria-label="${esc(a.name)}"></button>`).join('');

    const effects = EFFECT_ROWS.map(r => `
      <label class="switch-row">
        <span><strong>${r.title}</strong><small>${r.text}</small></span>
        <input type="checkbox" class="switch" data-effect="${r.key}" />
      </label>`).join('');

    return `<div class="page page-personalize">
      <div class="page-head">
        <div>
          <h1>Personalizar</h1>
          <p>Troque o visual quando quiser: vale na hora e fica salvo neste navegador.</p>
        </div>
        <button type="button" class="btn btn-ghost" data-reset>${icon('restart', 15)} Restaurar padrão</button>
      </div>

      <section class="panel">
        <div class="panel-head"><h2>${icon('palette', 15)} Tema</h2></div>
        <div class="theme-grid" role="radiogroup" aria-label="Tema">${themes}</div>
      </section>

      <div class="pz-row">
        <section class="panel">
          <div class="panel-head"><h2>${icon('sparkles', 15)} Cor de destaque</h2></div>
          <div class="pz-body">
            <p class="hint">A cor de botões, links, abas e indicadores. "Do tema" usa a cor original de cada tema.</p>
            <div class="swatches" role="radiogroup" aria-label="Cor de destaque">
              <button type="button" class="swatch swatch-theme" role="radio" data-pick-accent="">Do tema</button>
              ${swatches}
              <label class="swatch swatch-custom" title="Escolher outra cor">
                <input type="color" data-accent-custom aria-label="Escolher outra cor" />
                ${icon('plus', 14)}
              </label>
            </div>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head"><h2>${icon('wand', 15)} Efeitos</h2></div>
          <div class="pz-body">
            ${effects}
            <label class="switch-row">
              <span><strong>Animações</strong><small>Deslizes, entrada dos modais e pulsos dos indicadores.</small></span>
              <input type="checkbox" class="switch" data-motion />
            </label>
            <p class="hint">${icon('info', 13)}<span>Trocar de tema volta brilho, varredura e cantos ao padrão do tema novo.</span></p>
          </div>
        </section>
      </div>

      <section class="panel">
        <div class="panel-head"><h2>${icon('layers', 15)} Modais</h2></div>
        <div class="pz-body pz-modal">
          <label class="switch-row">
            <span>
              <strong>Modal Cyberpunk Glitch</strong>
              <small>Formulários e avisos abrem como um terminal invadido: a barra lateral acende, o painel se desenrola, o título falha e os botões ficam soltos embaixo. Usa a cor de destaque do tema.</small>
            </span>
            <input type="checkbox" class="switch" data-glitch />
          </label>
          <button type="button" class="btn" data-test-modal>${icon('play', 14)} Ver prévia</button>
        </div>
      </section>

      <div data-program></div>
    </div>`;
  }

  _set(changes) {
    A.set(changes);
    this._sync();
  }

  _onClick(e) {
    const t = e.target.closest('[data-pick-theme], [data-pick-accent], [data-reset], [data-test-modal]');
    if (!t) return;
    if (t.hasAttribute('data-test-modal')) return this._previewGlitch();
    if (t.dataset.pickTheme) return this._set({ theme: t.dataset.pickTheme, glow: null, scan: null, shape: null });
    if (t.hasAttribute('data-pick-accent')) return this._set({ accent: t.dataset.pickAccent || null });
    if (t.hasAttribute('data-reset')) return this._set({ ...A.DEFAULTS });
  }

  _onChange(e) {
    const t = e.target;
    if (t.dataset.effect) {
      const k = t.dataset.effect;
      const p = A.load();
      // Matching the theme default stores "no preference", so the next theme change still resets it.
      this._set({ [k]: t.checked === A.theme(p.theme).effects[k] ? null : t.checked });
    } else if (t.hasAttribute('data-motion')) {
      this._set({ motion: t.checked });
    } else if (t.hasAttribute('data-glitch')) {
      this._set({ glitch: t.checked });
    }
  }

  /** Open the demo dialog (always in the glitch style) and apply the choice made in it. */
  _previewGlitch() {
    const dlg = document.getElementById('dlg-demo');
    const on = A.load().glitch;
    const no = document.getElementById('demo-no');
    no.textContent = on ? 'Desligar' : 'Agora não';
    no.value = on ? 'off' : 'cancel';
    document.getElementById('demo-ok').textContent = on ? 'Manter' : 'Usar este';
    dlg.returnValue = '';
    dlg.showModal();
    dlg.addEventListener('close', () => {
      if (dlg.returnValue === 'ok') this._set({ glitch: true });
      else if (dlg.returnValue === 'off') this._set({ glitch: false });
    }, { once: true });
  }

  /** Reflect the saved preferences in the controls (no re-render, so focus stays put). */
  _sync() {
    const p = A.load();
    this.el.querySelectorAll('[data-pick-theme]').forEach(b => {
      const on = b.dataset.pickTheme === p.theme;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-checked', String(on));
    });
    const custom = p.accent && !A.ACCENTS.some(a => a.color === p.accent);
    this.el.querySelectorAll('[data-pick-accent]').forEach(b => {
      const on = (b.dataset.pickAccent || null) === p.accent;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-checked', String(on));
    });
    const customEl = this.el.querySelector('.swatch-custom');
    customEl.classList.toggle('is-active', !!custom);
    customEl.style.setProperty('--sw', custom ? p.accent : 'transparent');
    this.el.querySelector('[data-accent-custom]').value = p.accent || '#00e5ff';
    for (const k of A.EFFECTS) this.el.querySelector(`[data-effect="${k}"]`).checked = A.effective(p, k);
    this.el.querySelector('[data-motion]').checked = p.motion !== false;
    this.el.querySelector('[data-glitch]').checked = !!p.glitch;
  }
}
