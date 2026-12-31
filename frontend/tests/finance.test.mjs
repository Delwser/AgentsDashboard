import test from 'node:test';
import assert from 'node:assert/strict';
import { brl, changeTitle, num, statsHTML, subtitle, tableHTML } from '../static/js/finance-view.js';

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
