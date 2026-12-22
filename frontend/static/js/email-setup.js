/** Setup parts of the E-mails page: the Gmail accounts and the local AI that scores the messages. */
import { emailApi } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { confirmDialog } from './dialogs.js';
import { esc } from './util.js';

const COLORS = ['#7c9dff', '#3dd68c', '#f2b84b', '#ff6b6b', '#c792ea', '#5ccfe6'];
export const nextColor = count => COLORS[count % COLORS.length];

export function accountsHTML(accounts) {
  return accounts.map(a => `<li>
    <i class="em-dot" style="background:${esc(a.cor)}"></i>
    <b>${esc(a.apelido)}</b>
    <span class="muted">${esc(a.email)}</span>
    <button type="button" class="btn btn-ghost btn-sm" data-acc-remove="${esc(a.apelido)}">Remover</button>
  </li>`).join('');
}

/** Sends the account. The password leaves the field before anything else happens. */
export async function submitAccount(f, send) {
  const data = { apelido: f.apelido.value, email: f.email.value, cor: f.cor.value, senha: f.senha.value };
  f.senha.value = '';
  await send(data);
}

/**
 * Lives outside the page's redraws: `el` keeps what was typed while the list around it changes.
 */
export class AccountsBox {
  constructor({ onChange }) {
    this.onChange = onChange;
    this.accounts = null;
    this.el = document.createElement('section');
    this.el.className = 'panel em-accounts';
    this.el.innerHTML = `
      <div class="panel-head"><h2>${icon('mail', 15)} Contas do Gmail</h2></div>
      <div class="em-panel-body">
        <ul class="em-acc-list"></ul>
        <form class="em-acc-form" autocomplete="off">
          <label>Apelido<input class="input" name="apelido" maxlength="20" placeholder="Ex.: Pessoal" required /></label>
          <label>E-mail<input class="input" name="email" type="email" maxlength="200" placeholder="voce@gmail.com" required /></label>
          <label>Cor<input class="input em-acc-color" name="cor" type="color" /></label>
          <label>Senha de app<input class="input" name="senha" type="password" maxlength="100" autocomplete="new-password"
            placeholder="16 letras" required /></label>
          <button class="btn btn-primary" type="submit">${icon('plus', 14)} <span>Adicionar conta</span></button>
        </form>
        <p class="hint">A senha de app não é a senha da sua conta: é um código que o Google cria em
          <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener">myaccount.google.com/apppasswords</a>
          (a conta precisa ter a verificação em duas etapas). Ela fica no Cofre do Windows, só neste computador.</p>
      </div>`;
    this.form = this.el.querySelector('form');
    this.form.addEventListener('submit', e => { e.preventDefault(); e.stopPropagation(); this.add(); });
    this.el.addEventListener('click', e => {
      const b = e.target.closest('[data-acc-remove]');
      if (b) this.remove(b.dataset.accRemove);
    });
  }

  update(accounts) {
    if (this.accounts?.length !== accounts.length) this.form.cor.value = nextColor(accounts.length);
    this.accounts = accounts;
    this.el.querySelector('.em-acc-list').innerHTML = accountsHTML(accounts);
  }

  async add() {
    const btn = this.form.querySelector('button');
    const label = btn.querySelector('span');
    btn.disabled = true;
    label.textContent = 'Testando o login…';
    try {
      const first = !this.accounts?.length;
      await submitAccount(this.form, emailApi.addAccount);
      toast('Conta adicionada', 'success');
      this.form.apelido.value = this.form.email.value = '';
      await this.onChange({ added: true, first });
    } catch (e) {
      toast(e.message, 'error', 8000);
      this.form.senha.focus();
    } finally {
      btn.disabled = false;
      label.textContent = 'Adicionar conta';
    }
  }

  async remove(apelido) {
    if (!await confirmDialog({
      title: `Remover a conta ${apelido}?`,
      text: 'O agente deixa de ler esta conta, e a senha de app sai do Cofre do Windows. Se outra cópia do agente neste PC usa a mesma conta, ela vai pedir a senha de novo. Nada muda no seu Gmail.',
      ok: 'Remover',
    })) return;
    try {
      await emailApi.removeAccount(apelido);
      toast('Conta removida', 'success');
      await this.onChange({ added: false });
    } catch (e) {
      toast(e.message, 'error');
    }
  }
}

// ── Local AI ──────────────────────────────────────────────────────────────────
const SIZE = { 'qwen2.5:3b': ' (cerca de 2 GB)' };

/** What the notice says; null when there is nothing to say. */
export function aiNotice(s) {
  const size = SIZE[s.model] ?? '';
  switch (s.state) {
    case 'missing': return {
      text: 'As notas e o resumo usam uma IA que roda só neste computador, e ela ainda não está instalada. Sem ela, os e-mails aparecem sem nota.',
      button: 'Instalar a IA',
      confirm: `Isto baixa da internet e instala o Ollama, o programa gratuito que roda a IA, e depois o modelo ${s.model}${size}. Ao continuar, você aceita os termos do Ollama. Pode demorar, e dá para seguir usando o painel.`,
    };
    case 'no_model': return {
      text: `Falta baixar o modelo da IA (${s.model}). Sem ele, os e-mails aparecem sem nota.`,
      button: 'Baixar o modelo',
      confirm: `Isto baixa da internet o modelo ${s.model}${size}. Dá para seguir usando o painel enquanto isso.`,
    };
    case 'stopped': return { text: 'A IA das notas (Ollama) está desligada.', button: 'Ligar a IA' };
    case 'installing': return { text: s.percent == null ? `${s.step}…` : `${s.step}: ${s.percent}%`, button: null, percent: s.percent };
    case 'error': return { text: s.error, button: s.installable ? 'Tentar de novo' : null, error: true };
    default: return null;
  }
}

/** Notice above the list. Like AccountsBox, `el` survives the page's redraws. */
export class AiBox {
  constructor({ onReady }) {
    this.onReady = onReady;
    this.alive = true;
    this.el = document.createElement('div');
    this.el.className = 'em-ai';
    this.el.addEventListener('click', e => { if (e.target.closest('[data-ai]')) this.install(); });
    this.poll();
  }

  destroy() {
    this.alive = false;
    clearTimeout(this.timer);
  }

  async poll() {
    try {
      const s = await emailApi.ai();
      if (this.alive) this.show(s);
    } catch { /* no e-mail agent chosen yet, or the dashboard is restarting */ }
    if (this.alive && this.state?.state === 'installing') this.timer = setTimeout(() => this.poll(), 1000);
  }

  show(s) {
    const before = this.state?.state;
    const n = aiNotice(s);
    this.state = s;
    this.el.innerHTML = n ? `<div class="libs-box ${n.error ? 'libs-err' : ''}" role="status">
      ${icon(n.error ? 'alert' : 'sparkles', 16)}<p>${esc(n.text)}</p>
      ${n.percent != null ? `<progress max="100" value="${Number(n.percent)}"></progress>` : ''}
      ${n.button ? `<button type="button" class="btn btn-primary btn-sm" data-ai>${esc(n.button)}</button>` : ''}</div>` : '';
    if (before === 'installing' && s.state === 'ready') {
      toast('A IA está pronta', 'success');
      this.onReady();
    }
  }

  async install() {
    const n = aiNotice(this.state);
    if (n.confirm && !await confirmDialog({ title: `${n.button}?`, text: n.confirm, ok: 'Continuar' })) return;
    try {
      this.show(await emailApi.installAi());
    } catch (e) {
      toast(e.message, 'error');
    }
    clearTimeout(this.timer);
    this.poll();
  }
}
