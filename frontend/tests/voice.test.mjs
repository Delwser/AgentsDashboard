// Run: node --test frontend/tests/voice.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { groups, micView, move, naturalView, phrasesOf, stepLabel, testResult, whenLabel } from '../static/js/voice-view.js';

const on = extra => ({ installed: true, enabled: true, wake: false, name: 'Alan', state: 'idle', error: null, ...extra });
const pick = v => { const { cls, action } = micView(v); return `${cls} ${action}`; };

test('each state has its own look and click', () => {
  assert.equal(pick(on({ enabled: false, state: 'off' })), 'off settings');
  assert.equal(pick(on()), 'idle listen');
  assert.equal(pick(on({ state: 'waiting' })), 'waiting listen');
  assert.equal(pick(on({ state: 'hearing' })), 'hearing cancel');
  assert.equal(pick(on({ state: 'thinking' })), 'thinking none');
  assert.equal(pick(on({ state: 'speaking' })), 'speaking cancel');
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

test('voices being downloaded tell when they are trying again', () => {
  assert.equal(naturalView({ state: 'downloading', step: 'Baixando', percent: 7 }).text, 'Baixando as vozes: 7%');
  assert.equal(naturalView({ state: 'downloading', step: 'A conexão falhou. Tentando de novo (1 de 4)', percent: 7 }).text,
    'A conexão falhou. Tentando de novo (1 de 4): 7%');
  assert.equal(naturalView({ state: 'downloading', step: 'Conectando', percent: null }).text, 'Começando o download…');
});

test('result of a try-out in plain words', () => {
  const r = (kind, agents = [], text = 'x') => testResult({ kind, agents, text });
  assert.equal(testResult(null), '');
  assert.equal(r('silence', [], ''), 'Não ouvi nada.');
  assert.equal(r('start', ['Email-agent']), 'Iniciaria Email-agent.');
  assert.equal(r('ask', ['Email-agent']), 'Perguntaria se é para iniciar Email-agent.');
  assert.equal(r('choose', ['A', 'B', 'C']), 'Perguntaria qual deles: A, B ou C.');
  assert.equal(r('unknown'), 'Não encontrei esse agente.');
  assert.equal(testResult({ kind: 'command', agents: [], text: 'x', title: 'Listar agentes' }), 'Faria: Listar agentes.');
  assert.equal(testResult({ kind: 'command', agents: ['A', 'B'], text: 'x', title: 'Parar um agente' }), 'Perguntaria qual deles: A ou B.');
  assert.equal(testResult({ kind: 'maybe', agents: [], text: 'x', title: 'Listar agentes' }), 'Perguntaria se você quis dizer: Listar agentes.');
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

const catalog = {
  commands: [{ id: 'time', group: 'Outros', title: 'Dizer as horas', examples: ['Que horas são?'], step: true },
    { id: 'agents', group: 'Agentes', title: 'Listar agentes', examples: ['Listar agentes'], step: true },
    { id: 'help', group: 'Outros', title: 'Ajuda', examples: ['Ajuda'], step: false }],
  pages: { '#/voz': 'Voz' },
};

test('steps of a routine in plain words', () => {
  const agents = [{ id: 'e', name: 'Email-agent' }];
  const label = (what, arg = '') => stepLabel({ do: what, arg }, catalog, agents);
  assert.equal(label('time'), 'Dizer as horas');
  assert.equal(label('say', 'Vamos lá'), 'Falar “Vamos lá”');
  assert.equal(label('goto', '#/voz'), 'Abrir a aba Voz');
  assert.equal(label('start', 'e'), 'Iniciar Email-agent');
  assert.equal(label('stop', 'gone'), 'Parar um agente que não existe mais');
});

test('when a routine runs by itself', () => {
  assert.equal(whenLabel({ at: '', days: [] }), 'Só quando você falar');
  assert.equal(whenLabel({ at: '08:00', days: [0, 1, 2, 3, 4, 5, 6] }), 'Todo dia às 08:00');
  assert.equal(whenLabel({ at: '08:00', days: [0, 1, 2, 3, 4] }), 'De segunda a sexta às 08:00');
  assert.equal(whenLabel({ at: '08:00', days: [5, 6] }), 'Sáb e dom às 08:00');
  assert.equal(whenLabel({ at: '08:00', days: [0, 2, 4] }), 'Seg, qua e sex às 08:00');
});

test('phrases are typed with commas', () => {
  assert.deepEqual(phrasesOf(' bom dia, acorda ,, '), ['bom dia', 'acorda']);
});

test('steps change places, never leaving the list', () => {
  assert.deepEqual(move(['a', 'b', 'c'], 1, -1), ['b', 'a', 'c']);
  assert.deepEqual(move(['a', 'b'], 0, -1), ['a', 'b']);
  assert.deepEqual(move(['a', 'b'], 1, 1), ['a', 'b']);
});

test('commands by group, in the order they came', () => {
  assert.deepEqual(groups(catalog.commands).map(([name, list]) => [name, list.length]), [['Outros', 2], ['Agentes', 1]]);
});
