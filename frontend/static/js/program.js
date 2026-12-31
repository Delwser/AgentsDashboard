/** What only exists when the dashboard runs as the installed Windows program, and the updates. */
import { api } from './api.js';
import { FilePicker } from './filepicker.js';
import { icon } from './icons.js';
import { installs } from './install-popup.js';
import { toast } from './toast.js';
import { esc } from './util.js';

let started;
/** Resolves with /api/app, in the program and in the browser mode. */
export const programReady = new Promise(resolve => { started = resolve; });

const joined = list => (list.length > 1 ? `${list.slice(0, -1).join(', ')} e ${list.at(-1)}` : list[0]);

// ── Leaving ───────────────────────────────────────────────────────────────────
export function quitText(names) {
  const shown = names.length > 4 ? [...names.slice(0, 3), `mais ${names.length - 3}`] : names;
  return `${joined(shown)} ${names.length > 1 ? 'estão' : 'está'} rodando. O que fazer antes de sair?`;
}

/** Resolves "stop", "keep" or null (cancelled, or already on screen). */
export function quitDialog(names, dlg = document.getElementById('dlg-quit')) {
  if (dlg.open) return Promise.resolve(null);
  dlg.querySelector('p').textContent = quitText(names);
  dlg.returnValue = '';
  dlg.showModal();
  return new Promise(resolve => {
    dlg.addEventListener('close', () => {
      resolve(['stop', 'keep'].includes(dlg.returnValue) ? dlg.returnValue : null);
    }, { once: true });
  });
}

// ── Bringing the browser mode's data ──────────────────────────────────────────
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

export function importText(r) {
  if (!r.ok) return r.error;
  const what = joined([count(r.agents, 'agente', 'agentes'), count(r.tasks, 'tarefa', 'tarefas'), count(r.commands, 'comando', 'comandos')]);
  return `Encontrei ${what}, além das configurações de voz, escritório e agenda que existirem.`
    + (r.has_current_data ? ' O que já está no programa será trocado, e uma cópia fica guardada.' : '')
    + ' A pasta antiga não muda. O tema e as cores são escolhidos de novo.';
}

export function openImport() {
  const dlg = document.getElementById('dlg-import');
  const [text, go, cancel] = ['#import-text', '#import-go', '#import-cancel'].map(s => dlg.querySelector(s));
  const picker = dlg.querySelector('#import-picker');
  let folder = '';
  let done = false;
  const say = (msg, cls = '') => { text.textContent = msg; text.className = `hint ${cls}`; };
  picker.hidden = false;
  cancel.hidden = false;
  go.textContent = 'Trazer dados';
  go.disabled = true;
  say('Abra a pasta do Agents Dashboard que você usava no navegador: a que tem o start.bat.');
  new FilePicker(picker, {
    onFolder: async path => {
      folder = path;
      go.disabled = true;
      if (!path) return;
      try {
        const r = await api.lookImport(path);
        if (folder !== path || done) return;  // already in another folder
        go.disabled = !r.ok;
        say(importText(r), r.ok ? 't-ok' : '');
      } catch (e) { say(e.message, 't-err'); }
    },
  });
  go.onclick = async () => {
    if (done) { location.reload(); return; }
    go.disabled = true;
    try {
      const { backup } = await api.runImport(folder);
      done = true;
      picker.hidden = true;
      cancel.hidden = true;
      go.textContent = 'Concluir';
      say(`Pronto, seus dados estão no programa.${backup ? ` Uma cópia do que havia antes ficou em ${backup}.` : ''}`, 't-ok');
    } catch (e) { say(e.message, 't-err'); }
    go.disabled = false;
  };
  dlg.onclose = () => { if (done) location.reload(); };
  dlg.showModal();
}

/** First time the program opens: start from zero or bring what the person already had. */
function offerImport() {
  const dlg = document.getElementById('dlg-welcome');
  dlg.returnValue = '';
  dlg.addEventListener('close', () => {
    api.appSettings({ import_offered: true }).catch(() => {});
    if (dlg.returnValue === 'import') openImport();
  }, { once: true });
  dlg.showModal();
}

// ── New version ───────────────────────────────────────────────────────────────
const DISMISSED = 'update-dismissed';

export const updateToShow = (update, dismissed) => (update && update.version !== dismissed ? update : null);

const IDLE = { state: 'idle', step: '', percent: null, error: null };
const isBusy = job => job.state === 'downloading' || job.state === 'installing';

export function stopsText(names) {
  if (!names.length) return 'O programa fecha e abre de novo sozinho, e seus dados continuam como estão.';
  return `A atualização vai interromper ${joined(names)}. Depois dela, só volta sozinho quem está marcado para iniciar junto com o painel. `
    + 'Seus dados continuam como estão.';
}

/** Agents about to be stopped that the person has not been told about. */
export const newlyStopped = (shown, now) => now.filter(name => !shown.includes(name));

