// Isometric pixel art of the "Escritório" page: room and furniture, drawn by
// code with the colors of the current theme. Edges are filled row by row (no
// anti-aliasing), so everything stays crisp when the canvas is scaled up.
import { darker, lighter, mix } from './office-sprites.js';

export const TILE_W = 32;
export const TILE_H = 16;
export const WALL_H = 54;

/** Tile position → pixel position (before the scene offset). */
export const project = (x, y, z = 0) => [(x - y) * TILE_W / 2, (x + y) * TILE_H / 2 - z];

// ── Theme colors ──────────────────────────────────────────────────────────────
/** Reads the theme's CSS variables as #rrggbb, whatever notation they use. */
function cssColors(names) {
  const c = document.createElement('canvas');
  c.width = c.height = 1;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  const probe = document.createElement('i');
  document.body.appendChild(probe);
  const out = {};
  for (const n of names) {
    probe.style.color = `var(--${n})`;
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = getComputedStyle(probe).color;
    ctx.fillRect(0, 0, 1, 1);
    const d = ctx.getImageData(0, 0, 1, 1).data;
    out[n] = '#' + [d[0], d[1], d[2]].map(v => v.toString(16).padStart(2, '0')).join('');
  }
  probe.remove();
  return out;
}

export function themePalette() {
  const c = cssColors(['bg', 'surface', 'surface-2', 'surface-3', 'border-strong', 'text', 'accent', 'hot', 'ok', 'warn', 'err']);
  const light = parseInt(c.bg.slice(1, 3), 16) > 128;
  const base = light ? mix(c['surface-3'], '#8d97b0', 0.25) : mix(c['surface-3'], c.text, 0.1);
  const tint = (color, t = 0.3) => mix(color, base, t);
  return {
    light, accent: c.accent, hot: c.hot, ok: c.ok, warn: c.warn, err: c.err,
    floorA: light ? '#dfe3ec' : mix(c['surface-2'], c.text, 0.05),
    floorB: light ? '#d3d8e4' : mix(c['surface-2'], c.text, 0.095),
    slab: light ? '#aab2c4' : darker(c['surface-2'], 0.45),
    wallL: light ? '#eef0f6' : mix(c['surface-3'], c.text, 0.06),
    wallR: light ? '#e2e6ef' : c['surface-3'],
    wallTop: light ? '#b9c1d2' : mix(c['surface-3'], c.text, 0.28),
    wood: tint('#b9794a'), woodD: tint('#7d4c30'), metal: tint('#8f98b3'), dark: '#1d1830',
    fabric: tint(c.hot, 0.35), fabric2: tint(c.accent, 0.4), chair: light ? '#6f7aa6' : '#7480b8',
    rugA: mix(c.accent, base, 0.62), rugB: mix(c.accent, base, 0.78),
    leaf: tint('#3fae6a', 0.15), leafD: tint('#246b47', 0.15), pot: tint('#d07a4b', 0.2),
    paper: '#eef0f6', glass: '#bfe6ff',
  };
}

// ── Drawing primitives ────────────────────────────────────────────────────────
export class Iso {
  constructor(ctx, ox = 0, oy = 0) {
    this.ctx = ctx;
    this.ox = ox;
    this.oy = oy;
  }

  /** Fills a polygon given in pixels, one row at a time. */
  poly(points, color) {
    const { ctx } = this;
    const p = points.map(([x, y]) => [x + this.ox, y + this.oy]);
    const ys = p.map(q => q[1]);
    ctx.fillStyle = color;
    for (let y = Math.floor(Math.min(...ys)); y < Math.ceil(Math.max(...ys)); y++) {
      const mid = y + 0.5;
      const xs = [];
      for (let i = 0; i < p.length; i++) {
        const [x1, y1] = p[i], [x2, y2] = p[(i + 1) % p.length];
        if ((y1 <= mid) !== (y2 <= mid)) xs.push(x1 + (mid - y1) * (x2 - x1) / (y2 - y1));
      }
      xs.sort((a, b) => a - b);
      for (let i = 0; i + 1 < xs.length; i += 2) {
        const a = Math.round(xs[i]), b = Math.round(xs[i + 1]);
        if (b > a) ctx.fillRect(a, y, b - a, 1);
      }
    }
  }

  /** Flat pixel rectangle at an offset from a tile position. */
  rect(x, y, z, dx, dy, w, h, color) {
    const [px, py] = project(x, y, z);
    this.ctx.fillStyle = color;
    this.ctx.fillRect(Math.round(px + this.ox + dx), Math.round(py + this.oy + dy), w, h);
  }

