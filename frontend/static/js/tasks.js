// "Tarefas" page: list grouped by day on the left, the chosen task on the right.
// The server works out the groups, due moments and reminders; this page only
// shows them and sends changes. Edits save on their own (text after a pause).
import { taskApi } from './api.js';
import { icon, hydrateIcons } from './icons.js';
import { toast } from './toast.js';
import { confirmDialog } from './dialogs.js';
import { esc } from './util.js';

const GROUPS = [
  ['overdue', 'Atrasadas'],
  ['today', 'Hoje'],
  ['tomorrow', 'Amanhã'],
  ['upcoming', 'Próximas'],
];
const REPEATS = [['none', 'Não'], ['daily', 'Todo dia'], ['weekdays', 'Dias da semana'], ['weekly', 'Toda semana'], ['monthly', 'Todo mês']];
const REMINDS = [['0', 'Na hora'], ['10', '10 min'], ['60', '1 h'], ['1440', '1 dia'], ['none', 'Sem lembrete']];
const PRIORITIES = [['high', 'Alta'], ['medium', 'Média'], ['low', 'Baixa'], ['none', 'Nenhuma']];
const SNOOZES = [['10m', '10 min'], ['1h', '1 h'], ['tomorrow', 'Amanhã']];
const WEEKDAY_BTNS = ['S', 'T', 'Q', 'Q', 'S', 'S', 'D']; // 0 = segunda
const WEEKDAY_NAMES = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'];
const FILTER_KEY = 'tasks.filter';
const SAVE_DELAY = 600;
const NARROW = 1000;

const pad = n => String(n).padStart(2, '0');
const todayISO = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const remindValue = t => (t.remind === null || t.remind === undefined ? 'none' : String(t.remind));

function parseLocal(iso) { // "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM", read as local time
  const [d, t = '00:00'] = iso.split('T');
  const [y, m, day] = d.split('-').map(Number);
  const [hh, mm] = t.split(':').map(Number);
  return new Date(y, m - 1, day, hh, mm);
}

function dayDiff(date) {
  const a = new Date(); a.setHours(0, 0, 0, 0);
  const b = new Date(date); b.setHours(0, 0, 0, 0);
  return Math.round((b - a) / 86_400_000);
}

const isAllDay = t => t.date && !t.time && !t.due_override;

/** Short "when" for a list row. */
function whenLabel(t) {
  if (t.group === 'done') {
    return t.done_at ? `feita ${parseLocal(t.done_at.slice(0, 16)).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' })}` : 'feita';
  }
  if (!t.due_at) return '';
  const at = parseLocal(t.due_at);
  const hm = isAllDay(t) ? '' : `${pad(at.getHours())}:${pad(at.getMinutes())}`;
  const dm = `${pad(at.getDate())}/${pad(at.getMonth() + 1)}`;
  const diff = dayDiff(at);
  if (diff === 0) return hm || 'hoje';
  if (diff === 1) return hm ? (t.group === 'tomorrow' ? hm : `amanhã ${hm}`) : 'amanhã';
  if (diff === -1) return `ontem${hm ? ` ${hm}` : ''}`;
  if (diff < 0) return `${dm}${hm ? ` ${hm}` : ''}`;
  return `${WEEKDAY_NAMES[(at.getDay() + 6) % 7]} ${dm}${hm ? ` ${hm}` : ''}`;
}

function repeatLabel(rep) {
  switch (rep.kind) {
    case 'daily': return 'todo dia';
    case 'weekly': return 'toda semana';
    case 'monthly': return 'todo mês';
    case 'weekdays': {
      const names = rep.days.map(d => WEEKDAY_NAMES[d]);
      return names.length > 1 ? `${names.slice(0, -1).join(', ')} e ${names.at(-1)}` : names[0] || '';
    }
    default: return '';
  }
}

function remindLabel(t) {
  if (!t.date || t.remind === null) return '';
  return { 0: 'na hora', 10: '10 min antes', 60: '1 h antes', 1440: '1 dia antes' }[t.remind] || '';
}

function segmented(name, options, cls = '') {
  return `<div class="segmented tk-seg ${cls}" role="radiogroup" data-seg="${name}">
    ${options.map(([v, label]) => `<button type="button" role="radio" data-value="${v}">${label}</button>`).join('')}
  </div>`;
}

