import test from 'node:test';
import assert from 'node:assert/strict';
import { gcalSteps } from '../static/js/gcal-steps.js';
import { Installs } from '../static/js/install-popup.js';
import { checkText, importText, newlyStopped, quitDialog, quitText, stopsText, updateToShow, updateView, UPDATE_SOURCE, followUpdate } from '../static/js/program.js';

test('quit question names the agents', () => {
  assert.match(quitText(['A', 'B']), /A e B estão rodando/);
  assert.match(quitText(['A']), /A está rodando/);
  assert.match(quitText(['A', 'B', 'C', 'D', 'E']), /A, B, C e mais 2 estão rodando/);
});

function fakeDialog(answer) {
  const text = { textContent: '' };
  return {
    text, open: false, returnValue: 'antes', handlers: [],
    querySelector: () => text,
    addEventListener(_e, fn) { this.handlers.push(fn); },
    showModal() { this.open = true; queueMicrotask(() => { this.returnValue = answer ?? this.returnValue; this.open = false; this.handlers.forEach(f => f()); }); },
  };
}

test('quit dialog answers stop, keep or nothing', async () => {
  for (const [answer, want] of [['stop', 'stop'], ['keep', 'keep'], ['cancel', null], [undefined, null]]) {
    const dlg = fakeDialog(answer);
    assert.equal(await quitDialog(['A', 'B'], dlg), want);
    assert.match(dlg.text.textContent, /A e B/);
  }
});

test('asking twice does not open two dialogs', async () => {
  const dlg = fakeDialog('stop');
  dlg.open = true;
  assert.equal(await quitDialog(['A'], dlg), null);
});

test('what will be brought is said before confirming', () => {
  const base = { ok: true, error: null, agents: 1, tasks: 5, commands: 0, has_current_data: false };
  assert.match(importText(base), /1 agente, 5 tarefas e 0 comandos/);
  assert.match(importText(base), /[Tt]ema e as cores/);
  assert.doesNotMatch(importText(base), /cópia/);
  assert.match(importText({ ...base, has_current_data: true }), /trocado.*cópia/s);
  assert.equal(importText({ ok: false, error: 'Não é a pasta' }), 'Não é a pasta');
});

test('a dismissed version stays dismissed, the next one shows', () => {
  const u = { version: '2.2.0', url: 'https://github.com/Delwser/AgentsDashboard/releases/tag/v2.2.0' };
  assert.equal(updateToShow(null, null), null);
  assert.equal(updateToShow(u, null), u);
  assert.equal(updateToShow(u, '2.2.0'), null);
  assert.equal(updateToShow(u, '2.1.5'), u);
});

test('Google Agenda steps say where the file really goes', () => {
  const inProgram = gcalSteps({ client_file: 'C:\\Users\\a&b\\google_client.json', guide: 'https://github.com/x/y' });
  assert.match(inProgram, /C:\\Users\\a&amp;b\\google_client\.json/);
  assert.match(inProgram, /<a href="https:\/\/github\.com\/x\/y"/);
  const inBrowser = gcalSteps({ client_file: 'backend/google_client.json', guide: 'docs/google-agenda.md' });
  assert.match(inBrowser, /<code>docs\/google-agenda\.md<\/code>/);
});

// ── Updating ──
const NEW = { version: '2.4.0', url: 'https://github.com/Delwser/AgentsDashboard/releases/tag/v2.4.0' };
const job = (state, more = {}) => ({ state, step: '', percent: null, error: null, ...more });

test('agents that will stop are named before the click', () => {
  assert.match(stopsText(['Email', 'Bot']), /vai interromper Email e Bot/);
  assert.match(stopsText(['Email']), /vai interromper Email\..*volta sozinho/);
  assert.doesNotMatch(stopsText([]), /interromper/);
  assert.match(stopsText([]), /dados continuam/);
  const v = updateView(job('idle'), NEW, ['Email']);
  assert.match(v.text, /versão 2\.4\.0/);
  assert.match(v.detail, /interromper Email/);
  assert.deepEqual([v.button, v.url, v.busy], ['Atualizar', NEW.url, false]);
});

test('an agent that started after the text was shown needs another click', () => {
  assert.deepEqual(newlyStopped(['A'], ['A', 'B']), ['B']);
  assert.deepEqual(newlyStopped(['A', 'B'], ['A']), []);
});

test('nothing to show when there is nothing new', () => {
  assert.equal(updateView(job('idle'), null, []), null);
  assert.equal(updateView(job('done', { step: 'x' }), null, []), null);
});

test('download shows the percentage, and has nothing to click', () => {
  const v = updateView(job('downloading', { step: 'Baixando a versão 2.4.0', percent: 42 }), NEW, []);
  assert.equal(v.text, 'Baixando a versão 2.4.0: 42%');
  assert.deepEqual([v.percent, v.button, v.busy], [42, null, true]);
  assert.equal(updateView(job('downloading', { step: 'Perguntando ao GitHub' }), NEW, []).text, 'Perguntando ao GitHub…');
  const i = updateView(job('installing', { step: 'Instalando' }), NEW, []);
  assert.deepEqual([i.text, i.percent, i.button, i.busy], ['Instalando…', null, null, true]);
});

test('who will stop stays on screen while it downloads', () => {
  assert.match(updateView(job('downloading', { step: 'x' }), NEW, ['Email']).detail, /interromper Email/);
});

test('a failure says why and lets the person try again', () => {
  const v = updateView(job('error', { error: 'Falta espaço no disco' }), NEW, []);
  assert.deepEqual([v.text, v.button, v.failed], ['Falta espaço no disco', 'Tentar de novo', true]);
});

test('browser mode only links to the page', () => {
  const v = updateView(job('idle'), NEW, [], false);
  assert.deepEqual([v.button, v.url], [null, NEW.url]);
  assert.match(v.detail, /modo navegador/);
});

test('"Verificar agora" always answers', () => {
  assert.match(checkText({ state: 'latest', version: '2.3.0' }), /última versão \(2\.3\.0\)/);
  assert.equal(checkText({ state: 'error', error: 'Sem internet' }), 'Sem internet');
  assert.equal(checkText({ state: 'new', version: '2.4.0' }), '');
});

test('the update shows in the corner window only while it works', () => {
  const corner = new Installs({ storage: { getItem: () => null, setItem() {} }, later() {} });
  corner.add(UPDATE_SOURCE);
  const said = state => ({ state, step: 'Baixando a versão 2.4.0', percent: 40, error: state === 'error' ? 'Caiu' : null });
  followUpdate(corner, said('idle'));
  assert.deepEqual(corner.shown(), []);
  followUpdate(corner, said('downloading'));
  assert.deepEqual(corner.shown().map(e => [e.name, e.phase, e.percent]), [['Atualização do programa', 'busy', 40]]);
  followUpdate(corner, said('error')); // the notice tells the reason and has the button: not twice
  assert.deepEqual(corner.shown(), []);
  assert.equal(corner.followed.has('update'), false);
});
