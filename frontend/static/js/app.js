import { api, taskApi } from './api.js';
import { icon, hydrateIcons } from './icons.js';
import { toast } from './toast.js';
import { FilePicker } from './filepicker.js';
import { LogViewer } from './logs.js';
import { TerminalPage, openAgentTerminal } from './terminal.js';
import { EmailPage } from './emails.js';
import { FinancePage } from './finance.js';
import { CallBar } from './call-bar.js';
import { ChatPage } from './chat.js';
import { ModulesPage, modules } from './modules-page.js';
import { mountTopbar } from './topbar.js';
import { PersonalizePage } from './personalize.js';
import { TasksPage } from './tasks.js';
import { OfficePage } from './office.js';
import { VoiceButton, VoicePage } from './voice.js';
import { confirmDialog } from './dialogs.js';
import { initProgram } from './program.js';
import { LibsBox } from './libs.js';
import { installs } from './install-popup.js';
import { startInstalls } from './install-sources.js';
import {
  esc, fmtDate, fmtDuration, fmtAgo, fmtMem, parseDate, statusLabel, sparkline, copyText,
} from './util.js';

// ── State ─────────────────────────────────────────────────────────────────────
const state = {
  agents: [],
  byId: new Map(),
  history: new Map(),   // id -> { cpu: [], mem: [] }, filled by live updates
  loaded: false,
  filter: 'all',
  search: '',
  route: { view: 'overview', id: null },
  viewer: null,         // LogViewer of the open agent
  libs: null,           // LibsBox of the open agent
  termPage: null,       // TerminalPage while the terminal view is open
  emailPage: null,      // EmailPage while the e-mails view is open
  financePage: null,    // FinancePage while the Finanças view is open
  chatPage: null,       // ChatPage while the Conversa view is open
  modulesPage: null,    // ModulesPage while the Módulos view is open
  tasksPage: null,      // TasksPage while the Tarefas view is open
  officePage: null,     // OfficePage while the Escritório view is open
  voicePage: null,      // VoicePage while the Voz view is open
  voice: null,          // last /api/voice snapshot; null while the server has none
  busy: new Set(),      // "id:action" in flight
};
const HISTORY_POINTS = 90; // 3 min at one update every 2 s

const $ = sel => document.querySelector(sel);
const main = () => $('#main');

// ── WebSocket (live status) ───────────────────────────────────────────────────
let ws = null;
let retryDelay = 1000;

