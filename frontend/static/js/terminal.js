import { Terminal } from '/static/vendor/xterm/xterm.mjs';
import { FitAddon } from '/static/vendor/xterm/addon-fit.mjs';
import { api } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { esc, copyText } from './util.js';
import { CommandPanel } from './commands.js';

// xterm colors come from the active theme (CSS variables), so the terminal
// follows the "Personalizar" page; refreshed on every 'appearancechange'.
function mixHex(a, b, t) {
  const p = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const [x, y] = [p(a), p(b)];
  return '#' + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join('');
}

function xtermTheme() {
  const css = getComputedStyle(document.documentElement);
  const v = (name, fallback) => {
    const val = css.getPropertyValue(name).trim();
    return /^#[0-9a-f]{6}$/i.test(val) ? val : fallback;
  };
  const bg = v('--term-bg', '#08061a');
  const fg = v('--term-fg', '#dcd8f7');
  const accent = v('--accent', '#00e5ff');
  const hot = v('--hot', '#ff2bd6');
  const ok = v('--ok', '#3dffb0');
  const warn = v('--warn', '#ffcc33');
  const err = v('--err', '#ff3d5a');
  const blue = '#5b8cff';
  const hi = c => mixHex(c, '#ffffff', 0.35);
  return {
    background: bg, foreground: fg, cursor: accent, cursorAccent: bg,
    selectionBackground: mixHex(bg, hot, 0.4),
    black: mixHex(bg, '#ffffff', 0.12), red: err, green: ok, yellow: warn,
    blue, magenta: hot, cyan: accent, white: fg,
    brightBlack: mixHex(bg, fg, 0.45), brightRed: hi(err), brightGreen: hi(ok), brightYellow: hi(warn),
    brightBlue: hi(blue), brightMagenta: hi(hot), brightCyan: hi(accent), brightWhite: '#ffffff',
  };
}

const SHELL_ICON = { powershell: 'terminal', pwsh: 'terminal', cmd: 'terminal', bash: 'terminal', python: 'python' };
const LAST_CWD_KEY = 'term.lastCwd';
const LAST_SHELL_KEY = 'term.lastShell';
const PANEL_KEY = 'term.commandsOpen';

/** One xterm.js view attached to a server-side terminal session. */
class TermView {
  constructor(info, host, onExit) {
    this.info = info;
    this.onExit = onExit;
    this.el = document.createElement('div');
    this.el.className = 'term-view';
    host.appendChild(this.el);

    this.term = new Terminal({
      theme: xtermTheme(),
      fontFamily: '"Cascadia Code", "Cascadia Mono", Consolas, monospace',
      fontSize: 13.5,
      lineHeight: 1.15,
      cursorBlink: true,
      scrollback: 10000,
      allowProposedApi: false,
      macOptionIsMeta: true,
    });
    this.fit = new FitAddon();
    this.term.loadAddon(this.fit);
    this.term.open(this.el);

    // Windows Terminal-style clipboard: Ctrl+C copies when text is selected
    // (otherwise it interrupts), Ctrl+Shift+C copies, Ctrl+V / Ctrl+Shift+V paste.
    this.term.attachCustomKeyEventHandler(e => {
      if (e.type !== 'keydown') return true;
      const key = e.key.toLowerCase();
      if (e.ctrlKey && key === 'c' && (e.shiftKey || this.term.hasSelection())) {
        copyText(this.term.getSelection());
        this.term.clearSelection();
        return false;
      }
      if (e.ctrlKey && key === 'v') {
        navigator.clipboard.readText().then(t => t && this.send(t)).catch(() => {});
        return false;
      }
      return true;
    });
    this.el.addEventListener('contextmenu', e => {
      // Right click: copy selection, or paste if nothing is selected
      e.preventDefault();
      if (this.term.hasSelection()) {
        copyText(this.term.getSelection());
        this.term.clearSelection();
      } else {
        navigator.clipboard.readText().then(t => t && this.send(t)).catch(() => {});
      }
    });

    this.term.onData(d => this.send(d));
    this.term.onResize(({ cols, rows }) => this._sendJSON({ t: 'r', c: cols, r: rows }));
    this._connect();
  }

