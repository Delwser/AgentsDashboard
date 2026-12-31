import test from 'node:test';
import assert from 'node:assert/strict';
import { Installs, installView, summary, timeText } from '../static/js/install-popup.js';
import { libsState } from '../static/js/install-sources.js';

const busy = (more = {}) => ({ state: 'installing', step: 'Baixando', percent: 25, error: null, ...more });
const READY = { state: 'ready', step: '', percent: null, error: null };
const failed = error => ({ state: 'error', step: '', percent: null, error });

function memory(saved = {}) {
  const data = new Map(Object.entries(saved));
  return { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)) };
}

/** Installs whose clock and timers only move when the test says so. */
function make(storage = memory()) {
  const timers = [];
  const x = new Installs({ storage, clock: () => x.now, later: (fn, ms) => { timers.push({ fn, ms }); return timers.length; } });
  x.now = 0;
  x.tick = async () => { for (const t of timers.splice(0)) await t.fn(); };
  x.timers = timers;
  return x;
}
const phases = x => x.shown().map(e => [e.id, e.phase]);

test('an installation shows up, moves and ends in "Pronto"', () => {
  const x = make();
  x.add({ id: 'voice', name: 'Vozes naturais' });
  x.update('voice', { state: 'missing' });
  assert.deepEqual(phases(x), []);
  x.update('voice', busy({ state: 'downloading' }));
  assert.deepEqual(phases(x), [['voice', 'busy']]);
  x.update('voice', READY);
  assert.deepEqual(phases(x), [['voice', 'done']]);
  x.update('voice', READY); // the voice tells its state all the time
  assert.deepEqual(phases(x), [['voice', 'done']]);
  x.close('voice');
  x.update('voice', READY);
  assert.deepEqual(phases(x), []);
});

test('what was ready or wrong before anybody installed is not announced', () => {
  const x = make();
  x.add({ id: 'ai', name: 'IA local' });
  x.update('ai', failed('A IA está configurada em outro computador.'));
  x.update('ai', READY);
  assert.deepEqual(phases(x), []);
});

test('an error stays until the person closes it', () => {
  const x = make();
  x.add({ id: 'ai', name: 'IA local' });
  x.update('ai', busy());
  x.update('ai', failed('Sem internet.'));
  x.update('ai', failed('Sem internet.'));
  assert.equal(x.shown()[0].error, 'Sem internet.');
  x.close('ai');
  x.update('ai', failed('Sem internet.'));
  assert.deepEqual(phases(x), []);
});

test('an installation that just vanished is an error, not silence', () => {
  const x = make();
  x.add({ id: 'ai', name: 'IA local' });
  x.update('ai', busy());
  x.update('ai', { state: 'no_model' }); // the dashboard was closed halfway
  assert.equal(x.shown()[0].phase, 'error');
  assert.match(x.shown()[0].error, /interrompida/);
});

test('reloading the page keeps the installation, and what became of it', () => {
  const ends = [[busy(), 'busy'], [READY, 'done'], [failed('Caiu.'), 'error'], [{ state: 'missing' }, 'error']];
  for (const [state, phase] of ends) {
    const storage = memory();
    const before = make(storage);
    before.add({ id: 'ai', name: 'IA local' });
    before.update('ai', busy());
    const after = make(storage);
    after.add({ id: 'ai', name: 'IA local' });
    assert.deepEqual(phases(after), []);
    after.update('ai', state);
    assert.deepEqual(phases(after), [['ai', phase]]);
  }
});

test('a closed error does not come back when the page is reloaded', () => {
  const storage = memory();
  const x = make(storage);
  x.add({ id: 'ai', name: 'IA local' });
  x.update('ai', busy());
  x.update('ai', failed('Caiu.'));
  x.close('ai');
  const again = make(storage);
  again.add({ id: 'ai', name: 'IA local' });
  again.update('ai', failed('Caiu.'));
  assert.deepEqual(phases(again), []);
});

test('a source with read is asked again only while it installs', async () => {
  const x = make();
  const answers = [busy(), busy({ percent: 80 }), READY];
  x.add({ id: 'ai', name: 'IA local', read: async () => answers.shift() });
  await x.check('ai');
  assert.equal(x.shown()[0].percent, 25);
  await x.tick();
  assert.equal(x.shown()[0].percent, 80);
  await x.tick();
  assert.equal(x.shown()[0].phase, 'done');
  assert.equal(x.timers.length, 0);
});

test('it keeps asking with the timer of a browser, which refuses to be a method of something else', async t => {
  const asked = [];
  t.mock.method(globalThis, 'setTimeout', function (fn) {
    if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation');
    asked.push(fn);
  });
  const x = new Installs({ storage: memory() });
  const answers = [busy(), busy({ percent: 80 })];
  x.add({ id: 'ai', name: 'IA local', read: async () => answers.shift() });
  await x.check('ai');
  await asked.shift()?.();
  assert.equal(x.shown()[0].percent, 80);
});

test('dashboard not answering keeps the popup; a refusal is shown', async () => {
  const x = make();
  const answers = [() => busy(), () => { throw new TypeError('Failed to fetch'); }, () => busy({ percent: 50 }),
    () => { throw Object.assign(new Error('O agente foi removido'), { status: 409 }); }];
  x.add({ id: 'ai', name: 'IA local', read: async () => answers.shift()() });
  await x.check('ai');
  await x.tick();
  assert.deepEqual(phases(x), [['ai', 'busy']]);
  await x.tick();
  assert.equal(x.shown()[0].percent, 50);
  await x.tick();
  assert.equal(x.shown()[0].error, 'O agente foi removido');
});

