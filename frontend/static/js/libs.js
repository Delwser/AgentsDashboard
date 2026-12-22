/** "Instalar bibliotecas": shown in the agent form and on the agent page while it is needed. */
import { api } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { confirmDialog } from './dialogs.js';
import { esc } from './util.js';

const VIEWS = {
  needed: {
    text: 'Este agente pede bibliotecas no requirements.txt. Elas são baixadas da internet e ficam na pasta do agente.',
    button: 'Instalar bibliotecas',
  },
  rebuild: {
    text: 'O ambiente .venv deste agente está quebrado. Dá para refazer e instalar o que o requirements.txt pede, baixando da internet.',
    button: 'Refazer e instalar',
    confirm: true,
  },
  blocked: {
    text: 'Para instalar as bibliotecas, renomeie ou apague o que existe com o nome .venv na pasta do agente: não é um ambiente Python.',
    button: null,
  },
  running: { text: 'Instalando as bibliotecas. Pode levar alguns minutos.', button: null },
  error: { text: 'A instalação não deu certo. O motivo está no fim do texto abaixo.', button: 'Tentar de novo' },
};

export const libsView = state => VIEWS[state] ?? null;

export class LibsBox {
  /** onDone runs after a successful install. */
  constructor(root, folder, { onDone = () => {} } = {}) {
    Object.assign(this, { root, folder, onDone, offset: 0, state: null, alive: true });
    root.innerHTML = '';
    root.onclick = e => { if (e.target.closest('[data-libs]')) this.install(); };
    this.poll();
  }

  destroy() {
    this.alive = false;
    clearTimeout(this.timer);
    this.root.onclick = null;
    this.root.innerHTML = '';
  }

  async poll() {
    try {
      const s = await api.libs(this.folder, this.offset);
      if (this.alive) this.show(s);
    } catch { /* dashboard restarting: the next try tells */ }
    if (this.alive && this.state === 'running') this.timer = setTimeout(() => this.poll(), 1000);
  }

  show({ state, offset, output }) {
    const before = this.state;
    if (state !== before) this.draw(state);
    this.state = state;
    this.offset = offset;
    const out = this.root.querySelector('.libs-output');
    if (out && output) {
      const atEnd = out.scrollHeight - out.scrollTop - out.clientHeight < 30;
      out.append(output);
      out.hidden = false;
      if (atEnd) out.scrollTop = out.scrollHeight;
    }
    if (before === 'running' && state === 'none') {
      toast('Bibliotecas instaladas', 'success');
      this.onDone();
    }
  }

  draw(state) {
    const v = libsView(state);
    if (!v) { this.root.innerHTML = ''; return; }
    const kept = this.root.querySelector('.libs-output')?.textContent ?? '';
    this.root.innerHTML = `
      <div class="libs-box ${state === 'error' ? 'libs-err' : ''}" role="status">
        ${icon(state === 'error' || state === 'blocked' ? 'alert' : 'download', 16)}
        <p>${esc(v.text)}</p>
        ${v.button ? `<button type="button" class="btn btn-primary btn-sm" data-libs>${esc(v.button)}</button>` : ''}
      </div>
      <pre class="libs-output" tabindex="0" aria-label="Saída da instalação" ${kept ? '' : 'hidden'}>${esc(kept)}</pre>`;
  }

  async install() {
    const rebuild = !!libsView(this.state)?.confirm;
    if (rebuild && !await confirmDialog({
      title: 'Refazer o ambiente?',
      text: 'A pasta .venv deste agente será apagada e criada de novo. O resto da pasta não muda.',
      ok: 'Refazer',
    })) return;
    this.root.querySelector('.libs-output')?.replaceChildren();
    this.offset = 0;
    try {
      await api.installLibs(this.folder, rebuild);
    } catch (e) {
      toast(e.message, 'error');
    }
    clearTimeout(this.timer);
    this.poll();
  }
}
