import test from 'node:test';
import assert from 'node:assert/strict';
import { accountsHTML, aiNotice, nextColor, submitAccount } from '../static/js/email-setup.js';

test('accounts are listed without letting text become HTML', () => {
  const html = accountsHTML([{ apelido: '<b>x', email: 'a@gmail.com', cor: '#fff"onload=' }]);
  assert.match(html, /&lt;b&gt;x/);
  assert.doesNotMatch(html, /<b>x|"onload=/);
  assert.match(html, /Remover/);
});

test('each new account starts with another color', () => {
  assert.notEqual(nextColor(0), nextColor(1));
  assert.equal(nextColor(0), nextColor(6));
});

const form = () => Object.fromEntries(
  Object.entries({ apelido: 'João', email: 'a@gmail.com', cor: '#3dd68c', senha: 'segredo' }).map(([k, v]) => [k, { value: v }]));

test('password leaves the screen as soon as it is sent, right or wrong', async () => {
  for (const send of [async () => {}, async () => { throw new Error('login'); }]) {
    const f = form();
    let sent;
    await submitAccount(f, async data => { sent = data; assert.equal(f.senha.value, ''); return send(); }).catch(() => {});
    assert.deepEqual(sent, { apelido: 'João', email: 'a@gmail.com', cor: '#3dd68c', senha: 'segredo' });
    assert.equal(f.senha.value, '');
    assert.equal(f.apelido.value, 'João');
  }
});

test('AI notice for each state', () => {
  const s = (state, more = {}) => aiNotice({ state, step: '', percent: null, error: null, installable: true, model: 'qwen2.5:3b', ...more });
  assert.equal(s('ready'), null);
  assert.equal(s('missing').button, 'Instalar a IA');
  assert.match(s('missing').confirm, /Ollama/);
  assert.match(s('missing').confirm, /termos/);
  assert.match(s('missing').confirm, /Ollama, o programa gratuito que roda a IA \(cerca de 2 GB\)/);
  assert.match(s('missing').confirm, /qwen2.5:3b \(cerca de 2 GB\)/);
  assert.match(s('no_model').confirm, /cerca de 2 GB/);
  assert.doesNotMatch(s('no_model', { model: 'llama3:70b' }).confirm, /GB/);
  assert.equal(s('stopped').confirm, undefined);
  assert.equal(s('installing', { step: 'Baixando o modelo', percent: 25 }).text, 'Baixando o modelo: 25%');
  assert.equal(s('installing', { step: 'Baixando o modelo' }).button, null);
  assert.equal(s('error', { error: 'caiu' }).button, 'Tentar de novo');
  assert.equal(s('error', { error: 'outro computador', installable: false }).button, null);
});