export class TasksPage {
  constructor(root, { initialId = null } = {}) {
    this.root = root;
    this.tasks = [];
    this.byId = new Map();
    this.gcal = null;
    this.filter = localStorage.getItem(FILTER_KEY) === 'high' ? 'high' : 'all';
    this.selectedId = initialId;
    this.panelOpen = Boolean(initialId); // narrow screens: panel shown as an overlay
    this.draft = null;
    this.pending = {}; // text typed but not saved yet: name -> { id, value, timer }
    this.root.innerHTML = this._html();
    this.el = this.root.querySelector('.page-tasks');
    hydrateIcons(this.el);
    this.listEl = this.el.querySelector('.tk-list');
    this.panelEl = this.el.querySelector('.tk-panel');

    this._onClick = e => this._click(e);
    this.el.addEventListener('click', this._onClick);
    this.el.addEventListener('input', e => this._input(e));
    this.el.addEventListener('change', e => this._change(e));
    this.el.addEventListener('keydown', e => this._keydown(e));
    this.el.addEventListener('focusout', e => {
      if (e.target.name === 'title' || e.target.name === 'note') this._flushText(e.target.name);
    });
    this._onDocClick = e => {
      if (!e.target.closest('.tk-gcal')) this._toggleGcalMenu(false);
    };
    this._onKey = e => {
      if (e.key !== 'Escape' || document.querySelector('dialog[open]')) return;
      if (!this.el.querySelector('.tk-gcal-pop').hidden) { this._toggleGcalMenu(false); return; }
      if (this.narrow && this.panelOpen) this._closePanel();
    };
    this._onVisible = () => { if (!document.hidden) this.reload(); };
    document.addEventListener('click', this._onDocClick);
    document.addEventListener('keydown', this._onKey);
    document.addEventListener('visibilitychange', this._onVisible);
    this.resizeObs = new ResizeObserver(() => this._layout());
    this.resizeObs.observe(this.el);
    this.timer = setInterval(() => this.reload(), 60_000); // a task may have just become overdue

    this._syncFilter();
    this.reload().then(() => this._renderPanel());
    this._pollGcal();
  }

  destroy() {
    this._flushAll(); // leaving the tab must not drop what was just typed
    clearInterval(this.timer);
    clearTimeout(this.gcalTimer);
    this.resizeObs.disconnect();
    document.removeEventListener('click', this._onDocClick);
    document.removeEventListener('keydown', this._onKey);
    document.removeEventListener('visibilitychange', this._onVisible);
    this.destroyed = true;
  }

  // ── Data ──────────────────────────────────────────────────────────────────
  async reload() {
    try {
      const data = await taskApi.list();
      if (this.destroyed) return;
      this.tasks = data.tasks;
      this.byId = new Map(data.tasks.map(t => [t.id, t]));
      this._renderList();
      this._refreshPanelBits();
    } catch (err) {
      if (!this.destroyed) this.listEl.innerHTML = `<p class="tk-empty">Não deu para carregar as tarefas: ${esc(err.message)}</p>`;
    }
  }

  _changed() {
    window.dispatchEvent(new Event('taskschange'));
  }

  /** Run an API call, refresh the list, report errors. Returns the result or null. */
  async _act(promise) {
    try {
      const res = await promise;
      await this.reload();
      this._changed();
      return res ?? true;
    } catch (err) {
      toast(err.message, 'error');
      await this.reload();
      return null;
    }
  }

  // ── Selection ─────────────────────────────────────────────────────────────
  select(id) {
    id = id || null;
    if (id && !this.byId.has(id) && this.tasks.length) id = null; // deleted meanwhile
    const changed = id !== this.selectedId;
    if (changed) this._flushAll();
    this.selectedId = id;
    if (id) this.panelOpen = true;
    if (changed || !id) this._renderPanel();
    this._markSelected();
    this._layout();
  }

  _go(id) {
    const hash = id ? `#/tarefas/${id}` : '#/tarefas';
    if (location.hash !== hash) location.hash = hash; // the router calls select()
    else this.select(id);
  }

