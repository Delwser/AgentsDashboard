/**
 * Small window in the corner with what is being installed. It lives outside the pages, so it stays while
 * the person goes around the dashboard, and comes back after a reload.
 *
 * To show something in it, register a source once and tell what happens:
 *   installs.add({ id, name, read, retry });
 *   installs.check(id);          // `read` answers the state; asked again every second while it installs
 *   installs.update(id, state);  // or, without `read`, whoever receives the state passes it on
 * state: { state, step, percent, error }, plus stage/stages ("Etapa 1 de 2") and elapsed (seconds) if known.
 * `state.state`: installing (or downloading, running) | ready | error | anything else = not installed.
 * percent: a measured number, or null: then the bar just moves. `retry` starts it again.
 */
import { icon } from './icons.js';
import { esc } from './util.js';

const KEY = 'installs';
const POLL = 1000;
const DONE_STAYS = 12_000;
const BUSY = ['installing', 'downloading', 'running'];
const VANISHED = 'A instalação foi interrompida antes de terminar.';

export class Installs {
  constructor({ storage = globalThis.localStorage, clock = Date.now, later = (fn, ms) => setTimeout(fn, ms) } = {}) {
    Object.assign(this, { storage, clock, later, items: new Map(), watchers: new Map(), draw: () => {} });
    let saved = null;
    try { saved = JSON.parse(storage.getItem(KEY)); } catch { /* storage off or broken */ }
    /** Installations the person is following, by id: what became of them must still be told. */
    this.followed = new Set(Array.isArray(saved?.followed) ? saved.followed.filter(id => typeof id === 'string') : []);
    this.collapsed = saved?.collapsed === true;
  }

  add({ id, name, read = null, retry = null }) {
    const old = this.items.get(id) ?? { id, phase: null, turn: 0, waiting: false, retrying: false };
    this.items.set(id, Object.assign(old, { name, read, retry }));
  }

  /** What is on screen: phase is busy, done or error. */
  shown() { return [...this.items.values()].filter(e => e.phase); }

  /** Tells `fn` every state of an installation, on screen or not. Returns how to stop. */
  watch(id, fn) {
    const all = this.watchers.get(id) ?? new Set();
    this.watchers.set(id, all.add(fn));
    return () => all.delete(fn);
  }

  update(id, s) {
    const e = this.items.get(id);
    if (!e || !s) return;
    for (const fn of this.watchers.get(id) ?? []) fn(s);
    if (BUSY.includes(s.state)) {
      const { step, percent, stage, stages, elapsed } = s;
      Object.assign(e, { phase: 'busy', step, percent, stage, stages, elapsed, at: this.clock() });
      this._follow(id, true);
    } else if (this.followed.has(id)) {
      if (s.state === 'ready') {
        e.phase = 'done';
        this._follow(id, false);
      } else if (s.state === 'error' || e.phase !== 'error') {
        this._fail(e, s.state === 'error' ? s.error : VANISHED);
      }
    }
    this.draw();
  }

  async check(id) {
    const e = this.items.get(id);
    if (!e?.read) return;
    const turn = ++e.turn; // an older answer that arrives later is worth nothing
    let s;
    try {
      s = await e.read();
    } catch (err) {
      if (turn !== e.turn || !this.followed.has(id) || e.phase === 'error') return;
      if (err.status) { this._fail(e, err.message); this.draw(); } else this._again(e); // dashboard restarting
      return;
    }
    if (turn !== e.turn) return;
    this.update(id, s);
    if (e.phase === 'busy') this._again(e);
  }

  async retry(id) {
    const e = this.items.get(id);
    if (!e?.retry || e.retrying) return;
    e.retrying = true;
    this.draw();
    try {
      await e.retry();
      await this.check(id);
    } catch (err) {
      this._fail(e, err.message);
    } finally {
      e.retrying = false;
      this.draw();
    }
  }

  close(id) {
    const e = this.items.get(id);
    if (e) e.phase = null;
    this._follow(id, false);
    this.draw();
  }

  collapse(yes) {
    this.collapsed = yes;
    this._save();
    this.draw();
  }

  _again(e) {
    if (e.waiting) return;
    e.waiting = true;
    this.later(() => {
      e.waiting = false;
      return this.followed.has(e.id) && e.phase !== 'error' ? this.check(e.id) : null;
    }, POLL);
  }

  _fail(e, error) {
    if (e.phase !== 'error') this.collapsed = false; // an error is never hidden
    Object.assign(e, { phase: 'error', error });
    this._follow(e.id, true);
  }

  _follow(id, yes) {
    if (yes) this.followed.add(id); else this.followed.delete(id);
    this._save();
  }

  _save() {
    const text = JSON.stringify({ followed: [...this.followed], collapsed: this.collapsed });
    if (text === this.saved) return;
    this.saved = text;
    try { this.storage.setItem(KEY, text); } catch { /* storage off: still works on this visit */ }
  }
}

