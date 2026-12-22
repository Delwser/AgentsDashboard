// "Escritório" page: the agents as characters in a pixel-art office. The canvas
// shows the room; balloons and panels are normal HTML over it, so they can be
// read, focused and clicked.
import { api, officeApi } from './api.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { Furniture, Iso, WALL_H, drawRoom, project, themePalette } from './office-furniture.js';
import { LookEditor } from './office-look.js';
import { Office, bubbleText, lastUsefulLine, poseOf } from './office-sim.js';
import { CharacterSprites, ORIGIN_X, ORIGIN_Y, SPRITE_H, SPRITE_W, lookFor } from './office-sprites.js';
import { esc, statusLabel } from './util.js';

const FPS = 30;
const MARGIN = 10;     // room around the office, in art pixels
const HEAD = 34;       // height of a character, for the balloon
const MAX_SCALE = 4;
const MIN_SCALE = 1.5; // below this the stage scrolls instead of shrinking

export class OfficePage {
  /** agents(): current list; actionButtons(agent): HTML of the start/stop buttons. */
  constructor(root, { agents, loaded, actionButtons }) {
    this.root = root;
    this.getAgents = agents;
    this.isLoaded = loaded;
    this.actionButtons = actionButtons;
    this.saved = {};             // looks saved on the server, by agent id
    this.sprites = new Map();    // agent id -> CharacterSprites
    this.logs = new Map();       // agent id -> { run, offset, line, busy, done }
    this.bubbles = new Map();    // agent id -> { el, ... }
    this.selected = null;
    this.time = 0;
    this.dead = false;

    this.root.innerHTML = `
      <div class="page-office">
        <header class="of-head">
          <h1>Escritório</h1>
          <p class="of-count" data-count></p>
        </header>
        <div class="of-stage" data-stage>
          <div class="of-scene" data-scene>
            <canvas data-canvas aria-hidden="true"></canvas>
            <div class="of-bubbles" data-bubbles></div>
          </div>
        </div>
        <aside class="of-card" data-card hidden aria-label="Agente selecionado"></aside>
        <div class="of-empty" data-empty hidden>
          <h2>Escritório vazio</h2>
          <p>Cadastre um agente e ele ganha uma mesa aqui.</p>
          <button type="button" class="btn btn-primary" data-open-form>${icon('plus')} Novo agente</button>
        </div>
      </div>`;
    const $ = name => this.root.querySelector(`[data-${name}]`);
    this.el = this.root.querySelector('.page-office');
    this.stage = $('stage');
    this.scene = $('scene');
    this.canvas = $('canvas');
    this.layer = $('bubbles');
    this.card = $('card');
    this.empty = $('empty');
    this.count = $('count');

    this.art = document.createElement('canvas'); // the office at its real pixel size
    this.room = document.createElement('canvas');
    this.reduced = matchMedia('(prefers-reduced-motion: reduce)');
    this.editor = new LookEditor(this.el, { onSave: (id, look) => this._saveLook(id, look) });

    this.still = this._isStill();
    this.office = new Office({ still: this.still });

    this.el.addEventListener('click', e => this._onClick(e));
    this.canvas.addEventListener('mousemove', e => {
      this.canvas.style.cursor = this._hit(e) ? 'pointer' : '';
    });
    this.el.addEventListener('keydown', e => {
      if (e.key === 'Escape' && this.selected && !this.editor.isOpen) this._select(null);
    });
    this._onAppearance = () => this._restyle();
    window.addEventListener('appearancechange', this._onAppearance);
    this.reduced.addEventListener('change', this._onAppearance);
    this.resizer = new ResizeObserver(() => this._fit());
    this.resizer.observe(this.stage);

    this._restyle();
    this.onAgents(this.getAgents());
    officeApi.looks().then(({ looks }) => {
      if (this.dead) return;
      this.saved = looks || {};
      this.sprites.clear();
      this._renderCard();
    }).catch(() => { /* an older server has no looks: the random ones stay */ });

    this.last = performance.now();
    this.frame = requestAnimationFrame(t => this._loop(t));
  }

  destroy() {
    this.dead = true;
    cancelAnimationFrame(this.frame);
    this.resizer.disconnect();
    window.removeEventListener('appearancechange', this._onAppearance);
    this.reduced.removeEventListener('change', this._onAppearance);
    this.editor.destroy();
  }