  _connect() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    this.ws = new WebSocket(`${proto}://${location.host}/ws/term/${this.info.id}`);
    this.ws.onopen = () => {
      this.fitNow();
      this._sendJSON({ t: 'r', c: this.term.cols, r: this.term.rows });
    };
    this.ws.onmessage = e => {
      const msg = JSON.parse(e.data);
      if (msg.d) this.term.write(msg.d);
      if (msg.t === 'x') {
        this.info.alive = false;
        this.info.exit_code = msg.code;
        this.onExit(this.info);
      }
    };
    this.ws.onclose = e => {
      if (e.code === 4404 || this.disposed) return;
      if (this.info.alive) {
        this.term.write('\r\n\x1b[33m[conexão perdida com o painel]\x1b[0m\r\n');
        this.info.alive = false;
        this.onExit(this.info);
      }
    };
  }

  send(data) {
    this._sendJSON({ t: 'i', d: data });
  }

  _sendJSON(obj) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(obj));
  }

  fitNow() {
    if (!this.el.offsetParent) return; // hidden
    try { this.fit.fit(); } catch { /* not laid out yet */ }
  }

  show(on) {
    this.el.hidden = !on;
    if (on) {
      requestAnimationFrame(() => { this.fitNow(); this.term.focus(); });
    }
  }

  dispose() {
    this.disposed = true;
    this.ws?.close();
    this.term.dispose();
    this.el.remove();
  }
}

/** The Terminal page: tabs of shell sessions. */
export class TerminalPage {
  constructor(root, { initialId = null, agents = () => [] } = {}) {
    this.root = root;
    this.agents = agents;
    this.views = new Map();   // id -> TermView
    this.sessions = [];
    this.activeId = initialId;
    this.shells = [];
    this.defaultCwd = '';
    this._render();
    this._resizeObs = new ResizeObserver(() => this.views.get(this.activeId)?.fitNow());
    this._resizeObs.observe(this.host);
    this._onTheme = () => {
      const theme = xtermTheme();
      for (const v of this.views.values()) v.term.options.theme = theme;
    };
    window.addEventListener('appearancechange', this._onTheme);
    this._load();
  }