test('a source that is not available says nothing', async () => {
  const x = make();
  x.add({ id: 'ai', name: 'IA local', read: async () => { throw Object.assign(new Error('Escolha o agente'), { status: 404 }); } });
  await x.check('ai');
  assert.deepEqual(phases(x), []);
  assert.equal(x.timers.length, 0);
});

test('"Tentar de novo" starts again, once, and says when it cannot', async () => {
  const x = make();
  let started = 0;
  let state = busy();
  x.add({ id: 'ai', name: 'IA local', read: async () => state, retry: async () => { started += 1; state = busy({ percent: 1 }); } });
  await x.check('ai');
  x.update('ai', failed('Caiu.'));
  await Promise.all([x.retry('ai'), x.retry('ai')]);
  assert.equal(started, 1);
  assert.deepEqual(phases(x), [['ai', 'busy']]);
  x.add({ id: 'voice', name: 'Vozes', retry: async () => { throw new Error('Sem espaço'); } });
  x.update('voice', busy());
  x.update('voice', failed('Caiu.'));
  await x.retry('voice');
  assert.equal(x.shown().find(e => e.id === 'voice').error, 'Sem espaço');
});

test('collapsing is remembered, and an error opens it again', () => {
  const storage = memory();
  const x = make(storage);
  x.add({ id: 'ai', name: 'IA local' });
  x.update('ai', busy());
  x.collapse(true);
  assert.equal(make(storage).collapsed, true);
  x.update('ai', failed('Caiu.'));
  assert.equal(x.collapsed, false);
  x.collapse(true);
  x.update('ai', failed('Caiu.'));
  assert.equal(x.collapsed, true); // the same error does not insist
});

test('pages that show the same installation are told, until they leave', () => {
  const x = make();
  x.add({ id: 'ai', name: 'IA local' });
  const seen = [];
  const off = x.watch('ai', s => seen.push(s.state));
  x.update('ai', { state: 'missing' });
  off();
  x.update('ai', busy());
  assert.deepEqual(seen, ['missing']);
});

test('storage turned off or with rubbish does not stop anything', () => {
  const off = { getItem() { throw new Error('off'); }, setItem() { throw new Error('off'); } };
  for (const storage of [off, memory({ installs: '{"seen":7' }), memory({ installs: '"x"' })]) {
    const x = make(storage);
    x.add({ id: 'ai', name: 'IA local' });
    x.update('ai', busy());
    assert.deepEqual(phases(x), [['ai', 'busy']]);
  }
});

test('percentage only when there is a real number', () => {
  const view = more => installView({ phase: 'busy', at: 0, ...busy(more) }, 0);
  assert.equal(view().percent, 25);
  assert.equal(view({ percent: 0 }).percent, 0);
  assert.equal(view({ percent: 140 }).percent, 100);
  for (const percent of [null, undefined, NaN, '40']) assert.equal(view({ percent }).percent, null);
});

test('step, stage and time passed', () => {
  const e = { phase: 'busy', at: 1000, ...busy({ step: 'Baixando o Ollama', stage: 1, stages: 2, elapsed: 70 }) };
  assert.equal(installView(e, 6000).text, 'Etapa 1 de 2: Baixando o Ollama');
  assert.equal(installView(e, 6000).time, '1:15'); // goes on between two answers
  assert.equal(installView({ ...e, stage: null, elapsed: undefined }, 6000).text, 'Baixando o Ollama');
  assert.equal(installView({ ...e, elapsed: undefined }, 6000).time, '');
  assert.equal(timeText(5), '0:05');
  assert.equal(timeText(3723), '1:02:03');
});

test('how it ended', () => {
  assert.deepEqual(installView({ phase: 'done' }, 0), { cls: 'done', text: 'Pronto', percent: null, time: '', retry: false, close: true });
  const e = installView({ phase: 'error', error: 'Caiu.', retry: async () => {} }, 0);
  assert.deepEqual([e.text, e.retry, e.close], ['Caiu.', true, true]);
  assert.equal(installView({ phase: 'error', error: 'Caiu.' }, 0).retry, false);
  assert.equal(installView({ phase: 'error' }, 0).text, 'A instalação não deu certo.');
});

test('collapsed, it still says what matters in one line', () => {
  const e = more => ({ phase: 'busy', name: 'IA local', at: 0, ...busy(more) });
  assert.equal(summary([e()]), 'IA local: 25%');
  assert.equal(summary([e({ percent: null })]), 'IA local: instalando');
  assert.equal(summary([e(), e()]), '2 instalações em andamento');
  assert.equal(summary([e(), { phase: 'error', name: 'Vozes' }]), 'Vozes: erro');
  assert.equal(summary([{ phase: 'done', name: 'Vozes' }]), 'Vozes: pronto');
});

test('libraries of an agent, in the format of the popup', () => {
  assert.deepEqual(libsState({ state: 'running', step: 'Criando o ambiente', elapsed: 4 }),
    { state: 'installing', step: 'Criando o ambiente', percent: null, error: null, elapsed: 4 });
  assert.equal(libsState({ state: 'none' }).state, 'ready');
  assert.equal(libsState({ state: 'needed' }).state, 'needed');
  const output = 'Collecting x\nERROR: No matching distribution found for x\n\nNão deu certo: terminou com o código 1\n';
  assert.match(libsState({ state: 'error', output }).error, /No matching distribution found for x/);
  assert.match(libsState({ state: 'error', output: '\nNão deu certo: disco cheio\n' }).error, /disco cheio/);
  assert.ok(libsState({ state: 'error', output: '' }).error);
});