  floor(x, y, w, d, color, z = 0) {
    this.poly([project(x, y, z), project(x + w, y, z), project(x + w, y + d, z), project(x, y + d, z)], color);
  }

  /** Face looking down-right (plane at x) or down-left (plane at y). */
  faceX(x, y1, y2, z1, z2, color) {
    this.poly([project(x, y1, z2), project(x, y2, z2), project(x, y2, z1), project(x, y1, z1)], color);
  }

  faceY(y, x1, x2, z1, z2, color) {
    this.poly([project(x1, y, z2), project(x2, y, z2), project(x2, y, z1), project(x1, y, z1)], color);
  }

  /** Solid block: lit top, medium left face, dark right face. */
  box(x, y, w, d, h, z, color, top = lighter(color, 0.14)) {
    this.faceY(y + d, x, x + w, z, z + h, darker(color, 0.1));
    this.faceX(x + w, y, y + d, z, z + h, darker(color, 0.3));
    this.floor(x, y, w, d, top, z + h);
  }
}

// ── Room ──────────────────────────────────────────────────────────────────────
function skyColors(date) {
  const h = date.getHours() + date.getMinutes() / 60;
  if (h < 5 || h >= 19.5) return ['#141a3f', '#26306b', true];
  if (h < 7) return ['#4a4f8f', '#f0a582', false];
  if (h < 17) return ['#6fb8ee', '#c6e8fb', false];
  return ['#5b4a92', '#ff9a6b', false];
}

/** Floor, walls and what hangs on them. counts = { running, stopped, crashed }. */
export function drawRoom(iso, map, pal, counts, date = new Date()) {
  const { w, h } = map;

  // Slab under the floor
  iso.faceY(h, 0, w, -7, 0, pal.slab);
  iso.faceX(w, 0, h, -7, 0, darker(pal.slab, 0.25));

  for (let x = 0; x < w; x++) {
    for (let y = 0; y < h; y++) iso.floor(x, y, 1, 1, (x + y) % 2 ? pal.floorA : pal.floorB);
  }
  const r = map.rug;
  iso.floor(r.x - 0.25, r.y - 0.1, r.w + 0.5, r.h, pal.rugA);
  iso.floor(r.x, r.y + 0.15, r.w, r.h - 0.5, pal.rugB);
  iso.floor(r.x + 0.25, r.y + 0.4, r.w - 0.5, r.h - 1, pal.rugA);

  // Walls, skirting board and light strip
  iso.faceX(0, 0, h, 0, WALL_H, pal.wallL);
  iso.faceY(0, 0, w, 0, WALL_H, pal.wallR);
  iso.faceX(0, 0, h, 0, 4, darker(pal.wallL, 0.22));
  iso.faceY(0, 0, w, 0, 4, darker(pal.wallR, 0.22));
  iso.faceX(0, 0, h, WALL_H - 5, WALL_H - 3, pal.accent);
  iso.faceY(0, 0, w, WALL_H - 5, WALL_H - 3, pal.accent);
  iso.poly([project(0, 0, WALL_H), project(0, h, WALL_H), project(-0.25, h, WALL_H), project(-0.25, -0.25, WALL_H),
    project(w, -0.25, WALL_H), project(w, 0, WALL_H)], pal.wallTop);

  // Windows, one beside each row of desks, with the sky of the current hour
  const [skyTop, skyLow, night] = skyColors(date);
  for (let i = 0; i < map.rows; i++) {
    const y = 2.2 + i * 3;
    iso.faceX(0, y, y + 1.9, 14, 45, pal.wallTop);
    iso.faceX(0, y + 0.12, y + 1.78, 16, 43, skyTop);
    iso.faceX(0, y + 0.12, y + 1.78, 16, 29, mix(skyTop, skyLow, 0.5));
    iso.faceX(0, y + 0.12, y + 1.78, 16, 23, skyLow);
    const b = night ? '#0d1130' : mix(skyTop, '#2b3358', 0.6); // skyline
    [[0.12, 0.5, 25], [0.5, 0.8, 20], [0.95, 1.3, 28], [1.3, 1.78, 22]].forEach(([a, e, top], j) => {
      iso.faceX(0, y + a, y + e, 16, top, b);
      if (night) iso.rect(0, y + a + 0.15, 19, 0, 0, 1, 1, j % 2 ? '#ffd873' : '#ffb35c');
    });
    if (night) { iso.rect(0, y + 0.5, 39, 0, 0, 1, 1, '#ffffff'); iso.rect(0, y + 1.4, 37, 0, 0, 1, 1, '#cfd6ff'); }
    iso.faceX(0, y + 0.9, y + 1, 16, 43, pal.wallTop);
  }

  // Shelf with mugs over the coffee corner
  const L = map.lounge;
  iso.faceX(0, L + 0.1, L + 1.9, 34, 36, pal.woodD);
  [pal.hot, pal.accent, pal.paper, pal.warn].forEach((c, i) => iso.faceX(0, L + 0.25 + i * 0.42, L + 0.47 + i * 0.42, 36, 40, c));

  // Big screen: one bar per status, with the real counts
  const s = 5;
  iso.faceY(0, s, s + 2.7, 13, 44, pal.dark);
  iso.faceY(0, s + 0.12, s + 2.58, 15, 42, mix(pal.dark, pal.accent, 0.14));
  const max = Math.max(1, counts.running, counts.stopped, counts.crashed);
  [[counts.running, pal.ok], [counts.stopped, pal.accent], [counts.crashed, pal.err]].forEach(([n, color], i) => {
    const x = s + 0.35 + i * 0.72;
    iso.faceY(0, x, x + 0.5, 18, 19, color);
    if (n) iso.faceY(0, x, x + 0.5, 18, 21 + Math.round(17 * n / max), color);
  });

  // Clock, with the real time
  iso.faceY(0, 0.72, 1.6, 26, 41, pal.dark);
  iso.faceY(0, 0.82, 1.5, 28, 39, pal.paper);
  const [cx, cy] = project(1.16, 0, 34);
  const hand = (turn, len) => {
    for (let i = 0; i <= len; i++) {
      const u = Math.sin(turn * 2 * Math.PI) * i, v = -Math.cos(turn * 2 * Math.PI) * i;
      iso.ctx.fillStyle = pal.dark;
      iso.ctx.fillRect(Math.round(cx + iso.ox + u), Math.round(cy + iso.oy + v + u * 0.5), 1, 1);
    }
  };
  hand((date.getHours() % 12 + date.getMinutes() / 60) / 12, 2);
  hand(date.getMinutes() / 60, 4);
}

