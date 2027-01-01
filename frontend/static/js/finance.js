// Aba "Finanças": mostra o que o Finance-Agent guardou e edita a lista de ativos.
import { api, financeApi } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { esc } from './util.js';
import { parseQuantity, statsHTML, subtitle, tableHTML, totalsHTML } from './finance-view.js';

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
    this.onChange = this.onChange.bind(this);
    this.onKey = this.onKey.bind(this);
    this.saving = Promise.resolve(); // uma quantidade por vez, na ordem em que foram digitadas
    this.waiting = 0;
    root.addEventListener('click', this.onClick);
    root.addEventListener('submit', this.onSubmit);
    root.addEventListener('change', this.onChange);
    root.addEventListener('keydown', this.onKey);
    root.innerHTML = '<div class="page"><div class="list-empty">Carregando…</div></div>';
    this.load();
    this.timer = setInterval(() => { if (!document.hidden && !this.busy && !this.waiting) this.load(); }, POLL_MS);
  }

  destroy() {
    this.destroyed = true;
    clearInterval(this.timer);
    this.root.removeEventListener('click', this.onClick);
    this.root.removeEventListener('submit', this.onSubmit);
    this.root.removeEventListener('change', this.onChange);
    this.root.removeEventListener('keydown', this.onKey);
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
      <div id="fin-totals"></div>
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

  /** Redesenha sem atrapalhar quem está digitando as cotas de outro ativo. */
  setTable(html) {
    const at = document.activeElement?.closest?.('[data-qty]');
    const typing = at && { code: at.dataset.qty, value: at.value, dirty: at.value !== at.defaultValue, from: at.selectionStart, to: at.selectionEnd };
    this.set('#fin-table', html);
    if (!typing || at.isConnected) return;
    const input = this.root.querySelector(`[data-qty="${typing.code}"]`);
    if (!input || input.disabled) return;
    input.focus();
    if (typing.dirty) input.value = typing.value;
    input.setSelectionRange(typing.from, typing.to);
  }

  update() {
    const v = this.view;
    if (!v?.agent_id || !this.root.querySelector('#fin-table')) return;
    this.set('#fin-sub', esc(subtitle(v)));
    this.set('#fin-stats', statsHTML(v.resumo));
    this.set('#fin-totals', totalsHTML(v));
    this.setTable(tableHTML(v, this.busy));
    this.set('#fin-foot', `<span>A variação compara com o fechamento anterior. Preços da B3, que podem ter alguns minutos de atraso;
      histórico${v.cotas ? ' e proventos' : ''} do Yahoo Finance.${v.cotas ? ` Proventos são aproximados: o que cada cota pagou × as suas cotas de hoje,
      em valor bruto. "Ex" é o dia a partir do qual quem compra não recebe; o dinheiro cai depois. As cotas ficam só neste PC.` : ''} Você também pode editar a lista em <code>${esc(v.arquivo)}</code></span>`);
    this.root.querySelectorAll('[data-refresh], #fin-form button').forEach(b => { b.disabled = this.busy; });
    this.root.querySelector('[data-refresh]').classList.toggle('is-busy', this.busy);
    this.updateAgent();
  }

  updateAgent() {
    const agent = this.agents().find(a => a.id === this.view.agent_id);
    const alerts = [];
    if (this.view.problema) alerts.push(`<div class="em-alert t-err">${icon('alert', 15)}<span>${esc(this.view.problema)}</span></div>`);
    if (this.view.cotas === false) {
      alerts.push(`<div class="em-alert t-warn">${icon('info', 15)}<span>Atualize o módulo Finanças para informar suas cotas e ver quanto você tem.</span>
        <a class="btn btn-sm" href="#/modulos">Ver módulos</a></div>`);
    }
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

  onKey(e) {
    const input = e.target.closest?.('[data-qty]');
    if (!input) return;
    if (e.key === 'Enter') input.blur(); // o "change" salva
    if (e.key === 'Escape') { input.value = input.defaultValue; input.blur(); }
  }

  onChange(e) {
    const input = e.target.closest('[data-qty]');
    if (!input) return;
    const code = input.dataset.qty, amount = parseQuantity(input.value);
    if (amount === null) {
      input.value = input.defaultValue;
      toast('A quantidade precisa ser um número inteiro, como 100.', 'error');
      return;
    }
    input.defaultValue = input.value;
    this.waiting += 1;
    this.asked += 1;
    this.saving = this.saving.then(async () => {
      let view = null;
      try { view = await financeApi.setQuantity(code, amount); } catch (err) { if (!this.destroyed) toast(err.message, 'error'); }
      this.waiting -= 1;
      this.asked += 1;
      if (this.waiting) return; // a resposta da última já traz todas
      if (view) this.show(view); else this.load();
    });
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
