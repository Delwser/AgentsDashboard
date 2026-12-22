// What each character of the "Escritório" page is doing: walking, working at the
// desk, resting. Follows the agents' real status. No DOM here (see frontend/tests).
import { buildMap, findPath, isFree } from './office-map.js';
import { fmtAgo } from './util.js';

const WALK_SPEED = 1.5; // tiles per second
const HURRY_SPEED = 3;  // going to the desk to work

const LEISURE = {
  coffee: 'Pausa para o café',
  water: 'Bebendo uma água',
  sofa: 'Descansando no sofá',
  puff: 'De boa no puff',
  book: 'Lendo um livro',
  arcade: 'Jogando fliperama',
  window: 'Olhando pela janela',
  plant: 'Cuidando da planta',
  walk: 'Dando uma volta',
};

// ── Balloon text ──────────────────────────────────────────────────────────────
const ANSI = /\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[@-Z\\-_])/g;
const TIME_PREFIX = /^\[?(?:\d{4}-\d\d-\d\d[T ])?\d\d:\d\d(?::\d\d)?(?:[.,]\d+)?\]?\s*(?:[-|]\s*)?/;

/** Last log line worth reading: no colors, separators, timestamps or panel notes. */
export function lastUsefulLine(lines) {
  for (let i = lines.length - 1; i >= 0; i--) {
    let text = String(lines[i]).replace(ANSI, '').trim();
    if (!text || text.startsWith('[dashboard]')) continue;
    text = text.replace(TIME_PREFIX, '').replace(/^[=\-*#>\s]{2,}|[=\-*#\s]{2,}$/g, '').trim();
    if (!/[\p{L}\p{N}]/u.test(text)) continue;
    return text.length > 160 ? `${text.slice(0, 159)}…` : text;
  }
  return '';
}

function stoppedText(agent) {
  if (!agent.started_at) return 'Ainda não fui iniciado';
  const done = agent.exit_code === 0 ? 'Terminei' : 'Parado';
  return agent.stopped_at ? `${done} ${fmtAgo(agent.stopped_at)}` : done;
}

/** Text of the balloon: work and errors always come from the log. */
export function bubbleText(agent, actor, line) {
  if (agent.status === 'running') return line || 'Trabalhando… ainda sem mensagens no log';
  if (agent.status === 'crashed') {
    return line || `Parei com erro${agent.exit_code != null ? ` (código ${agent.exit_code})` : ''}`;
  }
  // Resting: status for 8 s, then the pastime for 6 s
  const showPastime = actor && actor.spot && (actor.clock % 14) > 8;
  return showPastime ? LEISURE[actor.moving ? 'walk' : actor.spot.kind] : stoppedText(agent);
}

// ── Simulation ────────────────────────────────────────────────────────────────
export class Office {
  /** still = nobody walks: characters appear at their places (reduced motion). */
  constructor({ rng = Math.random, still = false } = {}) {
    this.rng = rng;
    this.still = still;
    this.map = buildMap(0);
    this.actors = new Map();
  }

  /** Matches the characters to the agents: who exists, and who must be at the desk. */
  sync(agents) {
    const size = m => `${m.cols}x${m.rows}`;
    const map = buildMap(agents.length);
    if (size(map) !== size(this.map)) {
      this.map = map;
      this.actors.clear(); // the furniture moved: everyone is placed again
    }
    const ids = new Set(agents.map(a => a.id));
    for (const id of this.actors.keys()) if (!ids.has(id)) this.actors.delete(id);

    agents.forEach((agent, i) => {
      const desk = this.map.desks[i];
      let actor = this.actors.get(agent.id);
      const atDesk = agent.status !== 'stopped';
      if (!actor) {
        actor = { id: agent.id, x: desk.x, y: desk.y, dir: '+x', path: [], moving: false,
          goal: '', spot: null, rest: 0, since: 0, clock: this.rng() * 14, step: this.rng() * 4 };
        this.actors.set(agent.id, actor);
        actor.desk = desk;
        if (!atDesk) this._rest(actor, true);
      }
      if (actor.desk !== desk) { actor.desk = desk; if (actor.goal === 'desk') actor.goal = ''; }
      actor.status = agent.status;
      if (atDesk && actor.goal !== 'desk') {
        actor.goal = 'desk';
        actor.spot = null;
        this._go(actor, desk);
      } else if (!atDesk && actor.goal === 'desk') {
        this._rest(actor);
      }
    });
  }

  tick(dt) {
    for (const a of this.actors.values()) {
      a.clock += dt;
      a.since += dt;
      if (a.path.length) this._walk(a, dt);
      else if (a.goal === 'rest' && (a.rest -= dt) <= 0) this._rest(a);
    }
  }

  /** Picks the next leisure spot (or a stroll) and heads there. */
  _rest(actor, place = false) {
    const taken = new Set();
    for (const o of this.actors.values()) if (o !== actor && o.spot) taken.add(`${o.spot.x},${o.spot.y}`);
    const free = this.map.spots.filter(s => s !== actor.spot && !taken.has(`${s.x},${s.y}`));

    let spot = null;
    if (free.length && this.rng() < 0.8) spot = free[Math.floor(this.rng() * free.length)];
    for (let i = 0; !spot && i < 60; i++) {
      const x = Math.floor(this.rng() * this.map.w), y = Math.floor(this.rng() * this.map.h);
      if (isFree(this.map, x, y) && !taken.has(`${x},${y}`)) {
        spot = { kind: 'walk', x, y, dir: this.rng() < 0.5 ? '+x' : '+y' };
      }
    }
    if (!spot) { actor.rest = 5; actor.goal = 'rest'; return; }

    actor.goal = 'rest';
    actor.spot = spot;
    // Without walking, changing places is a jump: do it rarely.
    actor.rest = this.still ? 40 + this.rng() * 40 : spot.kind === 'walk' ? 2 + this.rng() * 3 : 10 + this.rng() * 16;
    this._go(actor, spot, place);
  }

  _go(actor, target, place = false) {
    // Mid-step, finish reaching the next tile first: no cutting through furniture.
    const from = actor.path[0] || { x: Math.round(actor.x), y: Math.round(actor.y) };
    const path = place || this.still ? null : findPath(this.map, from, target);
    if (!path) {
      Object.assign(actor, { x: target.x, y: target.y, path: [] });
      this._arrive(actor);
      return;
    }
    actor.path = actor.path.length ? [from, ...path] : path;
    actor.moving = actor.path.length > 0;
    if (!actor.moving) this._arrive(actor);
  }

  _walk(a, dt) {
    let left = dt * (a.goal === 'desk' ? HURRY_SPEED : WALK_SPEED);
    a.step += left * 3.2;
    while (left > 0 && a.path.length) {
      const next = a.path[0];
      const dx = next.x - a.x, dy = next.y - a.y;
      const dist = Math.abs(dx) + Math.abs(dy);
      if (dist > 0) a.dir = Math.abs(dx) >= Math.abs(dy) ? (dx > 0 ? '+x' : '-x') : (dy > 0 ? '+y' : '-y');
      if (dist <= left) {
        a.x = next.x; a.y = next.y;
        a.path.shift();
        left -= dist;
      } else {
        a.x += (dx / dist) * left;
        a.y += (dy / dist) * left;
        left = 0;
      }
    }
    if (!a.path.length) this._arrive(a);
  }

  _arrive(a) {
    a.moving = false;
    a.since = 0;
    a.dir = a.goal === 'desk' ? '+x' : a.spot?.dir || '+x';
  }
}

/** Sprite pose of a character right now. */
export function poseOf(actor, still = false) {
  const { clock, since, status } = actor;
  const slow = still ? 0 : Math.floor(clock * 1.6) % 2;
  const face = dir => ({ view: dir[0] === '+' ? 'front' : 'back', flip: dir === '+y' || dir === '-x' });
  const blink = !still && clock % 3.7 < 0.14 ? 'closed' : 'open';
  const pose = { ...face(actor.dir), legs: 'stand', arms: 'down', eyes: blink, mouth: 'smile', bob: slow };

  if (actor.moving) {
    const f = Math.floor(actor.step) % 4;
    return { ...pose, bob: f % 2 ? -1 : 0, legs: f === 1 ? 'walk1' : f === 3 ? 'walk2' : 'stand',
      arms: f === 1 ? 'swing1' : f === 3 ? 'swing2' : 'down',
      mouth: status === 'crashed' ? 'sad' : 'smile' };
  }
  if (actor.goal === 'desk') {
    if (status === 'crashed') return { ...pose, legs: 'sit', bob: 0, mouth: 'sad', arms: still || clock % 1 < 0.5 ? 'head1' : 'head2' };
    // Types in bursts, with short pauses to think
    const typing = clock % 6 < 5;
    return { ...pose, legs: 'sit', bob: 0, mouth: 'flat',
      arms: !still && typing && Math.floor(clock * 7) % 2 ? 'type2' : 'type1' };
  }
  switch (actor.spot?.kind) {
    case 'sofa': return { ...pose, legs: 'sit', bob: 0, eyes: since > 6 ? 'closed' : pose.eyes };
    case 'puff': return { ...pose, legs: 'sit', bob: 0, arms: 'book' };
    case 'arcade': return { ...pose, arms: !still && Math.floor(clock * 6) % 2 ? 'game2' : 'game1' };
    // First at the counter or shelf, then turns around with the mug or book
    case 'coffee': case 'water':
      return since < 2.5 && !still ? pose : { ...pose, ...face('+x'), arms: clock % 5 < 1.2 ? 'sip' : 'mug' };
    case 'book':
      return since < 2 && !still ? pose : { ...pose, ...face('+y'), arms: 'book' };
    default: return pose;
  }
}