// ── What each one looks like ──────────────────────────────────────────────────
export function timeText(seconds) {
  const two = n => String(n).padStart(2, '0');
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

const realPercent = p => (Number.isFinite(p) ? Math.max(0, Math.min(100, Math.floor(p))) : null);

export function installView(e, now) {
  if (e.phase === 'done') return { cls: 'done', text: 'Pronto', percent: null, time: '', retry: false, close: true };
  if (e.phase === 'error') {
    return { cls: 'error', text: e.error || 'A instalação não deu certo.', percent: null, time: '', retry: !!e.retry, close: true };
  }
  const step = e.step || 'Instalando';
  return {
    cls: 'busy',
    text: e.stage && e.stages ? `Etapa ${e.stage} de ${e.stages}: ${step}` : step,
    percent: realPercent(e.percent),
    time: Number.isFinite(e.elapsed) ? timeText(e.elapsed + (now - e.at) / 1000) : '',
    retry: false,
    close: false,
  };
}

/** One line for the collapsed window: errors first, then what is still running. */
export function summary(list) {
  const failed = list.find(e => e.phase === 'error');
  if (failed) return `${failed.name}: erro`;
  const busy = list.filter(e => e.phase === 'busy');
  if (busy.length > 1) return `${busy.length} instalações em andamento`;
  if (!busy.length) return list.length ? `${list[0].name}: pronto` : '';
  const percent = realPercent(busy[0].percent);
  return `${busy[0].name}: ${percent == null ? 'instalando' : `${percent}%`}`;
}

// ── On the page ───────────────────────────────────────────────────────────────
const ICONS = { busy: 'download', done: 'check', error: 'alert' };
const put = (el, text) => { if (el.textContent !== text) el.textContent = text; };

export function mountInstallPopup(installs) {
  const root = document.createElement('section');
  root.id = 'installs';
  root.setAttribute('aria-label', 'Instalações');
  root.hidden = true;
  root.innerHTML = `<div class="in-card">
      <button type="button" class="in-head" aria-controls="installs-list">
        <span data-icon-slot></span><b></b><span class="in-arrow"></span></button>
      <div class="in-list" id="installs-list"></div>
    </div>
    <p class="in-live" role="status"></p>`;
  document.body.append(root);
  const head = root.querySelector('.in-head');
  const list = root.querySelector('.in-list');
  const rows = new Map();
  const leaving = new Map();

  // "Pronto" goes away by itself, but only after the person had the chance to see it.
  const leaveLater = id => setTimeout(() => {
    if (document.hidden) document.addEventListener('visibilitychange', () => leaving.set(id, leaveLater(id)), { once: true });
    else installs.close(id);
  }, DONE_STAYS);

  // Built once per installation and then only updated: the bar keeps moving and the focus stays on the button.
  function row(e) {
    const el = document.createElement('div');
    el.className = 'in-row';
    el.innerHTML = `<div class="in-line"><strong>${esc(e.name)}</strong><span class="in-percent"></span>
        <button type="button" class="btn btn-icon btn-ghost btn-xs" data-close aria-label="Fechar ${esc(e.name)}">${icon('x', 13)}</button></div>
      <div class="in-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(e.name)}"><i></i></div>
      <div class="in-line in-foot"><p></p><time></time></div>
      <button type="button" class="btn btn-primary btn-sm" data-retry>${icon('repeat', 13)} Tentar de novo</button>`;
    el.querySelector('[data-close]').onclick = () => installs.close(e.id);
    el.querySelector('[data-retry]').onclick = () => installs.retry(e.id);
    list.append(el);
    return el;
  }

  function fill(el, e) {
    const v = installView(e, installs.clock());
    el.className = `in-row in-${v.cls}`;
    put(el.querySelector('.in-percent'), v.percent == null ? '' : `${v.percent}%`);
    const bar = el.querySelector('.in-bar');
    bar.hidden = v.cls !== 'busy';
    bar.classList.toggle('in-moving', v.percent == null);
    bar.firstElementChild.style.width = v.percent == null ? '' : `${v.percent}%`;
    if (v.percent == null) bar.removeAttribute('aria-valuenow'); else bar.setAttribute('aria-valuenow', v.percent);
    put(el.querySelector('p'), v.text);
    put(el.querySelector('time'), v.time);
    el.querySelector('[data-close]').hidden = !v.close;
    const retry = el.querySelector('[data-retry]');
    retry.hidden = !v.retry;
    retry.disabled = e.retrying;
  }

  function draw() {
    const shown = installs.shown();
    for (const [id, el] of rows) if (!shown.some(e => e.id === id)) { el.remove(); rows.delete(id); }
    for (const e of shown) {
      if (!rows.has(e.id)) rows.set(e.id, row(e));
      fill(rows.get(e.id), e);
      if (e.phase === 'done' && !leaving.has(e.id)) leaving.set(e.id, leaveLater(e.id));
      if (e.phase !== 'done') { clearTimeout(leaving.get(e.id)); leaving.delete(e.id); }
    }
    for (const id of leaving.keys()) if (!rows.has(id)) { clearTimeout(leaving.get(id)); leaving.delete(id); }
    root.hidden = !shown.length;
    const phase = ['error', 'busy', 'done'].find(p => shown.some(e => e.phase === p)) ?? 'done';
    root.dataset.phase = phase;
    list.hidden = installs.collapsed;
    head.setAttribute('aria-expanded', String(!installs.collapsed));
    head.title = installs.collapsed ? 'Mostrar' : 'Recolher';
    put(head.querySelector('b'), installs.collapsed ? summary(shown) : 'Instalações');
    const slot = head.querySelector('[data-icon-slot]');
    if (slot.dataset.shown !== phase) { slot.dataset.shown = phase; slot.innerHTML = icon(ICONS[phase], 15); }
    // Read aloud when the step changes, not at every 1%.
    put(root.querySelector('.in-live'), shown.map(e => `${e.name}: ${installView(e, 0).text}`).join('. '));
  }

  head.onclick = () => installs.collapse(!installs.collapsed);
  // Toasts and the new version notice use the same corner: they go above it.
  new ResizeObserver(() => {
    document.documentElement.style.setProperty('--installs-h', root.hidden ? '0px' : `${root.offsetHeight + 10}px`);
  }).observe(root);
  installs.draw = draw;
  setInterval(() => { if (installs.shown().some(e => e.phase === 'busy')) draw(); }, 1000); // the time passed
  draw();
}

export const installs = new Installs();