function connect() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/ws`);

  ws.onopen = () => {
    retryDelay = 1000;
    setConn(true);
    ws._ping = setInterval(() => ws.readyState === 1 && ws.send('{"type":"ping"}'), 20000);
  };
  ws.onmessage = e => {
    const msg = JSON.parse(e.data);
    if (msg.type === 'agents_update') applyAgents(msg.agents);
    if (msg.type === 'voice') applyVoice(msg);
    if (msg.type === 'chat') applyChat(msg)
    if (msg.type === 'navigate') location.hash = msg.route; // "Alan, mudar para tarefas"
    if (msg.type === 'tasks') { state.tasksPage?.reload(); refreshTaskBadge(); } // changed by voice
  };
  ws.onclose = () => {
    clearInterval(ws._ping);
    setConn(false);
    setTimeout(connect, retryDelay);
    retryDelay = Math.min(retryDelay * 2, 10000);
  };
}

let callBar = null;
function applyChat(snapshot) {
  state.chat = snapshot;
  $('#chat-badge').hidden = !snapshot.ask;
  callBar ??= new CallBar($('#call-bar'));
  callBar.draw(snapshot, state.voice);
  state.chatPage?.onChat(snapshot);
}

let voiceButton = null;
function applyVoice(snapshot) {
  state.voice = snapshot;
  voiceButton ??= new VoiceButton($('#voice-ctl'));
  voiceButton.onVoice(snapshot);
  state.voicePage?.onVoice(snapshot);
  state.chatPage?.onVoice(snapshot);
  callBar?.draw(state.chat, snapshot);
  installs.update('voice', snapshot.natural);
}

function setConn(online) {
  const el = $('#conn');
  el.classList.toggle('online', online);
  el.querySelector('.conn-label').textContent = online ? 'Ao vivo' : 'Reconectando…';
}

function applyAgents(list) {
  const prev = state.byId;
  state.agents = list;
  state.byId = new Map(list.map(a => [a.id, a]));
  state.loaded = true;

  for (const a of list) {
    let h = state.history.get(a.id);
    if (!h) state.history.set(a.id, (h = { cpu: [], mem: [] }));
    h.cpu.push(a.status === 'running' ? a.cpu : 0);
    h.mem.push(a.status === 'running' ? a.mem : 0);
    if (h.cpu.length > HISTORY_POINTS) { h.cpu.shift(); h.mem.shift(); }
  }
  for (const id of state.history.keys()) if (!state.byId.has(id)) state.history.delete(id);

  // A new run rotates the log file: make the open viewer start over.
  const open = state.route.id && state.byId.get(state.route.id);
  const before = open && prev.get(open.id);
  if (open && before && before.started_at !== open.started_at) state.viewer?.reload();

  renderSummary();
  renderSidebar();
  updateMain();
  state.emailPage?.onAgents(state.agents);
  state.financePage?.onAgents();
  modules.onAgents(state.agents);
  state.officePage?.onAgents(state.agents);
  state.voicePage?.onAgents();
}

// ── Header summary ────────────────────────────────────────────────────────────
function renderSummary() {
  const count = s => state.agents.filter(a => a.status === s).length;
  $('#sum-total').textContent = state.agents.length;
  $('#sum-running').textContent = count('running');
  const crashed = count('crashed');
  $('#sum-crashed').textContent = crashed;
  $('#sum-crashed-wrap').hidden = crashed === 0;
  document.title = count('running')
    ? `(${count('running')}) Agents Dashboard`
    : 'Agents Dashboard';
}

// ── Sidebar ───────────────────────────────────────────────────────────────────
function visibleAgents() {
  const q = state.search.toLowerCase();
  return state.agents.filter(a =>
    (state.filter === 'all' || a.status === state.filter) &&
    (!q || a.name.toLowerCase().includes(q) || a.script.toLowerCase().includes(q) ||
      (a.description || '').toLowerCase().includes(q)));
}

function renderSidebar() {
  const list = $('#agent-list');
  const items = visibleAgents();

  if (!state.loaded) {
    list.innerHTML = `<div class="list-empty">Carregando…</div>`;
    return;
  }
  if (!items.length) {
    list.innerHTML = state.agents.length
      ? `<div class="list-empty">Nenhum agente encontrado.</div>`
      : `<div class="list-empty">Nenhum agente cadastrado.<br>Clique em <b>Novo agente</b>.</div>`;
    return;
  }

  list.innerHTML = items.map(a => {
    const active = a.id === state.route.id ? ' active' : '';
    const meta = a.status === 'running'
      ? `<span data-uptime="${a.id}">${uptimeText(a)}</span> · ${a.cpu}% CPU`
      : a.status === 'crashed'
        ? `<span class="t-err">Caiu${a.exit_code != null ? ` (código ${a.exit_code})` : ''}</span>`
        : esc(a.script);
    return `<a class="agent-item${active}" href="#/agent/${a.id}" title="${esc(a.folder)}\\${esc(a.script)}">
      <i class="dot ${a.status}"></i>
      <span class="agent-item-text">
        <span class="agent-item-name">${esc(a.name)}</span>
        <span class="agent-item-meta">${meta}</span>
      </span>
    </a>`;
  }).join('');
}

// ── Routing ───────────────────────────────────────────────────────────────────
function parseRoute() {
  const t = location.hash.match(/^#\/terminal(?:\/([\w-]+))?/);
  if (t) return { view: 'terminal', id: null, termId: t[1] || null };
  if (/^#\/emails\b/.test(location.hash)) return { view: 'emails', id: null };
  if (/^#\/financas\b/.test(location.hash)) return { view: 'financas', id: null };
  if (/^#\/conversa\b/.test(location.hash)) return { view: 'conversa', id: null };
  if (/^#\/modulos\b/.test(location.hash)) return { view: 'modulos', id: null };
  if (/^#\/escritorio\b/.test(location.hash)) return { view: 'escritorio', id: null };
  if (/^#\/voz\b/.test(location.hash)) return { view: 'voz', id: null };
  if (/^#\/personalizar\b/.test(location.hash)) return { view: 'personalizar', id: null };
  const tk = location.hash.match(/^#\/tarefas(?:\/([\w-]+))?/);
  if (tk) return { view: 'tarefas', id: null, taskId: tk[1] || null };
  const m = location.hash.match(/^#\/agent\/([\w-]+)/);
  return m ? { view: 'agent', id: m[1] } : { view: 'overview', id: null };
}

function onRoute() {
  const prev = state.route;
  state.route = parseRoute();
  // Switching tabs inside the terminal page: no need to rebuild it
  if (prev.view === 'terminal' && state.route.view === 'terminal' && state.termPage) {
    if (state.route.termId && state.route.termId !== state.termPage.activeId) state.termPage.select(state.route.termId);
    return;
  }
  // Picking another task inside the Tarefas page: no need to rebuild it
  if (prev.view === 'tarefas' && state.route.view === 'tarefas' && state.tasksPage) {
    state.tasksPage.select(state.route.taskId);
    return;
  }
  state.viewer?.destroy();
  state.viewer = null;
  state.libs?.destroy();
  state.libs = null;
  state.termPage?.destroy();
  state.termPage = null;
  state.emailPage?.destroy();
  state.emailPage = null;
  state.financePage?.destroy();
  state.financePage = null;
  state.chatPage?.destroy();
  state.chatPage = null;
  state.modulesPage?.destroy();
  state.modulesPage = null;
  state.tasksPage?.destroy();
  state.tasksPage = null;
  state.officePage?.destroy();
  state.officePage = null;
  state.voicePage?.destroy();
  state.voicePage = null;
  main().scrollTop = 0;
  const nav = ['terminal', 'emails', 'financas', 'conversa', 'modulos', 'personalizar', 'tarefas', 'escritorio', 'voz'].includes(state.route.view) ? state.route.view : 'agents';
  document.querySelectorAll('.nav-link').forEach(a => a.classList.toggle('active', a.dataset.nav === nav));
  document.querySelector('.nav-link.active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); // narrow screens: the tabs scroll
  main().classList.toggle('main-flush', ['terminal', 'escritorio'].includes(state.route.view));
  renderSidebar();
  mountMain();
}

function mountMain() {
  const { view, id } = state.route;
  if (view === 'terminal') {
    main().dataset.mounted = 'terminal';
    state.termPage = new TerminalPage(main(), { initialId: state.route.termId, agents: () => state.agents });
    return;
  }
  if (view === 'emails') {
    main().dataset.mounted = 'emails';
    state.emailPage = new EmailPage(main(), { agents: () => state.agents });
    return;
  }
  if (view === 'financas') {
    main().dataset.mounted = 'financas';
    state.financePage = new FinancePage(main(), { agents: () => state.agents });
    return;
  }
  if (view === 'conversa') {
    main().dataset.mounted = 'conversa';
    state.chatPage = new ChatPage(main(), { voice: () => state.voice });
    return;
  }
  if (view === 'modulos') {
    main().dataset.mounted = 'modulos';
    state.modulesPage = new ModulesPage(main());
    return;
  }
  if (view === 'tarefas') {
    main().dataset.mounted = 'tarefas';
    state.tasksPage = new TasksPage(main(), { initialId: state.route.taskId });
    return;
  }
  if (view === 'escritorio') {
    main().dataset.mounted = 'escritorio';
    state.officePage = new OfficePage(main(), {
      agents: () => state.agents,
      loaded: () => state.loaded,
      actionButtons: a => actionButtons(a, { compact: true }),
    });
    return;
  }
  if (view === 'voz') {
    main().dataset.mounted = 'voz';
    state.voicePage = new VoicePage(main(), { agents: () => state.agents, voice: () => state.voice });
    return;
  }
  if (view === 'personalizar') {
    main().dataset.mounted = 'personalizar';
    new PersonalizePage(main()); // listens on its own page element, replaced on the next route
    return;
  }
  if (view === 'agent') {
    if (!state.loaded) { main().innerHTML = loadingHTML(); return; }
    const agent = state.byId.get(id);
    if (!agent) { main().innerHTML = notFoundHTML(); return; }
    main().innerHTML = detailHTML(agent);
    main().dataset.mounted = `agent:${id}`;
    const logRoot = main().querySelector('.log-panel');
    state.viewer = new LogViewer(logRoot, id, {
      isRunning: () => state.byId.get(id)?.status === 'running',
    });
    state.viewer.start();
    state.libs = new LibsBox(main().querySelector('#d-libs'), agent.folder);
    updateDetail(agent);
  } else {
    main().innerHTML = overviewHTML();
    main().dataset.mounted = 'overview';
    updateOverview();
  }
}

/** Called on every live update: refresh values in place (no flicker, keeps scroll). */
function updateMain() {
  const { view, id } = state.route;
  const mounted = main().dataset.mounted;
  if (['terminal', 'emails', 'financas', 'conversa', 'modulos', 'personalizar', 'tarefas', 'escritorio', 'voz'].includes(view)) return; // these pages update themselves (or need no live data)
  if (view === 'agent') {
    const agent = state.byId.get(id);
    if (mounted !== `agent:${id}` || !agent) return mountMain();
    updateDetail(agent);
  } else {
    if (mounted !== 'overview') return mountMain();
    updateOverview();
  }
}

// ── Overview ──────────────────────────────────────────────────────────────────
function overviewHTML() {
  return `
    <div class="page">
      <div class="page-head">
        <div>
          <h1>Visão geral</h1>
          <p class="muted">Status em tempo real de todos os agentes.</p>
        </div>
        <button class="btn btn-primary" data-open-form>${icon('plus')} Novo agente</button>
      </div>
      <div class="stat-row" id="ov-stats"></div>
      <div class="card-grid" id="ov-grid"></div>
    </div>`;
}

function updateOverview() {
  const grid = $('#ov-grid');
  if (!grid) return;
  const agents = state.agents;
  const running = agents.filter(a => a.status === 'running');
  const totalCpu = running.reduce((s, a) => s + a.cpu, 0);
  const totalMem = running.reduce((s, a) => s + a.mem, 0);
  const crashed = agents.filter(a => a.status === 'crashed').length;

  $('#ov-stats').innerHTML = `
    ${statTile('Agentes', agents.length, 'grid')}
    ${statTile('Rodando', running.length, 'play', 'ok')}
    ${statTile('Com erro', crashed, 'alert', crashed ? 'err' : '')}
    ${statTile('CPU total', `${totalCpu.toFixed(1)}%`, 'cpu')}
    ${statTile('Memória total', fmtMem(totalMem), 'memory')}`;

  if (!agents.length) {
    grid.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">${icon('bot', 40)}</div>
        <h2>Nenhum agente ainda</h2>
        <p>Cadastre um script Python para iniciar, parar e acompanhar a saída dele por aqui.</p>
        <button class="btn btn-primary" data-open-form>${icon('plus')} Cadastrar primeiro agente</button>
      </div>`;
    return;
  }

  grid.innerHTML = agents.map(a => {
    const h = state.history.get(a.id) || { cpu: [] };
    return `
    <article class="agent-card status-${a.status}">
      <a class="agent-card-link" href="#/agent/${a.id}" aria-label="Abrir ${esc(a.name)}"></a>
      <header class="agent-card-head">
        <i class="dot ${a.status}"></i>
        <h3>${esc(a.name)}</h3>
        <span class="pill pill-${a.status}">${statusLabel(a.status)}</span>
      </header>
      <p class="agent-card-desc">${esc(a.description) || `<span class="muted mono">${esc(a.script)}</span>`}</p>
      <dl class="agent-card-metrics">
        <div><dt>CPU</dt><dd>${a.status === 'running' ? `${a.cpu}%` : '—'}</dd></div>
        <div><dt>Memória</dt><dd>${a.status === 'running' ? fmtMem(a.mem) : '—'}</dd></div>
        <div><dt>${a.status === 'running' ? 'Ativo há' : 'Parado'}</dt>
            <dd data-uptime="${a.id}">${a.status === 'running' ? uptimeText(a) : stoppedText(a)}</dd></div>
      </dl>
      <div class="agent-card-spark">${sparkline(h.cpu, { width: 240, height: 36, max: 5 })}</div>
      <footer class="agent-card-foot">
        ${actionButtons(a, { compact: true })}
      </footer>
    </article>`;
  }).join('');
}

