// Desenho da aba Finanças: recebe o que veio do servidor e devolve HTML. Sem rede e sem página, para testar.
import { icon } from './icons.js';
import { esc, sparkline } from './util.js';

const money = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const signed = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: 'exceptZero' });
const SIDES = {
  subiu: { mark: '▲', cls: 't-ok', word: 'subiu' },
  caiu: { mark: '▼', cls: 't-err', word: 'caiu' },
  igual: { mark: '=', cls: 'muted', word: 'sem mudança' },
};

export const brl = v => money.format(v).replace(/\u00a0/g, ' ');
export const num = v => signed.format(v).replace('-', '−');
export const dayMonth = iso => (iso ? iso.slice(0, 10).split('-').reverse().slice(0, 2).join('/') : '');
const hour = iso => (iso ? iso.slice(11, 16) : '');  // já vem no horário de Brasília

function side(value) { return SIDES[value > 0 ? 'subiu' : value < 0 ? 'caiu' : 'igual']; }

export function subtitle(v) {
  if (!v.atualizado) return v.ativos.length ? 'Buscando as primeiras cotações…' : 'Acompanhe o preço dos ativos que você escolher.';
  const day = v.atualizado.slice(0, 10) === v.hoje ? '' : `${dayMonth(v.atualizado)} às `;
  const market = v.aberto && v.pregao === v.hoje ? '' : ` · último pregão em ${dayMonth(v.pregao)}`;
  return `Atualizado ${day || 'às '}${hour(v.atualizado)}${v.pregao ? market : ''}`;
}

export const changeTitle = v => (!v.pregao || v.pregao === v.hoje ? 'Hoje' : `Em ${dayMonth(v.pregao)}`);

export function statsHTML({ subiu, caiu, igual }) {
  const tile = (label, value, ic, tone) => `<div class="stat ${value && tone ? `stat-${tone}` : ''}">
    <span class="stat-icon">${ic}</span>
    <span class="stat-body"><span class="stat-label">${label}</span><span class="stat-value">${value}</span></span></div>`;
  return tile('Subiram', subiu, icon('up', 18), 'ok') + tile('Caíram', caiu, icon('arrowDown', 18), 'err')
    + tile('Sem mudança', igual, '=', '');
}

function row(a, v, busy) {
  const head = `<th scope="row"><span class="fin-code">${esc(a.codigo)}</span><span class="fin-name" title="${esc(a.nome)}">${esc(a.nome)}</span></th>`;
  const remove = `<td class="fin-act"><button class="btn btn-icon btn-sm btn-ghost btn-danger" data-remove="${esc(a.codigo)}"
    ${busy ? 'disabled' : ''} title="Remover ${esc(a.codigo)}" aria-label="Remover ${esc(a.codigo)} da lista">${icon('trash', 15)}</button></td>`;
  if (a.preco == null) {
    return `<tr>${head}<td colspan="3" class="${a.erro ? 't-err' : 'muted'} fin-wait">${esc(a.erro || 'Buscando…')}</td><td class="fin-chart"></td>${remove}</tr>`;
  }
  const s = SIDES[a.sentido];
  const notes = [];
  if (a.erro) notes.push(a.erro);
  else if (a.desatualizado) notes.push('Desatualizado');
  if (a.erro || a.desatualizado) notes.push(`de ${dayMonth(a.buscado)} às ${hour(a.buscado)}`);
  else if (a.pregao && a.pregao !== v.pregao) notes.push(`pregão de ${dayMonth(a.pregao)}`);
  const month = a.percentual_30d == null ? '<span class="muted">—</span>'
    : `<span class="${side(a.percentual_30d).cls}">${side(a.percentual_30d).mark} ${num(a.percentual_30d)}%</span>`;
  const low = Math.min(...a.historico), high = Math.max(...a.historico);
  const chart = a.historico.length < 2 ? '' : `<span class="fin-spark" role="img"
    aria-label="Últimos 30 dias, de ${brl(low)} a ${brl(high)}" title="30 dias: de ${brl(low)} a ${brl(high)}">${
    sparkline(a.historico, { width: 120, height: 30, min: low, max: high })}</span>`;
  return `<tr class="fin-${a.sentido}">${head}
    <td class="fin-num fin-price">${brl(a.preco)}${notes.length ? `<small class="t-warn">${esc(notes.join(', '))}</small>` : ''}</td>
    <td class="fin-num ${s.cls}"><span aria-label="${s.word}">${s.mark}</span> ${num(a.mudanca)} <span class="fin-pct">(${num(a.percentual)}%)</span></td>
    <td class="fin-num">${month}</td><td class="fin-chart">${chart}</td>${remove}</tr>`;
}

export function tableHTML(v, busy = false) {
  if (!v.ativos.length) return '<div class="list-empty">Nenhum ativo na lista. Adicione um código acima, como MXRF11.</div>';
  return `<table class="fin-table"><thead><tr><th scope="col">Ativo</th><th scope="col" class="fin-num">Preço</th>
    <th scope="col" class="fin-num">${changeTitle(v)}</th><th scope="col" class="fin-num">30 dias</th>
    <th scope="col"><span class="fin-hide">Gráfico de 30 dias</span></th><th scope="col"><span class="fin-hide">Remover</span></th></tr></thead>
    <tbody>${v.ativos.map(a => row(a, v, busy)).join('')}</tbody></table>`;
}