  _newTask() {
    this.panelOpen = true;
    if (this.selectedId) this._go(null);
    else this.select(null);
    this.panelEl.querySelector('[name="title"]')?.focus();
  }

  _closePanel() {
    this._flushAll();
    this.panelOpen = false;
    this._go(null);
    this._layout();
  }

  _layout() {
    this.narrow = this.el.clientWidth < NARROW;
    this.el.classList.toggle('tk-narrow', this.narrow);
    this.el.classList.toggle('tk-panel-open', this.narrow && this.panelOpen);
  }

  // ── Page ──────────────────────────────────────────────────────────────────
  _html() {
    return `<div class="page page-tasks">
      <div class="page-head">
        <div>
          <h1>Tarefas</h1>
          <p>Os lembretes chegam como notificação do Windows, mesmo com o navegador fechado.</p>
        </div>
        <div class="tk-head-actions">
          <div class="segmented tk-filter" role="radiogroup" aria-label="Filtro">
            <button type="button" role="radio" data-tk-filter="all">Todas</button>
            <button type="button" role="radio" data-tk-filter="high">Só Alta</button>
          </div>
          <div class="tk-gcal">
            <label class="tk-gcal-toggle" title="Enviar as tarefas com data para o Google Agenda">
              <input type="checkbox" class="switch" data-gcal-toggle disabled />
              <span>Google Agenda</span>
            </label>
            <button type="button" class="btn btn-ghost btn-icon btn-sm" data-gcal-menu aria-expanded="false"
              title="Configurar o Google Agenda" aria-label="Configurar o Google Agenda">${icon('gear', 16)}</button>
            <div class="term-menu tk-gcal-pop" hidden></div>
          </div>
          <button type="button" class="btn btn-primary" data-new>${icon('plus', 15)} Nova</button>
        </div>
      </div>
      <div class="tk-layout">
        <section class="panel tk-list-panel" aria-label="Lista de tarefas"><div class="tk-list"></div></section>
        <aside class="panel tk-panel" aria-label="Detalhes da tarefa"></aside>
        <div class="tk-backdrop" data-close-panel></div>
      </div>
    </div>`;
  }

  _syncFilter() {
    this.el.querySelectorAll('[data-tk-filter]').forEach(b => {
      const on = b.dataset.tkFilter === this.filter;
      b.classList.toggle('active', on);
      b.setAttribute('aria-checked', String(on));
    });
  }

  // ── List ──────────────────────────────────────────────────────────────────
  _renderList() {
    const visible = this.filter === 'high' ? this.tasks.filter(t => t.priority === 'high') : this.tasks;
    const by = g => visible.filter(t => t.group === g);
    if (!visible.length) {
      this.listEl.innerHTML = `<div class="tk-empty">${icon('checklist', 22)}<p>${this.filter === 'high'
        ? 'Nenhuma tarefa de prioridade Alta.'
        : 'Nenhuma tarefa. Crie a primeira em <b>+ Nova</b>.'}</p></div>`;
      return;
    }
    const groups = GROUPS.map(([g, label]) => {
      const items = by(g);
      if (!items.length) return '';
      return `<div class="tk-group tk-group-${g}">
        <h3 class="tk-group-head"><span>${label}</span><b>${items.length}</b></h3>
        ${items.map(t => this._rowHTML(t)).join('')}
      </div>`;
    }).join('');
    const nodate = by('nodate');
    const done = by('done');
    const openFold = key => (this.folds?.[key] ? ' open' : '');
    this.listEl.innerHTML = `${groups}
      ${nodate.length ? `<details class="tk-fold" data-fold="nodate"${openFold('nodate')}>
        <summary class="tk-group-head"><span>${icon('arrowDown', 13)} Sem data</span><b>${nodate.length}</b></summary>
        ${nodate.map(t => this._rowHTML(t)).join('')}
      </details>` : ''}
      ${done.length ? `<details class="tk-fold" data-fold="done"${openFold('done')}>
        <summary class="tk-group-head"><span>${icon('arrowDown', 13)} Concluídas</span><b>${done.length}</b>
          <button type="button" class="btn btn-ghost btn-sm tk-clear" data-clear-done>Limpar</button></summary>
        ${done.map(t => this._rowHTML(t)).join('')}
      </details>` : ''}`;
    this._markSelected();
  }

