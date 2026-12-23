/**
 * Decorative floor plan behind a controller's group on the network map.
 *
 * It is pure decoration: random rooms, floors, doors, windows and a few pieces of
 * furniture, unrelated to where the devices are. The same seed always gives the same
 * plan, and more devices give more rooms. The result is an SVG data URL.
 */

/** Small seeded PRNG (mulberry32): same seed, same sequence. */
export function seededRandom(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Stable number from a text (e.g. a controller id), so a controller keeps its plan. */
export function seedOf(text: string) {
  let hash = 2166136261;
  for (let i = 0; i < text.length; i++) hash = Math.imul(hash ^ text.charCodeAt(i), 16777619);
  return hash >>> 0;
}

interface Rect { x: number; y: number; w: number; h: number }

// A restrained palette: warm wood, pale stone and a sage green close to the app's own colour.
const FLOORS = [
  { kind: 'wood', base: '#e3c9a3', line: '#cdaa7c' },
  { kind: 'wood', base: '#ddc19a', line: '#c4a073' },
  { kind: 'tile', base: '#dde3e0', line: '#c3ccc8' },
  { kind: 'tile', base: '#e6e2da', line: '#cfc9bd' },
  { kind: 'plain', base: '#c9ddd3', line: '#a9c6b8' },
] as const;

const WALL = '#5f6b67';
const DOOR_GAP = '#f8f4ec';

/** Rooms for the plan: 2 + ¾ of the device count, at most 12. */
export function roomCount(deviceCount: number) {
  return Math.min(12, 2 + Math.ceil(Math.max(0, deviceCount) * 0.75));
}

/** Splits the outline into rooms, always cutting the largest piece (binary space partition). */
export function splitRooms(outline: Rect, count: number, random: () => number): Rect[] {
  const rooms: Rect[] = [{ ...outline }];
  for (let guard = 0; rooms.length < count && guard < 60; guard++) {
    rooms.sort((a, b) => b.w * b.h - a.w * a.h);
    const r = rooms[0];
    const ratio = 0.34 + random() * 0.32;
    const vertical = r.w > r.h ? random() < 0.8 : random() < 0.2;
    if (vertical && r.w > 120) {
      const w1 = Math.round(r.w * ratio);
      rooms.splice(0, 1, { x: r.x, y: r.y, w: w1, h: r.h }, { x: r.x + w1, y: r.y, w: r.w - w1, h: r.h });
    } else if (r.h > 120) {
      const h1 = Math.round(r.h * ratio);
      rooms.splice(0, 1, { x: r.x, y: r.y, w: r.w, h: h1 }, { x: r.x, y: r.y + h1, w: r.w, h: r.h - h1 });
    } else {
      break;
    }
  }
  return rooms;
}

function pattern(floor: (typeof FLOORS)[number], id: string) {
  if (floor.kind === 'wood') {
    return `<pattern id="${id}" width="60" height="16" patternUnits="userSpaceOnUse"><rect width="60" height="16" fill="${floor.base}"/>`
      + `<path d="M0 15.5h60M38 0v16" stroke="${floor.line}" stroke-width="1.5"/></pattern>`;
  }
  if (floor.kind === 'tile') {
    return `<pattern id="${id}" width="22" height="22" patternUnits="userSpaceOnUse"><rect width="22" height="22" fill="${floor.base}"/>`
      + `<path d="M0 21.5h22M21.5 0v22" stroke="${floor.line}" stroke-width="1.5"/></pattern>`;
  }
  return `<pattern id="${id}" width="30" height="30" patternUnits="userSpaceOnUse"><rect width="30" height="30" fill="${floor.base}"/>`
    + `<path d="M0 30L30 0" stroke="${floor.line}" stroke-width="1.2"/></pattern>`;
}

function furniture(r: Rect, random: () => number) {
  if (r.w < 70 || r.h < 70) return '';
  const cx = r.x + r.w / 2, cy = r.y + r.h / 2;
  const pick = random();
  if (pick < 0.25) { // bed
    const w = Math.min(r.w * 0.5, 110), h = Math.min(r.h * 0.55, 130);
    return `<rect x="${cx - w / 2}" y="${r.y + 14}" width="${w}" height="${h}" rx="8" fill="#f7f5f0" stroke="#8a9490" stroke-width="3"/>`
      + `<rect x="${cx - w / 2 + 8}" y="${r.y + 20}" width="${w / 2 - 12}" height="20" rx="6" fill="#c9d3cf"/>`
      + `<rect x="${cx + 4}" y="${r.y + 20}" width="${w / 2 - 12}" height="20" rx="6" fill="#c9d3cf"/>`;
  }
  if (pick < 0.5) { // sofa and rug
    const w = Math.min(r.w * 0.6, 150);
    return `<ellipse cx="${cx}" cy="${cy}" rx="${w * 0.55}" ry="${Math.min(r.h * 0.25, 60)}" fill="#ece6db"/>`
      + `<rect x="${cx - w / 2}" y="${r.y + r.h - 46}" width="${w}" height="32" rx="10" fill="#8fa9a0"/>`;
  }
  if (pick < 0.75) { // table and chairs
    const radius = Math.min(r.w, r.h) * 0.16;
    let chairs = '';
    for (let i = 0; i < 4; i++) {
      const a = i * Math.PI / 2 + 0.4;
      chairs += `<circle cx="${cx + Math.cos(a) * (radius + 14)}" cy="${cy + Math.sin(a) * (radius + 14)}" r="9" fill="#b9b1a4"/>`;
    }
    return `<circle cx="${cx}" cy="${cy}" r="${radius}" fill="#c8ab86" stroke="#9c8060" stroke-width="3"/>${chairs}`;
  }
  return `<circle cx="${r.x + 26}" cy="${r.y + 26}" r="14" fill="#8fb8a3"/><circle cx="${r.x + r.w - 26}" cy="${r.y + r.h - 26}" r="12" fill="#a3c4b3"/>`;
}

/** The plan as SVG markup, `width`×`height` px, slightly blurred with a soft fading edge. */
export function floorPlanSvg(seed: number, deviceCount: number, width: number, height: number) {
  const W = Math.max(200, Math.round(width)), H = Math.max(200, Math.round(height));
  const random = seededRandom(Math.imul(seed, 7919) + deviceCount * 104729);
  const pad = 36; // room for the blur and the faded edge inside the image
  const rooms = splitRooms({ x: pad, y: pad, w: W - 2 * pad, h: H - 2 * pad }, roomCount(deviceCount), random);
  const defs: string[] = [], floors: string[] = [], extras: string[] = [], walls: string[] = [];

  rooms.forEach((r, index) => {
    const floor = FLOORS[Math.floor(random() * FLOORS.length)];
    const id = `p${index}`;
    defs.push(pattern(floor, id));
    floors.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="url(#${id})"/>`);
    extras.push(furniture(r, random));
    walls.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="none" stroke="${WALL}" stroke-width="6"/>`);
    // A door on an inner wall: a gap and its swing.
    const inner: ('left' | 'top')[] = [];
    if (r.x > pad + 1) inner.push('left');
    if (r.y > pad + 1) inner.push('top');
    if (inner.length) {
      const side = inner[Math.floor(random() * inner.length)];
      const d = 34;
      if (side === 'left' && r.h > d + 30) {
        const y = r.y + 16 + random() * (r.h - d - 32);
        extras.push(`<rect x="${r.x - 5}" y="${y}" width="10" height="${d}" fill="${DOOR_GAP}"/>`
          + `<path d="M${r.x} ${y}a${d} ${d} 0 0 1 ${d} ${d}" fill="none" stroke="${WALL}" stroke-width="2"/>`);
      }
      if (side === 'top' && r.w > d + 30) {
        const x = r.x + 16 + random() * (r.w - d - 32);
        extras.push(`<rect x="${x}" y="${r.y - 5}" width="${d}" height="10" fill="${DOOR_GAP}"/>`
          + `<path d="M${x} ${r.y}a${d} ${d} 0 0 0 ${d} ${d}" fill="none" stroke="${WALL}" stroke-width="2"/>`);
      }
    }
    // Windows on the outer wall.
    if (r.y <= pad + 1 && r.w > 80) {
      extras.push(`<rect x="${r.x + r.w * (0.25 + random() * 0.3)}" y="${pad - 5}" width="${r.w * 0.3}" height="10" fill="#bfe6ff" stroke="${WALL}" stroke-width="2"/>`);
    }
    if (r.y + r.h >= H - pad - 1 && r.w > 80) {
      extras.push(`<rect x="${r.x + r.w * (0.2 + random() * 0.35)}" y="${H - pad - 5}" width="${r.w * 0.3}" height="10" fill="#bfe6ff" stroke="${WALL}" stroke-width="2"/>`);
    }
  });
  walls.push(`<rect x="${pad}" y="${pad}" width="${W - 2 * pad}" height="${H - 2 * pad}" fill="none" stroke="${WALL}" stroke-width="7"/>`);

  const feather = 22;
  const full = `filterUnits="userSpaceOnUse" x="0" y="0" width="${W}" height="${H}"`;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><defs>${defs.join('')}`
    + `<filter id="soft" ${full}><feGaussianBlur stdDeviation="3"/></filter>`
    + `<filter id="feather" ${full}><feGaussianBlur stdDeviation="${feather / 2}"/></filter>`
    + `<mask id="fade" maskUnits="userSpaceOnUse" x="0" y="0" width="${W}" height="${H}">`
    + `<rect x="${feather}" y="${feather}" width="${W - 2 * feather}" height="${H - 2 * feather}" rx="${feather}" fill="#fff" filter="url(#feather)"/></mask></defs>`
    + `<g mask="url(#fade)"><g filter="url(#soft)">${floors.join('')}${extras.join('')}${walls.join('')}</g></g></svg>`;
}

export function floorPlanUrl(seed: number, deviceCount: number, width: number, height: number) {
  return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(floorPlanSvg(seed, deviceCount, width, height));
}

