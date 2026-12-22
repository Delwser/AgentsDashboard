import test from 'node:test';
import assert from 'node:assert/strict';
import { gcalSteps } from '../static/js/gcal-steps.js';
import { importText, quitDialog, quitText, updateToShow } from '../static/js/program.js';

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
