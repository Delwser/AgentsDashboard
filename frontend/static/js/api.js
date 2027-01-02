// Same origin as the page, so it works on localhost or 127.0.0.1 alike.
const API = '/api';

async function request(path, options = {}) {
  const r = await fetch(API + path, {
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
  });
  if (r.status === 204) return null;
  let data = null;
  try { data = await r.json(); } catch { /* empty body */ }
  if (!r.ok) {
    let msg = data?.detail ?? `Erro ${r.status}`;
    // FastAPI validation errors come as a list
    if (Array.isArray(msg)) msg = msg.map(d => d.msg).join('; ');
    throw Object.assign(new Error(msg), { status: r.status });
  }
  return data;
}

const json = body => JSON.stringify(body);

export const api = {
  app: () => request('/app'),
  quit: agents => request('/app/quit', { method: 'POST', body: json({ agents }) }),
  appSettings: data => request('/app/settings', { method: 'PUT', body: json(data) }),
  checkUpdate: () => request('/app/update/check', { method: 'POST' }),
  updateState: () => request('/app/update'),
  updateStops: () => request('/app/update/agents'),
  startUpdate: () => request('/app/update', { method: 'POST' }),
  seenUpdate: () => request('/app/update', { method: 'DELETE' }),
  lookImport: folder => request('/app/import/look', { method: 'POST', body: json({ folder }) }),
  runImport: folder => request('/app/import', { method: 'POST', body: json({ folder }) }),
  libs: (folder, offset = 0) => request(`/libs?folder=${encodeURIComponent(folder)}&offset=${offset}`),
  installLibs: (folder, rebuild) => request('/libs', { method: 'POST', body: json({ folder, rebuild }) }),
  list: () => request('/agents'),
  create: data => request('/agents', { method: 'POST', body: json(data) }),
  update: (id, data) => request(`/agents/${id}`, { method: 'PATCH', body: json(data) }),
  remove: id => request(`/agents/${id}`, { method: 'DELETE' }),
  action: (id, action) => request(`/agents/${id}/action`, { method: 'POST', body: json({ action }) }),
  bulk: action => request('/agents/bulk', { method: 'POST', body: json({ action }) }),
  logs: (id, offset = 0) => request(`/agents/${id}/logs?offset=${offset}`),
  logsDownloadUrl: id => `${API}/agents/${id}/logs/download`,
  browse: (path = '') => request(`/browse${path ? `?path=${encodeURIComponent(path)}` : ''}`),
  inspect: folder => request(`/inspect?folder=${encodeURIComponent(folder)}`),
};

export const officeApi = {
  looks: () => request('/office'),
  saveLook: (id, look) => request(`/office/${id}`, { method: 'PUT', body: json(look) }),
};

export const voiceApi = {
  get: () => request('/voice'),
  set: data => request('/voice', { method: 'PUT', body: json(data) }),
  setAgent: (id, data) => request(`/voice/agents/${id}`, { method: 'PUT', body: json(data) }),
  listen: (test = false) => request('/voice/listen', { method: 'POST', body: json({ test }) }),
  cancel: () => request('/voice/cancel', { method: 'POST' }),
  sample: () => request('/voice/sample', { method: 'POST' }),
  natural: () => request('/voice/natural', { method: 'POST' }),
  download: what => request(`/voice/download/${what}`, { method: 'POST' }),
  commands: () => request('/voice/commands'),
  setRoutines: routines => request('/voice/routines', { method: 'PUT', body: json({ routines }) }),
};

export const chatApi = {
  get: () => request('/chat'),
  send: text => request('/chat/send', { method: 'POST', body: json({ text }) }),
  dictate: () => request('/chat/dictate', { method: 'POST' }),
  stop: () => request('/chat/stop', { method: 'POST' }),
  call: () => request('/chat/call', { method: 'POST' }),
  interrupt: () => request('/chat/interrupt', { method: 'POST' }),
  hangUp: () => request('/chat/hang-up', { method: 'POST' }),
  fresh: () => request('/chat/new', { method: 'POST' }),
  /** `forgive`: the person says they signed in, so believe the tools again. */
  check: (forgive = true) => request('/chat/check', { method: 'POST', body: json({ forgive }) }),
  login: provider => request('/chat/login', { method: 'POST', body: json({ provider }) }),
  config: data => request('/chat/config', { method: 'PUT', body: json(data) }),
  answer: (id, allow) => request(`/chat/ask/${encodeURIComponent(id)}`, { method: 'POST', body: json({ allow }) }),
};