  _render() {
    this.root.innerHTML = `
      <div class="term-layout">
      <div class="term-page">
        <div class="term-bar">
          <div class="term-tabs" role="tablist"></div>
          <button class="btn btn-sm btn-ghost term-toggle" data-toggle-cmds aria-controls="cmd-panel">${icon('layers', 14)} Comandos</button>
          <div class="term-new">
            <button class="btn btn-sm btn-primary" data-term-new>${icon('plus', 14)} Novo terminal</button>
            <div class="term-menu" hidden>
              <div class="term-menu-shells"></div>
              <label class="term-menu-cwd">
                <span>Abrir na pasta</span>
                <input class="input mono" type="text" spellcheck="false" />
              </label>
              <div class="term-menu-agents"></div>
            </div>
          </div>
        </div>
        <div class="term-host"></div>
        <div class="term-empty" hidden>
          <div class="empty-icon">${icon('terminal', 38)}</div>
          <h2>Nenhum terminal aberto</h2>
          <p>Abra um shell para rodar scripts e comandos direto do painel. Os terminais continuam abertos mesmo se você sair desta tela ou recarregar a página.</p>
          <div class="term-empty-actions"></div>
        </div>
        <div class="term-status muted"></div>
      </div>
      <aside class="cmd-panel" id="cmd-panel"></aside>
      </div>`;
    this.tabsEl = this.root.querySelector('.term-tabs');
    this.host = this.root.querySelector('.term-host');
    this.menu = this.root.querySelector('.term-menu');
    this.cwdInput = this.root.querySelector('.term-menu-cwd input');
    this.emptyEl = this.root.querySelector('.term-empty');
    this.statusEl = this.root.querySelector('.term-status');
    this.panelEl = this.root.querySelector('.cmd-panel');
    this.layoutEl = this.root.querySelector('.term-layout');
    this._setPanel(localStorage.getItem(PANEL_KEY) !== '0');
    // Animate only from now on, so opening the page doesn't play the slide.
    requestAnimationFrame(() => requestAnimationFrame(() => this.layoutEl.classList.add('cmds-anim')));
    this.commands = new CommandPanel(this.panelEl, {
      shells: () => this.shells,
      agents: () => this.agents(),
      canRunHere: () => !!this.sessions.find(s => s.id === this.activeId && s.alive),
      runHere: text => this.typeInActive(text),
      runNew: (cmd, text) => this.newSession(cmd.shell, {
        agent_id: cmd.agent_id || '',
        cwd: cmd.agent_id ? '' : (cmd.cwd || localStorage.getItem(LAST_CWD_KEY) || this.defaultCwd),
        command: text,
        title: cmd.name,
      }),
    });

    this.root.addEventListener('click', e => this._onClick(e));
    this.tabsEl.addEventListener('dblclick', e => {
      const tab = e.target.closest('[data-tab]');
      if (tab) this._rename(tab.dataset.tab);
    });
    this.tabsEl.addEventListener('auxclick', e => {
      const tab = e.target.closest('[data-tab]');
      if (tab && e.button === 1) this.closeSession(tab.dataset.tab); // middle click closes
    });
    this._outside = e => {
      if (!this.menu.hidden && !e.target.closest('.term-new')) this.menu.hidden = true;
    };
    document.addEventListener('mousedown', this._outside);
    // Ctrl+Shift+B toggles the saved commands, even while typing in a terminal
    // (no shell here uses it). Capture phase, because xterm swallows the keys.
    this._keys = e => {
      if (e.ctrlKey && e.shiftKey && !e.altKey && e.key.toLowerCase() === 'b' && !document.querySelector('dialog[open]')) {
        e.preventDefault();
        e.stopPropagation();
        this._setPanel(!this._panelOpen());
      }
    };
    document.addEventListener('keydown', this._keys, true);
    this.cwdInput.addEventListener('keydown', e => {
      if (e.key === 'Enter') this.newSession(localStorage.getItem(LAST_SHELL_KEY) || this.shells[0]?.id);
      if (e.key === 'Escape') this.menu.hidden = true;
    });
  }

  async _load() {
    try {
      const [shells, data] = await Promise.all([fetch('/api/shells').then(r => r.json()), fetch('/api/terminals').then(r => r.json())]);
      this.shells = shells;
      this.defaultCwd = data.default_cwd;
      this.sessions = data.sessions;
    } catch (err) {
      toast('Não foi possível carregar os terminais', 'error');
      return;
    }
    this._renderMenu();
    this.commands.reload();
    if (!this.sessions.some(s => s.id === this.activeId)) this.activeId = this.sessions.at(-1)?.id || null;
    this._renderTabs();
    if (this.activeId) this.select(this.activeId);
    else this._showEmpty();
  }

  _renderMenu() {
    this.root.querySelector('.term-menu-shells').innerHTML = this.shells.map(s => `
      <button class="term-menu-item" data-shell="${s.id}">${icon(SHELL_ICON[s.id] || 'terminal', 15)}<span>${esc(s.name)}</span></button>`).join('');
    this.root.querySelector('.term-empty-actions').innerHTML = this.shells.map(s => `
      <button class="btn ${s.id === 'powershell' || s.id === 'pwsh' ? 'btn-primary' : ''}" data-shell="${s.id}">${icon(SHELL_ICON[s.id] || 'terminal', 15)} ${esc(s.name)}</button>`).join('');
  }

