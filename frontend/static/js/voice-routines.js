// "Rotinas" of the Voz page: the list, and the form that creates or changes one.
import { voiceApi } from './api.js';
import { confirmDialog } from './dialogs.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { esc } from './util.js';
import { DAYS, STEPS_WITH_ARG, groups, move, phrasesOf, stepLabel, whenLabel } from './voice-view.js';

const DAY_NAMES = ['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo'];

export class VoiceRoutines {
  /** `saved(snapshot)`: the dashboard accepted a change. */
  constructor(root, { agents, saved }) {
    Object.assign(this, { root, agents, saved, list: [], name: 'Alan', catalog: null, draft: null, key: '' });
    root.addEventListener('click', e => this._click(e));
    root.addEventListener('input', e => this._input(e));
    root.addEventListener('change', e => this._change(e));
  }

  onCatalog(catalog) { this.catalog = catalog; this._draw(); }

  onVoice(v) { this.list = v.routines ?? []; this.name = v.name; this._draw(); }

  onAgents() { this._draw(); }

  /** Redraws only when something shown changed, and never under someone's typing. */
  _draw(force = false) {
    if (!this.catalog || (this.draft && !force)) return;
    const key = JSON.stringify([this.list, this.name, this.agents().map(a => [a.id, a.name])]);
    if (key === this.key && !force) return;
    this.key = key;
    this.root.innerHTML = this.draft ? this._form() : `${this.list.map(r => this._row(r)).join('')}
      <button type="button" class="btn" data-r="new">${icon('plus', 14)} Nova rotina</button>`;
  }

  _row(r) {
    const steps = r.steps.map(s => `<li>${esc(stepLabel(s, this.catalog, this.agents()))}</li>`).join('');
    const title = r.phrases.map(p => `“${esc(this.name)}, ${esc(p)}”`).join(' ou ');
    return `<article class="vz-routine" data-id="${esc(r.id)}">
      <div><strong>${title}</strong><small>${icon('clock', 13)} ${esc(whenLabel(r))}</small></div>
      <ol>${steps}</ol>
      <div class="vz-tools">
        <button type="button" class="btn btn-sm" data-r="edit">${icon('edit', 13)} Editar</button>
        <button type="button" class="btn btn-sm btn-ghost" data-r="delete">${icon('trash', 13)} Excluir</button>
      </div>
    </article>`;
  }

  _form() {
    const d = this.draft;
    const add = [...groups(this.catalog.commands.filter(c => c.step)).map(([name, list]) => [name, list.map(c => [c.id, c.title])]),
      ['Você escolhe', STEPS_WITH_ARG]];
    return `<form class="vz-form" novalidate>
      <div class="field"><label for="vz-r-phrases">Frase</label>
        <input class="input" id="vz-r-phrases" value="${esc(d.phrases)}" maxlength="480" autocomplete="off" placeholder="bom dia" />
        <small class="hint">O que você fala depois de “${esc(this.name)}”. Para mais de uma frase, separe com vírgula.</small></div>
      <div class="field"><span class="vz-label">O que ele faz, nesta ordem</span>
        <ol class="vz-steps">${d.steps.map((s, i) => this._step(s, i)).join('')}</ol>
        <select class="input" data-add aria-label="Adicionar passo"><option value="">Adicionar um passo…</option>${add.map(([name, list]) =>
          `<optgroup label="${esc(name)}">${list.map(([id, title]) => `<option value="${id}">${esc(title)}</option>`).join('')}</optgroup>`).join('')}</select>
        <small class="hint">Os e-mails demoram alguns minutos para ler, então ele fala deles no fim.</small></div>
      <div class="field"><label class="vz-confirm"><input type="checkbox" class="switch" data-auto ${d.auto ? 'checked' : ''} /> Rodar também sozinha, em um horário</label>
        <div class="vz-when" ${d.auto ? '' : 'hidden'}>
          <input type="time" class="input" data-at value="${esc(d.at)}" aria-label="Horário" />
          <div class="tk-days">${DAYS.map((l, i) => `<button type="button" data-r="day" data-day="${i}" class="${d.days.includes(i) ? 'active' : ''}"
            aria-pressed="${d.days.includes(i)}" aria-label="${DAY_NAMES[i]}" title="${DAY_NAMES[i]}">${l}</button>`).join('')}</div>
        </div></div>
      <small class="vz-err" role="alert"></small>
      <div class="vz-tools">
        <button type="submit" class="btn btn-primary btn-sm" data-r="save">Salvar</button>
        <button type="button" class="btn btn-sm btn-ghost" data-r="cancel">Cancelar</button>
      </div>
    </form>`;
  }