export const taskApi = {
  list: () => request('/tasks'),
  create: data => request('/tasks', { method: 'POST', body: json(data) }),
  update: (id, data) => request(`/tasks/${id}`, { method: 'PATCH', body: json(data) }),
  remove: id => request(`/tasks/${id}`, { method: 'DELETE' }),
  complete: id => request(`/tasks/${id}/complete`, { method: 'POST' }),
  reopen: id => request(`/tasks/${id}/reopen`, { method: 'POST' }),
  snooze: (id, mode) => request(`/tasks/${id}/snooze`, { method: 'POST', body: json({ mode }) }),
  clearDone: () => request('/tasks/done', { method: 'DELETE' }),
  gcal: () => request('/gcal'),
  setGcal: enabled => request('/gcal', { method: 'PUT', body: json({ enabled }) }),
  connectGcal: () => request('/gcal/connect', { method: 'POST' }),
  clearGcal: () => request('/gcal/clear', { method: 'POST' }),
};

export const modulesApi = {
  list: () => request('/modules'),
  install: id => request(`/modules/${id}`, { method: 'POST' }),
  remove: id => request(`/modules/${id}`, { method: 'DELETE' }),
  externos: () => request('/modules/externos'),
  carregar: caminho => request('/modules/externos', { method: 'POST', body: json({ caminho }) }),
  removerExterno: id => request(`/modules/externos/${encodeURIComponent(id)}`, { method: 'DELETE' }),
};

export const financeApi = {
  view: () => request('/finance'),
  add: codigo => request('/finance/assets', { method: 'POST', body: json({ codigo }) }),
  remove: codigo => request(`/finance/assets/${encodeURIComponent(codigo)}`, { method: 'DELETE' }),
  setQuantity: (codigo, quantidade) => request(`/finance/assets/${encodeURIComponent(codigo)}`, { method: 'PUT', body: json({ quantidade }) }),
  refresh: () => request('/finance/refresh', { method: 'POST' }),
};

export const emailApi = {
  config: () => request('/email/config'),
  setAgent: agent_id => request('/email/config', { method: 'PUT', body: json({ agent_id }) }),
  ai: () => request('/email/ai'),
  installAi: () => request('/email/ai', { method: 'POST' }),
  addAccount: data => request('/email/accounts', { method: 'POST', body: json(data) }),
  removeAccount: apelido => request(`/email/accounts/${encodeURIComponent(apelido)}`, { method: 'DELETE' }),
  view: (conta = '') => request(`/email/view${conta ? `?conta=${encodeURIComponent(conta)}` : ''}`),
  filters: () => request('/email/filters'),
  addRule: rule => request('/email/filters/rules', { method: 'POST', body: json(rule) }),
  deleteRule: id => request(`/email/filters/rules/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  setLimit: limite => request('/email/filters/limit', { method: 'PUT', body: json({ limite }) }),
  profile: () => request('/email/profile'),
  saveProfile: texto => request('/email/profile', { method: 'PUT', body: json({ texto }) }),
  refresh: () => request('/email/refresh', { method: 'POST' }),
  rescore: modo => request('/email/rescore', { method: 'POST', body: json({ modo }) }),
  /** Raw Response: the caller reads the body as a stream. */
  summary: async (conta, signal) => {
    const r = await fetch(`${API}/email/summary`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: json({ conta }), signal,
    });
    if (!r.ok) {
      let msg = `Erro ${r.status}`;
      try { msg = (await r.json()).detail ?? msg; } catch { /* not JSON */ }
      throw new Error(msg);
    }
    return r;
  },
};
