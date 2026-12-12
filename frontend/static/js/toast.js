import { icon } from './icons.js';
import { esc } from './util.js';

const ICONS = { success: 'check', error: 'alert', info: 'info' };

export function toast(message, type = 'info', duration = 3800) {
  const container = document.getElementById('toasts');
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.setAttribute('role', type === 'error' ? 'alert' : 'status');
  el.innerHTML = `${icon(ICONS[type] || 'info', 16)}<span>${esc(message)}</span>`;
  container.appendChild(el);

  const close = () => {
    el.classList.add('leaving');
    setTimeout(() => el.remove(), 200);
  };
  el.addEventListener('click', close);
  setTimeout(close, type === 'error' ? duration * 1.6 : duration);
}
