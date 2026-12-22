// Pixel-art characters of the "Escritório" page, painted part by part from a
// "look" (skin, hair, clothes...). Everything up to toCanvas() is plain data, so
// it runs without a browser (see frontend/tests).

// The ids are validated by OfficeLook in backend/models.py: change both together.
export const OPTIONS = {
  hair: [
    ['curto', 'Curto'], ['franja', 'Franja'], ['espetado', 'Espetado'], ['longo', 'Longo'],
    ['coque', 'Coque'], ['cacheado', 'Cacheado'], ['moicano', 'Moicano'], ['careca', 'Careca'],
  ],
  top: [
    ['camiseta', 'Camiseta'], ['moletom', 'Moletom'], ['social', 'Social'],
    ['jaleco', 'Jaleco'], ['jaqueta', 'Jaqueta'], ['regata', 'Regata'],
  ],
  bottom: [['calca', 'Calça'], ['bermuda', 'Bermuda'], ['saia', 'Saia']],
  glasses: [
    ['nenhum', 'Nenhum'], ['redondo', 'Redondo'], ['quadrado', 'Quadrado'],
    ['escuro', 'Escuro'], ['visor', 'Visor neon'],
  ],
  hat: [
    ['nenhum', 'Nenhum'], ['bone', 'Boné'], ['gorro', 'Gorro'],
    ['cartola', 'Cartola'], ['coroa', 'Coroa'], ['capacete', 'Capacete'],
  ],
  accessory: [
    ['nenhum', 'Nenhum'], ['fone', 'Fone'], ['cachecol', 'Cachecol'],
    ['mochila', 'Mochila'], ['cracha', 'Crachá'], ['capa', 'Capa'],
  ],
};

const CLOTHES = ['#5b8cff', '#00c2d9', '#2fbf83', '#f2c230', '#ff8a3d', '#ef4a5f', '#e052c4', '#8b63e8', '#eef0f6', '#3b3f55'];

export const COLORS = {
  skin: ['#ffe0c7', '#f5c9a1', '#e0a97a', '#c68a5b', '#9c6540', '#6f4429', '#9be08c', '#a9b8ff'],
  hairColor: ['#1f1a24', '#4a2f20', '#8a5530', '#d9a441', '#f0dfae', '#c4472f', '#b9bdca', '#ff4fc3', '#36c6ff', '#6be675'],
  topColor: CLOTHES,
  bottomColor: ['#2a2f45', '#3f5a8c', '#6b7185', '#8a6b4a', '#4b3b6b', '#2f5d4c', '#7a2f3d', '#d8d4c8'],
  extraColor: CLOTHES,
};

const KEYS = [...Object.keys(OPTIONS), ...Object.keys(COLORS)];
const isHex = v => typeof v === 'string' && /^#[0-9a-f]{6}$/i.test(v);

// ── Color helpers ─────────────────────────────────────────────────────────────
const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));

export function mix(a, b, t) {
  const [x, y] = [rgb(a), rgb(b)];
  return '#' + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join('');
}

export const darker = (c, t = 0.25) => mix(c, '#0a0616', t);
export const lighter = (c, t = 0.25) => mix(c, '#ffffff', t);

