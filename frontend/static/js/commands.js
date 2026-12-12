import { icon } from './icons.js';
import { toast } from './toast.js';
import { confirmDialog } from './dialogs.js';
import { esc } from './util.js';

const PARAM_RE = /\{\{\s*([\w-]+)\s*(?::([^}]*))?\}\}/g;
const LAST_VALUES_KEY = 'cmd.lastValues';

async function request(path, options = {}) {
  const r = await fetch('/api' + path, {
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
  });
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map(x => x.msg).join('; ') : d || `Erro ${r.status}`);
  }
  return data;
}

/** Replace {{name}} / {{name:default}} with the given values. */
export function fillParams(command, values) {
  return command.replace(PARAM_RE, (_, name, def) => {
    const v = values[name];
    return v !== undefined && v !== '' ? v : (def ?? '').trim();
  });
}

function paramsOf(command) {
  const seen = new Set();
  const out = [];
  for (const m of command.matchAll(PARAM_RE)) {
    if (!seen.has(m[1])) { seen.add(m[1]); out.push({ name: m[1], default: (m[2] || '').trim() }); }
  }
  return out;
}

/**
 * Side panel on the Terminal page with saved commands.
 * hooks: shells(), agents(), runNew(cmd, text), runHere(text), canRunHere()
 */
export class CommandPanel {
  constructor(root, hooks) {
    this.root = root;
    this.hooks = hooks;
    this.commands = [];
    this.query = '';
    this.editing = null;
    this._render();
    this.reload();
  }

  _render() {
    this.root.innerHTML = `
      <header class="cmd-head">
        <h2>${icon('layers', 15)} Comandos</h2>
        <button class="btn btn-sm btn-ghost" data-cmd-new title="Salvar um novo comando">${icon('plus', 14)} Novo</button>
      </header>
      <label class="cmd-search">${icon('search', 14)}<input type="search" placeholder="Buscar comando" /></label>
      <div class="cmd-list"></div>`;
    this.listEl = this.root.querySelector('.cmd-list');
    this.root.querySelector('.cmd-search input').addEventListener('input', e => {
      this.query = e.target.value.trim().toLowerCase();
      this._renderList();
    });
    this.root.addEventListener('click', e => this._onClick(e));
    this.listEl.addEventListener('dblclick', e => {
      const item = e.target.closest('[data-cmd]');
      if (item && !e.target.closest('button')) this.run(item.dataset.cmd, 'new');
    });
  }

  async reload() {
    try {
      this.commands = await request('/commands');
    } catch (err) {
      toast(err.message, 'error');
    }
    this._renderList();
  }

  /** Refresh the "Aqui" buttons when the active terminal changes. */
  refreshTargets() {
    const ok = this.hooks.canRunHere();
    this.listEl.querySelectorAll('[data-run-here]').forEach(b => { b.disabled = !ok; });
  }

  _shellName(id) {
    return this.hooks.shells().find(s => s.id === id)?.name || id;
  }

