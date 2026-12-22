// Aba "E-mails": mostra o resultado do Email-Agent, edita filtros e perfil, e pede o resumo.
// Todo texto que vem de e-mail passa por esc() ou textContent: nunca vira HTML.
import { emailApi } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { confirmDialog } from './dialogs.js';
import { esc, fmtDate } from './util.js';
import { AccountsBox, AiBox } from './email-setup.js';

const NOT_CONFIGURED = 'Escolha qual agente é o agente de e-mail.';

const CATEGORY_LABEL = {
  principal: 'Principal', promocoes: 'Promoções', social: 'Social', atualizacoes: 'Atualizações', foruns: 'Fóruns',
};

function fmtShort(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d)) return '—';
  const today = new Date();
  const sameDay = d.toDateString() === today.toDateString();
  return sameDay
    ? d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
}

function fmtTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
}

const GMAIL_PREFIX = 'https://mail.google.com/';

export class EmailPage {
  constructor(root, { agents }) {
    this.root = root;
    this.agents = agents;
    this.config = null;
    this.view = null;
    this.filters = null;
    this.conta = '';            // '' = todas
    this.showAll = false;
    this.ruleTab = 'prioridade';
    this.showBlocked = false;
    this.showRead = false;
    this.agentRunning = false;
    this.summaryAbort = null;
    this.accountsBox = new AccountsBox({ onChange: change => this.accountsChanged(change) });
    this.destroyed = false;
    this.onClick = this.onClick.bind(this);
    this.onSubmit = this.onSubmit.bind(this);
    this.onChange = this.onChange.bind(this);
    root.addEventListener('click', this.onClick);
    root.addEventListener('submit', this.onSubmit);
    root.addEventListener('change', this.onChange);
    root.innerHTML = `<div class="page"><div class="list-empty">Carregando…</div></div>`;
    this.load();
  }

  destroy() {
    this.destroyed = true;
    this.aiBox?.destroy();
    this.summaryAbort?.abort();
    this.summaryReader?.cancel().catch(() => {});
    this.root.removeEventListener('click', this.onClick);
    this.root.removeEventListener('submit', this.onSubmit);
    this.root.removeEventListener('change', this.onChange);
  }

  // ── Data ──────────────────────────────────────────────────────────────────
  async load() {
    try {
      this.config = await emailApi.config();
      if (!this.config.agent_id) {
        this.renderSetup();
        return;
      }
      try {
        await Promise.all([this.loadView(), this.loadFilters(), this.loadProfile()]);
      } catch (err) {
        if (err.message === NOT_CONFIGURED) { this.view = null; this.renderSetup(); return; }  // agent was deleted
        throw err;
      }
      this.syncRunning();
      this.aiBox?.destroy();
      this.aiBox = new AiBox({ onReady: () => this.reloadList() });
      this.render();
    } catch (err) {
      if (this.destroyed) return;
      this.root.innerHTML = `<div class="page"><div class="empty-state">
        <div class="empty-icon">${icon('alert', 36)}</div><h2>Não foi possível carregar</h2>
        <p>${esc(err.message)}</p></div></div>`;
    }
  }

  async loadView() { this.view = await emailApi.view(this.conta); }
  async loadFilters() { this.filters = await emailApi.filters(); }
  async loadProfile() { this.profile = (await emailApi.profile()).texto; }

