/** The Conversa page (#/conversa): talking to the AI tool the person has on this PC. */
import { chatApi, voiceApi } from './api.js';
import { aloudHTML, askHTML, current, headText, helpHTML, levelsHTML, messageHTML, noticeHTML, providerHTML } from './chat-view.js';
import { confirmDialog } from './dialogs.js';
import { FilePicker } from './filepicker.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { copyText } from './util.js';
import { micView } from './voice-view.js';

const setHTML = (el, html) => {
  if (el._html === html) return false;
  el._html = html;
  el.innerHTML = html;
  return true;
};

const SETTLE_MS = 700; // a card that just appeared can't be allowed by the second half of a double click
let unsent = '';      // what was being written when the person went to another tab

export class ChatPage {
  constructor(root, { voice }) {
    this.v = voice();
    this.s = null;
    this.draft = '';
    root.innerHTML = this._html();
    this.el = root.querySelector('.page-chat');
    this.$ = sel => this.el.querySelector(sel);
    this.box = this.$('textarea');
    this.box.value = unsent;
    this.askAt = 0;
    this.el.addEventListener('click', e => this._click(e));
    this.el.addEventListener('submit', e => { e.preventDefault(); this._send(); });
    this.box.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); this._send(); }
    });
    this.box.addEventListener('input', () => this._grow());
    this._mic();
    this._load();
  }

  destroy() { this.gone = true; unsent = this.box.value; this.settings?.close(); }

  _html() {
    return `<div class="page page-chat">
      <div class="page-head"><h1>Conversa</h1><div class="chat-tools">
        <button type="button" class="btn" data-settings aria-haspopup="dialog"><span data-head>…</span> ${icon('cog', 15)}</button>
        <button type="button" class="btn btn-icon" data-speak></button>
        <button type="button" class="btn btn-primary" data-call>${icon('phone', 14)} Ligar</button>
        <button type="button" class="btn" data-new>${icon('plus', 14)} Nova conversa</button></div></div>
      <div class="chat-notice panel" data-notice role="status" hidden></div>
      <div class="chat-scroll" data-scroll tabindex="0" aria-label="Mensagens"><div data-messages></div><div data-partial aria-live="polite"></div>
        <div class="chat-ask panel" data-ask role="alert" hidden></div></div>
      <p class="chat-error t-err" data-error role="alert" hidden></p>
      <form class="chat-form"><textarea class="input" rows="1" maxlength="8000" placeholder="Escreva aqui…" aria-label="Mensagem"></textarea>
        <button type="button" class="btn btn-icon mic" data-mic></button>
        <button type="submit" class="btn btn-primary" data-send>Enviar</button>
        <button type="button" class="btn" data-stop hidden>${icon('stop', 14)} Parar</button></form></div>`;
  }

  async _load() {
    try {
      const s = await chatApi.get();
      if (this.gone) return;
      this.onChat(s);
      if (s.login === 'checking') await chatApi.check(false);
      this.box.focus();
    } catch (e) {
      if (this.gone) return;
      this.$('[data-error]').hidden = false;
      this.$('[data-error]').textContent = e.message;
    }
  }

  // ── what changed ──
  onVoice(v) { this.v = v; this._mic(); if (this.s) this.onChat(this.s); }

  _buttons() {
    const { s } = this;
    this.$('[data-send]').hidden = s.busy;
    this.$('[data-stop]').hidden = !s.busy && (s.call || this.v?.state !== 'speaking');
    this.$('[data-call]').hidden = s.call;
    this.$('[data-mic]').hidden = s.call; // the call already has the microphone
  }

  onChat(s) {
    if (s.ask?.id !== this.s?.ask?.id) this.askAt = performance.now();
    this.s = s;
    const { name } = current(s);
    this.$('[data-head]').textContent = headText(s);
    const speak = this.$('[data-speak]');
    setHTML(speak, icon(s.speak ? 'wave' : 'ban', 16));
    speak.title = s.speak ? 'As respostas são faladas. Clique para calar' : 'As respostas não são faladas. Clique para ouvir';
    speak.setAttribute('aria-label', speak.title);
    speak.setAttribute('aria-pressed', s.speak);

    const notice = this.$('[data-notice]');
    setHTML(notice, noticeHTML(s));
    notice.hidden = !notice._html;

    const scroll = this.$('[data-scroll]');
    const atEnd = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 80;
    const messages = s.messages.length ? s.messages.map(m => messageHTML(m, name)).join('')
      : `<div class="list-empty">Pergunte, por exemplo: “como foram os agentes hoje?”</div>${helpHTML(this.v)}`;
    const news = setHTML(this.$('[data-messages]'), messages);
    const partial = !s.busy ? '' : s.partial ? messageHTML({ who: 'ai', text: s.partial }, name) : `<p class="chat-wait">${icon('loader', 14)} Pensando…</p>`;
    const more = setHTML(this.$('[data-partial]'), s.ask && !s.partial ? '' : partial);
    const ask = this.$('[data-ask]');
    const asked = setHTML(ask, s.ask ? askHTML(s.ask, name) : '');
    ask.hidden = !s.ask;
    if ((atEnd && (news || more)) || (asked && s.ask)) scroll.scrollTop = scroll.scrollHeight;

    const error = this.$('[data-error]');
    error.textContent = s.error ?? '';
    error.hidden = !s.error;
    this._buttons();
    this._giveBack(s.draft);
    this.settings?.draw(s);
  }

  /** Text that was not sent, or was dictated while it was busy, joins what is being written. */
  _giveBack(draft) {
    const news = draft !== this.draft;
    this.draft = draft;
    if (!news || !draft || this.box.value.includes(draft)) return;
    this.box.value = this.box.value.trim() ? `${draft}\n\n${this.box.value}` : draft;
    this._grow();
  }

  _mic() {
    const btn = this.$('[data-mic]');
    const view = micView(this.v) ?? { cls: 'off', icon: 'micOff', action: 'settings' };
    this.mic = view.action === 'settings' ? 'settings' : this.v.dictating ? 'cancel' : 'dictate';
    btn.className = `btn btn-icon mic mic-${this.v?.dictating ? view.cls : view.action === 'settings' ? 'off' : 'idle'}`;
    btn.title = { settings: 'Ligue a voz na página Voz para falar', cancel: 'Ouvindo… Clique para cancelar', dictate: 'Falar. Termina quando você fizer uma pausa' }[this.mic];
    btn.setAttribute('aria-label', btn.title);
    setHTML(btn, icon(this.mic === 'settings' ? 'micOff' : 'mic', 18));
  }

  _grow() {
    this.box.style.height = 'auto';
    this.box.style.height = `${Math.min(this.box.scrollHeight + 2, 180)}px`;
  }

  // ── what the person does ──
  async _do(call) {
    try {
      const s = await call();
      if (!this.gone && s) this.onChat(s);
      return true;
    } catch (e) {
      toast(e.message, 'error');
      return false;
    }
  }

  async _send() {
    const text = this.box.value.trim();
    if (!text || this.s?.busy || this.sending) return;
    this.sending = true;
    this.box.value = '';
    this._grow();
    const sent = await this._do(() => chatApi.send(text));
    this.sending = false;
    if (!sent && !this.box.value) { this.box.value = text; this._grow(); }
  }

  _sure() { return confirmDialog({ title: 'Começar outra conversa?', text: 'As mensagens desta somem. Elas não ficam guardadas.', ok: 'Começar' }); }

  async _click(e) {
    const b = e.target.closest('button');
    if (!b) return;
    const has = name => name in b.dataset;
    if (has('settings')) this.settings = new ChatSettings(this);
    else if (has('speak')) this._do(() => chatApi.config({ speak: !this.s.speak }));
    else if (has('new')) { if (!this.s.messages.length || await this._sure()) this._do(chatApi.fresh); }
    else if (has('call')) this._do(chatApi.call);
    else if (has('stop')) { if (this.s.busy) this._do(chatApi.stop); else voiceApi.cancel().catch(err => toast(err.message, 'error')); }
    else if (has('login')) this._do(() => chatApi.login(b.dataset.login));
    else if (has('check')) this._do(() => chatApi.check());
    else if (has('allow') || has('deny')) {
      if (has('allow') && performance.now() - this.askAt < SETTLE_MS) return;
      b.disabled = true;
      if (!await this._do(() => chatApi.answer(b.dataset.allow ?? b.dataset.deny, has('allow')))) b.disabled = false;
    }
    else if (has('copy')) toast(await copyText(b.parentElement.querySelector('code').textContent) ? 'Copiado' : 'Não foi possível copiar', 'info');
    else if (has('mic')) {
      if (this.mic === 'settings') location.hash = '#/voz';
      else if (this.mic === 'cancel') voiceApi.cancel().catch(err => toast(err.message, 'error'));
      else this._do(chatApi.dictate);
    }
  }
}

