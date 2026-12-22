/** What only exists when the dashboard runs as the installed Windows program. */
import { api } from './api.js';
import { FilePicker } from './filepicker.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { esc } from './util.js';

let started;
/** Resolves with /api/app when this is the program; stays pending in the browser mode. */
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

function showUpdate(update) {
  let saved = null;
  try { saved = localStorage.getItem(DISMISSED); } catch { /* storage off */ }
  document.getElementById('update-bar')?.remove();
  const u = updateToShow(update, saved);
  if (!u) return;
  const bar = document.createElement('div');
  bar.id = 'update-bar';
  bar.setAttribute('role', 'status');
  bar.innerHTML = `${icon('download', 15)}<span>Saiu a versão ${esc(u.version)}.</span>
    <a class="btn btn-ghost btn-sm" href="${esc(u.url)}" target="_blank" rel="noopener">Ver no GitHub</a>
    <button type="button" class="btn btn-icon btn-ghost btn-xs" aria-label="Fechar aviso">${icon('x', 13)}</button>`;
  bar.querySelector('button').onclick = () => {
    try { localStorage.setItem(DISMISSED, u.version); } catch { /* storage off */ }
    bar.remove();
  };
  document.body.append(bar);
}

const lookForUpdate = () => api.app().then(info => showUpdate(info.update)).catch(() => {});

// ── Personalizar ──────────────────────────────────────────────────────────────
export function mountProgramPanel(root, info) {
  root.innerHTML = `<section class="panel">
    <div class="panel-head"><h2>${icon('info', 15)} Programa <span class="muted">versão ${info.version}</span></h2></div>
    <div class="pz-body">
      <div class="switch-row">
        <span><strong>Dados do modo navegador</strong>
          <small>Traz agentes, tarefas, comandos e configurações de uma pasta do Agents Dashboard.</small></span>
        <button type="button" class="btn" data-import>${icon('folder', 14)} Trazer dados</button>
      </div>
      <label class="switch-row">
        <span><strong>Avisar quando sair versão nova</strong>
          <small>Uma vez por dia o programa pergunta ao GitHub qual é a última versão. Nenhum dado seu é enviado, e nada é baixado sozinho.</small></span>
        <input type="checkbox" class="switch" data-check-updates />
      </label>
    </div>
  </section>`;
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
}

// ── Start ─────────────────────────────────────────────────────────────────────
/** Called once at boot, only when /api/app says this is the program. */
export function initProgram(info) {
  document.documentElement.classList.add('is-program');
  started(info);
  // Called by the "Sair" item near the clock (desktop/programa.py)
  window.askQuit = async names => {
    const agents = await quitDialog(names);
    if (!agents) return;
    try { await api.quit(agents); } catch (e) { toast(e.message, 'error'); }
  };
  showUpdate(info.update);
  setTimeout(lookForUpdate, 20_000);  // the first question to GitHub happens right after opening
  setInterval(lookForUpdate, 3600_000);
  if (!info.settings.import_offered) offerImport();
}