  _renderAgentShortcuts() {
    const agents = this.agents();
    const el = this.root.querySelector('.term-menu-agents');
    if (!agents.length) { el.innerHTML = ''; return; }
    el.innerHTML = `<div class="term-menu-label">Na pasta de um agente (com o venv dele)</div>` +
      agents.map(a => `
        <div class="term-menu-agent">
          <button class="term-menu-item" data-agent-shell="${a.id}" title="${esc(a.folder)}">${icon('folder', 15)}<span>${esc(a.name)}</span></button>
          <button class="btn btn-xs btn-ghost" data-agent-run="${a.id}" title="Rodar ${esc(a.script)} ${esc(a.args || '')}">${icon('play', 12)}</button>
        </div>`).join('');
  }

  _renderTabs() {
    this.tabsEl.innerHTML = this.sessions.map(s => `
      <div class="term-tab${s.id === this.activeId ? ' active' : ''}${s.alive ? '' : ' dead'}" data-tab="${s.id}" role="tab" title="${esc(s.cwd)}  (duplo clique para renomear)">
        <i class="dot ${s.alive ? 'running' : 'stopped'}"></i>
        <span class="term-tab-title">${esc(s.title)}</span>
        <button class="term-tab-close" data-close-tab="${s.id}" title="Fechar terminal">${icon('x', 12)}</button>
      </div>`).join('');
    const active = this.sessions.find(s => s.id === this.activeId);
    this.statusEl.textContent = active
      ? `${active.cwd} · PID ${active.pid}${active.alive ? '' : ` · encerrado (código ${active.exit_code ?? '?'})`} · Ctrl+C interrompe (ou copia, se houver seleção) · Ctrl+V cola · botão direito copia/cola`
      : '';
  }

  _showEmpty() {
    this.emptyEl.hidden = false;
    this.host.hidden = true;
    this.statusEl.textContent = '';
  }

  select(id) {
    const info = this.sessions.find(s => s.id === id);
    if (!info) return;
    this.activeId = id;
    this.emptyEl.hidden = true;
    this.host.hidden = false;
    if (!this.views.has(id)) {
      this.views.set(id, new TermView(info, this.host, () => { this._renderTabs(); this.commands.refreshTargets(); }));
    }
    for (const [vid, v] of this.views) v.show(vid === id);
    this._renderTabs();
    this.commands?.refreshTargets();
    if (location.hash !== `#/terminal/${id}`) history.replaceState(null, '', `#/terminal/${id}`);
  }