/** What the notice and Personalizar show; null = nothing. `found`: the new version; `stops`: agents it interrupts. */
export function updateView(job, found, stops, canInstall = true) {
  const url = found?.url ?? null;
  if (isBusy(job)) {
    const text = job.percent == null ? `${job.step}…` : `${job.step}: ${job.percent}%`;
    return { text, detail: stopsText(stops), percent: job.percent, button: null, url: null, busy: true, failed: false };
  }
  const still = { percent: null, busy: false, url };
  if (job.state === 'error') return { ...still, text: job.error, detail: '', button: 'Tentar de novo', failed: true };
  if (!found) return null;
  const text = `Saiu a versão ${found.version}.`;
  if (!canInstall) return { ...still, text, detail: 'No modo navegador, a atualização é feita por você, com os arquivos do GitHub.', button: null, failed: false };
  return { ...still, text, detail: stopsText(stops), button: 'Atualizar', failed: false };
}

/** The answer of "Verificar agora"; a new version has its own box, with the button. */
export function checkText(r) {
  if (r.state === 'latest') return `Você está na última versão (${r.version}).`;
  return r.state === 'error' ? r.error : '';
}

/** `notice`: goes in the bar (automatic check on). `found`: any new version we know of, for Personalizar. */
const up = { job: IDLE, notice: null, found: null, stops: [], canInstall: true, box: null };
let polling = false;

const dismissed = () => { try { return localStorage.getItem(DISMISSED); } catch { return null; } };
const dismiss = version => { try { localStorage.setItem(DISMISSED, version); } catch { /* storage off */ } };

/** Draws a view in `el`. While only the percentage changes nothing is rebuilt, so the focus stays where it is. */
function draw(el, v, extra = '') {
  const key = JSON.stringify([v.busy, v.failed, v.detail, v.button, v.url, v.percent == null]);
  if (el.dataset.key !== key) {
    el.dataset.key = key;
    el.classList.toggle('up-failed', v.failed);
    el.innerHTML = `${icon(v.failed ? 'alert' : 'download', 15)}
      <span class="up-text"><strong role="status"></strong>${v.detail ? `<small>${esc(v.detail)}</small>` : ''}
        ${v.busy ? `<progress max="100"${v.percent == null ? '' : ' value="0"'} aria-label="Andamento da atualização"></progress>` : ''}</span>
      ${v.url ? `<a class="btn btn-ghost btn-sm" href="${esc(v.url)}" target="_blank" rel="noopener">Ver no GitHub</a>` : ''}
      ${v.button ? `<button type="button" class="btn btn-primary btn-sm" data-update>${v.button}</button>` : ''}${extra}`;
    el.querySelector('[data-update]')?.addEventListener('click', e => update(e.currentTarget));
  }
  const [text, bar] = [el.querySelector('strong'), el.querySelector('progress')];
  if (text.textContent !== v.text) text.textContent = v.text;
  if (bar && v.percent != null) bar.value = v.percent;
}

/** In the corner window, like every other installation, while it works. How it ended is told by the notice. */
export const UPDATE_SOURCE = { id: 'update', name: 'Atualização do programa' };

export function followUpdate(corner, job) {
  if (isBusy(job)) corner.update(UPDATE_SOURCE.id, job);
  else corner.close(UPDATE_SOURCE.id);
}

function paint() {
  followUpdate(installs, up.job);
  if (up.box) {
    const v = updateView(up.job, up.found, up.stops, up.canInstall);
    up.box.hidden = !v;
    if (v) draw(up.box, v);
  }
  // one of them is enough: the bar would cover the box in Personalizar, and the corner window has its own
  const hidden = up.box?.offsetParent || isBusy(up.job) || up.job.state === 'idle' && !updateToShow(up.notice, dismissed());
  const v = hidden ? null : updateView(up.job, up.notice ?? up.found, up.stops, up.canInstall);
  let bar = document.getElementById('update-bar');
  if (!v) bar?.remove();
  else {
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'update-bar';
      bar.addEventListener('click', e => { if (e.target.closest('[data-close-bar]')) closeBar(); });
      document.body.append(bar);
    }
    draw(bar, v, v.busy ? '' : `<button type="button" class="btn btn-icon btn-ghost btn-xs" data-close-bar aria-label="Fechar aviso">${icon('x', 13)}</button>`);
  }
}

function closeBar() {
  if (up.notice) dismiss(up.notice.version);
  if (up.job.state === 'error') api.seenUpdate().catch(() => {});
  up.job = IDLE;
  paint();
}

/** The click on "Atualizar". From here on nobody needs to do anything else. */
async function update(button) {
  button.disabled = true;
  try {
    const now = await api.updateStops();
    const more = up.job.state === 'error' ? [] : newlyStopped(up.stops, now);
    up.stops = now;
    if (more.length) {
      toast(`Antes de atualizar, veja: ${joined(more)} também vai ser interrompido.`, 'info', 8000);
    } else {
      up.job = await api.startUpdate();
      follow();
    }
  } catch (e) { toast(e.message, 'error'); }
  button.disabled = false;
  paint();
}

