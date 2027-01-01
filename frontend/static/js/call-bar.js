/** The bar of a call with the AI, on every page: an open microphone always shows. */
import { chatApi } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';

/** What the bar says; null = no call. */
export function callState(chat, voice) {
  if (!chat?.call) return null;
  if (chat.ask) return { cls: 'ask', icon: 'alert', text: 'Esperando a sua permissão' };
  if (voice?.state === 'speaking') return { cls: 'speaking', icon: 'wave', text: 'Falando' };
  if (chat.busy) return { cls: 'thinking', icon: 'loader', text: 'Pensando…' };
  if (voice?.state === 'hearing') return { cls: 'hearing', icon: 'mic', text: 'Ouvindo você' };
  return { cls: 'thinking', icon: 'loader', text: 'Só um instante…' };
}

/** Space interrupts, unless it is being typed or pressing something. */
export const interrupts = e => e.code === 'Space' && !e.repeat && !e.target.isContentEditable
  && !['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON', 'A'].includes(e.target.tagName);

export class CallBar {
  constructor(el) {
    this.el = el;
    el.innerHTML = `<span class="call-state" role="status"></span>
      <button type="button" class="btn btn-sm" data-interrupt title="Ou aperte Espaço">${icon('stop', 13)} Interromper</button>
      <button type="button" class="btn btn-sm btn-danger" data-hang>${icon('phone', 13)} Desligar</button>`;
    const go = call => call().catch(e => toast(e.message, 'error'));
    el.querySelector('[data-interrupt]').addEventListener('click', () => go(chatApi.interrupt));
    el.querySelector('[data-hang]').addEventListener('click', () => go(chatApi.hangUp));
    document.addEventListener('keydown', e => {
      if (el.hidden || this.cls === 'hearing' || document.querySelector('dialog[open]') || !interrupts(e)) return;
      e.preventDefault();
      go(chatApi.interrupt);
    });
  }

  draw(chat, voice) {
    const s = callState(chat, voice);
    this.el.hidden = !s;
    this.cls = s?.cls;
    if (!s) return;
    this.el.dataset.state = s.cls;
    const html = `${icon(s.icon, 16)} ${s.text}`;
    const at = this.el.querySelector('.call-state');
    if (at._html !== html) { at._html = html; at.innerHTML = html; }
    this.el.querySelector('[data-interrupt]').hidden = s.cls === 'hearing';
  }
}