  async newSession(shell, extra = {}) {
    this.menu.hidden = true;
    const manual = !extra.agent_id && extra.cwd === undefined;
    const cwd = extra.cwd ?? (extra.agent_id ? '' : this.cwdInput.value.trim().replace(/^"|"$/g, ''));
    try {
      const info = await this._create({ shell, ...extra, cwd });
      if (manual) {
        localStorage.setItem(LAST_SHELL_KEY, shell);
        if (cwd) localStorage.setItem(LAST_CWD_KEY, cwd);
      }
      this.sessions.push(info);
      this.select(info.id);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async _create(body) {
    const size = this._estimateSize();
    const r = await fetch('/api/terminals', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...body, ...size }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(Array.isArray(data.detail) ? data.detail.map(d => d.msg).join('; ') : data.detail || 'Falha ao abrir terminal');
    return data;
  }

  _estimateSize() {
    // Start the shell close to the final size so the first prompt isn't re-wrapped.
    const w = this.host.clientWidth || this.root.clientWidth || 900;
    const h = this.host.clientHeight || 500;
    return { cols: Math.max(40, Math.floor((w - 24) / 8.1)), rows: Math.max(10, Math.floor((h - 16) / 18)) };
  }

  async closeSession(id) {
    const info = this.sessions.find(s => s.id === id);
    if (!info) return;
    try {
      await fetch(`/api/terminals/${id}`, { method: 'DELETE' });
    } catch { /* already gone */ }
    this.views.get(id)?.dispose();
    this.views.delete(id);
    const idx = this.sessions.indexOf(info);
    this.sessions.splice(idx, 1);
    if (this.activeId === id) {
      const next = this.sessions[idx] || this.sessions[idx - 1];
      this.activeId = next?.id || null;
      if (next) this.select(next.id);
      else {
        this._renderTabs();
        this._showEmpty();
        this.commands.refreshTargets();
        history.replaceState(null, '', '#/terminal');
      }
    } else {
      this._renderTabs();
    }
  }

  async _rename(id) {
    const info = this.sessions.find(s => s.id === id);
    const title = prompt('Nome do terminal:', info?.title || '');
    if (!title?.trim()) return;
    const r = await fetch(`/api/terminals/${id}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: title.trim() }),
    });
    if (r.ok) { Object.assign(info, await r.json()); this._renderTabs(); }
  }

  _onClick(e) {
    const t = e.target.closest('button, [data-tab]');
    if (!t) return;
    if (t.hasAttribute('data-toggle-cmds')) return this._setPanel(!this._panelOpen());
    if (t.dataset.closeTab) { e.stopPropagation(); return this.closeSession(t.dataset.closeTab); }
    if (t.dataset.tab) return this.select(t.dataset.tab);
    if (t.hasAttribute('data-term-new')) {
      this.menu.hidden = !this.menu.hidden;
      if (!this.menu.hidden) {
        this.cwdInput.value = localStorage.getItem(LAST_CWD_KEY) || this.defaultCwd;
        this._renderAgentShortcuts();
      }
      return;
    }
    if (t.dataset.shell) return this.newSession(t.dataset.shell);
    if (t.dataset.agentShell) return this.newSession(localStorage.getItem(LAST_SHELL_KEY) || 'powershell', { agent_id: t.dataset.agentShell });
    if (t.dataset.agentRun) return this.newSession('powershell', { agent_id: t.dataset.agentRun, run_agent: true });
  }

  _panelOpen() {
    return !this.layoutEl.classList.contains('cmds-collapsed');
  }

  _setPanel(open) {
    // The panel slides out (CSS) instead of vanishing; inert keeps Tab out of it.
    // The terminal refits through the ResizeObserver on the host.
    this.layoutEl.classList.toggle('cmds-collapsed', !open);
    this.panelEl.inert = !open;
    const btn = this.root.querySelector('[data-toggle-cmds]');
    if (btn) {
      btn.classList.toggle('active', open);
      btn.setAttribute('aria-expanded', String(open));
      btn.title = `${open ? 'Ocultar' : 'Mostrar'} comandos salvos (Ctrl+Shift+B)`;
    }
    localStorage.setItem(PANEL_KEY, open ? '1' : '0');
  }

  /** Type a (possibly multi-line) command into the active terminal and run it. */
  typeInActive(text) {
    const view = this.views.get(this.activeId);
    const info = this.sessions.find(s => s.id === this.activeId);
    if (!view || !info?.alive) throw new Error('Nenhum terminal aberto para receber o comando');
    const lines = text.replace(/\r\n/g, '\n').replace(/\n+$/, '').split('\n');
    view.send(lines.join('\r') + '\r');
    view.term.focus();
  }

  destroy() {
    this._resizeObs.disconnect();
    window.removeEventListener('appearancechange', this._onTheme);
    document.removeEventListener('mousedown', this._outside);
    document.removeEventListener('keydown', this._keys, true);
    for (const v of this.views.values()) v.dispose(); // sessions keep running on the server
    this.views.clear();
  }
}

/** Open a terminal for an agent from elsewhere in the app, then go to it. */
export async function openAgentTerminal(agentId, { run = false } = {}) {
  const r = await fetch('/api/terminals', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ shell: 'powershell', agent_id: agentId, run_agent: run }),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || 'Falha ao abrir terminal');
  location.hash = `#/terminal/${data.id}`;
}