  _rowHTML(t) {
    const done = t.status === 'done';
    const meta = [
      t.repeat.kind !== 'none' ? `<span>${icon('repeat', 12)} ${repeatLabel(t.repeat)}</span>` : '',
      !done && remindLabel(t) ? `<span>${icon('bell', 12)} ${remindLabel(t)}</span>` : '',
    ].join('');
    const snooze = t.group === 'overdue' ? `
      <span class="tk-snooze">
        <button type="button" class="btn btn-ghost btn-sm" data-snooze-open title="Adiar">${icon('clock', 13)} Adiar</button>
        <span class="tk-snooze-opts">${SNOOZES.map(([m, l]) => `<button type="button" class="btn btn-sm" data-snooze="${m}">${l}</button>`).join('')}</span>
      </span>` : '';
    return `<div class="tk-row pri-${t.priority}${done ? ' is-done' : ''}" data-id="${t.id}">
      <button type="button" class="tk-check" data-${done ? 'reopen' : 'complete'}
        aria-label="${done ? 'Reabrir' : 'Concluir'} ${esc(t.title)}" title="${done ? 'Reabrir' : (t.repeat.kind !== 'none' ? 'Concluir esta vez' : 'Concluir')}">${done ? icon('check', 13) : ''}</button>
      <button type="button" class="tk-main" data-select>
        <span class="tk-title">${esc(t.title)}</span>
        ${meta ? `<span class="tk-meta">${meta}</span>` : ''}
      </button>
      <span class="tk-when${t.group === 'overdue' ? ' late' : ''}">${whenLabel(t)}</span>
      ${snooze}
    </div>`;
  }

  _markSelected() {
    this.listEl.querySelectorAll('.tk-row').forEach(r => r.classList.toggle('sel', r.dataset.id === this.selectedId));
  }

  // ── Panel ─────────────────────────────────────────────────────────────────
  _current() {
    return this.selectedId ? this.byId.get(this.selectedId) : this.draft;
  }

  _renderPanel() {
    const task = this.selectedId ? this.byId.get(this.selectedId) : null;
    if (!task) {
      this.selectedId = null;
      this.draft = { title: '', note: '', date: '', time: '', repeat: { kind: 'none', days: [] }, remind: 0, priority: 'none' };
    }
    const isNew = !task;
    this.panelEl.innerHTML = `
      <div class="panel-head">
        <h2>${icon(isNew ? 'plus' : 'edit', 15)} ${isNew ? 'Nova tarefa' : 'Tarefa'}</h2>
        <button type="button" class="btn btn-ghost btn-icon btn-sm tk-close" data-close-panel aria-label="Fechar">${icon('x', 15)}</button>
      </div>
      <form class="tk-form" autocomplete="off" onsubmit="return false">
        <div class="field">
          <label for="tk-title">Título</label>
          <input id="tk-title" class="input" name="title" maxlength="200" placeholder="O que precisa ser feito?" />
        </div>
        <div class="field">
          <label for="tk-note">Nota</label>
          <textarea id="tk-note" class="input" name="note" rows="3" maxlength="5000" placeholder="Opcional"></textarea>
        </div>
        <div class="tk-when-row">
          <div class="field">
            <label for="tk-date">Data</label>
            <div class="tk-clearable">
              <input id="tk-date" class="input" type="date" name="date" />
              <button type="button" class="btn btn-ghost btn-xs" data-clear-field="date" aria-label="Tirar a data">${icon('x', 12)}</button>
            </div>
          </div>
          <div class="field">
            <label for="tk-time">Hora</label>
            <div class="tk-clearable">
              <input id="tk-time" class="input" type="time" name="time" />
              <button type="button" class="btn btn-ghost btn-xs" data-clear-field="time" aria-label="Tirar a hora">${icon('x', 12)}</button>
            </div>
          </div>
        </div>
        <div class="field"><label>Repetir</label>${segmented('repeat', REPEATS, 'tk-seg-5')}
          <div class="tk-days" data-days>${WEEKDAY_BTNS.map((l, i) => `<button type="button" data-day="${i}" title="${WEEKDAY_NAMES[i]}" aria-label="${WEEKDAY_NAMES[i]}">${l}</button>`).join('')}</div>
        </div>
        <div class="field"><label>Lembrete</label>${segmented('remind', REMINDS, 'tk-seg-5')}</div>
        <div class="field"><label>Prioridade</label>${segmented('priority', PRIORITIES, 'tk-seg-prio')}</div>
        <p class="hint tk-hint" data-hint></p>
      </form>
      <div class="tk-foot">
        <div class="tk-foot-left" data-agenda></div>
        <div class="tk-foot-actions">
          ${isNew
            ? `<button type="button" class="btn btn-primary" data-create>${icon('plus', 15)} Criar</button>`
            : `<span class="tk-snooze-panel" data-panel-snooze></span>
               <button type="button" class="btn btn-ghost btn-danger" data-delete>${icon('trash', 15)} Apagar</button>
               <button type="button" class="btn btn-go" data-panel-complete></button>`}
        </div>
      </div>`;
    this._fillPanel(isNew ? this.draft : task, { force: true });
  }