  _renderList() {
    const q = this.query;
    const items = this.commands.filter(c => !q ||
      c.name.toLowerCase().includes(q) || c.command.toLowerCase().includes(q) ||
      (c.description || '').toLowerCase().includes(q));

    if (!this.commands.length) {
      this.listEl.innerHTML = `<div class="cmd-empty">Nenhum comando salvo.<br>Clique em <b>Novo</b> para guardar um comando que você usa sempre.</div>`;
      return;
    }
    if (!items.length) {
      this.listEl.innerHTML = `<div class="cmd-empty">Nada encontrado.</div>`;
      return;
    }

    const canHere = this.hooks.canRunHere();
    const agents = this.hooks.agents();
    this.listEl.innerHTML = items.map(c => {
      const agent = c.agent_id ? agents.find(a => a.id === c.agent_id) : null;
      const where = agent ? `${icon('bot', 12)} ${esc(agent.name)}` : c.cwd ? `${icon('folder', 12)} ${esc(c.cwd)}` : '';
      const preview = c.command.split('\n').map(l => l.trim()).filter(Boolean);
      const code = esc(preview[0] || '') + (preview.length > 1 ? ` <span class="muted">+${preview.length - 1} linha${preview.length > 2 ? 's' : ''}</span>` : '');
      const highlighted = code.replace(/\{\{\s*([\w-]+)[^}]*\}\}/g, '<span class="cmd-param">$&</span>');
      return `
      <div class="cmd-item" data-cmd="${c.id}" title="Duplo clique para rodar num terminal novo">
        <div class="cmd-item-top">
          <span class="cmd-name">${esc(c.name)}</span>
          <span class="badge badge-muted">${esc(this._shellName(c.shell))}</span>
        </div>
        ${c.description ? `<div class="cmd-desc">${esc(c.description)}</div>` : ''}
        <code class="cmd-code">${highlighted}</code>
        ${where ? `<div class="cmd-where muted">${where}</div>` : ''}
        <div class="cmd-actions">
          <button class="btn btn-sm btn-go" data-run-new="${c.id}" title="Abrir um terminal novo e rodar">${icon('play', 12)} Rodar</button>
          <button class="btn btn-sm btn-ghost" data-run-here="${c.id}" ${canHere ? '' : 'disabled'} title="Digitar no terminal aberto">${icon('terminal', 13)} Aqui</button>
          <span class="cmd-actions-spacer"></span>
          <button class="btn btn-icon btn-sm btn-ghost" data-cmd-edit="${c.id}" title="Editar">${icon('edit', 14)}</button>
          <button class="btn btn-icon btn-sm btn-ghost btn-danger" data-cmd-del="${c.id}" title="Excluir">${icon('trash', 14)}</button>
        </div>
      </div>`;
    }).join('');
  }

  _onClick(e) {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.hasAttribute('data-cmd-new')) return this.openForm();
    if (t.dataset.runNew) return this.run(t.dataset.runNew, 'new');
    if (t.dataset.runHere) return this.run(t.dataset.runHere, 'here');
    if (t.dataset.cmdEdit) return this.openForm(this.commands.find(c => c.id === t.dataset.cmdEdit));
    if (t.dataset.cmdDel) return this.remove(t.dataset.cmdDel);
  }

  // ── Running ────────────────────────────────────────────────────────────────
  async run(id, where) {
    const cmd = this.commands.find(c => c.id === id);
    if (!cmd) return;
    let text = cmd.command;
    if (cmd.params?.length) {
      const values = await this._askParams(cmd);
      if (!values) return;
      text = fillParams(cmd.command, values);
    }
    try {
      if (where === 'here') await this.hooks.runHere(text);
      else await this.hooks.runNew(cmd, text);
      request(`/commands/${id}/ran`, { method: 'POST' }).catch(() => {});
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  _askParams(cmd) {
    const dlg = document.getElementById('dlg-params');
    const fields = document.getElementById('params-fields');
    const preview = document.getElementById('params-preview');
    const saved = JSON.parse(localStorage.getItem(LAST_VALUES_KEY) || '{}')[cmd.id] || {};

    document.getElementById('params-title').textContent = cmd.name;
    fields.innerHTML = cmd.params.map((p, i) => `
      <div class="field">
        <label for="p-${i}">${esc(p.name)}</label>
        <input id="p-${i}" class="input mono" data-param="${esc(p.name)}" type="text" spellcheck="false" autocomplete="off"
          value="${esc(saved[p.name] ?? '')}" placeholder="${esc(p.default || '')}" />
      </div>`).join('');

    const values = () => Object.fromEntries([...fields.querySelectorAll('[data-param]')].map(i => [i.dataset.param, i.value.trim()]));
    const update = () => { preview.textContent = fillParams(cmd.command, values()); };
    fields.oninput = update;
    update();

    dlg.returnValue = '';
    dlg.showModal();
    setTimeout(() => fields.querySelector('input')?.select(), 30);

    return new Promise(resolve => {
      dlg.addEventListener('close', () => {
        if (dlg.returnValue !== 'run') return resolve(null);
        const v = values();
        const all = JSON.parse(localStorage.getItem(LAST_VALUES_KEY) || '{}');
        all[cmd.id] = v;
        localStorage.setItem(LAST_VALUES_KEY, JSON.stringify(all));
        resolve(v);
      }, { once: true });
    });
  }

  // ── Create / edit / delete ────────────────────────────────────────────────
  openForm(cmd = null) {
    this.editing = cmd?.id || null;
    const $ = id => document.getElementById(id);
    $('command-form-title').textContent = cmd ? 'Editar comando' : 'Novo comando';
    $('c-name').value = cmd?.name || '';
    $('c-command').value = cmd?.command || '';
    $('c-desc').value = cmd?.description || '';
    $('c-cwd').value = cmd?.cwd || '';
    $('c-shell').innerHTML = this.hooks.shells().map(s =>
      `<option value="${s.id}" ${s.id === (cmd?.shell || 'powershell') ? 'selected' : ''}>${esc(s.name)}</option>`).join('');
    $('c-agent').innerHTML = `<option value="">Não (pasta abaixo)</option>` + this.hooks.agents().map(a =>
      `<option value="${a.id}" ${a.id === cmd?.agent_id ? 'selected' : ''}>${esc(a.name)}</option>`).join('');
    [$('c-name'), $('c-command')].forEach(el => el.classList.remove('invalid'));

    const syncAgent = () => { $('c-cwd-field').hidden = !!$('c-agent').value; };
    $('c-agent').onchange = syncAgent;
    syncAgent();
    const showParams = () => {
      const ps = paramsOf($('c-command').value);
      $('c-params').innerHTML = ps.length
        ? `Parâmetros: ${ps.map(p => `<span class="cmd-param">${esc(p.name)}${p.default ? ` = ${esc(p.default)}` : ''}</span>`).join(' ')}`
        : '';
    };
    $('c-command').oninput = showParams;
    showParams();

    $('command-form').onsubmit = e => { e.preventDefault(); this._submit(); };
    $('dlg-command').showModal();
    setTimeout(() => $('c-name').focus(), 30);
  }

  async _submit() {
    const $ = id => document.getElementById(id);
    const body = {
      name: $('c-name').value.trim(),
      command: $('c-command').value.replace(/\s+$/, ''),
      shell: $('c-shell').value,
      agent_id: $('c-agent').value,
      cwd: $('c-agent').value ? '' : $('c-cwd').value.trim().replace(/^"|"$/g, ''),
      description: $('c-desc').value.trim(),
    };
    $('c-name').classList.toggle('invalid', !body.name);
    $('c-command').classList.toggle('invalid', !body.command);
    if (!body.name || !body.command) { toast('Preencha o nome e o comando', 'error'); return; }

    try {
      if (this.editing) await request(`/commands/${this.editing}`, { method: 'PATCH', body: JSON.stringify(body) });
      else await request('/commands', { method: 'POST', body: JSON.stringify(body) });
      toast(this.editing ? 'Comando atualizado' : `"${body.name}" salvo`, 'success');
      $('dlg-command').close();
      this.reload();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async remove(id) {
    const cmd = this.commands.find(c => c.id === id);
    if (!cmd) return;
    const ok = await confirmDialog({ title: `Excluir "${cmd.name}"?`, text: 'O comando salvo será apagado.', ok: 'Excluir' });
    if (!ok) return;
    try {
      await request(`/commands/${id}`, { method: 'DELETE' });
      toast('Comando excluído', 'success');
      this.reload();
    } catch (err) {
      toast(err.message, 'error');
    }
  }
}