  // ── Data ────────────────────────────────────────────────────────────────────
  /** Called on every live update of the agents. */
  onAgents(agents) {
    this.agents = new Map(agents.map(a => [a.id, a]));
    this.empty.hidden = !this.isLoaded() || agents.length > 0;
    const before = this.office.map;
    this.office.sync(agents);
    if (this.office.map !== before || !this.sceneW) this._layout();

    const n = s => agents.filter(a => a.status === s).length;
    const counts = { running: n('running'), stopped: n('stopped'), crashed: n('crashed') };
    const text = [`${counts.running} trabalhando`, `${counts.stopped} de folga`];
    if (counts.crashed) text.push(`${counts.crashed} com erro`);
    this.count.textContent = agents.length ? text.join(' · ') : '';
    if (JSON.stringify(counts) !== JSON.stringify(this.counts)) { this.counts = counts; this._paintRoom(); }

    for (const id of this.bubbles.keys()) {
      if (this.agents.has(id)) continue;
      this.bubbles.get(id).el.remove();
      this.bubbles.delete(id);
      this.sprites.delete(id);
      this.logs.delete(id);
    }
    if (this.selected && !this.agents.has(this.selected)) this._select(null);
    for (const a of agents) this._readLog(a);
    this._renderCard();
  }

  /** Keeps the last useful log line of the agents that need one in the balloon. */
  async _readLog(agent) {
    if (agent.status === 'stopped') return;
    const run = `${agent.started_at}|${agent.status}`;
    let log = this.logs.get(agent.id);
    if (!log || log.run !== run) this.logs.set(agent.id, (log = { run, offset: 0, line: '', busy: false, done: false }));
    if (log.busy || log.done) return;
    log.busy = true;
    try {
      const res = await api.logs(agent.id, log.offset);
      const line = lastUsefulLine(res.lines);
      if (line || res.reset) log.line = line;
      log.offset = res.offset;
      log.done = agent.status === 'crashed'; // it won't write anything else
    } catch { /* server restarting: the next update tries again */ } finally {
      log.busy = false;
    }
  }

  _spritesOf(id) {
    let s = this.sprites.get(id);
    if (!s) this.sprites.set(id, (s = new CharacterSprites(lookFor(id, this.saved[id]))));
    return s;
  }

  async _saveLook(id, look) {
    try {
      this.saved[id] = await officeApi.saveLook(id, look);
    } catch (err) {
      const old = err.status === 405; // the running server has no such route yet
      toast(old ? 'Reinicie o painel (start.bat) para poder salvar os visuais' : err.message, 'error');
      return false;
    }
    this.sprites.delete(id);
    this._renderCard();
    toast(`Visual de ${this.agents.get(id)?.name || 'agente'} salvo`, 'success');
    return true;
  }

  // ── Selection ───────────────────────────────────────────────────────────────
  _onClick(e) {
    const bubble = e.target.closest('[data-bubble]');
    if (bubble) return this._select(bubble.dataset.bubble);
    if (e.target.closest('[data-card-close]')) return this._select(null);
    if (e.target.closest('[data-look]')) {
      const a = this.agents.get(this.selected);
      if (a) this.editor.open(a, lookFor(a.id, this.saved[a.id]));
      return;
    }
    if (e.target === this.canvas) this._select(this._hit(e));
  }

  /** Agent under the mouse, the front-most one first. */
  _hit(e) {
    const r = this.canvas.getBoundingClientRect();
    const x = (e.clientX - r.left) / this.scale, y = (e.clientY - r.top) / this.scale;
    for (const a of this._sorted().reverse()) {
      const p = this._feet(a);
      if (Math.abs(x - p.x) <= 10 && y <= p.y + 3 && y >= p.y - HEAD) return a.id;
    }
    return null;
  }

  _select(id) {
    this.selected = id;
    this._renderCard();
  }

  _renderCard() {
    const a = this.agents.get(this.selected);
    this.card.hidden = !a;
    for (const [id, b] of this.bubbles) b.el.setAttribute('aria-pressed', String(id === this.selected));
    if (!a) { this.cardHTML = ''; return; }
    const html = `
      <div class="of-card-head">
        <canvas class="of-portrait" width="22" height="22" data-portrait aria-hidden="true"></canvas>
        <div>
          <h2>${esc(a.name)}</h2>
          <span class="pill pill-${a.status}">${statusLabel(a.status)}</span>
        </div>
        <button type="button" class="btn btn-icon btn-ghost btn-sm" data-card-close aria-label="Fechar">${icon('x', 15)}</button>
      </div>
      ${a.description ? `<p class="of-card-desc">${esc(a.description)}</p>` : ''}
      <div class="of-card-actions">${this.actionButtons(a)}</div>
      <div class="of-card-actions">
        <a class="btn btn-sm" href="#/agent/${a.id}">${icon('terminal', 14)} Ver log</a>
        <button type="button" class="btn btn-sm" data-look>${icon('palette', 14)} Personalizar</button>
      </div>`;
    if (html !== this.cardHTML) { this.card.innerHTML = html; this.cardHTML = html; }
    const ctx = this.card.querySelector('[data-portrait]').getContext('2d');
    ctx.clearRect(0, 0, 22, 22);
    ctx.drawImage(this._spritesOf(a.id).get({}), 11 - ORIGIN_X, 33 - ORIGIN_Y);
  }

