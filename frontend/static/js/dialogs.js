/** "Are you sure?" dialog. Resolves true when confirmed. */
export function confirmDialog({ title, text, ok = 'Confirmar' }) {
  const dlg = document.getElementById('dlg-confirm');
  document.getElementById('confirm-title').textContent = title;
  document.getElementById('confirm-text').textContent = text;
  document.getElementById('confirm-ok').textContent = ok;
  dlg.returnValue = '';
  dlg.showModal();
  return new Promise(resolve => {
    dlg.addEventListener('close', () => resolve(dlg.returnValue === 'ok'), { once: true });
  });
}
