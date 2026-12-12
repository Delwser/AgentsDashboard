export function esc(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function parseDate(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  return isNaN(d) ? null : d;
}

export function fmtDate(iso) {
  const d = parseDate(iso);
  if (!d) return '—';
  return d.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function fmtDuration(ms) {
  if (ms == null || ms < 0) return '—';
  const s = Math.floor(ms / 1000);
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${String(m).padStart(2, '0')}m`;
  if (m) return `${m}m ${String(sec).padStart(2, '0')}s`;
  return `${sec}s`;
}

export function fmtAgo(iso) {
  const d = parseDate(iso);
  if (!d) return '—';
  return `há ${fmtDuration(Date.now() - d)}`;
}

export function fmtMem(mb) {
  if (!mb) return '0 MB';
  return mb >= 1024 ? `${(mb / 1024).toFixed(2)} GB` : `${mb.toFixed(mb < 10 ? 1 : 0)} MB`;
}

export const STATUS_LABEL = {
  running: 'Rodando',
  stopped: 'Parado',
  crashed: 'Erro',
};

export function statusLabel(s) {
  return STATUS_LABEL[s] || s;
}

/** Small SVG sparkline (line + soft area) for a series of numbers. */
export function sparkline(values, { width = 120, height = 32, min = 0, max = null } = {}) {
  if (!values || values.length < 2) {
    return `<svg class="spark" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none"></svg>`;
  }
  const top = Math.max(max ?? 0, ...values, min + 1e-6);
  const stepX = width / (values.length - 1);
  const pts = values.map((v, i) => {
    const y = height - 2 - ((v - min) / (top - min)) * (height - 4);
    return [i * stepX, Math.max(1, Math.min(height - 1, y))];
  });
  const line = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ');
  const area = `${line} L${width} ${height} L0 ${height} Z`;
  return `<svg class="spark" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
    <path class="spark-area" d="${area}"/>
    <path class="spark-line" d="${line}" vector-effect="non-scaling-stroke"/>
  </svg>`;
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}