function statTile(label, value, ic, tone = '') {
  return `<div class="stat ${tone ? `stat-${tone}` : ''}">
    <span class="stat-icon">${icon(ic, 18)}</span>
    <span class="stat-body"><span class="stat-label">${label}</span><span class="stat-value">${value}</span></span>
  </div>`;
}

// ── Agent detail ──────────────────────────────────────────────────────────────
function detailHTML(a) {
  return `
    <div class="page page-detail">
      <a class="back" href="#/">${icon('back', 15)} Visão geral</a>

      <div class="detail-head">
        <div class="detail-title">
          <i class="dot dot-lg ${a.status}" id="d-dot"></i>
          <div>
            <div class="detail-name-row">
              <h1 id="d-name">${esc(a.name)}</h1>
              <span class="pill" id="d-pill"></span>
            </div>
            <p class="muted" id="d-desc"></p>
          </div>
        </div>
        <div class="detail-actions">
          <div class="btn-group" id="d-actions"></div>
          <button class="btn btn-ghost" data-term-agent="${a.id}" title="Abrir um PowerShell na pasta do agente, com o venv dele">${icon('terminal', 15)} Terminal</button>
          <button class="btn btn-icon btn-ghost" data-term-run="${a.id}" title="Rodar o script num terminal interativo (para scripts que pedem entrada)">${icon('play', 14)}</button>
          <button class="btn btn-icon btn-ghost" data-edit="${a.id}" title="Editar">${icon('edit')}</button>
          <button class="btn btn-icon btn-ghost btn-danger" data-delete="${a.id}" title="Excluir">${icon('trash')}</button>
        </div>
      </div>

      <div class="banner banner-err" id="d-banner" hidden></div>
      <div id="d-libs"></div>

      <div class="metric-row">
        <div class="metric">
          <div class="metric-top"><span>${icon('clock', 15)} <span id="d-time-label">Tempo ativo</span></span></div>
          <div class="metric-value" id="d-time">—</div>
          <div class="metric-sub" id="d-time-sub"></div>
        </div>
        <div class="metric">
          <div class="metric-top"><span>${icon('cpu', 15)} CPU</span><span class="metric-peak" id="d-cpu-peak"></span></div>
          <div class="metric-value" id="d-cpu">—</div>
          <div class="metric-spark" id="d-cpu-spark"></div>
        </div>
        <div class="metric">
          <div class="metric-top"><span>${icon('memory', 15)} Memória</span><span class="metric-peak" id="d-mem-peak"></span></div>
          <div class="metric-value" id="d-mem">—</div>
          <div class="metric-spark" id="d-mem-spark"></div>
        </div>
        <div class="metric">
          <div class="metric-top"><span>${icon('layers', 15)} Processo</span></div>
          <div class="metric-value" id="d-pid">—</div>
          <div class="metric-sub" id="d-pid-sub"></div>
        </div>
      </div>

      <div class="detail-body">
        <section class="panel log-panel">
          <header class="panel-head">
            <h2>${icon('terminal', 15)} Saída <span class="live-tag" id="d-live" hidden>ao vivo</span></h2>
            <div class="log-tools">
              <label class="log-search">${icon('search', 14)}<input type="search" placeholder="Filtrar" data-log-filter /></label>
              <button class="btn btn-icon btn-ghost btn-sm active" data-log-wrap title="Quebrar linhas">${icon('wrap', 15)}</button>
              <button class="btn btn-icon btn-ghost btn-sm" data-log-copy title="Copiar">${icon('copy', 15)}</button>
              <a class="btn btn-icon btn-ghost btn-sm" href="${api.logsDownloadUrl(a.id)}" title="Baixar log completo">${icon('download', 15)}</a>
              <button class="btn btn-icon btn-ghost btn-sm" data-log-clear title="Limpar tela">${icon('eraser', 15)}</button>
            </div>
          </header>
          <div class="log-wrap">
            <div class="log-body" data-log-body></div>
            <button class="log-jump" data-log-jump hidden>${icon('arrowDown', 14)} Novas linhas</button>
          </div>
          <footer class="panel-foot muted" data-log-count></footer>
        </section>

        <section class="panel info-panel">
          <header class="panel-head"><h2>${icon('info', 15)} Detalhes</h2></header>
          <dl class="info-list" id="d-info"></dl>
        </section>
      </div>
    </div>`;
}