// ── Furniture ─────────────────────────────────────────────────────────────────
// Each function draws one tile of furniture at (0,0)-(1,1).
const DRAW = {
  desk(iso, pal, item) {
    const first = item.part === 'laptop';
    // Two-tile desk: this tile is one half of it
    const y0 = first ? 0.06 : 0, len = 0.94;
    const legY = first ? 0.1 : 0.82;
    iso.box(0.12, legY, 0.1, 0.1, 10, 0, pal.woodD);
    iso.box(0.8, legY, 0.1, 0.1, 10, 0, pal.woodD);
    if (!first) iso.box(0.16, 0.2, 0.66, 0.6, 9, 1, pal.wood); // drawers
    iso.box(0.06, y0, 0.88, len, 2, 10, pal.wood);
    if (first) {
      iso.box(0.2, 0.26, 0.36, 0.52, 1, 12, pal.metal);       // keyboard
      iso.box(0.58, 0.24, 0.07, 0.56, 9, 12, item.lid || pal.metal); // lid, seen from behind
      iso.faceX(0.65, 0.46, 0.58, 16, 18, item.led || pal.dark);
    } else {
      iso.box(0.2, 0.14, 0.4, 0.3, 1, 12, pal.paper);
      iso.box(0.24, 0.18, 0.36, 0.28, 1, 13, lighter(pal.paper, 0.4));
      iso.box(0.62, 0.6, 0.2, 0.2, 4, 12, [pal.hot, pal.accent, pal.warn, pal.ok][item.index % 4]); // mug
    }
  },
  chair(iso, pal) {
    iso.box(0.44, 0.44, 0.12, 0.12, 4, 0, pal.dark);
    iso.box(0.24, 0.24, 0.52, 0.52, 1, 0, pal.dark);
    iso.box(0.2, 0.18, 0.62, 0.64, 2, 4, pal.chair);
    iso.box(0.12, 0.18, 0.1, 0.64, 14, 6, pal.chair);
  },
  sofa(iso, pal, item) {
    iso.box(0, 0.02, 1, 0.24, 15, 0, pal.fabric);
    iso.box(0, 0.26, 1, 0.62, 6, 0, pal.fabric, lighter(pal.fabric, 0.22));
    iso.faceY(0.88, 0, 0.03, 0, 6, darker(pal.fabric, 0.35));
    if (item.end === 'left') iso.box(0, 0.1, 0.16, 0.78, 10, 0, pal.fabric);
    if (item.end === 'right') iso.box(0.84, 0.1, 0.16, 0.78, 10, 0, pal.fabric);
  },
  table(iso, pal) {
    iso.box(0.2, 0.2, 0.12, 0.12, 6, 0, pal.woodD);
    iso.box(0.7, 0.2, 0.12, 0.12, 6, 0, pal.woodD);
    iso.box(0.2, 0.7, 0.12, 0.12, 6, 0, pal.woodD);
    iso.box(0.7, 0.7, 0.12, 0.12, 6, 0, pal.woodD);
    iso.box(0.08, 0.08, 0.84, 0.84, 2, 6, pal.wood);
    iso.box(0.22, 0.3, 0.34, 0.24, 1, 8, pal.accent);
    iso.box(0.62, 0.58, 0.16, 0.16, 4, 8, pal.paper);
  },
  puff(iso, pal, item) {
    const c = item.variant ? pal.fabric2 : pal.fabric;
    iso.box(0.1, 0.1, 0.8, 0.8, 4, 0, c);
    iso.box(0.18, 0.18, 0.64, 0.64, 3, 4, c, lighter(c, 0.25));
  },
  counter(iso, pal, item) {
    iso.box(0.04, 0, 0.8, 1, 13, 0, pal.wood);
    iso.faceX(0.84, 0.08, 0.92, 2, 11, darker(pal.wood, 0.42));
    iso.faceX(0.84, 0.12, 0.88, 3, 10, darker(pal.wood, 0.26));
    iso.box(0, 0, 0.9, 1, 2, 13, pal.paper);
    if (item.variant === 'machine') {
      iso.box(0.12, 0.2, 0.5, 0.56, 15, 15, pal.dark);
      iso.faceX(0.62, 0.3, 0.66, 17, 23, pal.metal);
      iso.faceX(0.62, 0.3, 0.42, 26, 28, pal.err);
      iso.faceX(0.62, 0.5, 0.62, 26, 28, pal.ok);
    } else {
      iso.box(0.3, 0.14, 0.18, 0.18, 4, 15, pal.hot);
      iso.box(0.3, 0.44, 0.18, 0.18, 4, 15, pal.accent);
      iso.box(0.24, 0.7, 0.26, 0.2, 7, 15, pal.warn);
    }
  },
  cooler(iso, pal) {
    iso.box(0.2, 0.22, 0.54, 0.56, 18, 0, pal.paper);
    iso.faceX(0.74, 0.34, 0.66, 10, 14, pal.metal);
    iso.box(0.27, 0.3, 0.4, 0.4, 11, 18, pal.glass);
    iso.box(0.27, 0.3, 0.4, 0.4, 5, 18, '#5cb8f0');
  },
  shelf(iso, pal, item) {
    iso.box(0.02, 0.05, 0.96, 0.45, 38, 0, pal.woodD);
    const colors = [pal.hot, pal.accent, pal.warn, pal.ok, pal.paper, pal.err];
    for (let row = 0; row < 3; row++) {
      const z = 3 + row * 12;
      iso.faceY(0.5, 0.1, 0.9, z, z + 10, darker(pal.woodD, 0.5));
      for (let i = 0; i < 6; i++) {
        const n = (i * 5 + row * 3 + item.variant * 2) % 7;
        if (n === 6) continue;
        const x = 0.12 + i * 0.13;
        iso.faceY(0.5, x, x + 0.12, z, z + 6 + (n % 3), mix(colors[n], pal.woodD, 0.2));
      }
    }
  },
  rack(iso, pal) {
    iso.box(0.12, 0.08, 0.76, 0.6, 38, 0, pal.dark);
    for (let i = 0; i < 5; i++) iso.faceY(0.68, 0.2, 0.8, 4 + i * 7, 9 + i * 7, mix(pal.dark, pal.metal, 0.35));
  },
  arcade(iso, pal) {
    iso.box(0.12, 0.06, 0.76, 0.5, 40, 0, pal.hot);
    iso.box(0.12, 0.56, 0.76, 0.26, 17, 0, pal.hot, pal.dark);
    iso.faceY(0.56, 0.2, 0.8, 21, 33, pal.dark);
    iso.faceY(0.56, 0.18, 0.82, 35, 39, pal.warn);
    iso.rect(0.36, 0.7, 17, 0, -4, 1, 4, pal.metal);
    iso.rect(0.36, 0.7, 17, -1, -5, 3, 2, pal.err);
    iso.rect(0.62, 0.7, 17, 0, -1, 2, 1, pal.ok);
  },
  plant(iso, pal) {
    iso.box(0.3, 0.3, 0.4, 0.4, 8, 0, pal.pot);
    const leaf = (dx, dy, w, h, c) => iso.rect(0.5, 0.5, 8, dx, dy, w, h, c);
    leaf(-1, -16, 2, 17, pal.leafD);
    leaf(-4, -4, 3, 3, pal.leafD); leaf(1, -4, 3, 3, pal.leafD);
    leaf(-7, -12, 6, 5, pal.leafD); leaf(-9, -14, 5, 3, pal.leaf);
    leaf(1, -13, 6, 5, pal.leafD); leaf(4, -15, 5, 3, pal.leaf);
    leaf(-5, -20, 5, 6, pal.leaf); leaf(0, -22, 5, 7, pal.leaf);
    leaf(-3, -24, 4, 4, lighter(pal.leaf, 0.2)); leaf(2, -18, 2, 2, lighter(pal.leaf, 0.2));
    leaf(-6, -7, 4, 3, pal.leaf); leaf(2, -7, 4, 3, pal.leaf);
  },
};

