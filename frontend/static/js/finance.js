// Aba "Finanças": mostra o que o Finance-Agent guardou e edita a lista de ativos.
import { api, financeApi } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { esc } from './util.js';
import { statsHTML, subtitle, tableHTML } from './finance-view.js';

const POLL_MS = 10000;

export class FinancePage {
  constructor(root, { agents }) {
    this.root = root;
    this.agents = agents;
    this.view = null;
    this.busy = false;
    this.asked = 0;       // uma resposta antiga não desfaz uma mudança nova
    this.destroyed = false;
    this.onClick = this.onClick.bind(this);
    this.onSubmit = this.onSubmit.bind(this);
    root.addEventListener('click', this.onClick);
    root.addEventListener('submit', this.onSubmit);
    root.innerHTML = '<div class="page"><div class="list-empty">Carregando…</div></div>';
    this.load();
    this.timer = setInterval(() => { if (!document.hidden && !this.busy) this.load(); }, POLL_MS);
  }

  destroy() {
    this.destroyed = true;
    clearInterval(this.timer);
    this.root.removeEventListener('click', this.onClick);
    this.root.removeEventListener('submit', this.onSubmit);
  }

  async load() {
    const mine = ++this.asked;
    try {
      const view = await financeApi.view();
      if (mine === this.asked) this.show(view);
    } catch (err) {
      if (this.destroyed || this.view || mine !== this.asked) return; // já há algo na tela: o topo mostra "Reconectando"
      this.root.innerHTML = `<div class="page"><div class="empty-state"><div class="empty-icon">${icon('alert', 36)}</div>
        <h2>Não foi possível carregar</h2><p>${esc(err.message)}</p></div></div>`;
    }
  }

  show(view) {
    if (this.destroyed) return;
    this.view = view;
    if (!view.agent_id) { this.renderMissing(); return; }
    if (!this.root.querySelector('#fin-table')) this.renderPage();
    this.update();
  }

  /** Chamado pelo app.js a cada atualização ao vivo. */
  onAgents() {
    if (!this.view) return;
    if (!this.view.agent_id) {
      if (this.agents().length !== this.missingWith) this.load();
      return;
    }
    this.updateAgent();
  }

  renderMissing() {
    this.missingWith = this.agents().length;
    if (this.root.querySelector('#fin-missing')) return;
    this.root.innerHTML = `<div class="page"><div class="empty-state" id="fin-missing">
      <div class="empty-icon">${icon('chart', 36)}</div><h2>Finanças é um módulo</h2>
      <p>Instale o módulo Finanças para acompanhar aqui o preço dos ativos que você escolher.</p>
      <a class="btn btn-primary" href="#/modulos">Ver módulos</a></div></div>`;
  }

  renderPage() {
    this.root.innerHTML = `<div class="page page-finance">
      <div class="page-head"><div><h1>Finanças</h1><p id="fin-sub"></p></div>
        <button class="btn" data-refresh>${icon('restart', 15)} Atualizar</button></div>
      <div id="fin-alerts"></div>
      <div class="stat-row fin-stats" id="fin-stats"></div>
      <section class="panel">
        <header class="panel-head"><h2>${icon('chart', 15)} Meus ativos</h2>
          <form class="fin-form" id="fin-form"><input class="input mono" id="fin-code" maxlength="10" autocomplete="off" spellcheck="false"
            placeholder="Ex.: MXRF11" aria-label="Código do ativo" />
            <button class="btn btn-primary" type="submit">${icon('plus', 15)} Adicionar ativo</button></form></header>
        <div class="fin-scroll" id="fin-table"></div>
      </section>
      <p class="hint fin-foot" id="fin-foot"></p></div>`;
  }

  set(id, html) {
    const el = this.root.querySelector(id);
    if (el && el._html !== html) { el._html = html; el.innerHTML = html; }  // só troca o que mudou: não pisca nem perde o foco
  }

  update() {
    const v = this.view;
    if (!v?.agent_id || !this.root.querySelector('#fin-table')) return;
    this.set('#fin-sub', esc(subtitle(v)));
    this.set('#fin-stats', statsHTML(v.resumo));
    this.set('#fin-table', tableHTML(v, this.busy));
    this.set('#fin-foot', `<span>A variação compara com o fechamento anterior. Preços da B3, que podem ter alguns minutos de atraso;
      histórico do Yahoo Finance. Você também pode editar a lista em <code>${esc(v.arquivo)}</code></span>`);
    this.root.querySelectorAll('[data-refresh], #fin-form button').forEach(b => { b.disabled = this.busy; });
    this.root.querySelector('[data-refresh]').classList.toggle('is-busy', this.busy);
    this.updateAgent();
  }

  updateAgent() {
    const agent = this.agents().find(a => a.id === this.view.agent_id);
    const alerts = [];
    if (this.view.problema) alerts.push(`<div class="em-alert t-err">${icon('alert', 15)}<span>${esc(this.view.problema)}</span></div>`);
    if (agent && agent.status !== 'running') {
      alerts.push(`<div class="em-alert t-warn">${icon('info', 15)}<span>O agente está parado. Os preços só mudam quando você clica em Atualizar.</span>
        <button class="btn btn-sm btn-go" data-start>${icon('play', 13)} Iniciar agente</button></div>`);
    }
    this.set('#fin-alerts', alerts.join(''));
  }

  /** Uma ação por vez; a resposta já traz a tela nova. */
  async run(action, done) {
    if (this.busy) return false;
    this.busy = true;
    this.asked += 1;
    this.update();
    try {
      const view = await action();
      this.asked += 1;
      this.busy = false;
      this.show(view);
      if (done && !this.destroyed) toast(done, 'success');
      return true;
    } catch (err) {
      this.busy = false;
      this.update();
      if (!this.destroyed) toast(err.message, 'error');
      return false;
    }
  }

  async onSubmit(e) {
    if (e.target.id !== 'fin-form') return;
    e.preventDefault();
    const input = this.root.querySelector('#fin-code');
    const code = input.value.trim().toUpperCase();
    if (!code) { input.focus(); return; }
    if (await this.run(() => financeApi.add(code), `${code} adicionado`)) input.value = '';
    input.focus();
  }

  async onClick(e) {
    const remove = e.target.closest('[data-remove]');
    if (remove) {
      const code = remove.dataset.remove;
      this.run(() => financeApi.remove(code), `${code} removido`);
    } else if (e.target.closest('[data-refresh]')) {
      this.run(() => financeApi.refresh());
    } else if (e.target.closest('[data-start]')) {
      try { await api.action(this.view.agent_id, 'start'); } catch (err) { toast(err.message, 'error'); }
    }
  }
}