function updateDetail(a) {
  const set = (id, html) => { const el = document.getElementById(id); if (el && el.innerHTML !== html) el.innerHTML = html; };
  const running = a.status === 'running';
  const h = state.history.get(a.id) || { cpu: [], mem: [] };

  $('#d-dot').className = `dot dot-lg ${a.status}`;
  set('d-name', esc(a.name));
  const pill = $('#d-pill');
  pill.className = `pill pill-${a.status}`;
  pill.textContent = statusLabel(a.status);
  set('d-desc', esc(a.description) || '<span class="muted">Sem descrição</span>');
  set('d-actions', actionButtons(a));
  $('#d-live').hidden = !running;

  // Crash banner
  const banner = $('#d-banner');
  if (a.status === 'crashed') {
    banner.hidden = false;
    set('d-banner', `${icon('alert', 16)}<span>O agente parou com erro${a.exit_code != null ? ` (código <b>${a.exit_code}</b>)` : ''} ${fmtAgo(a.stopped_at)}.
      ${a.auto_restart ? 'O reinício automático está ativo.' : 'Veja o final da saída abaixo para entender o motivo.'}</span>`);
  } else {
    banner.hidden = true;
  }

  // Metrics
  set('d-time-label', running ? 'Tempo ativo' : 'Parado');
  const timeEl = $('#d-time');
  timeEl.dataset.uptime = a.id;
  timeEl.textContent = running ? uptimeText(a) : stoppedText(a);
  set('d-time-sub', running ? `desde ${fmtDate(a.started_at)}` : a.started_at ? `última execução ${fmtDate(a.started_at)}` : 'nunca executado');

  set('d-cpu', running ? `${a.cpu}<small>%</small>` : '—');
  set('d-mem', running ? fmtMem(a.mem).replace(/ (MB|GB)/, '<small> $1</small>') : '—');
  set('d-cpu-peak', h.cpu.length ? `pico ${Math.max(...h.cpu).toFixed(1)}%` : '');
  set('d-mem-peak', h.mem.length ? `pico ${fmtMem(Math.max(...h.mem))}` : '');
  set('d-cpu-spark', sparkline(h.cpu, { width: 200, height: 34, max: 5 }));
  set('d-mem-spark', sparkline(h.mem, { width: 200, height: 34, max: 10 }));
  set('d-pid', running ? `${a.pid}` : '—');
  set('d-pid-sub', [
    running && a.children ? `${a.children} subprocesso${a.children > 1 ? 's' : ''}` : '',
    a.restarts ? `${a.restarts} reinício${a.restarts > 1 ? 's' : ''} automático${a.restarts > 1 ? 's' : ''}` : '',
    !running && a.exit_code != null ? `código de saída ${a.exit_code}` : '',
  ].filter(Boolean).join(' · ') || (running ? 'sem subprocessos' : ''));

  // Info list
  set('d-info', [
    infoRow('Pasta', `<span class="mono">${esc(a.folder)}</span>`, a.folder),
    infoRow('Script', `<span class="mono">${esc(a.script)}</span>`),
    infoRow('Argumentos', a.args ? `<span class="mono">${esc(a.args)}</span>` : '<span class="muted">nenhum</span>'),
    infoRow('Python', `<span class="mono">${esc(a.python || '—')}</span>
      <span class="badge ${a.own_env ? 'badge-ok' : 'badge-muted'}">${a.own_env ? 'venv do agente' : 'Python do dashboard'}</span>`, a.python),
    infoRow('Reinício automático', a.auto_restart ? '<span class="t-ok">Ativado</span>' : '<span class="muted">Desativado</span>'),
    infoRow('Iniciar com o painel', a.start_with_panel ? '<span class="t-ok">Sim</span>' : '<span class="muted">Não</span>'),
    infoRow('Início avançado', a.advanced_args ? `<span class="mono">${esc(a.advanced_args)}</span>` : '<span class="muted">não definido</span>'),
    infoRow('Início padrão', a.default_start === 'avancado' ? 'Avançado' : 'Normal'),
    infoRow('Modo do último início', a.started_at ? (a.last_mode === 'avancado' ? 'Avançado' : 'Normal') : '<span class="muted">—</span>'),
    infoRow('Criado em', fmtDate(a.created_at)),
    infoRow('Último início', fmtDate(a.started_at)),
    infoRow('Última parada', fmtDate(a.stopped_at)),
    infoRow('ID', `<span class="mono">${esc(a.id)}</span>`),
  ].join(''));
}

