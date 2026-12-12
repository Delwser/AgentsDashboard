const DASHBOARD_URL = 'http://localhost:51555';
const API_STATUS    = 'http://localhost:51555/api/status';
const POLL_INTERVAL = 15; // seconds

// ── Alarm setup ───────────────────────────────────────────────────────────────
chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create('poll', { periodInMinutes: POLL_INTERVAL / 60 });
  pollStatus(); // immediate first check
});

chrome.runtime.onStartup.addListener(() => {
  pollStatus();
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'poll') pollStatus();
});

// ── Polling ───────────────────────────────────────────────────────────────────
async function pollStatus() {
  try {
    const res = await fetch(API_STATUS, { signal: AbortSignal.timeout(5000) });
    if (!res.ok) throw new Error('bad status');
    const data = await res.json();
    await saveState({ online: true, ...data, lastCheck: Date.now() });
    updateBadge(data);
  } catch {
    await saveState({ online: false, running: 0, total: 0, lastCheck: Date.now() });
    setBadge('?', '#555');
  }
}

function updateBadge(data) {
  if (!data.online && data.online !== undefined) {
    setBadge('?', '#555');
    return;
  }
  const r = data.running ?? 0;
  const t = data.total   ?? 0;
  if (data.crashed > 0) {
    setBadge(String(data.crashed), '#f85149'); // red: some agent crashed
  } else if (t === 0) {
    setBadge('0', '#555');
  } else if (r === 0) {
    setBadge(String(t), '#8b949e');
  } else {
    setBadge(String(r), '#3fb950'); // green: agents running
  }
}

function setBadge(text, color) {
  chrome.action.setBadgeText({ text });
  chrome.action.setBadgeBackgroundColor({ color });
}

// ── Storage helpers ───────────────────────────────────────────────────────────
function saveState(data) {
  return chrome.storage.local.set({ agentStatus: data });
}

// ── Message handler (from popup) ──────────────────────────────────────────────
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === 'GET_STATUS') {
    chrome.storage.local.get('agentStatus', (r) => {
      sendResponse(r.agentStatus || null);
    });
    return true; // keep channel open for async
  }
  if (msg.type === 'POLL_NOW') {
    pollStatus().then(() => {
      chrome.storage.local.get('agentStatus', (r) => sendResponse(r.agentStatus || null));
    });
    return true;
  }
  if (msg.type === 'OPEN_DASHBOARD') {
    chrome.tabs.create({ url: DASHBOARD_URL });
    sendResponse({ ok: true });
  }
});
