import { api } from './api.js';
import { icon } from './icons.js';
import { esc } from './util.js';

/**
 * Folder browser for picking an agent's .py script.
 *   new FilePicker(container, { start: 'C:\\Projetos', selected: 'scan.py', onSelect(folder, file) {} })
 * With onFolder(path), it picks a folder instead: files are hidden and each folder opened is reported.
 */
export class FilePicker {
  constructor(container, { start = '', selected = '', onSelect = () => {}, onFolder = null,
    accept = e => !!e.is_python, kind = 'python', toggleLabel = 'só .py',
    emptyFiles = 'Nenhum arquivo .py nesta pasta' } = {}) {
    this.container = container;
    this.onSelect = onSelect;
    this.onFolder = onFolder;
    this.accept = accept;
    this.kind = kind;
    this.toggleLabel = toggleLabel;
    this.emptyFiles = emptyFiles;
    this.current = '';
    this.parent = '';
    this.selected = selected;
    this.selectedFolder = start;
    this.onlyPy = true;
    this.entries = [];
    this._build();
    this.load(start);
  }

  _build() {
    this.container.innerHTML = `
      <div class="picker">
        <div class="picker-bar">
          <button type="button" class="btn btn-icon btn-ghost btn-sm" data-up title="Pasta acima">${icon('up', 15)}</button>
          <input class="picker-path mono" type="text" spellcheck="false" placeholder="Unidades — cole um caminho e tecle Enter" />
          <label class="picker-toggle" ${this.onFolder ? 'hidden' : ''} title="Esconder arquivos fora do filtro">
            <input type="checkbox" checked /> ${esc(this.toggleLabel)}
          </label>
        </div>
        <div class="picker-list" role="listbox"></div>
      </div>`;
    this.pathInput = this.container.querySelector('.picker-path');
    this.list = this.container.querySelector('.picker-list');

    this.container.querySelector('[data-up]').addEventListener('click', () => this.load(this.parent || ''));
    this.pathInput.addEventListener('keydown', e => {
      if (e.key === 'Enter') {
        e.preventDefault();
        this.load(this.pathInput.value.trim().replace(/^"|"$/g, ''));
      }
    });
    this.container.querySelector('.picker-toggle input').addEventListener('change', e => {
      this.onlyPy = e.target.checked;
      this._renderList();
    });
    this.list.addEventListener('click', e => {
      const row = e.target.closest('[data-i]');
      if (!row) return;
      const entry = this.entries[Number(row.dataset.i)];
      if (entry.type !== 'file') {
        this.load(entry.path);
      } else if (this.accept(entry)) {
        this.selected = entry.name;
        this.selectedFolder = this.current;
        this._renderList();
        this.onSelect(this.current, entry.name, entry.path);
      }
    });
  }

  async load(path) {
    this.list.innerHTML = `<div class="picker-empty">Carregando…</div>`;
    let data;
    try {
      data = await api.browse(path);
    } catch (err) {
      data = { error: err.message };
    }
    if (data.error && !data.entries) {
      this.list.innerHTML = `<div class="picker-empty picker-error">${esc(data.error)}</div>`;
      return;
    }
    this.current = data.current || '';
    this.parent = data.parent || '';
    this.entries = data.entries || [];
    this.pathInput.value = this.current;
    this._renderList(data.error);
    this.onFolder?.(this.current);
  }

  _renderList(error) {
    const visible = this.entries
      .map((e, i) => ({ ...e, i }))
      .filter(e => e.type !== 'file' || (!this.onFolder && (!this.onlyPy || this.accept(e))));

    if (!visible.length) {
      const msg = error || (this.onFolder ? 'Nenhuma pasta aqui dentro' : this.entries.length ? this.emptyFiles : 'Pasta vazia');
      this.list.innerHTML = `<div class="picker-empty">${esc(msg)}</div>`;
      return;
    }

    this.list.innerHTML = visible.map(e => {
      const kind = e.type === 'drive' ? 'drive' : e.type === 'dir' ? 'folder' : this.accept(e) ? this.kind : 'file';
      const sel = e.type === 'file' && e.name === this.selected && this.current === this.selectedFolder;
      const cls = ['picker-row', `is-${kind}`, sel ? 'selected' : '', e.type === 'file' && !this.accept(e) ? 'disabled' : ''].join(' ');
      const badge = e.is_venv ? '<span class="badge badge-muted">venv</span>' : '';
      return `<div class="${cls}" data-i="${e.i}" role="option" aria-selected="${sel}">
        ${icon(kind, 15)}<span class="picker-name">${esc(e.name)}</span>${badge}
        ${sel ? `<span class="picker-check">${icon('check', 15)}</span>` : ''}
      </div>`;
    }).join('');
  }
}