function infoRow(label, valueHTML, copy) {
  const btn = copy
    ? `<button class="btn btn-icon btn-ghost btn-xs" data-copy="${esc(copy)}" title="Copiar">${icon('copy', 13)}</button>`
    : '';
  return `<div class="info-row"><dt>${label}</dt><dd>${valueHTML}${btn}</dd></div>`;
}

function actionButtons(a, { compact = false } = {}) {
  const busy = act => state.busy.has(`${a.id}:${act}`) ? ' is-busy' : '';
  const label = (text) => (compact ? '' : ` ${text}`);
  const size = compact ? ' btn-sm' : '';
  if (a.status === 'running') {
    return `
      <button class="btn btn-warn${size}${busy('restart')}" data-action="restart" data-id="${a.id}" title="Reiniciar">${icon('restart', 15)}${label('Reiniciar')}</button>
      <button class="btn btn-stop${size}${busy('stop')}" data-action="stop" data-id="${a.id}" title="Parar">${icon('stop', 14)}${label('Parar')}</button>`;
  }
  const advTitle = a.advanced_args ? `Início avançado: ${a.script} ${a.advanced_args}` : 'Início avançado: definir parâmetros';
  return `<button class="btn btn-go${size}${busy('start')}" data-action="start" data-id="${a.id}" title="Iniciar">${icon('play', 14)} Iniciar</button>
    <button class="btn${size}${busy('start_advanced')}" data-action="start_advanced" data-id="${a.id}" title="${esc(advTitle)}">${icon('sparkles', 14)}${label('Início avançado')}</button>
    ${!compact && a.advanced_args ? `<button class="btn btn-icon btn-ghost${size}" data-adv-edit="${a.id}" title="Editar parâmetros do início avançado" aria-label="Editar parâmetros do início avançado">${icon('edit', 14)}</button>` : ''}`;
}