  // ── Layout and theme ────────────────────────────────────────────────────────
  _isStill() {
    return this.reduced.matches || window.Appearance?.load().motion === false;
  }

  _restyle() {
    this.pal = themePalette();
    this.furniture = new Furniture(this.pal);
    const still = this._isStill();
    if (still !== this.still) {
      this.still = still;
      this.office = new Office({ still });
      this.office.sync(this.getAgents());
      this._layout();
    }
    this._paintRoom();
  }

  /** The floor plan changed: new picture size and drawing order. */
  _layout() {
    const { w, h } = this.office.map;
    this.sceneW = (w + h) * 16 + MARGIN * 2;
    this.sceneH = (w + h) * 8 + WALL_H + 8 + MARGIN * 2;
    this.ox = h * 16 + MARGIN;
    this.oy = WALL_H + MARGIN;
    for (const c of [this.art, this.room]) { c.width = this.sceneW; c.height = this.sceneH; }
    // Seats go under whoever sits on them
    const seat = t => (t === 'chair' || t === 'sofa' || t === 'puff' ? 0.4 : 0);
    this.items = this.office.map.items.map(item => ({ item, depth: item.x + item.y - seat(item.type) }));
    this._paintRoom();
    this._fit();
  }

  _paintRoom() {
    if (!this.sceneW || !this.counts) return;
    const ctx = this.room.getContext('2d');
    ctx.clearRect(0, 0, this.sceneW, this.sceneH);
    drawRoom(new Iso(ctx, this.ox, this.oy), this.office.map, this.pal, this.counts);
    this.roomMinute = new Date().getMinutes();
  }

  _fit() {
    const { clientWidth: w, clientHeight: h } = this.stage;
    if (!w || !h || !this.sceneW) return;
    this.scale = Math.max(MIN_SCALE, Math.min(MAX_SCALE, w / this.sceneW, h / this.sceneH));
    // Enlarged by a whole number (crisp pixels), then CSS brings it to the exact size.
    const zoom = Math.ceil(this.scale * (window.devicePixelRatio || 1) - 0.01);
    this.canvas.width = this.sceneW * zoom;
    this.canvas.height = this.sceneH * zoom;
    this.scene.style.width = `${this.sceneW * this.scale}px`;
    this.scene.style.height = `${this.sceneH * this.scale}px`;
    this._draw();
  }

  // ── Frame ───────────────────────────────────────────────────────────────────
  _loop(now) {
    if (this.dead) return;
    this.frame = requestAnimationFrame(t => this._loop(t));
    const dt = (now - this.last) / 1000;
    if (dt < 1 / FPS - 0.004) return;
    this.last = now;
    this.time += Math.min(dt, 0.1);
    this.office.tick(Math.min(dt, 0.1)); // a tab left in the background doesn't fast-forward
    if (new Date().getMinutes() !== this.roomMinute) this._paintRoom(); // clock and sky
    this._draw();
  }

  _sorted() {
    return [...this.office.actors.values()].sort((a, b) => (a.x + a.y) - (b.x + b.y));
  }

  _feet(actor) {
    const [x, y] = project(actor.x + 0.5, actor.y + 0.5);
    return { x: Math.round(x + this.ox), y: Math.round(y + this.oy) + 2 };
  }

  _draw() {
    if (!this.sceneW || !this.scale) return;
    const ctx = this.art.getContext('2d');
    ctx.clearRect(0, 0, this.sceneW, this.sceneH);
    ctx.drawImage(this.room, 0, 0);

    const list = this.items.map(i => ({ depth: i.depth, item: i.item }));
    for (const a of this.office.actors.values()) list.push({ depth: a.x + a.y + 0.05, actor: a });
    list.sort((a, b) => a.depth - b.depth);

    const deskState = new Map();
    for (const a of this.office.actors.values()) {
      if (a.goal === 'desk') deskState.set(a.desk.index, a.status === 'crashed' ? 'error' : a.moving ? 'off' : 'on');
    }
    for (const { item, actor } of list) {
      if (actor) { this._drawActor(ctx, actor); continue; }
      const state = item.type === 'desk' ? deskState.get(item.index) || 'off' : '';
      this.furniture.draw(ctx, this.ox, this.oy, item, state);
      this.furniture.animate(ctx, this.ox, this.oy, item, state, this.time, this.still);
    }

    const out = this.canvas.getContext('2d');
    out.imageSmoothingEnabled = false;
    out.clearRect(0, 0, this.canvas.width, this.canvas.height);
    out.drawImage(this.art, 0, 0, this.canvas.width, this.canvas.height);
    this._placeBubbles();
  }

