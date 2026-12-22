// Run: node --test frontend/tests/office.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildMap, findPath, isFree } from '../static/js/office-map.js';
import { Office, bubbleText, lastUsefulLine, poseOf } from '../static/js/office-sim.js';
import { COLORS, OPTIONS, lookFor, paintCharacter, randomLook, seededRandom } from '../static/js/office-sprites.js';

const agent = (id, status = 'stopped', extra = {}) =>
  ({ id, status, started_at: '2026-12-21T10:00:00', stopped_at: '2026-12-21T10:05:00', exit_code: 0, ...extra });
const crowd = (n, status) => Array.from({ length: n }, (_, i) => agent(`a${i}`, status));

test('every desk and leisure spot can be reached, whatever the number of agents', () => {
  for (const n of [0, 1, 3, 7, 12, 30]) {
    const map = buildMap(n);
    assert.ok(map.desks.length >= n, `${n} agentes`);
    assert.equal(new Set(map.items.map(i => `${i.x},${i.y}`)).size, map.items.length, 'móveis sobrepostos');
    for (const t of [...map.desks, ...map.spots]) {
      assert.ok(t.x >= 0 && t.y >= 0 && t.x < map.w && t.y < map.h);
      assert.ok(t.sit || t.index !== undefined || isFree(map, t.x, t.y), `lugar ocupado: ${JSON.stringify(t)}`);
      assert.ok(findPath(map, { x: 0, y: 1 }, t), `sem caminho: ${JSON.stringify(t)}`);
    }
  }
});

test('running and crashed agents go to their own desk; stopped ones never stay there', () => {
  const office = new Office({ rng: seededRandom('x') });
  office.sync([agent('a', 'running'), agent('b', 'crashed'), agent('c')]);
  for (let i = 0; i < 600; i++) office.tick(0.05);
  const [a, b, c] = ['a', 'b', 'c'].map(id => office.actors.get(id));
  assert.deepEqual([a.x, a.y], [office.map.desks[0].x, office.map.desks[0].y]);
  assert.deepEqual([b.x, b.y], [office.map.desks[1].x, office.map.desks[1].y]);
  assert.equal(poseOf(a).legs, 'sit');
  assert.equal(poseOf(b).mouth, 'sad');
  assert.equal(c.goal, 'rest');
});

test('an agent started in the middle of a walk reaches the desk without crossing furniture', () => {
  for (let seed = 0; seed < 25; seed++) {
    const office = new Office({ rng: seededRandom(`s${seed}`) });
    const list = [agent('a'), agent('b')];
    office.sync(list);
    const a = office.actors.get('a');
    const step = () => {
      office.tick(0.07);
      const ends = [a.desk, ...office.map.spots.filter(s => s.sit)];
      const tile = { x: Math.round(a.x), y: Math.round(a.y) };
      assert.ok(isFree(office.map, tile.x, tile.y) || ends.some(e => e.x === tile.x && e.y === tile.y),
        `dentro do móvel em ${tile.x},${tile.y}`);
    };
    for (let i = 0; i < 400 + seed * 9; i++) step();
    office.sync([agent('a', 'running'), list[1]]);
    for (let i = 0; i < 300; i++) step();
    assert.deepEqual([a.x, a.y, a.moving], [a.desk.x, a.desk.y, false]);
    office.sync(list);
    for (let i = 0; i < 100; i++) step();
    assert.equal(a.goal, 'rest');
  }
});

test('two resting agents never pick the same place, even in a crowd', () => {
  const office = new Office({ rng: seededRandom('crowd') });
  office.sync(crowd(30));
  for (let i = 0; i < 2000; i++) {
    office.tick(0.1);
    const places = [...office.actors.values()].filter(a => a.spot).map(a => `${a.spot.x},${a.spot.y}`);
    assert.equal(new Set(places).size, places.length);
  }
});

test('agents added and removed; reduced motion never walks', () => {
  const office = new Office({ rng: seededRandom('z'), still: true });
  office.sync(crowd(3));
  office.sync(crowd(8));
  assert.equal(office.actors.size, 8);
  office.sync(crowd(8, 'running'));
  for (const a of office.actors.values()) assert.deepEqual([a.moving, a.x], [false, a.desk.x]);
  office.sync([]);
  assert.equal(office.actors.size, 0);
});

test('last useful log line', () => {
  assert.equal(lastUsefulLine([]), '');
  assert.equal(lastUsefulLine(['[dashboard] 2026-12-21 iniciando: python x.py', '=======', '   ']), '');
  assert.equal(lastUsefulLine(['\x1b[32m[04:47:54] == Relatório\x1b[0m', '======', '[dashboard] fim']), 'Relatório');
  assert.equal(lastUsefulLine(['2026-12-21 10:00:01,123 - Lendo conta 1 de 3']), 'Lendo conta 1 de 3');
  assert.equal(lastUsefulLine(['Raptor.py: error: the following arguments are required: target']),
    'Raptor.py: error: the following arguments are required: target');
  assert.equal(lastUsefulLine(['x'.repeat(500)]).length, 160);
});

test('balloon: work comes from the log, rest tells how the last run ended', () => {
  const resting = { clock: 0, spot: { kind: 'coffee' } };
  assert.equal(bubbleText(agent('a', 'running'), null, 'Lendo e-mails'), 'Lendo e-mails');
  assert.match(bubbleText(agent('a', 'running'), null, ''), /sem mensagens/);
  assert.equal(bubbleText(agent('a', 'crashed', { exit_code: 2 }), null, ''), 'Parei com erro (código 2)');
  assert.match(bubbleText(agent('a'), resting, 'linha velha'), /^Terminei há /);
  assert.match(bubbleText(agent('a', 'stopped', { exit_code: 1 }), resting, ''), /^Parado há /);
  assert.equal(bubbleText(agent('a', 'stopped', { started_at: '' }), resting, ''), 'Ainda não fui iniciado');
  assert.equal(bubbleText(agent('a'), { ...resting, clock: 10 }, ''), 'Pausa para o café');
});

test('looks: fixed per agent, random on demand, broken values replaced', () => {
  assert.deepEqual(lookFor('abc'), lookFor('abc'));
  assert.notDeepEqual(lookFor('abc'), lookFor('abd'));
  const look = lookFor('abc', { hair: 'nao-existe', topColor: 'red', hat: 'coroa', skin: '#112233' });
  assert.deepEqual([look.hair, look.topColor, look.hat, look.skin],
    [lookFor('abc').hair, lookFor('abc').topColor, 'coroa', '#112233']);
  assert.deepEqual(lookFor('abc', 'lixo'), lookFor('abc'));
  assert.ok(new Set(Array.from({ length: 50 }, () => JSON.stringify(randomLook()))).size > 45);
});

test('every option and color changes the drawing', () => {
  const base = { skin: '#f5c9a1', hair: 'curto', hairColor: '#4a2f20', top: 'camiseta', topColor: '#5b8cff',
    bottom: 'calca', bottomColor: '#2a2f45', glasses: 'nenhum', hat: 'nenhum', accessory: 'nenhum', extraColor: '#ef4a5f' };
  const draw = look => paintCharacter(look).join();
  for (const [k, list] of Object.entries(OPTIONS)) {
    assert.equal(new Set(list.map(([v]) => draw({ ...base, [k]: v }))).size, list.length, k);
  }
  for (const [k, list] of Object.entries(COLORS)) {
    assert.equal(new Set(list.map(v => draw({ ...base, [k]: v }))).size, list.length, k);
  }
});