/** Asks how it is going every second. When the program closes to install, waits for the new one to answer. */
async function follow() {
  if (polling) return;
  polling = true;
  while (isBusy(up.job)) {
    await new Promise(resolve => setTimeout(resolve, 1000));
    const before = up.job.state;
    try { up.job = await api.updateState(); } catch { continue; }
    if (before === 'installing' && ['idle', 'done'].includes(up.job.state)) { location.reload(); return; }
    paint();
  }
  polling = false;
}

let looking = null;
/** Asked by several places at once, answered (and told) once. */
function lookForUpdate() {
  looking ??= look().finally(() => { looking = null; });
  return looking;
}

async function look() {
  try {
    const [info, job] = [await api.app(), await api.updateState()];
    up.notice = info.update;
    up.found = info.update ?? up.found;
    up.job = job;
    if (up.found) up.stops = await api.updateStops();
  } catch { return; }  // the program is closing, or the next hour tries again
  if (up.job.state === 'done') {
    toast(up.job.step, 'success', 8000);
    up.job = IDLE;
    api.seenUpdate().catch(() => {});
  }
  paint();
  follow();
}

// ── Personalizar ──────────────────────────────────────────────────────────────
const PROGRAM_ROWS = `
      <div class="switch-row">
        <span><strong>Dados do modo navegador</strong>
          <small>Traz agentes, tarefas, comandos e configurações de uma pasta do Agents Dashboard.</small></span>
        <button type="button" class="btn" data-import>${icon('folder', 14)} Trazer dados</button>
      </div>
      <label class="switch-row">
        <span><strong>Verificar atualizações sozinho</strong>
          <small>Uma vez por dia o programa pergunta ao GitHub qual é a última versão e avisa quando sair uma nova. Nenhum dado seu é enviado, e nada é baixado sem o seu clique.</small></span>
        <input type="checkbox" class="switch" data-check-updates />
      </label>`;

export function mountProgramPanel(root, info) {
  root.innerHTML = `<section class="panel">
    <div class="panel-head"><h2>${icon('info', 15)} Programa <span class="muted">versão ${info.version}</span></h2></div>
    <div class="pz-body">${info.program ? PROGRAM_ROWS : ''}
      <div class="switch-row up-row">
        <span><strong>Atualizações</strong>
          <small data-check-answer role="status">Pergunta agora ao GitHub se saiu uma versão nova.</small></span>
        <button type="button" class="btn" data-check-now>${icon('restart', 14)} Verificar agora</button>
      </div>
      <div class="up-box" data-update-box hidden></div>
    </div>
  </section>`;
  up.box = root.querySelector('[data-update-box]');
  mountCheckNow(root);
  if (!info.program) return;
  root.querySelector('[data-import]').onclick = openImport;
  const updates = root.querySelector('[data-check-updates]');
  updates.checked = info.settings.check_updates;
  updates.onchange = async () => {
    try {
      info.settings = await api.appSettings({ check_updates: updates.checked });
      lookForUpdate();
    } catch (e) {
      updates.checked = !updates.checked;
      toast(e.message, 'error');
    }
  };
  lookForUpdate();
}

function mountCheckNow(root) {
  const [answer, button] = ['[data-check-answer]', '[data-check-now]'].map(s => root.querySelector(s));
  button.onclick = async () => {
    button.disabled = true;
    answer.className = '';
    answer.textContent = 'Perguntando ao GitHub…';
    try {
      const r = await api.checkUpdate();
      if (r.state !== 'error') up.found = r.state === 'new' ? { version: r.version, url: r.url } : null;
      if (up.found && up.canInstall) up.stops = await api.updateStops();
      answer.textContent = checkText(r) || `Saiu a versão ${r.version}.`;
      answer.className = { latest: 't-ok', error: 't-err' }[r.state] ?? '';
    } catch (e) {
      answer.textContent = e.message;
      answer.className = 't-err';
    }
    button.disabled = false;
    paint();
  };
}

// ── Start ─────────────────────────────────────────────────────────────────────
/** Called once at boot with what /api/app says. */
export function initProgram(info) {
  if (!info.program) {
    up.canInstall = false;
    started(info);
    return;
  }
  document.documentElement.classList.add('is-program');
  started(info);
  installs.add(UPDATE_SOURCE);
  // Called by the "Sair" item near the clock (desktop/programa.py)
  window.askQuit = async names => {
    const agents = await quitDialog(names);
    if (!agents) return;
    try { await api.quit(agents); } catch (e) { toast(e.message, 'error'); }
  };
  lookForUpdate();
  window.addEventListener('hashchange', () => setTimeout(paint));  // the box may have left the screen
  setTimeout(lookForUpdate, 20_000);  // the first question to GitHub happens right after opening
  setInterval(lookForUpdate, 3600_000);
  if (!info.settings.import_offered) offerImport();
}