/** Which AI answers, and what it may touch. */
class ChatSettings {
  constructor(page) {
    this.page = page;
    this.dlg = document.createElement('dialog');
    this.dlg.className = 'modal chat-settings';
    this.dlg.setAttribute('aria-label', 'Configurações da Conversa');
    this.dlg.innerHTML = `<form method="dialog"><header class="modal-head"><h2>Configurações da Conversa</h2>
        <button class="btn btn-icon btn-ghost" value="cancel" aria-label="Fechar">${icon('x', 16)}</button></header>
      <div class="modal-body"><h3>Qual IA responde</h3><div data-ais></div>
        <button type="button" class="btn btn-sm" data-check>${icon('repeat', 13)} Verificar de novo</button>
        <h3>O que ela fala em voz alta</h3><div data-aloud></div>
        <h3>O que ela pode fazer</h3><div data-levels></div>
        <div data-picking hidden><div data-picker></div><div class="chat-pick-actions"><button type="button" class="btn" data-pick-cancel>Cancelar</button>
          <button type="button" class="btn btn-primary" data-pick>Liberar esta pasta</button></div></div></div></form>`;
    document.body.append(this.dlg);
    this.dlg.addEventListener('close', () => { this.dlg.remove(); if (page.settings === this) page.settings = null; });
    this.dlg.addEventListener('click', e => this._click(e));
    this.dlg.addEventListener('change', e => { if (e.target.name === 'chat-level') this._level(e.target.value); if (e.target.name === 'chat-aloud') this._save({ aloud: e.target.value }); });
    this.draw(page.s);
    this.dlg.showModal();
    chatApi.check(false).catch(e => toast(e.message, 'error'));
  }