  /** Put the task's values into the panel. Skips the field being typed in. */
  _fillPanel(t, { force = false } = {}) {
    const p = this.panelEl;
    for (const name of ['title', 'note', 'date', 'time']) {
      const input = p.querySelector(`[name="${name}"]`);
      if (input && (force || document.activeElement !== input)) input.value = t[name] || '';
    }
    const seg = (name, value) => p.querySelectorAll(`[data-seg="${name}"] button`).forEach(b => {
      const on = b.dataset.value === value;
      b.classList.toggle('active', on);
      b.setAttribute('aria-checked', String(on));
    });
    p.querySelectorAll('[data-clear-field]').forEach(b => { b.hidden = !t[b.dataset.clearField]; });
    seg('repeat', t.repeat.kind);
    seg('remind', remindValue(t));
    seg('priority', t.priority);
    const days = p.querySelector('[data-days]');
    days.hidden = t.repeat.kind !== 'weekdays';
    days.querySelectorAll('[data-day]').forEach(b => b.classList.toggle('active', t.repeat.days.includes(Number(b.dataset.day))));
    const noDate = !t.date;
    p.querySelectorAll('[data-seg="remind"] button').forEach(b => { b.disabled = noDate; });
    p.querySelector('[data-hint]').innerHTML = noDate
      ? `${icon('info', 13)}<span>Sem data a tarefa fica em "Sem data" e não tem lembrete.</span>`
      : (t.repeat.kind !== 'none' && t.series_start ? `${icon('info', 13)}<span>Concluir passa para a próxima data. Se esquecer, ela fica em "Atrasadas".</span>` : '');
    this._refreshPanelBits();
  }

  /** The parts of the panel that depend on server state (Agenda, complete, snooze). */
  _refreshPanelBits() {
    const t = this.selectedId ? this.byId.get(this.selectedId) : null;
    const agenda = this.panelEl.querySelector('[data-agenda]');
    if (!agenda) return;
    if (this.selectedId && !t) { this._closePanel(); return; } // deleted (here or in another tab)
    const subject = t || this.draft;
    agenda.innerHTML = this._agendaHTML(t, subject);
    if (!t) return;
    const done = t.status === 'done';
    const complete = this.panelEl.querySelector('[data-panel-complete]');
    complete.innerHTML = done ? `${icon('restart', 15)} Reabrir` : `${icon('check', 15)} ${t.repeat.kind !== 'none' ? 'Concluir esta vez' : 'Concluir'}`;
    complete.className = `btn ${done ? '' : 'btn-go'}`;
    this.panelEl.querySelector('[data-panel-snooze]').innerHTML = t.group === 'overdue'
      ? `<span class="tk-snooze-label">Adiar</span>${SNOOZES.map(([m, l]) => `<button type="button" class="btn btn-sm" data-panel-snooze-mode="${m}">${l}</button>`).join('')}`
      : '';
  }

