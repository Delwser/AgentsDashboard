/** The Módulos page, and the tabs that only exist while their module is installed. */
import { modulesApi } from './api.js';
import { confirmDialog } from './dialogs.js';
import { FilePicker } from './filepicker.js';
import { icon } from './icons.js';
import { installs } from './install-popup.js';
import { toast } from './toast.js';
import { esc } from './util.js';

const ICONS = { financas: 'chart', conversa: 'chat' };
const popupId = id => `module:${id}`;

export const sizeText = bytes => (bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3))} KB` : `${Math.round(bytes / 1e6)} MB`);

export const removeText = m => (!m.agent_id ? `A aba ${m.name} some. As pastas que você escolheu ficam guardadas.` : m.own
  ? `O agente ${m.name} sai da lista, e a aba some. O que você cadastrou nele fica guardado, para o caso de instalar de novo.`
  : `O agente ${m.name} sai da lista, e a aba some. A pasta do agente não é apagada.`);

export function cardHTML(m) {
  const { installed } = m;
  const busy = m.state === 'downloading';
  const button = (action, cls, ic, text) => `<button type="button" class="btn ${cls}" data-${action}="${esc(m.id)}">${icon(ic, 14)} ${text}</button>`;
  const actions = [];
  if (!busy) {
    if (installed) actions.push(`<a class="btn ${m.update ? '' : 'btn-primary'}" data-open href="${esc(m.route)}">Abrir</a>`);
    if (m.state === 'error') actions.push(button('install', 'btn-primary', 'repeat', 'Tentar de novo'));
    else if (!installed) actions.push(button('install', 'btn-primary', 'download', 'Instalar'));
    else if (m.update) actions.push(button('install', 'btn-primary', 'download', `Atualizar para a ${esc(m.version)}`));
    if (installed) actions.push(button('remove', 'btn-ghost btn-danger', 'trash', 'Remover'));
  }
  const status = busy ? `${m.step}${m.percent == null ? '…' : `: ${m.percent}%`}` : installed ? 'Instalado' : `versão ${m.version} · ${sizeText(m.size)}`;
  return `<span class="mod-icon">${icon(ICONS[m.id] ?? 'layers', 22)}</span>
    <div class="mod-body"><h2>${esc(m.name)} <span class="${installed && !busy ? 't-ok' : 'muted'}">${esc(status)}</span></h2>
      <p>${esc(m.about)}</p>${m.error ? `<p class="t-err" role="alert">${esc(m.error)}</p>` : ''}</div>
    <div class="mod-actions">${actions.join('')}</div>`;
}

export function externoCardHTML(m) {
  const versao = m.versao ? ` · versão ${esc(m.versao)}` : '';
  return `<span class="mod-icon">${icon('layers', 22)}</span>
    <div class="mod-body"><h2>${esc(m.nome)} <span class="badge badge-muted">externo</span></h2>
      <p class="muted">Módulo carregado de um .zip${versao}.</p></div>
    <div class="mod-actions">
      <button type="button" class="btn btn-ghost btn-danger" data-remove-externo="${esc(m.id)}">${icon('trash', 14)} Remover</button>
    </div>`;
}

/** What the server says about the modules, for the page, the tabs and the corner window. */
class Modules {
  constructor() { this.list = null; this.externos = null; this.page = null; this.agents = null; }

  async refresh() {
    let list;
    try { list = await modulesApi.list(); } catch { this.page?.failed(); return; }
    this.list = list;
    try { this.externos = await modulesApi.externos(); } catch { this.externos = this.externos || []; }
    for (const m of list) {
      installs.add({ id: popupId(m.id), name: `Módulo ${m.name}`, read: () => this.read(m.id), retry: () => modulesApi.install(m.id) });
      if (m.state === 'downloading' || installs.followed.has(popupId(m.id))) installs.check(popupId(m.id));
    }
    this.show();
  }

  /** One state for the popup; asked every second while it installs, so the page and the tabs follow along. */
  async read(id) {
    this.list = await modulesApi.list();
    this.show();
    return this.list.find(m => m.id === id);
  }

  show() {
    for (const m of this.list) {
      const tab = document.querySelector(`.nav-link[href="${m.route}"]`);
      if (tab) tab.hidden = !m.installed;
    }
    this.page?.draw(this.list, this.externos || []);
  }

  /** Agents changed: one that belongs to a module may have come or gone. */
  onAgents(agents) {
    const now = agents.map(a => a.id).sort().join();
    if (now === this.agents) return;
    this.agents = now;
    this.refresh();
  }
}

export const modules = new Modules();

export class ModulesPage {
  constructor(root) {
    this.root = root;
    root.innerHTML = `<div class="page page-modules">
      <div class="page-head"><div><h1>Módulos</h1><p>Funções à parte. Instale só o que for usar: cada uma ganha a própria aba.</p></div>
        <button type="button" class="btn" data-carregar>${icon('download', 14)} Carregar módulo externo (.zip)</button></div>
      <div class="mod-list"><div class="list-empty">Carregando…</div></div>
      <div class="mod-externos"></div></div>`;
    this.box = root.querySelector('.mod-list');
    this.externosBox = root.querySelector('.mod-externos');
    this.box.onclick = e => this.click(e);
    this.externosBox.onclick = e => this.clickExterno(e);
    root.querySelector('[data-carregar]').onclick = () => this.carregar();
    modules.page = this;
    if (modules.list) this.draw(modules.list, modules.externos || []);
    modules.refresh();
  }

  destroy() { modules.page = null; }

  failed() {
    if (!modules.list) this.box.innerHTML = '<div class="list-empty">Não foi possível carregar os módulos.</div>';
  }

  draw(list, externos = []) {
    if (!this.cards) { this.box.innerHTML = ''; this.cards = new Map(); }
    for (const m of list) {
      let el = this.cards.get(m.id);
      if (!el) {
        el = document.createElement('section');
        el.className = 'panel mod-card';
        this.box.append(el);
        this.cards.set(m.id, el);
      }
      const html = cardHTML(m);
      if (el._html !== html) { el._html = html; el.innerHTML = html; }
    }
    this.drawExternos(externos);
  }

  drawExternos(externos) {
    const html = externos.map(m => `<section class="panel mod-card">${externoCardHTML(m)}</section>`).join('');
    if (this.externosBox._html !== html) { this.externosBox._html = html; this.externosBox.innerHTML = html; }
  }

  carregar() {
    const dlg = document.createElement('dialog');
    dlg.className = 'dialog picker-dialog';
    dlg.innerHTML = `<h2>Carregar módulo externo (.zip)</h2>
      <p class="muted">Escolha o .zip do módulo. Ele é instalado só neste PC, fora do catálogo.</p>
      <div data-picker></div>
      <div class="dialog-actions"><button type="button" class="btn" data-cancel>Cancelar</button></div>`;
    document.body.append(dlg);
    const fechar = () => { dlg.close(); dlg.remove(); };
    dlg.querySelector('[data-cancel]').onclick = fechar;
    new FilePicker(dlg.querySelector('[data-picker]'), {
      accept: e => e.name.toLowerCase().endsWith('.zip'),
      kind: 'file', toggleLabel: 'só .zip', emptyFiles: 'Nenhum arquivo .zip nesta pasta',
      onSelect: async (folder, file, path) => {
        fechar();
        try {
          const m = await modulesApi.carregar(path);
          await modules.refresh();
          toast(`Módulo ${m.nome} carregado`, 'success');
        } catch (err) {
          toast(err.message, 'error');
        }
      },
    });
    dlg.showModal();
  }

  async clickExterno(e) {
    const b = e.target.closest('[data-remove-externo]');
    if (!b) return;
    const id = b.dataset.removeExterno;
    const m = (modules.externos || []).find(x => x.id === id);
    const nome = m?.nome || id;
    if (!await confirmDialog({ title: `Remover o módulo ${nome}?`,
      text: 'O agente sai da lista e a pasta do módulo é apagada deste PC.', ok: 'Remover' })) return;
    b.disabled = true;
    try {
      await modulesApi.removerExterno(id);
      await modules.refresh();
      toast(`Módulo ${nome} removido`, 'success');
    } catch (err) {
      b.disabled = false;
      toast(err.message, 'error');
    }
  }

  async click(e) {
    const b = e.target.closest('[data-install], [data-remove]');
    if (!b) return;
    const id = b.dataset.install ?? b.dataset.remove;
    const m = modules.list.find(x => x.id === id);
    if (b.dataset.remove && !await confirmDialog({ title: `Remover o módulo ${m.name}?`, text: removeText(m), ok: 'Remover' })) return;
    b.disabled = true;
    try {
      if (b.dataset.install) {
        await modulesApi.install(id);
        await installs.check(popupId(id));
      } else {
        await modulesApi.remove(id);
        await modules.refresh();
        toast(`Módulo ${m.name} removido`, 'success');
      }
    } catch (err) {
      b.disabled = false;
      toast(err.message, 'error');
    }
  }
}