  _step(s, i) {
    const pick = (label, options) => `<select class="input" data-arg="${i}" aria-label="${label}">${options.map(([id, name]) =>
      `<option value="${esc(id)}" ${id === s.arg ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select>`;
    const named = STEPS_WITH_ARG.find(([id]) => id === s.do);
    const agents = this.agents().map(a => [a.id, a.name]);
    if (s.arg && !agents.some(([id]) => id === s.arg)) agents.push([s.arg, 'Agente que não existe mais']);
    const control = !named ? '' : s.do === 'say'
      ? `<input class="input" data-arg="${i}" value="${esc(s.arg)}" maxlength="300" placeholder="Vamos trabalhar" aria-label="Texto para falar" />`
      : s.do === 'goto' ? pick('Aba', Object.entries(this.catalog.pages)) : pick('Agente', agents);
    const tool = (what, name, title, off) => `<button type="button" class="btn btn-icon btn-ghost btn-sm" data-r="${what}" data-i="${i}"
      title="${title}" aria-label="${title}" ${off ? 'disabled' : ''}>${icon(name, 14)}</button>`;
    return `<li><span>${esc(named?.[1] ?? stepLabel(s, this.catalog, []))}</span>${control}<span class="vz-tools">
      ${tool('up', 'up', 'Subir', i === 0)}${tool('down', 'arrowDown', 'Descer', i === this.draft.steps.length - 1)}${tool('drop', 'x', 'Tirar', false)}</span></li>`;
  }

  _open(r) {
    this.draft = r
      ? { id: r.id, phrases: r.phrases.join(', '), steps: r.steps.map(s => ({ ...s })), at: r.at || '08:00', auto: !!r.at, days: [...r.days] }
      : { id: `r${Date.now().toString(36)}`, phrases: '', steps: [], at: '08:00', auto: false, days: [] };
    if (!this.draft.days.length) this.draft.days = [0, 1, 2, 3, 4];
    this._draw(true);
    this.root.querySelector('#vz-r-phrases').focus();
  }

  _input(e) {
    const { target: el } = e;
    if (!this.draft) return;
    if (el.id === 'vz-r-phrases') this.draft.phrases = el.value;
    if (el.dataset.arg !== undefined) this.draft.steps[el.dataset.arg].arg = el.value;
    if (el.dataset.at !== undefined) this.draft.at = el.value;
  }

  _change(e) {
    const { target: el } = e;
    e.stopPropagation(); // the page saves its own fields on change
    if (!this.draft) return;
    if (el.dataset.auto !== undefined) {
      this.draft.auto = el.checked;
      this.root.querySelector('.vz-when').hidden = !el.checked;
    }
    if (el.dataset.add !== undefined && el.value) {
      const first = { goto: Object.keys(this.catalog.pages)[0], start: this.agents()[0]?.id, stop: this.agents()[0]?.id }[el.value];
      this.draft.steps.push({ do: el.value, arg: first ?? '' });
      this._draw(true);
      this.root.querySelector(`[data-arg="${this.draft.steps.length - 1}"], [data-add]`).focus();
    }
  }

  async _click(e) {
    const el = e.target.closest('[data-r]');
    if (!el) return;
    e.preventDefault(); // "Salvar" submits the form
    const id = el.closest('[data-id]')?.dataset.id;
    const i = Number(el.dataset.i);
    const d = this.draft;
    switch (el.dataset.r) {
      case 'new': return this._open(null);
      case 'edit': return this._open(this.list.find(r => r.id === id));
      case 'cancel': this.draft = null; return this._draw(true);
      case 'delete': {
        const r = this.list.find(x => x.id === id);
        if (await confirmDialog({ title: 'Excluir rotina?', text: `“${r.phrases[0]}” deixa de funcionar.`, ok: 'Excluir' })) {
          this._save(this.list.filter(x => x.id !== id));
        }
        return undefined;
      }
      case 'up': d.steps = move(d.steps, i, -1); return this._draw(true);
      case 'down': d.steps = move(d.steps, i, 1); return this._draw(true);
      case 'drop': d.steps.splice(i, 1); return this._draw(true);
      case 'day': {
        const day = Number(el.dataset.day);
        d.days = d.days.includes(day) ? d.days.filter(x => x !== day) : [...d.days, day].sort();
        el.classList.toggle('active', d.days.includes(day));
        el.setAttribute('aria-pressed', d.days.includes(day));
        return undefined;
      }
      default: {
        const r = { id: d.id, phrases: phrasesOf(d.phrases), steps: d.steps, at: d.auto ? d.at : '', days: d.auto ? d.days : [] };
        if (d.auto && !d.at) { this.root.querySelector('.vz-err').textContent = 'Escolha o horário'; return undefined; }
        const known = this.list.some(x => x.id === r.id);
        return this._save(known ? this.list.map(x => (x.id === r.id ? r : x)) : [...this.list, r]);
      }
    }
  }

  async _save(routines) {
    try {
      const v = await voiceApi.setRoutines(routines);
      this.draft = null;
      this.key = '';
      this.saved(v);
    } catch (ex) {
      const err = this.root.querySelector('.vz-err');
      if (err) err.textContent = ex.message; else toast(ex.message, 'error');
    }
  }
}