  _agendaHTML(t, subject) {
    if (!subject.date) return '';
    if (this.gcal?.enabled) {
      if (!t) return `<span class="tk-agenda muted">${icon('calendar', 13)} Vai para a Agenda ao criar</span>`;
      if (t.status === 'done') return '';
      return t.gcal.event_id && !t.gcal.dirty
        ? `<span class="tk-agenda ok">${icon('check', 13)} Na Agenda</span>`
        : `<span class="tk-agenda muted">${icon('calendar', 13)} Enviando…</span>`;
    }
    if (!t || t.status === 'done') return '';
    return `<a class="btn btn-ghost btn-sm" href="${esc(t.gcal_url)}" target="_blank" rel="noopener"
      title="Abre o Google Agenda com o evento preenchido">${icon('calendar', 14)} Colocar na Agenda</a>`;
  }

  // ── Editing ───────────────────────────────────────────────────────────────
  /** Change one or more fields: saved at once (existing task) or kept in the draft. */
  async _set(changes) {
    const t = this._current();
    // A time needs a date: picking one alone means today
    if (changes.time && !(changes.date ?? t.date)) changes.date = todayISO();
    // Removing the date also removes the time
    if (changes.date === '' && t.time) changes.time = '';
    if (!this.selectedId) {
      Object.assign(this.draft, changes);
      this._fillPanel(this.draft);
      return;
    }
    await this._saveFields(this.selectedId, changes);
  }

  /** Save fields of a task, which may no longer be the one on screen. */
  async _saveFields(id, changes) {
    if (this.destroyed) { // page already gone: just send it
      taskApi.update(id, changes).then(() => this._changed()).catch(err => toast(err.message, 'error'));
      return;
    }
    const saved = await this._act(taskApi.update(id, changes));
    if (this.selectedId !== id || !this.byId.get(id)) return;
    this._fillPanel(this.byId.get(id), { force: !saved });
  }

  _saveTextSoon(name, value) {
    if (!this.selectedId) { this.draft[name] = value; return; }
    const prev = this.pending[name];
    if (prev && prev.id !== this.selectedId) this._flushText(name);
    clearTimeout(this.pending[name]?.timer);
    this.pending[name] = { id: this.selectedId, value, timer: setTimeout(() => this._flushText(name), SAVE_DELAY) };
  }

  _flushText(name) {
    const p = this.pending[name];
    if (!p) return;
    clearTimeout(p.timer);
    delete this.pending[name];
    if (name === 'title' && !p.value.trim()) return; // a task needs a title: keep the old one
    this._saveFields(p.id, { [name]: p.value });
  }

  _flushAll() {
    Object.keys(this.pending).forEach(name => this._flushText(name));
  }

  async _create() {
    const d = this.draft;
    const titleInput = this.panelEl.querySelector('[name="title"]');
    if (!d.title.trim()) {
      titleInput.classList.add('invalid');
      titleInput.focus();
      return;
    }
    const created = await this._act(taskApi.create(d));
    if (created) {
      toast('Tarefa criada', 'success');
      this._go(created.id);
    }
  }

  async _delete(t) {
    const ok = await confirmDialog({ title: `Apagar "${t.title}"?`, text: 'A tarefa some do painel e do Google Agenda.', ok: 'Apagar' });
    if (!ok) return;
    if (await this._act(taskApi.remove(t.id))) toast('Tarefa apagada', 'success'); // the reload closes the panel
  }

  async _toggleDone(id, done) {
    const t = this.byId.get(id);
    await this._act(done ? taskApi.reopen(id) : taskApi.complete(id));
    if (!done && t?.repeat.kind !== 'none') toast(`Próxima: ${whenLabel(this.byId.get(id)) || 'agendada'}`, 'info');
  }

