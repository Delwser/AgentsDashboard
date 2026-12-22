// Run: node --test frontend/tests/voice.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { micView, naturalView, testResult } from '../static/js/voice-view.js';

const on = extra => ({ installed: true, enabled: true, wake: false, name: 'Alan', state: 'idle', error: null, ...extra });
const pick = v => { const { cls, action } = micView(v); return `${cls} ${action}`; };

test('each state has its own look and click', () => {
  assert.equal(pick(on({ enabled: false, state: 'off' })), 'off settings');
  assert.equal(pick(on()), 'idle listen');
  assert.equal(pick(on({ state: 'waiting' })), 'waiting listen');
  assert.equal(pick(on({ state: 'hearing' })), 'hearing cancel');
  assert.equal(pick(on({ state: 'thinking' })), 'thinking none');
  assert.equal(pick(on({ state: 'speaking' })), 'speaking none');
  assert.equal(pick(on({ state: 'loading' })), 'loading settings');
});

test('the hint says which name to call', () => {
  assert.match(micView(on({ state: 'waiting', name: 'Jarvis' })).title, /Jarvis/);
});

test('microphone problem shows the reason and lets try again', () => {
  const v = on({ wake: true, state: 'idle', error: { code: 'mic', msg: 'O microfone parou de responder' } });
  assert.equal(pick(v), 'error listen');
  assert.match(micView(v).title, /parou de responder/);
});

test('process problem sends to the settings', () => {
  assert.equal(pick(on({ state: 'off', error: { code: 'model', msg: 'x' } })), 'error settings');
  assert.equal(pick(on({ state: 'off', error: { code: 'worker', msg: 'x' } })), 'error settings');
});

test('an old error never hides that the microphone is open', () => {
  assert.equal(pick(on({ state: 'hearing', error: { code: 'voice', msg: 'x' } })), 'hearing cancel');
});

test('a voice problem does not hide the open microphone', () => {
  const v = on({ wake: true, state: 'waiting', error: { code: 'voice', msg: 'Sem voz em português' } });
  assert.equal(pick(v), 'waiting listen');
  assert.match(micView(v).title, /Alan.*Sem voz em português/);
});

test('not installed goes to the settings, even if it was on', () => {
  assert.equal(pick(on({ installed: false, state: 'off' })), 'off settings');
});

test('a dashboard without the voice routes hides the button', () => {
  assert.equal(micView(null), null);
  assert.equal(micView(undefined), null);
});

test('result of a try-out in plain words', () => {
  const r = (kind, agents = [], text = 'x') => testResult({ kind, agents, text });
  assert.equal(testResult(null), '');
  assert.equal(r('silence', [], ''), 'Não ouvi nada.');
  assert.equal(r('start', ['Email-agent']), 'Iniciaria Email-agent.');
  assert.equal(r('ask', ['Email-agent']), 'Perguntaria se é para iniciar Email-agent.');
  assert.equal(r('choose', ['A', 'B', 'C']), 'Perguntaria qual deles: A, B ou C.');
  assert.equal(r('unknown'), 'Não encontrei esse agente.');
  assert.equal(r('unclear'), 'Não entendi o que fazer.');
  assert.equal(r('called'), 'Ouvi o nome e esperaria a ordem.');
});

test('natural voices: what to show and offer', () => {
  assert.equal(naturalView(undefined), null); // a dashboard from before them
  assert.match(naturalView({ state: 'missing' }).button, /Baixar/);
  const going = naturalView({ state: 'downloading', percent: 42 });
  assert.equal(going.button, null);
  assert.match(going.text, /42%/);
  assert.equal(going.percent, 42);
  assert.equal(naturalView({ state: 'downloading', percent: null }).percent, null);
  const bad = naturalView({ state: 'error', error: 'Sem internet' });
  assert.equal(bad.text, 'Sem internet');
  assert.match(bad.button, /Tentar de novo/);
  assert.equal(naturalView({ state: 'ready' }).button, null);
});
