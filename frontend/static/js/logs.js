import { api } from './api.js';
import { esc } from './util.js';

const MAX_LINES = 5000;

/** Classify a log line for coloring. */
function lineClass(line) {
  if (line.startsWith('[dashboard]')) return 'l-sys';
  if (/\b(traceback|error|exception|critical|fatal|failed|erro|falha)\b/i.test(line)) return 'l-err';
  if (/\b(warn(ing)?|aviso)\b/i.test(line)) return 'l-warn';
  if (/^\s+(File ".*", line \d+|\^+|~+)/.test(line)) return 'l-err';
  if (/\b(success(fully)?|succeeded|conclu[ií]do|sucesso)\b/i.test(line)) return 'l-ok';
  return '';
}

/**
 * Live view of an agent's output. Polls the API with a byte offset, so each
 * request only brings new lines. Faster while the agent runs.
 */
export class LogViewer {
  constructor(root, agentId, { isRunning = () => false } = {}) {
    this.root = root;
    this.id = agentId;
    this.isRunning = isRunning;
    this.offset = 0;
    this.lines = [];
    this.filter = '';
    this.follow = true;
    this.timer = null;
    this.stopped = false;

    this.body = root.querySelector('[data-log-body]');
    this.jump = root.querySelector('[data-log-jump]');
    this.counter = root.querySelector('[data-log-count]');

    this.body.addEventListener('scroll', () => {
      const atBottom = this.body.scrollHeight - this.body.scrollTop - this.body.clientHeight < 24;
      this.follow = atBottom;
      this.jump.hidden = atBottom;
    });
    this.jump.addEventListener('click', () => this.scrollToEnd());
  }

  start() {
    this.stopped = false;
    this._tick();
  }

  destroy() {
    this.stopped = true;
    clearTimeout(this.timer);
  }

  /** Re-read from the end of the file (e.g. after a restart rotated the log). */
  reload() {
    this.offset = 0;
    clearTimeout(this.timer);
    this._tick();
  }

  async _tick() {
    if (this.stopped) return;
    try {
      const data = await api.logs(this.id, this.offset);
      if (this.stopped) return;
      if (data.reset) {
        this.lines = [];
        this.body.innerHTML = '';
      }
      this.offset = data.offset;
      if (data.lines.length) this._append(data.lines);
      else if (data.reset) this._renderEmpty();
    } catch {
      /* server offline: the connection badge already says so */
    }
    const delay = this.isRunning() ? 1000 : 4000;
    this.timer = setTimeout(() => this._tick(), delay);
  }

  _renderEmpty() {
    if (!this.lines.length) {
      this.body.innerHTML = `<div class="log-empty">Nenhuma saída ainda. Inicie o agente para ver o log aqui.</div>`;
      this._count();
    }
  }

  _append(newLines) {
    this.body.querySelector('.log-empty')?.remove();
    this.lines.push(...newLines);

    const frag = document.createDocumentFragment();
    for (const line of newLines) frag.appendChild(this._lineEl(line));
    this.body.appendChild(frag);

    // Keep the DOM bounded
    const extra = this.lines.length - MAX_LINES;
    if (extra > 0) {
      this.lines.splice(0, extra);
      for (let i = 0; i < extra && this.body.firstChild; i++) this.body.firstChild.remove();
    }
    this._count();
    if (this.follow) this.scrollToEnd();
    else this.jump.hidden = false;
  }

  _lineEl(line) {
    const el = document.createElement('div');
    el.className = `l ${lineClass(line)}`;
    if (this.filter) {
      const hit = line.toLowerCase().includes(this.filter);
      if (!hit) el.hidden = true;
      else {
        const re = new RegExp(`(${this.filter.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
        el.innerHTML = esc(line).replace(re, '<mark>$1</mark>');
        return el;
      }
    }
    el.textContent = line || ' ';
    return el;
  }

  setFilter(text) {
    this.filter = text.trim().toLowerCase();
    this.body.innerHTML = '';
    if (!this.lines.length) return this._renderEmpty();
    const frag = document.createDocumentFragment();
    for (const line of this.lines) frag.appendChild(this._lineEl(line));
    this.body.appendChild(frag);
    this._count();
    this.scrollToEnd();
  }

  setWrap(on) {
    this.body.classList.toggle('nowrap', !on);
  }

  clearView() {
    this.lines = [];
    this.body.innerHTML = '';
    this._renderEmpty();
  }

  text() {
    return this.lines.join('\n');
  }

  scrollToEnd() {
    this.body.scrollTop = this.body.scrollHeight;
    this.follow = true;
    this.jump.hidden = true;
  }

  _count() {
    if (!this.counter) return;
    if (this.filter) {
      const n = this.lines.filter(l => l.toLowerCase().includes(this.filter)).length;
      this.counter.textContent = `${n} de ${this.lines.length} linhas`;
    } else {
      this.counter.textContent = `${this.lines.length} linhas`;
    }
  }
}