const PIECE_W = 48, PIECE_H = 80, PIECE_OY = 60;

/** Furniture pictures, painted once per theme. */
export class Furniture {
  constructor(pal) {
    this.pal = pal;
    this.cache = new Map();
  }

  /** `state` changes the laptop: off | on | error. */
  draw(ctx, ox, oy, item, state = 'off') {
    const { pal } = this;
    const mutable = item.type === 'desk' && item.part === 'laptop';
    const k = [item.type, item.part, item.variant, item.end, item.type === 'desk' ? item.index % 4 : '', mutable ? state : ''].join('|');
    let c = this.cache.get(k);
    if (!c) {
      c = document.createElement('canvas');
      c.width = PIECE_W;
      c.height = PIECE_H;
      const look = mutable && state !== 'off'
        ? { ...item, led: state === 'on' ? pal.ok : pal.err } : item;
      DRAW[item.type](new Iso(c.getContext('2d'), PIECE_W / 2, PIECE_OY), pal, look);
      this.cache.set(k, c);
    }
    const [x, y] = project(item.x, item.y);
    ctx.drawImage(c, ox + x - PIECE_W / 2, oy + y - PIECE_OY);
  }

  /** Small moving details drawn over the pieces: lights, steam, smoke, game screen. */
  animate(ctx, ox, oy, item, state, t, still) {
    const { pal } = this;
    const iso = new Iso(ctx, ox, oy);
    const { x, y } = item;
    if (item.type === 'rack') {
      for (let i = 0; i < 5; i++) {
        for (let j = 0; j < 3; j++) {
          const on = still || Math.sin(t * (2 + j) + i * 2.1 + j) > -0.2;
          iso.rect(x + 0.3 + j * 0.14, y + 0.68, 6 + i * 7, 0, 0, 1, 1, on ? (j === 2 ? pal.warn : pal.ok) : pal.dark);
        }
      }
    } else if (item.type === 'arcade') {
      const step = still ? 0 : Math.floor(t * 4);
      [pal.accent, pal.warn, pal.ok].forEach((c, i) =>
        iso.rect(x + 0.26 + ((step + i * 5) % 9) * 0.055, y + 0.56, 23 + i * 3, 0, 0, 2, 2, c));
    } else if (item.type === 'counter' && item.variant === 'machine') {
      this._puffs(iso, x + 0.4, y + 0.5, 31, t, pal.light ? '#9aa4bd' : '#e8e6f5', 3, 0.7, 1, still);
    } else if (item.type === 'desk' && item.part === 'laptop') {
      if (state === 'error') this._puffs(iso, x + 0.5, y + 0.5, 21, t, pal.light ? '#6d7387' : '#a7a3bd', 5, 1, 3, still);
      if (state === 'on' && !still) {
        for (let i = 0; i < 3; i++) { // bits flying off the laptop
          const p = (t * 0.6 + i / 3) % 1;
          if (p < 0.8) iso.rect(x + 0.6, y + 0.3 + i * 0.2, 22 + p * 12, 0, 0, 1, 1, i % 2 ? pal.accent : pal.ok);
        }
      }
    }
  }

  _puffs(iso, x, y, z, t, color, count, speed, size, still) {
    iso.ctx.save();
    for (let i = 0; i < count; i++) {
      const p = still ? (i + 0.5) / count : (t * speed * 0.5 + i / count) % 1;
      iso.ctx.globalAlpha = (1 - p) * 0.75;
      const s = size + Math.round(p * size);
      iso.rect(x, y, z + p * 20, Math.round(Math.sin(p * 6 + i) * 3) - (s >> 1), 0, s, s, color);
    }
    iso.ctx.restore();
  }
}
