// Floor plan of the "Escritório" page: where the desks, furniture and leisure
// spots are, and how to walk between them. No DOM here (see frontend/tests).
//
// Tiles are (x, y). On screen x goes down-right and y goes down-left; the two
// walls are along x = 0 (left) and y = 0 (right). Directions: '+x' and '+y'
// face the viewer, '-x' and '-y' face the walls.

const key = (x, y) => `${x},${y}`;

/** Plan with one desk per agent (never fewer than 6 desks, so it looks like an office). */
export function buildMap(agentCount) {
  const n = Math.max(0, agentCount | 0);
  const cols = Math.max(3, Math.ceil(Math.sqrt(n)));
  const rows = Math.max(2, Math.ceil(n / cols));
  const w = cols * 3 + 2;
  const h = rows * 3 + 6;
  const L = rows * 3 + 2; // first row of the lounge

  const desks = [];
  const items = [];  // furniture: { type, x, y, ... }
  const spots = [];  // leisure: { kind, x, y, dir, sit }
  const put = (type, x, y, extra = {}) => items.push({ type, x, y, ...extra });

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const x = 1 + c * 3, y = 2 + r * 3;
      const index = desks.length;
      desks.push({ index, x, y });
      put('chair', x, y);
      put('desk', x + 1, y, { index, part: 'laptop' });
      put('desk', x + 1, y + 1, { index, part: 'side' });
    }
  }

  // Along the right wall
  put('plant', 0, 0);
  put('shelf', 2, 0, { variant: 0 });
  put('shelf', 3, 0, { variant: 1 });
  put('rack', w - 3, 0);
  put('arcade', w - 2, 0);
  spots.push({ kind: 'book', x: 2, y: 1, dir: '-y' }, { kind: 'book', x: 3, y: 1, dir: '-y' });
  spots.push({ kind: 'arcade', x: w - 2, y: 1, dir: '-y' });

  // Left wall: a window beside each row of desks
  for (let r = 0; r < rows; r++) spots.push({ kind: 'window', x: 0, y: 3 + r * 3, dir: '-x' });

  // Coffee corner
  put('counter', 0, L, { variant: 'machine' });
  put('counter', 0, L + 1, { variant: 'mugs' });
  put('cooler', 0, L + 2);
  spots.push({ kind: 'coffee', x: 1, y: L, dir: '-x' }, { kind: 'coffee', x: 1, y: L + 1, dir: '-x' });
  spots.push({ kind: 'water', x: 1, y: L + 2, dir: '-x' });

  // Sofa, table and beanbags
  for (let i = 0; i < 3; i++) {
    put('sofa', 3 + i, L, { end: i === 0 ? 'left' : i === 2 ? 'right' : '' });
    spots.push({ kind: 'sofa', x: 3 + i, y: L, dir: '+y', sit: true });
  }
  put('table', 4, L + 2);
  for (let x = 7, i = 0; x < w - 2; x += 2, i++) {
    const y = i % 2 ? L : L + 2;
    put('puff', x, y, { variant: i % 2 });
    spots.push({ kind: 'puff', x, y, dir: i % 2 ? '+y' : '+x', sit: true });
  }
  put('plant', w - 1, L);
  put('plant', w - 1, h - 1);
  put('plant', 0, h - 1);
  spots.push({ kind: 'plant', x: w - 1, y: L + 1, dir: '-y' });

  const blocked = new Set(items.map(i => key(i.x, i.y)));
  return { w, h, lounge: L, rows, cols, desks, items, spots, blocked, rug: { x: 3, y: L, w: 3, h: 3 } };
}

export function isFree(map, x, y) {
  return x >= 0 && y >= 0 && x < map.w && y < map.h && !map.blocked.has(key(x, y));
}

/**
 * Shortest walk between two tiles, as the list of tiles after `from`.
 * Furniture is walked around, but the two ends may be seats. Null = no way.
 */
export function findPath(map, from, to) {
  if (from.x === to.x && from.y === to.y) return [];
  const goal = key(to.x, to.y);
  const cameFrom = new Map([[key(from.x, from.y), null]]);
  const queue = [{ x: from.x, y: from.y }];
  for (let i = 0; i < queue.length; i++) {
    const cur = queue[i];
    for (const [dx, dy] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) {
      const next = { x: cur.x + dx, y: cur.y + dy };
      const k = key(next.x, next.y);
      if (cameFrom.has(k) || (k !== goal && !isFree(map, next.x, next.y))) continue;
      cameFrom.set(k, cur);
      if (k === goal) {
        const path = [next];
        for (let p = cur; cameFrom.get(key(p.x, p.y)); p = cameFrom.get(key(p.x, p.y))) path.unshift(p);
        return path;
      }
      queue.push(next);
    }
  }
  return null;
}
