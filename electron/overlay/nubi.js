/**
 * Nubi, NANO's mascot: the one and only drawing of her.
 *
 * WHY THIS FILE LIVES HERE. The app window (frontend/components/Nubi.tsx) and
 * the island (overlay.html) are two separate pages. Each used to hold its own
 * drawing, so every change had to be made twice and the two never matched.
 * Now both draw what this file returns: the island loads it as a plain script
 * (its CSP allows only its own files), and the frontend build imports it.
 *
 * It returns a small tree of [tag, attributes, children], never markup: there
 * is no HTML string for anything to be injected into.
 *
 * TWO DRAWINGS, ONE CHARACTER. From LARGE_FROM pixels up she is a soft, lit
 * cloud with the blue folds of the N. Below it there are too few pixels for
 * folds, a mouth or a glint, so she is a plain cloud with big eyes, and the
 * edges that matter (the base, the eyes) are placed on whole screen pixels.
 *
 * SIX FACES, each one a state NANO is really in. The state is always written
 * in words beside her: a face alone never carries it.
 */
'use strict';

const NanoNubi = (() => {
  const MOODS = Object.freeze(['calm', 'listening', 'thinking', 'speaking', 'done', 'error']);
  const LARGE_FROM = 40;
  /** How much of her square the cloud fills, side to side. The N mark is drawn
   *  to the same width, so switching between the two moves nothing. */
  const INK_WIDTH = Object.freeze({ large: 0.92, small: 1 });

  const INK = '#12203A';
  const n = (value) => Number(value.toFixed(2));

  /* ── The outline ───────────────────────────────────────────────────────
     A tall dome over two low tufts, all circles, joined by soft fillets and
     standing on a base. */

  /** The circle of radius f that touches a and b from outside, above them. */
  function fillet(a, b, f) {
    const ra = a.r + f, rb = b.r + f;
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy);
    const along = (ra * ra - rb * rb + d * d) / (2 * d);
    const h = Math.sqrt(Math.max(0, ra * ra - along * along));
    const mx = a.x + (dx * along) / d, my = a.y + (dy * along) / d;
    const one = { x: mx + (dy * h) / d, y: my - (dx * h) / d };
    const two = { x: mx - (dy * h) / d, y: my + (dx * h) / d };
    const c = one.y < two.y ? one : two;
    const touch = (o, r) => ({ x: o.x + ((c.x - o.x) * o.r) / r, y: o.y + ((c.y - o.y) * o.r) / r });
    return { r: f, a: touch(a, ra), b: touch(b, rb) };
  }

  function arcTo(circle, from, to) {
    const angle = (p) => Math.atan2(p.y - circle.y, p.x - circle.x);
    const sweep = (angle(to) - angle(from) + 4 * Math.PI) % (2 * Math.PI);
    return `A${n(circle.r)} ${n(circle.r)} 0 ${sweep > Math.PI ? 1 : 0} 1 ${n(to.x)} ${n(to.y)}`;
  }

  function cloud({ dome, left, right, base, soft, sag = 0 }) {
    const l = fillet(left, dome, soft), r = fillet(dome, right, soft);
    const start = { x: left.x, y: base }, end = { x: right.x, y: base };
    const third = (right.x - left.x) / 3;
    return `M${n(start.x)} ${n(base)}${arcTo(left, start, l.a)}`
      + `A${n(soft)} ${n(soft)} 0 0 0 ${n(l.b.x)} ${n(l.b.y)}${arcTo(dome, l.b, r.a)}`
      + `A${n(soft)} ${n(soft)} 0 0 0 ${n(r.b.x)} ${n(r.b.y)}${arcTo(right, r.b, end)}`
      + (sag ? `C${n(end.x - third)} ${n(base + sag)} ${n(start.x + third)} ${n(base + sag)} ${n(start.x)} ${n(base)}Z` : 'Z');
  }

  const stops = (list) => list.map(([offset, color, opacity]) => ['stop', {
    offset, 'stop-color': color, ...(opacity === undefined ? {} : { 'stop-opacity': opacity }),
  }]);
  const linear = (id, x1, y1, x2, y2, list) => ['linearGradient', { id, gradientUnits: 'userSpaceOnUse', x1, y1, x2, y2 }, stops(list)];
  const radial = (id, cx, cy, r, list, focus = {}) => ['radialGradient', { id, gradientUnits: 'userSpaceOnUse', cx, cy, r, ...focus }, stops(list)];
  const capsule = (x, y, w, h, fill = INK) => ['rect', { x: n(x - w / 2), y: n(y - h / 2), width: n(w), height: n(h), rx: n(Math.min(w, h) / 2), fill }];
  const stroke = (d, width) => ['path', { d, fill: 'none', stroke: INK, 'stroke-width': n(width), 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }];

  /* ── Large: 100 units, soft volume ─────────────────────────────────────── */

  const DOME = { x: 46, y: 46.5, r: 30 };
  const LEFT = { x: 19.5, y: 67.5, r: 15.5 };
  const RIGHT = { x: 77, y: 64, r: 19 };
  const BACK = { x: 73.5, y: 44, r: 15.5 };
  const BIG = cloud({ dome: DOME, left: LEFT, right: RIGHT, base: 83, soft: 11, sag: 1.4 });

  /** The amber warning sign of the error face, over the back tuft. */
  const ALERT = { x: 85, y: 28.5, r: 9.5 };
  const ALERT_INK = '#1B1304';

  /** A mask that cuts a ring of whatever is behind her around the warning, so
   *  it stands apart on any background: a page, a red band, the island. */
  const hole = (id, side, { x, y, r }, gap) => ['mask', { id, maskUnits: 'userSpaceOnUse', x: 0, y: 0, width: side, height: side }, [
    ['rect', { width: side, height: side, fill: '#fff' }],
    ['circle', { cx: n(x), cy: n(y), r: n(r + gap), fill: '#000' }]]];

  function large(mood, id, size) {
    const at = (name) => `${id}-${name}`;
    const url = (name) => `url(#${at(name)})`;
    const whole = { maskUnits: 'userSpaceOnUse', x: 0, y: 0, width: 100, height: 100 };
    const edge = { class: 'nubi__edge', 'stroke-width': n(110 / size) };
    const alert = mood === 'error';
    const body = [
      ['defs', {}, [
        // Lit from the upper left, with blue gathering underneath, as on the N.
        linear(at('body'), 32, 16, 60, 90, [[0, '#FFFFFF'], [0.42, '#F7FAFF'], [0.68, '#E1EDFF'], [0.86, '#B5D4FF'], [1, '#7DB4FF']]),
        linear(at('back'), 86, 30, 67, 50, [[0, '#FFFFFF'], [0.3, '#E9F2FF'], [0.58, '#93C0FF'], [0.85, '#2C78F6'], [1, '#1C66EE']]),
        // The folds: deep blue where a tuft meets the dome, gone a little way out.
        radial(at('foldR'), RIGHT.x, RIGHT.y, 33, [[0.57, '#1F6CF2', 0.78], [0.63, '#3B86F8', 0.5], [0.73, '#6BA6FF', 0.22], [0.86, '#9CC6FF', 0.07], [1, '#A9CCFF', 0]]),
        radial(at('foldL'), LEFT.x, LEFT.y, 27, [[0.56, '#3B86F8', 0.55], [0.63, '#5F9FFB', 0.33], [0.75, '#8BBAFF', 0.13], [1, '#A9CCFF', 0]]),
        linear(at('tuftR'), 70, 45, 85, 84, [[0, '#FFFFFF'], [0.3, '#F5F9FF'], [0.62, '#CBE0FF'], [0.85, '#8CBBFF'], [1, '#5E9FFB']]),
        linear(at('tuftL'), 13, 52, 24, 84, [[0, '#FFFFFF'], [0.4, '#F7FAFF'], [0.75, '#D6E7FF'], [1, '#9CC5FF']]),
        // Each fold is strongest on top and melts into the body lower down.
        linear(at('fadeR'), 78, 47, 61, 78, [[0, '#FFFFFF'], [0.35, '#FFFFFF'], [0.95, '#FFFFFF', 0]]),
        linear(at('fadeL'), 20, 53, 35, 77, [[0, '#FFFFFF'], [0.3, '#FFFFFF'], [0.95, '#FFFFFF', 0]]),
        ['mask', { id: at('maskR'), ...whole }, [['rect', { width: 100, height: 100, fill: url('fadeR') }]]],
        ['mask', { id: at('maskL'), ...whole }, [['rect', { width: 100, height: 100, fill: url('fadeL') }]]],
        ['clipPath', { id: at('clip') }, [['path', { d: BIG }]]],
      ]],
      ['circle', { cx: BACK.x, cy: BACK.y, r: BACK.r, fill: url('back') }],
      ['circle', { cx: BACK.x, cy: BACK.y, r: BACK.r, ...edge }],
      ['path', { d: BIG, fill: url('body') }],
      ['g', { 'clip-path': url('clip') }, [
        ['g', { mask: url('maskL') }, [
          ['circle', { cx: LEFT.x, cy: LEFT.y, r: 27, fill: url('foldL') }],
          ['circle', { cx: LEFT.x, cy: LEFT.y, r: LEFT.r, fill: url('tuftL') }]]],
        ['g', { mask: url('maskR') }, [
          ['circle', { cx: RIGHT.x, cy: RIGHT.y, r: 33, fill: url('foldR') }],
          ['circle', { cx: RIGHT.x, cy: RIGHT.y, r: RIGHT.r, fill: url('tuftR') }]]],
      ]],
      ['path', { d: BIG, ...edge }],
    ];
    return [
      ...(alert ? [hole(at('hole'), 100, ALERT, 2.6)] : []),
      // Listening, she tips her head a little.
      ['g', mood === 'listening' ? { transform: 'rotate(-4 50 83)' } : {}, [
        ['g', alert ? { mask: url('hole') } : {}, body],
        ['g', { class: 'nubi__face' }, largeFace(mood)]]],
      ...(alert ? [['g', { class: 'nubi__alert' }, [
        ['circle', { cx: ALERT.x, cy: ALERT.y, r: ALERT.r }],
        ['path', { d: `M${ALERT.x} ${ALERT.y - 4.8}v5.2`, stroke: ALERT_INK, 'stroke-width': 2.8, 'stroke-linecap': 'round' }],
        ['circle', { cx: ALERT.x, cy: ALERT.y + 4.9, r: 1.6, fill: ALERT_INK }]]]] : []),
    ];
  }

  /** Where her face sits: the middle of the dome, a little above centre. */
  const FACE = { x: 45, y: 50, gap: 11 };

  function largeFace(mood) {
    const { x, y, gap } = FACE;
    const L = x - gap, R = x + gap;
    const glint = (cx, cy) => ['circle', { cx: n(cx), cy: n(cy), r: 1.5, fill: '#FFFFFF' }];
    const eyes = (dx, dy, w, h) => ['g', { class: 'nubi__eyes' }, [
      capsule(L + dx, y + dy, w, h), capsule(R + dx, y + dy, w, h),
      glint(L + dx + w * 0.16, y + dy - h * 0.25), glint(R + dx + w * 0.16, y + dy - h * 0.25)]];
    const mouth = (d) => stroke(d, 2.3);
    switch (mood) {
      case 'listening':
        return [eyes(0, -1, 10, 17), mouth(`M${x - 2.2} ${y + 14.5}h4.4`)];
      case 'thinking':
        return [eyes(4.5, -4.5, 8.8, 12), mouth(`M${x + 1} ${y + 13}q3.4 -1.5 6.8 -.5`)];
      case 'speaking':
        return [eyes(0, -1.5, 9, 14), ['ellipse', { class: 'nubi__mouth', cx: x, cy: y + 13, rx: 4.6, ry: 3.8, fill: INK }]];
      case 'done':
        return [stroke(`M${L - 5.2} ${y + 2.5}q5.2 -8.8 10.4 0M${R - 5.2} ${y + 2.5}q5.2 -8.8 10.4 0`, 3),
          mouth(`M${x - 5} ${y + 11}q5 5.2 10 0`)];
      case 'error':
        return [eyes(0, 1.5, 8.2, 11.5),
          stroke(`M${L - 5} ${y - 7}l8.4 -3.4M${R + 5} ${y - 7}l-8.4 -3.4`, 2.3),
          mouth(`M${x - 4} ${y + 15}q4 -3.6 8 0`)];
      default:
        return [eyes(0, 0, 9, 14), mouth(`M${x - 4} ${y + 12.5}q4 3.2 8 0`)];
    }
  }

  /* ── Small: 24 units, on whole screen pixels ───────────────────────────── */

  /**
   * At 24px and 100% one unit is one screen pixel. Everything a person reads
   * (the top, the base, the eyes) is rounded to whole screen pixels for the
   * size and the scale she is really drawn at, so nothing is smeared over two.
   */
  function small(mood, id, size, dpr) {
    const px = 24 / Math.max(1, Math.round(size * dpr));   // one screen pixel
    const snap = (value, least = 0) => Math.max(least, Math.round(value / px)) * px;
    const at = (name) => `${id}-${name}`;
    const line = snap(24 / size, 1);                      // the light theme's edge: 1 CSS pixel
    const top = snap(3), base = 24 - snap(3);
    const inset = line / 2;
    const dome = { x: 10.6, y: top + 7.6, r: 7.6 - inset };
    const left = { x: 4.7, y: base - 4.7, r: 4.7 - inset };
    const right = { x: 18.2, y: base - 5.8, r: 5.8 - inset };
    const d = cloud({ dome, left, right, base: base - inset, soft: 2.6 });
    const alert = mood === 'error';
    const badge = { x: 20.2, y: 4, r: 3.4 };
    return [
      ['defs', {}, [linear(at('body'), 8, top, 15, base, [[0, '#FFFFFF'], [0.5, '#EEF5FF'], [1, '#9CC4FD']])]],
      ...(alert ? [hole(at('hole'), 24, badge, 1.3)] : []),
      ['g', alert ? { mask: `url(#${at('hole')})` } : {}, [
        ['path', { d, fill: `url(#${at('body')})`, stroke: `url(#${at('body')})`, 'stroke-width': n(line) }],
        ['path', { d, class: 'nubi__edge', 'stroke-width': n(line) }]]],
      ['g', { class: 'nubi__face' }, smallFace(mood, snap, px)],
      ...(alert ? [['g', { class: 'nubi__alert' }, [['circle', { cx: badge.x, cy: badge.y, r: badge.r }]]]] : []),
    ];
  }

  /** Only eyes, plus an open mouth while she speaks. Nothing thinner than two pixels. */
  function smallFace(mood, snap, px) {
    const wide = snap(3, 2);
    const space = snap(4.2, 3);                            // between the eyes
    const start = snap(11.2 - wide - space / 2);
    const pair = (dx, y, w, h) => {
      const left = start + snap(dx) - (w - wide) / 2, topY = snap(y);
      return [left, left + wide + space].map((x) => ['rect', { x: n(x), y: n(topY), width: n(w), height: n(h), rx: n(Math.min(w, h) / 2), fill: INK }]);
    };
    const thick = snap(2, 2);
    const L = start + wide / 2, R = L + wide + space;
    switch (mood) {
      case 'listening': return pair(0, 9.5, wide, snap(7.5));
      case 'thinking': return pair(1, 7.8, wide, snap(3, 2));
      case 'speaking': {
        // As wide as the gap between the eyes plus the same on each side, so it
        // is centred under them and still starts and ends on whole pixels.
        const over = snap(Math.max(0, (4.8 - space) / 2)), tall = snap(2.6, 2);
        return [...pair(0, 9.4, wide, snap(4)),
          ['rect', { class: 'nubi__mouth', x: n(start + wide - over), y: n(snap(15.2)), width: n(space + 2 * over), height: n(tall), rx: n(tall / 2), fill: INK }]];
      }
      case 'done': return [L, R].map((x) => stroke(`M${n(x - 2)} ${n(snap(13.4))}q2 -4.2 4 0`, thick));
      case 'error': return [stroke(`M${n(L - 1.9)} ${n(snap(13.5))}l3.6 -2.4M${n(R + 1.9)} ${n(snap(13.5))}l-3.6 -2.4`, thick)];
      default: return pair(0, 10.2, wide, snap(5));
    }
  }

  /**
   * The drawing for one face at one size.
   *
   *   mood  one of MOODS; anything else is the calm face
   *   size  CSS pixels, the side of her square
   *   dpr   the screen's scale (1 at 100%, 1.25 at 125%...), for the small one
   *   id    a prefix no other drawing on the page uses, for the gradients
   */
  function drawing({ mood, size = 24, dpr = 1, id = 'nubi' } = {}) {
    const face = MOODS.includes(mood) ? mood : 'calm';
    const isLarge = size >= LARGE_FROM;
    return {
      mood: face,
      large: isLarge,
      viewBox: isLarge ? '0 0 100 100' : '0 0 24 24',
      nodes: isLarge ? large(face, id, size) : small(face, id, size, dpr > 0 ? dpr : 1),
    };
  }

  return Object.freeze({ MOODS, LARGE_FROM, INK_WIDTH, drawing });
})();

if (typeof module === 'object' && module.exports) module.exports = NanoNubi;
