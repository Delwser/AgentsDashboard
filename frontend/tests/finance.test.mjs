import test from 'node:test';
import assert from 'node:assert/strict';
import { brl, changeTitle, num, parseQuantity, statsHTML, subtitle, tableHTML, totalsHTML } from '../static/js/finance-view.js';

const asset = {
  codigo: 'MXRF11', nome: 'Maxi Renda', preco: 8.88, mudanca: -0.04, percentual: -0.45, sentido: 'caiu', erro: null,
  pregao: '2026-12-30', buscado: '2026-12-31T18:25:00-03:00', percentual_30d: -0.89, historico: [8.96, 8.8, 8.88], desatualizado: false,
};
const view = (over = {}, ...ativos) => ({
  ativos: ativos.length ? ativos : [asset], hoje: '2026-12-31', pregao: '2026-12-30', aberto: false,
  atualizado: '2026-12-31T18:25:00-03:00', ...over,
});

test('numbers as they are written in Brazil', () => {
  assert.equal(brl(1234.5), 'R$ 1.234,50');
  assert.equal(num(-0.45), '−0,45');
  assert.equal(num(1.2), '+1,20');
  assert.equal(num(0), '0,00');
});

test('says which day the prices are from', () => {
  assert.equal(subtitle(view()), 'Atualizado às 18:25 · último pregão em 30/12');
  assert.equal(changeTitle(view()), 'Em 30/12');
  const open = view({ hoje: '2026-12-30', aberto: true, atualizado: '2026-12-30T14:35:00-03:00' });
  assert.equal(subtitle(open), 'Atualizado às 14:35');
  assert.equal(changeTitle(open), 'Hoje');
  assert.equal(subtitle(view({ atualizado: '2026-12-29T18:31:00-03:00' })), 'Atualizado 29/12 às 18:31 · último pregão em 30/12');
  assert.match(subtitle(view({ atualizado: null, pregao: null })), /Buscando/);
});

test('up and down are told by sign and word, not only by colour', () => {
  const html = tableHTML(view());
  assert.match(html, /aria-label="caiu">▼<\/span> −0,04 <span class="fin-pct">\(−0,45%\)/);
  assert.match(html, /R\$ 8,88/);
  assert.match(html, /30 dias: de R\$ 8,80 a R\$ 8,96/);
});

test('old values and failures are visible', () => {
  assert.match(tableHTML(view({}, { ...asset, desatualizado: true })), /Desatualizado, de 31\/12 às 18:25/);
  assert.match(tableHTML(view({}, { ...asset, erro: 'A consulta à B3 falhou.' })), /A consulta à B3 falhou\./);
  assert.match(tableHTML(view({}, { ...asset, pregao: '2026-12-28' })), /pregão de 28\/12/);
  const empty = { ...asset, preco: null, historico: [], sentido: null };
  assert.match(tableHTML(view({}, empty)), /Buscando…/);
  assert.match(tableHTML(view({}, { ...empty, erro: 'Sem cotação' })), /t-err[^>]*>Sem cotação/);
});

test('names that come from outside never become HTML', () => {
  const html = tableHTML(view({}, { ...asset, nome: '<img src=x onerror=alert(1)>' }));
  assert.ok(!html.includes('<img'));
});

test('empty list, new asset and counters', () => {
  assert.match(tableHTML({ ...view(), ativos: [] }), /Nenhum ativo/);
  assert.match(tableHTML(view({}, { ...asset, historico: [], percentual_30d: null })), /—/);
  assert.match(statsHTML({ subiu: 2, caiu: 0, igual: 1 }), /stat-ok/);
  assert.ok(!statsHTML({ subiu: 0, caiu: 0, igual: 1 }).includes('stat-ok'));
});

const held = {
  ...asset, quantidade: 1100, valor: 9768, valor_dia: -44, provento_cota: 0.095, provento_em: '2026-12-01', provento: 104.5,
  provento_12m_cota: 1.19, provento_12m: 1309,
};
const none = { quantidade: null, valor: null, valor_dia: null, provento: null, provento_12m: null };
const total = { valor: 9768, valor_dia: -44, provento: 104.5, provento_12m: 1309, ativos: 1, sem_quantidade: 0, sem_preco: 0, sem_proventos: 0 };

test('quantities as people type them', () => {
  assert.deepEqual(['100', ' 1.000 ', '1.234.567', '', '0'].map(parseQuantity), [100, 1000, 1234567, 0, 0]);
  assert.deepEqual(['1,5', '1.5', '-3', 'dez', '10.00', '99999999999'].map(parseQuantity), [null, null, null, null, null, null]);
});

test('what the person has, always marked as approximate', () => {
  const html = tableHTML(view({ cotas: true, total }, held));
  assert.match(html, /data-qty="MXRF11" value="1\.100"/);
  assert.match(html, /R\$ 9\.768,00/);
  assert.match(html, /≈ R\$ 104,50<small>R\$ 0,095 por cota, <span class="fin-ex">ex 01\/12/);
  assert.match(html, /≈ R\$ 1\.309,00<small>R\$ 1,19 por cota</);
  const top = totalsHTML(view({ cotas: true, total }, held));
  assert.match(top, /▼ R\$ 44,00/);
  assert.match(top, /≈ R\$ 1\.309,00/);
  assert.ok(!top.includes('Fora da conta'));
});

test('without quantities, without dividends, not known yet', () => {
  assert.match(totalsHTML(view({ cotas: true, total: null }, { ...held, ...none })), /Preencha a coluna/);
  assert.match(tableHTML(view({ cotas: true }, { ...held, ...none })), /data-label="Último provento"><small>R\$ 0,095 por cota/);
  assert.match(tableHTML(view({ cotas: true }, { ...held, provento_cota: null, provento_em: null, provento: 0, provento_12m: 0, provento_12m_cota: 0 })), /não pagou/);
  const missing = totalsHTML(view({ cotas: true, total: { ...total, sem_quantidade: 2, sem_preco: 1 } }, held));
  assert.match(missing, /Fora da conta: 2 ativos sem cotas, 1 ativo sem preço\./);
});

test('an older module keeps the page as it was', () => {
  const html = tableHTML(view({ cotas: false }));
  assert.ok(!html.includes('Cotas') && !html.includes('undefined') && !html.includes('NaN'));
  assert.equal(totalsHTML(view({ cotas: false })), '');
});