  close() { this.dlg.close(); }

  draw(s) {
    if (!s) return;
    setHTML(this.dlg.querySelector('[data-ais]'), s.providers.map(p => providerHTML(p, s)).join('') || '<p class="muted">Verificando…</p>');
    setHTML(this.dlg.querySelector('[data-levels]'), levelsHTML(s));
    setHTML(this.dlg.querySelector('[data-aloud]'), aloudHTML(s));
  }

  _save(fields) {
    const levels = this.dlg.querySelector('[data-levels]');
    return this.page._do(() => chatApi.config(fields)).then(ok => {
      if (!ok) { levels._html = null; this.draw(this.page.s); } // back to what is really saved
      return ok;
    });
  }

  _level(level) {
    if (level === 'pastas' && !this._folders().length) this._pick();
    else this._save({ level });
  }

  _folders() { const { s } = this.page; return [...s.folders, ...s.missing]; }

  _pick() {
    this.dlg.querySelector('[data-picking]').hidden = false;
    this.folder = '';
    new FilePicker(this.dlg.querySelector('[data-picker]'), { onFolder: path => {
      this.folder = path;
      this.dlg.querySelector('[data-pick]').disabled = !path;
    } });
    this.dlg.querySelector('[data-picking]').scrollIntoView({ block: 'end' });
  }

  _picked() {
    this.dlg.querySelector('[data-picking]').hidden = true;
    const levels = this.dlg.querySelector('[data-levels]');
    levels._html = null;
    this.draw(this.page.s);
  }

  async _click(e) {
    const b = e.target.closest('button');
    if (!b) return;
    const { s } = this.page;
    const has = name => name in b.dataset;
    if (has('check')) this.page._do(() => chatApi.check());
    else if (has('login')) this.page._do(() => chatApi.login(b.dataset.login));
    else if (has('use')) {
      const { name } = s.providers.find(p => p.id === b.dataset.use);
      if (s.messages.length && !await confirmDialog({ title: `Usar ${name}?`, text: 'A conversa aberta termina e começa outra.', ok: 'Trocar' })) return;
      this._save({ provider: b.dataset.use });
    } else if (has('folderAdd')) this._pick();
    else if (has('folderRemove')) {
      const folders = this._folders().filter((_, i) => i !== Number(b.dataset.folderRemove));
      this._save(folders.length ? { folders } : { folders, level: 'consultar' });
    } else if (has('pick')) {
      if (await this._save({ folders: [...this._folders(), this.folder], level: 'pastas' })) this._picked();
    } else if (has('pickCancel')) this._picked();
  }
}