// ── Advanced start dialog ────────────────────────────────────────────────────
const adv = { id: null };

function openAdvanced(id) {
  const a = state.byId.get(id);
  if (!a) return;
  adv.id = id;
  $('#adv-args').value = a.advanced_args || '';
  updateAdvPreview();
  $('#dlg-adv').showModal();
  setTimeout(() => $('#adv-args').focus(), 30);
}

function updateAdvPreview() {
  const a = state.byId.get(adv.id);
  if (!a) return;
  $('#adv-preview').textContent = `python ${a.script} ${$('#adv-args').value.trim()}`.trim();
}

async function saveAdvanced(run) {
  const args = $('#adv-args').value.trim();
  if (run && !args) { toast('Digite os parâmetros do início avançado', 'error'); return; }
  try {
    await api.update(adv.id, { advanced_args: args });
  } catch (err) {
    toast(err.message, 'error');
    return;
  }
  $('#dlg-adv').close();
  if (run) await runAction(adv.id, 'start_advanced');
  else toast('Parâmetros do início avançado salvos', 'success');
}

// ── Time helpers (ticked every second) ───────────────────────────────────────
function uptimeText(a) {
  const d = parseDate(a.started_at);
  return d ? fmtDuration(Date.now() - d) : '—';
}

function stoppedText(a) {
  if (!a.stopped_at) return a.started_at ? '—' : 'nunca rodou';
  return fmtAgo(a.stopped_at);
}

function tickClocks() {
  document.querySelectorAll('[data-uptime]').forEach(el => {
    const a = state.byId.get(el.dataset.uptime);
    if (!a) return;
    el.textContent = a.status === 'running' ? uptimeText(a) : stoppedText(a);
  });
}

// ── Actions ───────────────────────────────────────────────────────────────────
const ACTION_MSG = { start: 'iniciado', start_advanced: 'iniciado (início avançado)', stop: 'parado', restart: 'reiniciado' };

async function runAction(id, action) {
  const key = `${id}:${action}`;
  if (state.busy.has(key)) return;
  state.busy.add(key);
  updateMain();
  try {
    await api.action(id, action);
    const name = state.byId.get(id)?.name || 'Agente';
    toast(`${name} ${ACTION_MSG[action]}`, 'success');
  } catch (err) {
    toast(err.message, 'error');
  } finally {
    state.busy.delete(key);
    updateMain();
  }
}

async function bulk(action) {
  const targets = state.agents.filter(a => (action === 'start') !== (a.status === 'running'));
  if (!targets.length) {
    toast(action === 'start' ? 'Todos os agentes já estão rodando' : 'Nenhum agente rodando', 'info');
    return;
  }
  if (action === 'stop' && !(await confirmDialog({
    title: `Parar ${targets.length} agente${targets.length > 1 ? 's' : ''}?`,
    text: 'Todos os agentes em execução serão encerrados.',
    ok: 'Parar todos',
  }))) return;

  try {
    const res = await api.bulk(action);
    if (res.errors.length) {
      toast(`${res.done} ok, ${res.errors.length} com falha: ${res.errors.map(e => `${e.name} (${e.error})`).join('; ')}`, 'error');
    } else {
      toast(`${res.done} agente${res.done !== 1 ? 's' : ''} ${action === 'start' ? 'iniciado' : 'parado'}${res.done !== 1 ? 's' : ''}`, 'success');
    }
  } catch (err) {
    toast(err.message, 'error');
  }
}

async function deleteAgent(id) {
  const a = state.byId.get(id);
  if (!a) return;
  const ok = await confirmDialog({
    title: `Excluir "${a.name}"?`,
    text: a.status === 'running'
      ? 'O agente está rodando e será parado. O cadastro e os logs serão apagados; o script não é tocado.'
      : 'O cadastro e os logs serão apagados. O script em si não é tocado.',
    ok: 'Excluir',
  });
  if (!ok) return;
  try {
    await api.remove(id);
    toast(`"${a.name}" excluído`, 'success');
    location.hash = '#/';
  } catch (err) {
    toast(err.message, 'error');
  }
}

// ── Agent form (create / edit) ───────────────────────────────────────────────
const form = { editing: null, folder: '', script: '', libs: null };

