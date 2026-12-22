// Dialog that dresses up a character: options, colors, live preview, random look.
import { icon } from './icons.js';
import { COLORS, CharacterSprites, OPTIONS, ORIGIN_X, ORIGIN_Y, randomLook } from './office-sprites.js';
import { esc } from './util.js';

const GROUPS = [
  { title: 'Pele', color: 'skin' },
  { title: 'Cabelo', option: 'hair', color: 'hairColor' },
  { title: 'Roupa', option: 'top', color: 'topColor' },
  { title: 'Parte de baixo', option: 'bottom', color: 'bottomColor' },
  { title: 'Óculos', option: 'glasses' },
  { title: 'Chapéu', option: 'hat' },
  { title: 'Acessório', option: 'accessory' },
  { title: 'Cor dos detalhes', color: 'extraColor', hint: 'Estampa, gravata, chapéu, acessório e visor.' },
];

const VIEW_W = 34, VIEW_H = 46;

export class LookEditor {
  /** onSave(id, look) resolves true when the look was stored. */
  constructor(parent, { onSave }) {
    this.onSave = onSave;
    this.dlg = document.createElement('dialog');
    this.dlg.className = 'modal of-dialog';
    this.dlg.setAttribute('aria-labelledby', 'of-look-title');
    this.dlg.innerHTML = this._html();
    parent.appendChild(this.dlg);
    this.canvas = this.dlg.querySelector('canvas');
    this.form = this.dlg.querySelector('form');

    this.form.addEventListener('submit', e => { e.preventDefault(); this._save(); });
    this.dlg.addEventListener('mousedown', e => { if (e.target === this.dlg) this.dlg.close(); });
    this.dlg.addEventListener('click', e => this._onClick(e));
    this.dlg.addEventListener('input', e => {
      if (e.target.dataset.custom) this._set({ [e.target.dataset.custom]: e.target.value.toLowerCase() });
    });
    this.dlg.addEventListener('close', () => clearInterval(this.timer));
  }

  get isOpen() { return this.dlg.open; }

  destroy() {
    clearInterval(this.timer);
    if (this.dlg.open) this.dlg.close();
  }

  _html() {
    const groups = GROUPS.map(g => `
      <fieldset class="of-group">
        <legend>${g.title}</legend>
        ${g.option ? `<div class="of-options">${OPTIONS[g.option].map(([id, name]) =>
          `<button type="button" class="of-option" data-key="${g.option}" data-value="${id}">${esc(name)}</button>`).join('')}</div>` : ''}
        ${g.color ? `<div class="of-colors">${COLORS[g.color].map((c, i) =>
          `<button type="button" class="of-color" data-key="${g.color}" data-value="${c}" style="--c1:${c}" aria-label="${g.title}: cor ${i + 1}"></button>`).join('')}
          <label class="of-color of-color-custom" title="Escolher outra cor">
            <input type="color" data-custom="${g.color}" aria-label="${g.title}: escolher outra cor" />${icon('plus', 13)}
          </label></div>` : ''}
        ${g.hint ? `<p class="hint">${g.hint}</p>` : ''}
      </fieldset>`).join('');
    return `<form method="dialog" novalidate>
      <div class="modal-panel" data-code="x07.esc.91be2d">
        <header class="modal-head">
          <h2 id="of-look-title">Personalizar</h2>
          <button type="button" class="btn btn-icon btn-ghost" data-close aria-label="Fechar">${icon('x')}</button>
        </header>
        <div class="modal-body of-look">
          <div class="of-preview">
            <canvas width="${VIEW_W}" height="${VIEW_H}" role="img" aria-label="Prévia do boneco"></canvas>
            <button type="button" class="btn btn-block" data-random>${icon('wand', 15)} Randomizar</button>
            <button type="button" class="btn btn-ghost btn-sm btn-block" data-turn>${icon('restart', 14)} Virar</button>
          </div>
          <div class="of-groups">${groups}</div>
        </div>
      </div>
      <footer class="modal-foot">
        <button type="button" class="btn btn-ghost" data-close>Cancelar</button>
        <button type="submit" class="btn btn-primary" data-save>Salvar</button>
      </footer>
    </form>`;
  }

  open(agent, look) {
    this.agentId = agent.id;
    this.turn = 0;
    this.clock = 0;
    this.dlg.querySelector('h2').textContent = `Personalizar ${agent.name}`;
    this._set(look);
    this.dlg.showModal();
    this.dlg.querySelector('.of-groups').scrollTop = 0;
    this.dlg.querySelector('[data-random]').focus();
    clearInterval(this.timer);
    this.timer = setInterval(() => { this.clock++; this._draw(); }, 160);
  }

  _onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    // [data-close] is handled by app.js, like in every dialog
    if (t.dataset.key) this._set({ [t.dataset.key]: t.dataset.value });
    else if (t.hasAttribute('data-random')) this._set(randomLook());
    else if (t.hasAttribute('data-turn')) { this.turn = (this.turn + 1) % 4; this._draw(); }
  }

  _set(changes) {
    this.look = { ...this.look, ...changes };
    this.sprites = new CharacterSprites(this.look);
    this.dlg.querySelectorAll('[data-key]').forEach(b =>
      b.setAttribute('aria-pressed', String(this.look[b.dataset.key] === b.dataset.value)));
    this.dlg.querySelectorAll('[data-custom]').forEach(input => {
      const color = this.look[input.dataset.custom];
      const custom = !COLORS[input.dataset.custom].includes(color);
      input.value = color;
      input.parentElement.classList.toggle('is-active', custom);
      input.parentElement.style.setProperty('--c1', custom ? color : 'transparent');
    });
    this._draw();
  }

  _draw() {
    const still = document.documentElement.dataset.motion === 'off' || matchMedia('(prefers-reduced-motion: reduce)').matches;
    const f = still ? 0 : this.clock % 4;
    const sprite = this.sprites.get({
      view: this.turn < 2 ? 'front' : 'back',
      flip: this.turn === 1 || this.turn === 2,
      legs: f === 1 ? 'walk1' : f === 3 ? 'walk2' : 'stand',
      arms: f === 1 ? 'swing1' : f === 3 ? 'swing2' : 'down',
      bob: f % 2 ? -1 : 0,
    });
    const ctx = this.canvas.getContext('2d');
    ctx.clearRect(0, 0, VIEW_W, VIEW_H);
    ctx.globalAlpha = 0.25;
    ctx.fillStyle = '#05030d';
    ctx.fillRect(VIEW_W / 2 - 8, VIEW_H - 7, 16, 3);
    ctx.fillRect(VIEW_W / 2 - 6, VIEW_H - 8, 12, 5);
    ctx.globalAlpha = 1;
    ctx.drawImage(sprite, VIEW_W / 2 - ORIGIN_X, VIEW_H - 5 - ORIGIN_Y);
  }

  async _save() {
    const btn = this.dlg.querySelector('[data-save]');
    btn.disabled = true;
    try {
      if (await this.onSave(this.agentId, this.look)) this.dlg.close();
    } finally {
      btn.disabled = false;
    }
  }
}