  async reloadList() {
    try {
      await this.loadView();
      if (!this.destroyed) this.render();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  emailAgent() {
    return this.agents().find(a => a.id === this.config?.agent_id);
  }

  syncRunning() {
    this.agentRunning = this.emailAgent()?.status === 'running';
  }

  /** Called by app.js on every live update. */
  onAgents() {
    if (this.destroyed || !this.config) return;
    if (!this.view) {
      // live updates arrive every 2 s: only redraw the picker when the agent list changed
      if (this.root.querySelector('#em-setup') && this.agents().length !== this.setupCount) this.renderSetup();
      return;
    }
    const was = this.agentRunning;
    this.syncRunning();
    if (was && !this.agentRunning) {
      toast('Leitura de e-mails concluída', 'success');
      this.reloadList();
    } else if (was !== this.agentRunning) {
      this.render();
    }
  }

  // ── Rendering ─────────────────────────────────────────────────────────────
  renderSetup() {
    this.setupCount = this.agents().length;
    const options = this.agents()
      .map(a => `<option value="${esc(a.id)}">${esc(a.name)} — ${esc(a.folder)}</option>`).join('');
    this.root.innerHTML = `<div class="page">
      <div class="page-head"><div><h1>E-mails</h1><p class="muted">Primeiro passo</p></div></div>
      <form class="panel em-setup" id="em-setup">
        <div class="panel-head"><h2>${icon('mail', 15)} Qual agente é o agente de e-mail?</h2></div>
        <div class="em-setup-body">
          ${options
            ? `<select class="input" name="agent">${options}</select>
               <button class="btn btn-primary" type="submit">Usar este agente</button>`
            : `<p class="muted">Cadastre o Email-Agent em "Agentes" primeiro (pasta do agente, script email_agent.py).</p>`}
        </div>
      </form></div>`;
  }

  render() {
    if (this.destroyed || !this.view) return;
    const typed = this.root.querySelector('#em-profile-form textarea');
    if (typed) this.profile = typed.value;  // keep unsaved profile edits across re-renders
    const v = this.view;
    const accounts = v.contas_cadastradas || [];
    const running = this.agentRunning;
    const errors = (v.contas || []).filter(c => c.status === 'erro');
    const summary = this.summaryState();
    const manage = this.config.accounts_ui;
    const typing = this.accountsBox.el.contains(document.activeElement) ? document.activeElement : null;

    this.root.innerHTML = `<div class="page em-page">
      <div class="page-head">
        <div>
          <h1>E-mails</h1>
          <p class="muted">${v.vazio ? 'Nenhuma leitura ainda' : `Última leitura: ${esc(fmtDate(v.fim || v.inicio))}`}
            ${running ? ' · <span class="t-warn">lendo agora…</span>' : ''}</p>
        </div>
        <div class="em-actions">
          ${v.sem_nota > 0 ? `<button class="btn btn-ghost" data-act="score-missing" ${running ? 'disabled' : ''}>
            ${icon('sparkles', 15)} Dar nota agora (${v.sem_nota})</button>` : ''}
          <button class="btn btn-ghost" data-act="refresh" ${running ? 'disabled' : ''}>${icon('restart', 15)} Atualizar</button>
          <button class="btn btn-primary" data-act="summary" ${v.vazio || this.summary?.running ? 'disabled' : ''}>${icon('sparkles', 15)}
            Resumo ${this.conta ? `de ${esc(this.conta)}` : 'de todas'}</button>
        </div>
      </div>

      ${!v.vazio && v.ia === false ? `<div class="em-alert t-warn">${icon('alert', 15)}
        <span>A leitura foi feita sem a IA local (Ollama não respondeu). As notas faltam.</span></div>` : ''}
      <div data-ai-slot></div>
      ${errors.map(c => `<div class="em-alert t-err">${icon('alert', 15)}
        <span><b>${esc(c.apelido)}</b>: ${esc(c.erro)}</span></div>`).join('')}

      <div class="em-bar">
        <div class="segmented" role="tablist">
          <button data-conta="" class="${this.conta ? '' : 'active'}">Todas</button>
          ${accounts.map(a => `<button data-conta="${esc(a.apelido)}" class="${this.conta === a.apelido ? 'active' : ''}">
            <i class="em-dot" style="background:${esc(a.cor)}"></i>${esc(a.apelido)}</button>`).join('')}
        </div>
        <label class="em-check"><input type="checkbox" id="em-show-all" ${this.showAll ? 'checked' : ''}/> Mostrar todos</label>
      </div>

      <section class="panel em-summary" id="em-summary" ${summary ? '' : 'hidden'}>
        <div class="panel-head"><h2>${icon('sparkles', 15)} Resumo ${this.conta ? `de ${esc(this.conta)}` : 'de todas'}</h2>
          <span class="muted em-summary-when" id="em-summary-when"></span></div>
        <div class="em-sum-list" id="em-summary-text" aria-live="polite"></div>
      </section>

      ${manage && !accounts.length ? '<div data-accounts></div>' : v.vazio ? `<div class="empty-state"><div class="empty-icon">${icon('mail', 36)}</div>
        <h2>Nenhuma leitura ainda</h2><p>Clique em Atualizar para ler as contas agora.</p></div>` : this.listHTML(v)}

      <div class="em-grid">
        ${this.filtersHTML(accounts)}
        ${this.profileHTML()}
        ${manage && accounts.length ? '<div data-accounts></div>' : ''}
      </div>
    </div>`;
    this.root.querySelector('[data-ai-slot]').replaceWith(this.aiBox.el);
    if (manage) {
      this.accountsBox.update(accounts);
      this.root.querySelector('[data-accounts]').replaceWith(this.accountsBox.el);
      typing?.focus();
    }

    this.paintSummary();
    const ta = this.root.querySelector('#em-profile-form textarea');
    if (ta) ta.value = this.profile || '';
  }

  listHTML(v) {
    const section = (title, iconName, items, cls = '') => `
      <section class="panel em-section ${cls}">
        <div class="panel-head"><h2>${icon(iconName, 15)} ${title} <span class="badge badge-muted">${items.length}</span></h2></div>
        ${items.length ? `<ul class="em-list">${items.map(m => this.rowHTML(m)).join('')}</ul>`
          : '<div class="list-empty">Nada aqui.</div>'}
      </section>`;
    const blocked = v.bloqueados || [];
    const read = v.lidos || [];
    const collapsible = (act, open, iconName, title, items, empty, isBlocked = false) => `
      <section class="panel em-section em-blocked">
        <button class="panel-head em-toggle" data-act="${act}" aria-expanded="${open}">
          <h2>${icon(open ? 'up' : iconName, 15)} ${title} <span class="badge badge-muted">${items.length}</span></h2>
        </button>
        ${open ? (items.length ? `<ul class="em-list">${items.map(m => this.rowHTML(m, isBlocked)).join('')}</ul>`
          : `<div class="list-empty">${empty}</div>`) : ''}
      </section>`;
    return `
      ${v.prioridade.length ? section('Prioridade', 'star', v.prioridade, 'em-prio') : ''}
      ${section(`Mais relevantes <span class="muted">(nota ≥ ${esc(v.limite)})</span>`, 'mail', v.relevantes)}
      ${this.showAll ? section('Outros', 'layers', v.outros) : ''}
      ${collapsible('toggle-read', this.showRead, 'check',
        'Já lidos <span class="muted">(fora das notas e do resumo)</span>', read, 'Nenhum e-mail já lido.')}
      ${collapsible('toggle-blocked', this.showBlocked, 'ban', 'Bloqueados', blocked, 'Nada bloqueado.', true)}`;
  }

  rowHTML(m, blocked = false) {
    const score = m.nota == null ? '<span class="em-score muted" title="Sem nota">—</span>'
      : `<span class="em-score ${m.nota >= 80 ? 't-ok' : m.nota >= 60 ? '' : 'muted'}" title="Nota da IA">${esc(m.nota)}</span>`;
    const sender = m.de_nome || m.de_email || '(sem remetente)';
    const tags = [m.etiqueta, CATEGORY_LABEL[m.categoria]].filter(Boolean)
      .map(t => `<span class="badge badge-muted">${esc(t)}</span>`).join('');
    return `<li class="em-row" ${m.link ? `data-link="${esc(m.link)}"` : ''} title="${esc(m.de_email)}">
      <span class="em-acc"><i class="em-dot" style="background:${esc(m.cor || '#888')}"></i>${esc(m.conta)}</span>
      <span class="em-from">${esc(sender)}</span>
      <span class="em-subject">${esc(m.assunto || '(sem assunto)')}</span>
      <span class="em-tags">${tags}</span>
      <span class="em-date muted">${esc(fmtShort(m.data))}</span>
      ${score}
      <span class="em-row-actions">
        ${blocked ? '' : `<button class="btn btn-icon btn-ghost btn-xs" data-act="prio-sender" data-email="${esc(m.de_email)}" title="Priorizar este remetente">${icon('star', 13)}</button>
        <button class="btn btn-icon btn-ghost btn-xs" data-act="block-sender" data-email="${esc(m.de_email)}" title="Bloquear este remetente">${icon('ban', 13)}</button>`}
        ${m.link ? `<button class="btn btn-icon btn-ghost btn-xs" data-act="open" data-link="${esc(m.link)}" title="Abrir no Gmail">${icon('external', 13)}</button>` : ''}
      </span>
    </li>`;
  }

  filtersHTML(accounts) {
    const rules = (this.filters?.regras || []).filter(r => r.tipo === this.ruleTab);
    const contaOpts = accounts.map(a => `<option value="${esc(a.apelido)}">${esc(a.apelido)}</option>`).join('');
    return `<section class="panel em-filters">
      <div class="panel-head"><h2>${icon('ban', 15)} Filtros</h2>
        <div class="segmented">
          <button data-rule-tab="prioridade" class="${this.ruleTab === 'prioridade' ? 'active' : ''}">Prioridade</button>
          <button data-rule-tab="bloqueio" class="${this.ruleTab === 'bloqueio' ? 'active' : ''}">Bloqueio</button>
        </div>
      </div>
      <div class="em-panel-body">
        ${rules.length ? `<ul class="em-rules">${rules.map(r => `<li>
            <span class="badge badge-muted">${r.alvo === 'remetente' ? 'remetente' : 'palavra'}</span>
            <span class="mono">${esc(r.valor)}</span>
            <span class="muted">${r.conta ? esc(r.conta) : 'todas as contas'}</span>
            <button class="btn btn-icon btn-ghost btn-xs" data-act="del-rule" data-id="${esc(r.id)}" title="Remover">${icon('x', 13)}</button>
          </li>`).join('')}</ul>`
          : `<div class="list-empty">Nenhuma regra de ${this.ruleTab === 'prioridade' ? 'prioridade' : 'bloqueio'}.</div>`}
        <form class="em-rule-form" id="em-rule-form">
          <select class="input" name="alvo" aria-label="Tipo de regra"><option value="remetente">Remetente</option><option value="palavra">Palavra</option></select>
          <input class="input" name="valor" aria-label="Remetente ou palavra" placeholder="ana@x.com, @empresa.com ou uma palavra" autocomplete="off" maxlength="200"/>
          <select class="input" name="conta" aria-label="Conta"><option value="">Todas as contas</option>${contaOpts}</select>
          <button class="btn btn-primary" type="submit">${icon('plus', 14)} Adicionar</button>
        </form>
        <form class="em-limit-form" id="em-limit-form">
          <label for="em-limit">Nota mínima para "mais relevantes"</label>
          <input class="input" id="em-limit" type="number" name="limite" min="0" max="100" value="${esc(this.view?.limite ?? 60)}"/>
          <button class="btn btn-ghost" type="submit">Salvar</button>
        </form>
      </div>
    </section>`;
  }

  profileHTML() {
    return `<section class="panel em-profile">
      <div class="panel-head"><h2>${icon('info', 15)} Perfil (o que importa para você)</h2></div>
      <form class="em-panel-body" id="em-profile-form">
        <textarea class="input" name="texto" rows="6" maxlength="4000" aria-label="Perfil"
          placeholder="Ex.: Me importam cobranças, prazos, faculdade e mensagens de pessoas. Newsletters e promoções não."></textarea>
        <div class="em-profile-actions">
          <button class="btn btn-primary" type="submit">Salvar perfil</button>
          <button class="btn btn-ghost" type="button" data-act="rescore-all" ${this.agentRunning ? 'disabled' : ''}>
            ${icon('restart', 14)} Reavaliar notas</button>
        </div>
      </form>
    </section>`;
  }

  // ── Events ────────────────────────────────────────────────────────────────
  async onClick(e) {
    const contaBtn = e.target.closest('[data-conta]');
    if (contaBtn) {
      this.conta = contaBtn.dataset.conta;
      await this.reloadList();
      return;
    }
    const tab = e.target.closest('[data-rule-tab]');
    if (tab) {
      this.ruleTab = tab.dataset.ruleTab;
      this.render();
      return;
    }
    const btn = e.target.closest('[data-act]');
    if (!btn) {
      const row = e.target.closest('.em-row[data-link]');
      if (row) window.open(row.dataset.link, '_blank', 'noopener,noreferrer');
      return;
    }
    e.stopPropagation();
    const act = btn.dataset.act;
    try {
      if (act === 'open') window.open(btn.dataset.link, '_blank', 'noopener,noreferrer');
      else if (act === 'refresh') await this.runAgent(() => emailApi.refresh(), 'Lendo as contas…');
      else if (act === 'score-missing') await this.runAgent(() => emailApi.rescore('sem-nota'), 'Dando nota aos e-mails…');
      else if (act === 'rescore-all') {
        if (await confirmDialog({ title: 'Reavaliar todas as notas?', text: 'A IA vai dar nota de novo a todos os e-mails do dia com o perfil atual. O Gmail não é lido de novo.', ok: 'Reavaliar' })) {
          await this.runAgent(() => emailApi.rescore('todas'), 'Reavaliando notas…');
        }
      }
      else if (act === 'summary') await this.summarize();
      else if (act === 'toggle-blocked') { this.showBlocked = !this.showBlocked; this.render(); }
      else if (act === 'toggle-read') { this.showRead = !this.showRead; this.render(); }
      else if (act === 'prio-sender' || act === 'block-sender') {
        const email = btn.dataset.email;
        if (!email) return toast('Este e-mail não tem remetente', 'error');
        await emailApi.addRule({ tipo: act === 'prio-sender' ? 'prioridade' : 'bloqueio', alvo: 'remetente', valor: email, conta: null });
        toast(`${act === 'prio-sender' ? 'Priorizado' : 'Bloqueado'}: ${email}`, 'success');
        await this.afterFilterChange();
      }
      else if (act === 'del-rule') {
        await emailApi.deleteRule(btn.dataset.id);
        await this.afterFilterChange();
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  onChange(e) {
    if (e.target.id === 'em-show-all') {
      this.showAll = e.target.checked;
      this.render();
    }
  }

  async onSubmit(e) {
    e.preventDefault();
    const f = e.target;
    try {
      if (f.id === 'em-setup') {
        await emailApi.setAgent(f.agent.value);
        toast('Agente de e-mail definido', 'success');
        await this.load();
      } else if (f.id === 'em-rule-form') {
        await emailApi.addRule({ tipo: this.ruleTab, alvo: f.alvo.value, valor: f.valor.value, conta: f.conta.value || null });
        await this.afterFilterChange();
      } else if (f.id === 'em-limit-form') {
        await emailApi.setLimit(Number(f.limite.value));
        toast('Nota mínima salva', 'success');
        await this.afterFilterChange();
      } else if (f.id === 'em-profile-form') {
        await emailApi.saveProfile(f.texto.value);
        this.profile = f.texto.value;
        toast('Perfil salvo. Use "Reavaliar notas" para aplicar aos e-mails de hoje.', 'success');
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async accountsChanged({ added }) {
    if (this.destroyed) return;
    if (!added) this.conta = '';  // the one selected may be gone
    await this.reloadList();
    if (added && !this.agentRunning) await this.runAgent(() => emailApi.refresh(), 'Lendo a conta nova…');
  }

  async afterFilterChange() {
    await Promise.all([this.loadFilters(), this.loadView()]);
    this.render();
  }

  async runAgent(call, message) {
    await call();
    this.agentRunning = true;
    toast(message, 'info');
    this.render();
  }

  /** Text and label of the summary panel for the account chip now selected. */
  summaryState() {
    const key = this.conta || 'todas';
    const s = this.summary;
    if (s && s.key === key) {
      return { text: s.text, itens: [], when: s.running ? 'gerando…' : s.failed ? 'falhou' : s.at ? `gerado às ${fmtTime(s.at)}` : '' };
    }
    const saved = this.view?.resumos?.[key];
    return saved ? { text: saved.texto, itens: saved.itens || [], when: `gerado às ${fmtTime(saved.gerado_em)}` } : null;
  }

  /**
   * Summary as cards: every line becomes its own box. A numbered e-mail line and the AI
   * sentence under it (the indented next line) share one card, with an "abrir" link when
   * the saved summary has its Gmail link. Built with textContent only: never HTML.
   */
  paintSummaryText(el, text, itens) {
    const links = new Map(itens
      .filter(i => Number.isInteger(i?.n) && typeof i.link === 'string' && i.link.startsWith(GMAIL_PREFIX))
      .map(i => [i.n, i.link]));
    const colors = new Map((this.view?.contas_cadastradas || []).map(a => [a.apelido, a.cor]));
    const node = (tag, cls, txt) => {
      const n = document.createElement(tag);
      if (cls) n.className = cls;
      if (txt != null) n.textContent = txt;
      return n;
    };
    el.replaceChildren();
    let card = null;  // last e-mail card: an indented line is its description
    for (const raw of (text || '').split('\n')) {
      const line = raw.trim();
      if (!line) continue;
      if (/^\s/.test(raw) && card) {
        const desc = card.querySelector('.em-sum-desc') || card.appendChild(node('p', 'em-sum-desc'));
        desc.textContent = desc.textContent ? `${desc.textContent} ${line}` : line;
        continue;
      }
      card = null;
      const item = /^(\d+)\.\s+(?:\[([^\]]*)\]\s+)?(.*)$/.exec(line);
      if (item) {
        const n = Number(item[1]);
        let rest = item[3];
        let nota = null, tag = null;
        const meta = /\s*\((nota \d+|sem nota)(?: · ([^)]*))?\)$/.exec(rest);
        if (meta) { rest = rest.slice(0, meta.index); nota = meta[1]; tag = meta[2] || null; }
        const [sender, ...subj] = rest.split(' — ');
        card = node('article', 'em-sum-card');
        const head = card.appendChild(node('div', 'em-sum-head'));
        head.append(node('span', 'em-sum-num', String(n).padStart(2, '0')));
        const who = head.appendChild(node('div', 'em-sum-who'));
        const top = who.appendChild(node('div', 'em-sum-top'));
        if (item[2]) {
          const acc = top.appendChild(node('span', 'em-sum-acc'));
          const dot = acc.appendChild(node('i', 'em-dot'));
          dot.style.background = colors.get(item[2]) || '#888';
          acc.append(item[2]);
        }
        top.append(node('span', 'em-sum-from', sender));
        if (subj.length) who.append(node('div', 'em-sum-subject', subj.join(' — ')));
        const side = head.appendChild(node('div', 'em-sum-side'));
        if (tag) side.append(node('span', 'badge badge-muted', tag));
        if (nota) {
          const v = Number(nota.replace(/\D/g, '')) || 0;
          const cls = nota === 'sem nota' ? 'muted' : v >= 80 ? 'is-high' : v >= 60 ? 'is-mid' : 'muted';
          side.append(node('span', `em-sum-score ${cls}`, nota === 'sem nota' ? '—' : String(v)));
        }
        const link = links.get(n);
        if (link) {
          const a = side.appendChild(node('a', 'em-sum-link', 'abrir'));
          a.href = link;
          a.target = '_blank';
          a.rel = 'noopener noreferrer';
          a.title = 'Abrir este e-mail no Gmail';
        }
        el.append(card);
      } else if (/:$/.test(line) && !line.includes('[erro]')) {
        el.append(node('div', 'em-sum-title', line.replace(/:$/, '')));
      } else if (line.startsWith('Demais e-mails')) {
        const box = node('div', 'em-sum-box em-sum-rest');
        const m = /^(.*?:\s*\d+)\s*\((.*)\)\.?$/.exec(line);
        box.append(node('span', 'em-sum-rest-label', m ? m[1] : line));
        if (m) {
          const chips = box.appendChild(node('span', 'em-sum-chips'));
          m[2].split(',').map(s => s.trim()).filter(Boolean)
            .forEach(c => chips.append(node('span', 'badge badge-muted', c)));
        }
        el.append(box);
      } else {
        el.append(node('div', `em-sum-box${line.includes('[erro]') ? ' is-err' : ''}`, line));
      }
    }
    if (!el.childElementCount) el.append(node('div', 'em-sum-box muted', 'Gerando…'));
  }

  /** Paint the summary panel from state; safe to call after any render(). */
  paintSummary() {
    const panel = this.root.querySelector('#em-summary');
    if (!panel) return;
    const st = this.summaryState();
    panel.hidden = !st;
    this.paintSummaryText(this.root.querySelector('#em-summary-text'), st?.text || '', st?.itens || []);
    this.root.querySelector('#em-summary-when').textContent = st?.when || '';
    const btn = this.root.querySelector('[data-act="summary"]');
    if (btn && this.summary?.running) btn.disabled = true;
  }

  async summarize() {
    if (this.summary?.running) return;
    // The stream outlives re-renders (chip clicks, filters, live updates): keep it on `this`.
    const s = { key: this.conta || 'todas', text: '', running: true, failed: false, at: null };
    this.summary = s;
    const abort = new AbortController();
    this.summaryAbort = abort;
    this.render();
    try {
      const resp = await emailApi.summary(s.key, abort.signal);
      const reader = resp.body.getReader();
      this.summaryReader = reader;
      const decoder = new TextDecoder();
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        s.text += decoder.decode(value, { stream: true });
        if (!this.destroyed) this.paintSummary();
      }
      s.text += decoder.decode();
      s.failed = s.text.includes('[erro]');
      s.at = new Date().toISOString();
      if (this.view && !s.failed) {
        this.view.resumos = { ...(this.view.resumos || {}), [s.key]: { texto: s.text.trim(), gerado_em: s.at } };
        // The saved copy carries the Gmail links; use it when it is this very summary
        // (not when the run only said "nothing new" and the old summary is still saved).
        try {
          await this.loadView();
          const saved = this.view?.resumos?.[s.key];
          if (saved && saved.texto.trim() === s.text.trim()) this.summary = null;
        } catch { /* keep the streamed text */ }
      }
    } catch (err) {
      if (!abort.signal.aborted) {
        s.failed = true;
        toast(err.message, 'error');
      }
    } finally {
      s.running = false;
      this.summaryReader = null;
      if (!this.destroyed) this.render();
    }
  }
}
