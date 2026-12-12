// popup.js — runs in the extension popup

function render(data) {
  const online = data && data.online;

  // Server status indicator
  document.getElementById('srv-dot').className = `dot ${online ? 'online' : ''}`;
  document.getElementById('srv-label').textContent = online ? 'Server online' : 'Server offline';

  // Summary numbers
  document.getElementById('num-total').textContent   = online ? (data.total   ?? 0) : '—';
  document.getElementById('num-running').textContent = online ? (data.running ?? 0) : '—';
  document.getElementById('num-stopped').textContent = online ? (data.stopped ?? 0) : '—';

  // Last check
  if (data && data.lastCheck) {
    const d = new Date(data.lastCheck);
    document.getElementById('last-check').textContent =
      `Updated ${d.toLocaleTimeString()}`;
  }

  // Agent list
  const list = document.getElementById('agent-list');
  if (!online) {
    list.innerHTML = `<div class="empty-msg">Dashboard server is not running.<br><small>Start it and click ↻</small></div>`;
    return;
  }

  const agents = data.agents || [];
  if (agents.length === 0) {
    list.innerHTML = `<div class="empty-msg">No agents registered yet.</div>`;
    return;
  }

  list.innerHTML = agents.map(a => `
    <div class="agent-row">
      <span class="adot ${a.status}"></span>
      <span class="agent-name" title="${esc(a.name)}">${esc(a.name)}</span>
      <span class="agent-badge ${a.status}">${a.status}</span>
    </div>
  `).join('');
}

function esc(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

// ── Init ──────────────────────────────────────────────────────────────────────
document.getElementById('btn-open').addEventListener('click', () => {
  chrome.runtime.sendMessage({ type: 'OPEN_DASHBOARD' });
  window.close();
});

document.getElementById('btn-refresh').addEventListener('click', () => {
  document.getElementById('loading-msg') && (document.getElementById('agent-list').innerHTML =
    '<div class="empty-msg" id="loading-msg">Refreshing…</div>');
  chrome.runtime.sendMessage({ type: 'POLL_NOW' }, (data) => render(data));
});

// Get cached status immediately
chrome.runtime.sendMessage({ type: 'GET_STATUS' }, (data) => {
  if (data) {
    render(data);
  } else {
    // No cache yet — trigger a poll
    chrome.runtime.sendMessage({ type: 'POLL_NOW' }, (d) => render(d));
  }
});