  _drawActor(ctx, actor) {
    const { x, y } = this._feet(actor);
    const pose = poseOf(actor, this.still);
    ctx.save();
    ctx.globalAlpha = 0.28;
    ctx.fillStyle = '#05030d';
    ctx.fillRect(x - 6, y - 2, 12, 3);
    ctx.fillRect(x - 4, y - 3, 8, 5);
    ctx.restore();
    if (actor.id === this.selected) {
      ctx.fillStyle = this.pal.accent;
      const s = 1 + (this.still ? 0 : Math.floor(this.time * 2) % 2);
      for (const [cx, cy, dx, dy] of [[-10, -6, 1, 1], [9, -6, -1, 1], [-10, 3, 1, -1], [9, 3, -1, -1]]) {
        const px = x + cx + Math.sign(cx) * s, py = y + cy + (cy < 0 ? -s : s);
        ctx.fillRect(px, py, 1, 1);
        ctx.fillRect(px + dx, py, 1, 1); ctx.fillRect(px + 2 * dx, py, 1, 1); ctx.fillRect(px, py + dy, 1, 1);
      }
    }
    ctx.drawImage(this._spritesOf(actor.id).get(pose), 0, 0, SPRITE_W, SPRITE_H, x - ORIGIN_X, y - ORIGIN_Y, SPRITE_W, SPRITE_H);
    if (pose.eyes === 'closed' && actor.spot?.kind === 'sofa' && actor.since > 6) this._drawSleep(ctx, x, y);
  }

  _drawSleep(ctx, x, y) {
    ctx.save();
    ctx.fillStyle = this.pal.light ? '#3d4a78' : '#e8e6f5';
    for (let i = 0; i < 2; i++) {
      const p = this.still ? 0.3 + i * 0.4 : (this.time * 0.35 + i * 0.5) % 1;
      const zx = x + 8 + Math.round(p * 6), zy = y - 26 - Math.round(p * 10);
      ctx.globalAlpha = 1 - p;
      ctx.fillRect(zx, zy, 3, 1); ctx.fillRect(zx + 1, zy + 1, 1, 1); ctx.fillRect(zx, zy + 2, 3, 1);
    }
    ctx.restore();
  }

  // ── Balloons ────────────────────────────────────────────────────────────────
  _bubbleOf(id) {
    let b = this.bubbles.get(id);
    if (!b) {
      const el = document.createElement('button');
      el.type = 'button';
      el.className = 'of-bubble';
      el.dataset.bubble = id;
      el.setAttribute('aria-pressed', String(id === this.selected));
      el.innerHTML = '<strong></strong><span></span>';
      this.layer.appendChild(el);
      this.bubbles.set(id, (b = { el, key: '', w: 0, h: 0, lift: 0 }));
    }
    return b;
  }

  _placeBubbles() {
    const width = this.sceneW * this.scale;
    const placed = [];
    // Nearest to the viewer first: they keep their place, the ones behind move up
    for (const actor of this._sorted().reverse()) {
      const agent = this.agents.get(actor.id);
      if (!agent) continue;
      const b = this._bubbleOf(actor.id);
      const text = bubbleText(agent, actor, this.logs.get(agent.id)?.line || '');
      const key = `${agent.status}|${agent.name}|${text}`;
      if (key !== b.key) {
        b.key = key;
        b.el.dataset.status = agent.status;
        b.el.firstChild.textContent = agent.name;
        b.el.lastChild.textContent = text;
        b.el.title = agent.status === 'stopped' ? '' : text;
        b.w = b.el.offsetWidth;
        b.h = b.el.offsetHeight;
      }
      const feet = this._feet(actor);
      const cx = feet.x * this.scale;
      const left = Math.max(4, Math.min(width - b.w - 4, cx - b.w / 2));
      const top = (feet.y - HEAD) * this.scale - b.h - 10;

      let lift = 0;
      for (let again = true, i = 0; again && i < 40; i++) {
        again = false;
        for (const o of placed) {
          const y = top - lift;
          if (left < o.left + o.w + 8 && o.left < left + b.w + 8 && y < o.top + o.h + 8 && o.top < y + b.h + 8) {
            lift = top - (o.top - b.h - 9);
            again = true;
          }
        }
      }
      b.lift += (lift - b.lift) * (this.still ? 1 : 0.25); // slides instead of jumping
      placed.push({ left, top: top - lift, w: b.w, h: b.h });
      b.el.style.transform = `translate(${Math.round(left)}px, ${Math.round(top - b.lift)}px)`;
      b.el.style.setProperty('--tail', `${Math.round(Math.max(12, Math.min(b.w - 12, cx - left)))}px`);
    }
  }
}