  // ── Events ────────────────────────────────────────────────────────────────
  _click(e) {
    const b = e.target.closest('button, [data-close-panel], summary');
    if (!b) return;
    const row = b.closest('.tk-row');
    const id = row?.dataset.id;

    if (b.matches('[data-tk-filter]')) {
      this.filter = b.dataset.tkFilter;
      localStorage.setItem(FILTER_KEY, this.filter);
      this._syncFilter();
      this._renderList();
    } else if (b.matches('[data-new]')) {
      this._newTask();
    } else if (b.matches('[data-close-panel]')) {
      this._closePanel();
    } else if (b.matches('[data-select]')) {
      this.panelOpen = true;
      this._go(id);
    } else if (b.matches('[data-complete]')) {
      this._toggleDone(id, false);
    } else if (b.matches('[data-reopen]')) {
      this._toggleDone(id, true);
    } else if (b.matches('[data-snooze-open]')) {
      row.classList.toggle('snoozing');
    } else if (b.matches('[data-snooze]')) {
      this._act(taskApi.snooze(id, b.dataset.snooze));
    } else if (b.matches('[data-clear-done]')) {
      e.preventDefault(); // don't fold the list
      this._clearDone();
    } else if (b.matches('summary')) {
      const fold = b.parentElement.dataset.fold;
      this.folds = { ...this.folds, [fold]: !b.parentElement.open };
    } else if (b.matches('[data-seg] button')) {
      this._segment(b.closest('[data-seg]').dataset.seg, b.dataset.value);
    } else if (b.matches('[data-day]')) {
      const t = this._current();
      const day = Number(b.dataset.day);
      const days = t.repeat.days.includes(day) ? t.repeat.days.filter(d => d !== day) : [...t.repeat.days, day].sort();
      if (!days.length) { toast('Escolha pelo menos um dia', 'info'); return; }
      this._set({ repeat: { kind: 'weekdays', days } });
    } else if (b.matches('[data-clear-field]')) {
      this._set({ [b.dataset.clearField]: '' });
    } else if (b.matches('[data-create]')) {
      this._create();
    } else if (b.matches('[data-delete]')) {
      this._delete(this.byId.get(this.selectedId));
    } else if (b.matches('[data-panel-complete]')) {
      const t = this.byId.get(this.selectedId);
      this._toggleDone(t.id, t.status === 'done');
    } else if (b.matches('[data-panel-snooze-mode]')) {
      this._act(taskApi.snooze(this.selectedId, b.dataset.panelSnoozeMode));
    } else if (b.matches('[data-gcal-menu]')) {
      this._toggleGcalMenu();
    } else if (b.matches('[data-gcal-connect]')) {
      this._gcalAction(taskApi.connectGcal());
    } else if (b.matches('[data-gcal-clear]')) {
      this._clearAgenda();
    }
  }

  _segment(name, value) {
    const t = this._current();
    if (name === 'repeat') {
      const days = value === 'weekdays' ? (t.repeat.days.length ? t.repeat.days : [(new Date().getDay() + 6) % 7]) : [];
      this._set({ repeat: { kind: value, days } });
    } else if (name === 'remind') {
      this._set({ remind: value === 'none' ? null : Number(value) });
    } else if (name === 'priority') {
      this._set({ priority: value });
    }
  }

  _input(e) {
    const name = e.target.name;
    if (name === 'title' || name === 'note') {
      e.target.classList.remove('invalid');
      this._saveTextSoon(name, e.target.value);
    }
  }

  _change(e) {
    const name = e.target.name;
    if (name === 'date' && e.target.value && Number(e.target.value.slice(0, 4)) < 1900) return; // still typing the year
    if (name === 'date' || name === 'time') this._set({ [name]: e.target.value });
    else if (e.target.matches('[data-gcal-toggle]')) this._gcalAction(taskApi.setGcal(e.target.checked));
  }

  _keydown(e) {
    if (e.key === 'Enter' && e.target.name === 'title' && !this.selectedId) {
      e.preventDefault();
      this.draft.title = e.target.value;
      this._create();
    }
  }

  async _clearDone() {
    const n = this.tasks.filter(t => t.status === 'done').length;
    const ok = await confirmDialog({
      title: `Apagar ${n} ${n === 1 ? 'tarefa concluída' : 'tarefas concluídas'}?`,
      text: 'Elas somem de vez.', ok: 'Apagar',
    });
    if (ok) await this._act(taskApi.clearDone()); // the reload closes the panel if its task went away
  }

  // ── Google Agenda corner ──────────────────────────────────────────────────
  async _pollGcal() {
    clearTimeout(this.gcalTimer);
    try {
      const st = await taskApi.gcal();
      if (this.destroyed) return;
      const before = this.gcal;
      this.gcal = st;
      this._renderGcal();
      if (before && (before.state !== st.state || before.pending !== st.pending || before.enabled !== st.enabled)) {
        await this.reload(); // "Na Agenda" marks follow the sync
      } else if (!before) {
        this._refreshPanelBits();
      }
    } catch { /* server restarting */ }
    if (this.destroyed) return;
    const fast = ['connecting', 'syncing'].includes(this.gcal?.state);
    this.gcalTimer = setTimeout(() => this._pollGcal(), fast ? 5000 : 30_000);
  }