// ── Random looks ──────────────────────────────────────────────────────────────
/** Repeatable random generator (mulberry32) seeded by a string. */
export function seededRandom(text) {
  let h = 2166136261;
  for (const ch of String(text)) h = Math.imul(h ^ ch.codePointAt(0), 16777619);
  return () => {
    h = (h + 0x6d2b79f5) | 0;
    let t = Math.imul(h ^ (h >>> 15), 1 | h);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function randomLook(rng = Math.random) {
  const pick = list => list[Math.floor(rng() * list.length)];
  const look = {};
  for (const [key, list] of Object.entries(OPTIONS)) {
    // Half of the time no hat / glasses / accessory, so the crowd isn't all props.
    const none = list[0][0] === 'nenhum';
    look[key] = none && rng() < 0.5 ? 'nenhum' : pick(none ? list.slice(1) : list)[0];
  }
  for (const [key, list] of Object.entries(COLORS)) look[key] = pick(list);
  // The two alien skins stay rare.
  if (rng() < 0.85) look.skin = pick(COLORS.skin.slice(0, 6));
  while (look.extraColor === look.topColor) look.extraColor = pick(COLORS.extraColor);
  return look;
}

/** Saved look, with anything missing or unknown filled by the agent's fixed random look. */
export function lookFor(id, saved) {
  const look = randomLook(seededRandom(id));
  if (saved && typeof saved === 'object') {
    for (const k of KEYS) {
      const ok = OPTIONS[k] ? OPTIONS[k].some(([v]) => v === saved[k]) : isHex(saved[k]);
      if (ok) look[k] = saved[k];
    }
  }
  return look;
}

// ── Painting ──────────────────────────────────────────────────────────────────
export const SPRITE_W = 36;
export const SPRITE_H = 46;
export const ORIGIN_X = 18; // feet, horizontally centered
export const ORIGIN_Y = 42;

const INK = '#150f22';
const WHITE = '#f4f3fa';
const GOLD = '#f2c14e';

export const POSE = {
  view: 'front',   // front | back
  legs: 'stand',   // stand | walk1 | walk2 | sit
  arms: 'down',    // down | swing1 | swing2 | type1 | type2 | mug | sip | book | head1 | head2 | game1 | game2
  eyes: 'open',    // open | closed
  mouth: 'smile',  // smile | flat | sad
  bob: 0,          // upper body offset, in pixels
};

/** Paints a character facing right. Returns rows of colors (null = transparent). */
export function paintCharacter(look, poseIn = {}) {
  const pose = { ...POSE, ...poseIn };
  const grid = new Array(SPRITE_W * SPRITE_H).fill(null);
  // (x, y) = top-left corner, relative to the feet; y grows down.
  const px = (x, y, w, h, color) => {
    for (let j = y; j < y + h; j++) {
      for (let i = x; i < x + w; i++) {
        const cx = i + ORIGIN_X, cy = j + ORIGIN_Y;
        if (cx >= 0 && cy >= 0 && cx < SPRITE_W && cy < SPRITE_H) grid[cy * SPRITE_W + cx] = color;
      }
    }
  };
  const back = pose.view === 'back';
  const up = (x, y, w, h, c) => px(x, y + pose.bob, w, h, c); // upper body

  const { skin, hairColor: H, topColor: T, bottomColor: B, extraColor: E } = look;
  const skinD = darker(skin, 0.18);

  // Things worn behind the body
  if (!back && look.accessory === 'capa') { up(-8, -15, 15, 12, darker(E, 0.2)); up(-8, -5, 15, 2, darker(E, 0.35)); }
  if (!back && look.accessory === 'mochila') up(-9, -14, 4, 8, darker(E, 0.15));
  if (!back && look.hair === 'longo') up(-7, -25, 13, 13, darker(H, 0.25));

  paintLegs(px, pose.legs, look.bottom, B, skin, back);
  paintTorso(up, look, back, skin);

  // Head
  up(-6, -25, 12, 9, skin);
  up(-5, -26, 10, 11, skin);
  up(-6, -25, 1, 8, skinD);
  up(-5, -16, 10, 1, skinD);

  if (!back) paintFace(up, look, pose, skin);
  paintHair(up, look, back, skin);
  if (!back) paintGlasses(up, look.glasses, E);
  else if (look.glasses === 'visor') up(-6, -22, 12, 1, INK);

  if (look.accessory === 'cachecol') {
    up(-6, -16, 12, 2, E);
    up(-6, -15, 12, 1, darker(E, 0.2));
    if (back) up(-3, -14, 3, 5, darker(E, 0.15)); else up(2, -14, 3, 5, darker(E, 0.15));
  }
  if (look.accessory === 'fone') {
    if (look.hat === 'nenhum') up(-6, -28, 12, 1, INK);
    up(-8, -24, 3, 6, E);
    up(-8, -24, 1, 6, darker(E, 0.3));
    up(5, -24, 2, 6, darker(E, 0.15));
  }
  paintHat(up, look.hat, E, back);
  if (back && look.accessory === 'mochila') {
    up(-5, -15, 10, 9, E);
    up(-5, -15, 10, 1, lighter(E, 0.25));
    up(-3, -10, 6, 3, darker(E, 0.25));
  }
  if (back && look.accessory === 'capa') {
    up(-6, -15, 12, 11, E);
    up(-7, -11, 14, 8, E);
    up(-3, -13, 1, 10, darker(E, 0.2));
    up(2, -13, 1, 10, darker(E, 0.2));
  }
  paintArms(up, look, pose.arms, skin, back);
  return outline(grid);
}

function paintLegs(px, legs, bottom, B, skin, back) {
  const SHOE = '#262036';
  const dark = darker(B, 0.22);
  if (legs === 'sit') {
    px(-5, -8, 10, 3, B);
    px(-1, -8, 8, 3, bottom === 'calca' ? B : bottom === 'saia' ? B : lighter(B, 0.06));
    px(-1, -5, 7, 1, dark);
    const shin = bottom === 'calca' ? B : skin;
    px(1, -5, 2, 3, darker(shin, 0.2));
    px(5, -5, 2, 3, shin);
    px(1, -2, 3, 2, SHOE);
    px(5, -2, 3, 2, SHOE);
    return;
  }
  const lift = legs === 'walk1' ? [-2, 0] : legs === 'walk2' ? [0, -2] : [0, 0];
  const slide = legs === 'walk1' ? [1, -1] : legs === 'walk2' ? [-1, 1] : [0, 0];
  [-4, 1].forEach((x0, i) => {
    const x = x0 + slide[i], y = lift[i];
    const cloth = i === 0 ? dark : B;
    const bare = i === 0 ? darker(skin, 0.18) : skin;
    if (bottom === 'calca') px(x, -7 + y, 3, 5, cloth);
    else { px(x, -7 + y, 3, 5, bare); if (bottom === 'bermuda') px(x, -7 + y, 3, 3, cloth); }
    px(back ? x : x, -2 + y, back ? 3 : 4, 2, SHOE);
  });
  if (bottom === 'saia') { px(-5, -8, 10, 3, B); px(-6, -6, 12, 2, B); px(-6, -5, 12, 1, dark); }
  else px(-4, -8, 8, 2, B);
}

function paintTorso(up, look, back, skin) {
  const { top, topColor: T, extraColor: E, accessory } = look;
  up(-5, -15, 10, 8, T);
  up(-5, -15, 2, 8, darker(T, 0.18));
  up(-5, -8, 10, 1, darker(T, 0.22));
  if (top === 'jaleco') {
    up(-5, -15, back ? 10 : 4, 10, WHITE);
    if (!back) up(2, -15, 3, 10, WHITE);
    up(-5, -15, 2, 10, darker(WHITE, 0.14));
    up(-5, -6, back ? 10 : 4, 1, darker(WHITE, 0.2));
    if (!back) up(3, -11, 1, 2, darker(WHITE, 0.3));
  } else if (back) {
    if (top === 'moletom') up(-3, -15, 6, 3, darker(T, 0.2));
    if (top === 'regata') { up(-5, -15, 2, 2, skin); up(3, -15, 2, 2, skin); }
  } else if (top === 'camiseta') {
    up(-1, -15, 4, 1, skin);
    up(0, -12, 3, 3, E);
  } else if (top === 'moletom') {
    up(-3, -15, 7, 1, darker(T, 0.3));
    up(0, -14, 1, 3, WHITE);
    up(2, -14, 1, 3, WHITE);
    up(-2, -10, 6, 2, darker(T, 0.2));
  } else if (top === 'social') {
    up(-1, -15, 4, 1, WHITE);
    up(0, -15, 2, 1, darker(E, 0.2));
    up(0, -14, 2, 5, E);
    up(0, -9, 2, 1, darker(E, 0.25));
  } else if (top === 'jaqueta') {
    up(-1, -15, 4, 8, WHITE);
    up(-1, -9, 4, 2, darker(WHITE, 0.15));
    up(-2, -15, 1, 7, darker(T, 0.35));
    up(3, -15, 1, 7, darker(T, 0.35));
  } else if (top === 'regata') {
    up(-5, -15, 2, 2, skin);
    up(3, -15, 2, 2, skin);
    up(-1, -15, 4, 2, skin);
  }
  if (!back && accessory === 'mochila') { up(-3, -15, 1, 7, darker(E, 0.15)); up(4, -15, 1, 7, darker(E, 0.15)); }
  if (!back && accessory === 'cracha') {
    up(-1, -15, 1, 3, E); up(3, -15, 1, 3, E);
    up(0, -12, 3, 4, WHITE);
    up(0, -12, 3, 1, E);
  }
  if (!back && accessory === 'capa') { up(-5, -15, 10, 1, E); up(0, -15, 2, 2, GOLD); }
}

function paintArms(up, look, arms, skin, back) {
  const { top, topColor: T, extraColor: E } = look;
  const sleeve = top === 'jaleco' ? WHITE : top === 'regata' ? skin : T;
  const long = top !== 'camiseta' && top !== 'regata';
  const fore = long ? sleeve : skin;           // forearm
  const d = c => darker(c, 0.2);

  const hang = (x, dy, far) => {
    const [s, f, k] = far ? [d(sleeve), d(fore), d(skin)] : [sleeve, fore, skin];
    up(x, -14 + dy, 2, 3, s);
    up(x, -11 + dy, 2, 2, f);
    up(x, -9 + dy, 2, 2, k);
  };
  const mug = (x, y) => { up(x, y, 4, 4, WHITE); up(x, y + 1, 4, 1, E); up(x + 4, y + 1, 1, 2, WHITE); };

  switch (arms) {
    case 'swing1': hang(-7, -1, true); hang(5, 0, false); break;
    case 'swing2': hang(-7, 0, true); hang(5, -1, false); break;
    case 'type1': case 'type2': {
      const [a, b] = arms === 'type1' ? [0, 1] : [1, 0];
      up(-6, -14, 2, 4, d(sleeve));
      up(-4, -11 + a, 7, 2, d(fore));
      up(3, -11 + a, 2, 2, d(skin));
      up(4, -14, 2, 3, sleeve);
      up(5, -12 + b, 3, 2, fore);
      up(8, -12 + b, 2, 2, skin);
      break;
    }
    case 'mug': hang(-7, 0, true); up(5, -14, 2, 3, sleeve); up(6, -11, 2, 2, skin); mug(7, -14); break;
    case 'sip': hang(-7, 0, true); up(5, -14, 2, 3, sleeve); up(6, -15, 2, 2, skin); mug(4, -19); break;
    case 'book':
      up(-6, -14, 2, 4, d(sleeve));
      up(5, -14, 2, 4, sleeve);
      up(-3, -12, 9, 6, darker(E, 0.1));
      up(-2, -13, 7, 2, WHITE);
      up(1, -13, 1, 7, darker(E, 0.4));
      up(-4, -10, 2, 2, skin);
      up(5, -10, 2, 2, skin);
      break;
    case 'head1': case 'head2': {
      const y = arms === 'head1' ? 0 : 1;
      up(-8, -20 + y, 2, 7, d(fore)); up(-8, -23 + y, 3, 3, d(skin));
      up(6, -20 + y, 2, 7, fore); up(5, -23 + y, 3, 3, skin);
      break;
    }
    case 'game1': case 'game2': {
      const [a, b] = arms === 'game1' ? [0, -1] : [-1, 0];
      up(-7, -15 + a, 2, 4, d(sleeve));
      up(5, -15 + b, 2, 4, sleeve);
      break;
    }
    default: hang(-7, 0, !back); hang(5, 0, false);
  }
}

function paintFace(up, look, pose, skin) {
  const blush = mix(skin, '#ff5a78', 0.35);
  up(-4, -19, 2, 1, blush);
  up(4, -19, 1, 1, blush);
  for (const x of [-2, 3]) {
    if (pose.eyes === 'closed') up(x, -20, 2, 1, INK);
    else { up(x, -22, 2, 3, INK); up(x, -22, 1, 1, WHITE); }
  }
  const lip = mix(skin, '#5a1428', 0.7);
  if (pose.mouth === 'sad') { up(1, -18, 2, 1, lip); up(0, -17, 1, 1, lip); up(3, -17, 1, 1, lip); }
  else if (pose.mouth === 'flat') up(0, -17, 3, 1, lip);
  else { up(0, -18, 1, 1, lip); up(3, -18, 1, 1, lip); up(1, -17, 2, 1, lip); }
}

function paintHair(up, look, back, skin) {
  const { hair, hairColor: H } = look;
  const hatOn = !['nenhum', 'coroa'].includes(look.hat); // a hat flattens tall hair
  const hi = lighter(H, 0.22), lo = darker(H, 0.25);

  if (hair === 'careca') { up(1, -25, 3, 1, lighter(skin, 0.45)); return; }

  if (hair === 'moicano') {
    const shaved = mix(skin, H, 0.35);
    up(-6, -25, 12, back ? 7 : 2, shaved);
    up(-5, -26, 10, 1, shaved);
    if (!hatOn) { up(-3, -31, 5, 7, H); up(-1, -32, 3, 1, H); up(-1, -31, 1, 5, hi); }
    if (back) up(-2, -27, 4, 9, H);
    return;
  }

  // Common cap of hair
  up(-5, -27, 10, 1, H);
  up(-6, -26, 12, 3, H);
  up(-6, -23, 2, 4, lo);
  if (back) { up(-6, -26, 12, 8, H); up(-5, -18, 10, 1, lo); up(-6, -26, 2, 8, lo); }
  up(-1, -26, 4, 1, hi);

  switch (hair) {
    case 'curto':
      if (!back) { up(-4, -23, 4, 1, H); up(5, -23, 1, 2, H); }
      break;
    case 'franja':
      if (!back) { up(-4, -23, 10, 1, H); up(-4, -22, 2, 1, H); up(1, -22, 1, 1, H); up(5, -23, 1, 4, H); }
      break;
    case 'espetado':
      if (!hatOn) { up(-6, -29, 2, 3, H); up(-3, -31, 2, 5, H); up(0, -30, 2, 4, H); up(3, -31, 2, 5, H); up(-3, -30, 1, 2, hi); up(3, -30, 1, 2, hi); }
      if (!back) { up(-4, -23, 2, 1, H); up(0, -23, 2, 1, H); up(5, -23, 1, 1, H); }
      break;
    case 'longo':
      if (back) { up(-7, -25, 14, 15, H); up(-7, -25, 2, 15, lo); up(-1, -24, 1, 12, lo); up(3, -24, 1, 12, hi); }
      else { up(-4, -23, 5, 1, H); up(-7, -25, 2, 13, H); up(5, -24, 2, 11, H); up(-7, -13, 2, 1, lo); }
      break;
    case 'coque':
      if (!hatOn) { up(-3, -31, 6, 4, H); up(-2, -32, 4, 1, H); up(-1, -31, 2, 1, hi); up(-3, -28, 6, 1, lo); }
      if (!back) { up(-4, -23, 3, 1, H); up(5, -23, 1, 2, H); }
      break;
    case 'cacheado':
      if (!hatOn) { up(-6, -30, 12, 4, H); up(-4, -31, 8, 1, H); up(-3, -30, 2, 1, hi); up(2, -29, 2, 1, hi); }
      up(-8, -28, 3, 10, H);
      up(5, -28, 3, back ? 10 : 7, H);
      up(-7, -26, 1, 2, hi); up(-8, -22, 1, 2, lo); up(6, -25, 1, 2, hi);
      if (!back) { up(-4, -23, 2, 1, H); up(0, -23, 2, 1, H); up(3, -23, 2, 1, H); }
      break;
  }
}

function paintGlasses(up, kind, E) {
  if (kind === 'nenhum') return;
  if (kind === 'visor') {
    up(-5, -22, 12, 3, E);
    up(-5, -22, 12, 1, lighter(E, 0.5));
    up(4, -21, 2, 1, WHITE);
    up(-6, -21, 1, 1, INK);
    return;
  }
  if (kind === 'escuro') {
    up(-6, -22, 12, 1, INK);
    up(-3, -22, 4, 3, INK);
    up(2, -22, 4, 3, INK);
    up(-2, -21, 1, 1, '#7d86b8');
    up(3, -21, 1, 1, '#7d86b8');
    return;
  }
  const c = kind === 'redondo' ? GOLD : INK;
  for (const x of [-3, 2]) {
    const inset = kind === 'redondo' ? 1 : 0; // round frames lose their corners
    up(x + inset, -23, 4 - inset * 2, 1, c);
    up(x + inset, -19, 4 - inset * 2, 1, c);
    up(x, -23 + inset, 1, 5 - inset * 2, c);
    up(x + 3, -23 + inset, 1, 5 - inset * 2, c);
  }
  up(1, -21, 1, 1, c);
  up(-6, -21, 3, 1, c);
}

function paintHat(up, hat, E, back) {
  const lo = darker(E, 0.25), hi = lighter(E, 0.25);
  switch (hat) {
    case 'bone':
      up(-5, -30, 10, 1, E); up(-6, -29, 12, 5, E); up(-6, -29, 2, 5, lo); up(0, -31, 1, 1, lo); up(-1, -29, 4, 1, hi);
      if (!back) { up(0, -25, 9, 2, lo); up(0, -25, 9, 1, E); }
      break;
    case 'gorro':
      up(-5, -30, 10, 1, E); up(-6, -29, 12, 3, E); up(-6, -29, 2, 3, lo);
      up(-7, -26, 14, 2, hi); up(-5, -26, 1, 2, E); up(-1, -26, 1, 2, E); up(3, -26, 1, 2, E);
      up(-1, -33, 3, 3, WHITE);
      break;
    case 'cartola':
      up(-5, -36, 10, 10, E); up(-5, -36, 2, 10, lo); up(2, -35, 1, 6, hi);
      up(-5, -29, 10, 2, INK); up(-8, -26, 16, 2, E); up(-8, -25, 16, 1, lo);
      break;
    case 'coroa':
      up(-5, -29, 10, 3, GOLD); up(-5, -31, 2, 2, GOLD); up(-1, -32, 2, 3, GOLD); up(3, -31, 2, 2, GOLD);
      up(-5, -27, 10, 1, darker(GOLD, 0.25)); up(-1, -28, 2, 1, E); up(-4, -28, 1, 1, E); up(3, -28, 1, 1, E);
      break;
    case 'capacete':
      up(-5, -31, 10, 1, E); up(-6, -30, 12, 2, E); up(-7, -28, 14, 3, E); up(-7, -28, 2, 3, lo);
      up(-1, -32, 3, 6, hi); up(-8, -25, back ? 16 : 18, 1, lo);
      break;
  }
}

/** Adds a 1px dark contour around the figure. */
function outline(grid) {
  const out = grid.slice();
  const at = (x, y) => (x < 0 || y < 0 || x >= SPRITE_W || y >= SPRITE_H ? null : grid[y * SPRITE_W + x]);
  for (let y = 0; y < SPRITE_H; y++) {
    for (let x = 0; x < SPRITE_W; x++) {
      if (!at(x, y) && (at(x - 1, y) || at(x + 1, y) || at(x, y - 1) || at(x, y + 1))) out[y * SPRITE_W + x] = INK;
    }
  }
  return out;
}

// ── Canvas (browser only) ─────────────────────────────────────────────────────
function toCanvas(grid, flip) {
  const c = document.createElement('canvas');
  c.width = SPRITE_W;
  c.height = SPRITE_H;
  const ctx = c.getContext('2d');
  grid.forEach((color, i) => {
    if (!color) return;
    const x = i % SPRITE_W;
    ctx.fillStyle = color;
    ctx.fillRect(flip ? 2 * ORIGIN_X - 1 - x : x, Math.floor(i / SPRITE_W), 1, 1);
  });
  return c;
}

/** Remembers the painted frames of one look. */
export class CharacterSprites {
  constructor(look) {
    this.look = look;
    this.frames = new Map();
  }

  get(poseIn) {
    const p = { ...POSE, ...poseIn };
    const key = `${p.view}|${p.legs}|${p.arms}|${p.eyes}|${p.mouth}|${p.bob}|${p.flip ? 1 : 0}`;
    let c = this.frames.get(key);
    if (!c) this.frames.set(key, (c = toCanvas(paintCharacter(this.look, p), p.flip)));
    return c;
  }
}