function openForm(agent = null) {
  form.editing = agent?.id || null;
  form.folder = agent?.folder || '';
  form.script = agent?.script || '';

  $('#agent-form-title').textContent = agent ? 'Editar agente' : 'Novo agente';
  $('#f-submit').textContent = agent ? 'Salvar' : 'Criar agente';
  $('#f-name').value = agent?.name || '';
  $('#f-desc').value = agent?.description || '';
  $('#f-args').value = agent?.args || '';
  $('#f-auto').checked = !!agent?.auto_restart;
  $('#f-autostart').checked = !!agent?.start_with_panel;
  $('#f-adv').value = agent?.advanced_args || '';
  $('#f-default').value = agent?.default_start || 'normal';
  form.libs?.destroy();
  form.libs = null;
  $('#agent-form').querySelectorAll('.invalid').forEach(el => el.classList.remove('invalid'));

  new FilePicker($('#f-picker'), {
    start: form.folder,
    selected: form.script,
    onSelect: (folder, file) => {
      form.folder = folder;
      form.script = file;
      $('#f-target').classList.remove('invalid');
      updateTarget();
    },
  });
  updateTarget();
  $('#dlg-agent').showModal();
  setTimeout(() => $('#f-name').focus(), 30);
}

async function updateTarget() {
  const path = $('#f-target-path');
  const py = $('#f-python');
  if (form.libs?.folder !== (form.script && form.folder)) {
    form.libs?.destroy();
    form.libs = form.script ? new LibsBox($('#f-libs'), form.folder, { onDone: updateTarget }) : null;
  }
  if (!form.script) {
    $('#f-target').classList.remove('chosen');
    path.textContent = 'Nenhum script selecionado — escolha um arquivo .py acima';
    py.innerHTML = '';
    return;
  }
  $('#f-target').classList.add('chosen');
  const sep = form.folder.endsWith('\\') ? '' : '\\';
  path.textContent = `${form.folder}${sep}${form.script}`;
  py.innerHTML = '<span class="muted">Verificando ambiente Python…</span>';
  try {
    const info = await api.inspect(form.folder);
    if (info.venv) {
      py.innerHTML = `${icon('check', 13)}<span>Vai usar o venv do agente: <span class="mono">${esc(info.python)}</span></span>`;
    } else if (info.broken_venv) {
      py.innerHTML = `${icon('alert', 13)}<span>O venv <span class="mono">${esc(info.broken_venv.path)}</span> está quebrado
        (aponta para <span class="mono">${esc(info.broken_venv.home)}</span>, que não existe). Vai usar o Python do dashboard — recrie o venv do agente.</span>`;
    } else {
      py.innerHTML = `${icon('info', 13)}<span>Nenhum venv na pasta — vai usar o Python do dashboard. Se ela tiver um requirements.txt, dá para instalar as bibliotecas do agente aqui.</span>`;
    }
    py.className = `hint ${info.venv ? 't-ok' : 't-warn'}`;
  } catch {
    py.innerHTML = '';
  }
}

async function submitForm(e) {
  e.preventDefault();
  const name = $('#f-name').value.trim();
  let bad = false;
  $('#f-name').classList.toggle('invalid', !name);
  $('#f-target').classList.toggle('invalid', !form.script);
  const advArgs = $('#f-adv').value.trim();
  const defaultStart = $('#f-default').value;
  $('#f-adv').classList.toggle('invalid', defaultStart === 'avancado' && !advArgs);
  if (!name) { toast('Dê um nome ao agente', 'error'); bad = true; }
  else if (!form.script) { toast('Selecione o script .py do agente', 'error'); bad = true; }
  else if (defaultStart === 'avancado' && !advArgs) {
    toast('Para o início padrão ser Avançado, defina os parâmetros do início avançado', 'error'); bad = true;
  }
  if (bad) return;

  const payload = {
    name,
    description: $('#f-desc').value.trim(),
    folder: form.folder,
    script: form.script,
    args: $('#f-args').value.trim(),
    auto_restart: $('#f-auto').checked,
    start_with_panel: $('#f-autostart').checked,
    advanced_args: advArgs,
    default_start: defaultStart,
  };
  const btn = $('#f-submit');
  btn.disabled = true;
  try {
    if (form.editing) {
      const wasRunning = state.byId.get(form.editing)?.status === 'running';
      await api.update(form.editing, payload);
      toast(wasRunning ? 'Salvo. As mudanças valem a partir do próximo início.' : 'Agente atualizado', 'success');
    } else {
      const agent = await api.create(payload);
      toast(`"${agent.name}" cadastrado`, 'success');
      location.hash = `#/agent/${agent.id}`;
    }
    $('#dlg-agent').close();
  } catch (err) {
    toast(err.message, 'error');
  } finally {
    btn.disabled = false;
  }
}

// ── Static snippets ──────────────────────────────────────────────────────────
function loadingHTML() {
  return `<div class="page"><div class="list-empty">Carregando…</div></div>`;
}

function notFoundHTML() {
  return `<div class="page"><div class="empty-state">
    <div class="empty-icon">${icon('alert', 36)}</div>
    <h2>Agente não encontrado</h2>
    <p>Ele pode ter sido excluído.</p>
    <a class="btn" href="#/">${icon('back')} Voltar à visão geral</a>
  </div></div>`;
}

