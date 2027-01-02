import test from 'node:test';
import assert from 'node:assert/strict';
import { cardHTML, externoCardHTML, removeText, sizeText } from '../static/js/modules-page.js';
import { LEVELS, fitLevel } from '../static/js/topbar.js';

const base = { id: 'financas', name: 'Finanças', about: 'Preços <b>', route: '#/financas', version: '1.0.0', size: 25348,
  state: 'missing', step: '', percent: null, error: null, agent_id: null, installed: false, own: false, update: false };
const buttons = html => [...html.matchAll(/data-(install|remove|open)\b/g)].map(m => m[1]);

test('a card offers only what makes sense', () => {
  assert.deepEqual(buttons(cardHTML(base)), ['install']);
  const ready = { ...base, state: 'ready', agent_id: 'a', installed: true, own: true };
  assert.deepEqual(buttons(cardHTML(ready)), ['open', 'remove']);
  const old = cardHTML({ ...ready, update: true });
  assert.deepEqual(buttons(old), ['open', 'install', 'remove']);
  assert.match(old, /Atualizar para a 1\.0\.0/);
  assert.deepEqual(buttons(cardHTML({ ...base, state: 'downloading', step: 'Baixando', percent: 40 })), []);
  const failed = cardHTML({ ...base, state: 'error', error: 'Sem <internet>' });
  assert.match(failed, /Sem &lt;internet&gt;/);
  assert.match(failed, /Tentar de novo/);
  // an update that failed: the version that was there still opens
  assert.deepEqual(buttons(cardHTML({ ...ready, update: true, state: 'error', error: 'x' })), ['open', 'install', 'remove']);
  assert.match(cardHTML(base), /Preços &lt;b&gt;/);
});

test('small sizes are not shown as zero', () => {
  assert.equal(sizeText(25348), '25 KB');
  assert.equal(sizeText(400), '1 KB');
  assert.equal(sizeText(464_300_000), '464 MB');
});

test('removing says what is kept', () => {
  assert.match(removeText({ ...base, agent_id: 'a', own: true }), /fica guardado/);
  assert.match(removeText({ ...base, agent_id: 'a', own: false }), /pasta do agente não é apagada/);
  assert.equal(removeText({ ...base, name: 'Conversa', installed: true, own: true }), 'A aba Conversa some. As pastas que você escolheu ficam guardadas.');
});

test('the top bar tightens only as much as needed', () => {
  const seen = [];
  assert.equal(fitLevel(n => { seen.push(n); return n >= 2; }), 2);
  assert.deepEqual(seen, [0, 1, 2]);
  assert.equal(fitLevel(() => false), LEVELS);
});

test('cartão de módulo externo mostra selo e não deixa texto virar HTML', () => {
  const html = externoCardHTML({ id: 'x', nome: '<b>Mod', versao: '1.0.0' });
  assert.match(html, /externo/i);
  assert.match(html, /&lt;b&gt;Mod/);
  assert.doesNotMatch(html, /<b>Mod/);
  assert.match(html, /data-remove-externo="x"/);
});