  async _gcalAction(promise) {
    try {
      this.gcal = await promise;
      this._renderGcal();
      await this.reload();
    } catch (err) {
      toast(err.message, 'error');
    }
    this._pollGcal();
  }

  _toggleGcalMenu(open) {
    const pop = this.el.querySelector('.tk-gcal-pop');
    const btn = this.el.querySelector('[data-gcal-menu]');
    open = open ?? pop.hidden;
    pop.hidden = !open;
    btn.setAttribute('aria-expanded', String(open));
    btn.classList.toggle('active', open);
  }

  _renderGcal() {
    const st = this.gcal;
    if (!st) return;
    const toggle = this.el.querySelector('[data-gcal-toggle]');
    toggle.checked = st.enabled;
    toggle.disabled = !st.connected || st.state === 'connecting';
    const hm = st.last_sync ? st.last_sync.slice(11, 16) : '';
    const text = {
      no_client: 'Falta o arquivo de credenciais do Google.',
      disconnected: 'Conta Google não conectada.',
      connecting: 'Abrindo o login do Google no navegador…',
      off: 'Sincronização desligada.',
      ok: hm ? `Sincronizado às ${hm}` : 'Sincronizado',
      syncing: `Enviando ${st.pending} ${st.pending === 1 ? 'mudança' : 'mudanças'}…`,
      offline: 'Sem internet — tentando de novo',
      reauth: 'O login do Google expirou.',
    }[st.state] || '';
    const dot = { ok: 'running', syncing: 'starting', connecting: 'starting', offline: 'crashed', reauth: 'crashed' }[st.state] || 'stopped';
    const steps = st.state === 'no_client' ? `
      <ol class="tk-steps">
        <li>Crie um projeto no Google Cloud e ative a Google Calendar API.</li>
        <li>Crie um ID do cliente OAuth do tipo "App para computador".</li>
        <li>Baixe o JSON e salve como <code>backend/google_client.json</code>.</li>
        <li>Publique o app como "Em produção" e volte aqui para conectar.</li>
      </ol>
      <p class="hint">${icon('info', 13)}<span>Guia completo, passo a passo: <code>docs/google-agenda.md</code></span></p>` : '';
    const connect = ['disconnected', 'reauth'].includes(st.state)
      ? `<button type="button" class="btn btn-primary btn-sm" data-gcal-connect>${icon('external', 14)} ${st.state === 'reauth' ? 'Reconectar conta Google' : 'Conectar'}</button>` : '';
    const clear = st.connected
      ? `<button type="button" class="term-menu-item tk-danger-item" data-gcal-clear>${icon('trash', 15)}<span>Limpar agenda do painel</span></button>` : '';
    const error = st.error && !['offline'].includes(st.state) ? `<p class="tk-gcal-error">${esc(st.error)}</p>` : '';
    this.el.querySelector('.tk-gcal-pop').innerHTML = `
      <div class="tk-gcal-state"><i class="dot ${dot}"></i><span>${esc(text)}</span></div>
      ${error}${steps}${connect ? `<div class="tk-gcal-actions">${connect}</div>` : ''}
      <p class="hint">${icon('calendar', 13)}<span>Só as tarefas com data vão para a agenda "Tarefas do painel". Editar o evento no Google não muda a tarefa.</span></p>
      ${clear}`;
    this.el.querySelector('[data-gcal-menu]').classList.toggle('tk-attention', ['reauth', 'offline'].includes(st.state));
  }

  async _clearAgenda() {
    this._toggleGcalMenu(false);
    const ok = await confirmDialog({
      title: 'Limpar a agenda "Tarefas do painel"?',
      text: 'Apaga do Google todos os eventos criados pelo painel e desliga a sincronização. As tarefas continuam aqui.',
      ok: 'Limpar',
    });
    if (ok) {
      await this._gcalAction(taskApi.clearGcal());
      toast('Agenda do painel limpa', 'success');
    }
  }
}