// ── Events ────────────────────────────────────────────────────────────────────
function bindEvents() {
  document.addEventListener('click', async e => {
    const t = e.target.closest('button, a');
    if (!t) return;

    if (t.dataset.action === 'start_advanced' && !state.byId.get(t.dataset.id)?.advanced_args) {
      e.preventDefault();
      return openAdvanced(t.dataset.id);  // first time: ask for the parameters, then save and start
    }
    if (t.dataset.action) { e.preventDefault(); return runAction(t.dataset.id, t.dataset.action); }
    if (t.dataset.advEdit) return openAdvanced(t.dataset.advEdit);
    if (t.hasAttribute('data-open-form')) return openForm();
    if (t.dataset.edit) return openForm(state.byId.get(t.dataset.edit));
    if (t.dataset.delete) return deleteAgent(t.dataset.delete);
    if (t.dataset.termAgent || t.dataset.termRun) {
      try {
        await openAgentTerminal(t.dataset.termAgent || t.dataset.termRun, { run: !!t.dataset.termRun });
      } catch (err) { toast(err.message, 'error'); }
      return;
    }
    if (t.dataset.copy !== undefined) {
      toast(await copyText(t.dataset.copy) ? 'Copiado' : 'Não foi possível copiar', 'info', 1500);
      return;
    }
    if (t.hasAttribute('data-close')) return t.closest('dialog').close();

    // Log toolbar
    const v = state.viewer;
    if (!v) return;
    if (t.hasAttribute('data-log-wrap')) {
      t.classList.toggle('active');
      v.setWrap(t.classList.contains('active'));
    } else if (t.hasAttribute('data-log-copy')) {
      toast(await copyText(v.text()) ? 'Saída copiada' : 'Não foi possível copiar', 'info', 1500);
    } else if (t.hasAttribute('data-log-clear')) {
      v.clearView();
    }
  });

  document.addEventListener('input', e => {
    if (e.target.matches('[data-log-filter]')) state.viewer?.setFilter(e.target.value);
  });

  $('#btn-new').addEventListener('click', () => openForm());
  $('#btn-start-all').addEventListener('click', () => bulk('start'));
  $('#btn-stop-all').addEventListener('click', () => bulk('stop'));
  $('#agent-form').addEventListener('submit', submitForm);
  $('#adv-form').addEventListener('submit', e => { e.preventDefault(); saveAdvanced(true); });
  $('#adv-save').addEventListener('click', () => saveAdvanced(false));
  $('#adv-args').addEventListener('input', updateAdvPreview);

  $('#search').addEventListener('input', e => { state.search = e.target.value; renderSidebar(); });
  $('#filters').addEventListener('click', e => {
    const b = e.target.closest('[data-filter]');
    if (!b) return;
    state.filter = b.dataset.filter;
    $('#filters').querySelectorAll('button').forEach(x => x.classList.toggle('active', x === b));
    renderSidebar();
  });

  // Close dialogs by clicking the backdrop
  document.querySelectorAll('dialog').forEach(d => d.addEventListener('mousedown', e => {
    if (e.target === d) d.close();
  }));

  $('#btn-sidebar').addEventListener('click', () => setSidebar(!isSidebarCollapsed()));

  // "/" focuses search (opening the sidebar if needed); Ctrl+B toggles the sidebar.
  // Both stay out of the way while typing, so the shell keeps its own Ctrl+B.
  document.addEventListener('keydown', e => {
    if (e.target.closest('input, textarea, select, .xterm') || document.querySelector('dialog[open]')) return;
    if (e.key === '/') {
      e.preventDefault();
      if (isSidebarCollapsed()) setSidebar(false);
      $('#search').focus();
    } else if (e.ctrlKey && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'b') {
      e.preventDefault();
      setSidebar(!isSidebarCollapsed());
    }
  });

  window.addEventListener('hashchange', onRoute);
}

// ── Collapsible sidebar ───────────────────────────────────────────────────────
const SIDEBAR_KEY = 'sidebar-collapsed';

function isSidebarCollapsed() {
  return $('.app').classList.contains('sidebar-collapsed');
}

function setSidebar(collapsed, { save = true } = {}) {
  $('.app').classList.toggle('sidebar-collapsed', collapsed);
  $('#sidebar').inert = collapsed; // keeps Tab focus out of the hidden list
  const btn = $('#btn-sidebar');
  btn.setAttribute('aria-expanded', String(!collapsed));
  const label = collapsed ? 'Mostrar lista de agentes (Ctrl+B)' : 'Recolher lista de agentes (Ctrl+B)';
  btn.title = label;
  btn.setAttribute('aria-label', label);
  if (save) {
    try { localStorage.setItem(SIDEBAR_KEY, collapsed ? '1' : '0'); } catch { /* storage off */ }
  }
}

function restoreSidebar() {
  let saved = null;
  try { saved = localStorage.getItem(SIDEBAR_KEY); } catch { /* storage off */ }
  setSidebar(saved === '1', { save: false });
  // Animate only from now on, so a reload doesn't play the collapse.
  requestAnimationFrame(() => requestAnimationFrame(() => $('.app').classList.add('sidebar-anim')));
}

// ── Overdue tasks badge (menu) ────────────────────────────────────────────────
async function refreshTaskBadge() {
  try {
    const { counts } = await taskApi.list();
    const badge = $('#tasks-badge');
    badge.textContent = counts.overdue;
    badge.hidden = counts.overdue === 0;
  } catch { /* server restarting: try again on the next tick */ }
}

// ── Boot ──────────────────────────────────────────────────────────────────────
restoreSidebar();
hydrateIcons();
bindEvents();
mountTopbar($('.topbar'));
startInstalls();
onRoute();
connect();
setInterval(tickClocks, 1000);
refreshTaskBadge();
setInterval(refreshTaskBadge, 60_000);
window.addEventListener('taskschange', refreshTaskBadge);
api.app().then(initProgram).catch(() => {});
// Fallback in case the WebSocket is slow to connect
api.list().then(list => { if (!state.loaded) applyAgents(list); }).catch(() => {});
