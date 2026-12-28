/**
 * The one drawing of Nubi (overlay/nubi.js), shared by the app and the island.
 *
 * What is checked here is what a person would notice: a different face for each
 * state, no smile over an error, an outline on white, eyes on whole pixels in
 * the small sizes, and that no second drawing of her grows anywhere again.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const { assert, suite, test } = require('./harness');
const nubi = require('../overlay/nubi');

const ROOT = path.join(__dirname, '..', '..');
const read = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), 'utf8');

/** Every [tag, attributes] of a drawing, however deep. */
function flat(nodes) {
  return nodes.flatMap(([tag, attributes, children]) => [[tag, attributes], ...flat(children || [])]);
}
/** The children of the group with this class. */
function group(nodes, name) {
  for (const [, attributes, children] of nodes) {
    if (attributes.class === name) return children;
    const found = group(children || [], name);
    if (found) return found;
  }
  return null;
}
const draw = (mood, size, dpr = 1) => nubi.drawing({ mood, size, dpr, id: 't' });
const SIZES = [16, 20, 24, 28, 92, 150];

suite('Nubi, the drawing');

test('there are six faces, and each looks different at every size', () => {
  assert.deepStrictEqual([...nubi.MOODS], ['calm', 'listening', 'thinking', 'speaking', 'done', 'error']);
  for (const size of SIZES) {
    const faces = nubi.MOODS.map((mood) => JSON.stringify(group(draw(mood, size).nodes, 'nubi__face')));
    assert.strictEqual(new Set(faces).size, 6, `two faces are the same at ${size}px`);
  }
});

test('the error face never smiles, and is the only one with the amber warning', () => {
  // Her mouth, large: "q<w> <h> ..." with h > 0 curves down in the middle, a smile.
  const curve = (mood) => {
    const mouth = group(draw(mood, 92).nodes, 'nubi__face').filter(([tag]) => tag === 'path').at(-1);
    return Number(/q[-\d.]+ (-?[\d.]+)/.exec(mouth[1].d)[1]);
  };
  assert.ok(curve('error') < 0, 'the mouth of the error face must turn down');
  assert.ok(curve('calm') > 0 && curve('done') > 0);
  for (const size of SIZES) {
    for (const mood of nubi.MOODS) {
      assert.strictEqual(Boolean(group(draw(mood, size).nodes, 'nubi__alert')), mood === 'error', `${mood} at ${size}px`);
    }
  }
});

test('an unknown face is the calm one, never an error', () => {
  for (const mood of ['happy', '', null, undefined, '__proto__', 'constructor']) {
    assert.strictEqual(nubi.drawing({ mood, size: 24 }).mood, 'calm');
  }
});

test('small is a simpler drawing: no folds, no glint, no smile line', () => {
  const small = flat(draw('calm', 24).nodes), large = flat(draw('calm', 92).nodes);
  assert.ok(!draw('calm', 24).large && draw('calm', 92).large);
  assert.ok(small.length < large.length / 3, `${small.length} against ${large.length} shapes`);
  const face = group(draw('calm', 24).nodes, 'nubi__face');
  assert.deepStrictEqual(face.map(([tag]) => tag), ['rect', 'rect'], 'only two eyes');
  // No cheeks and no tongue at any size: the old childish details.
  for (const size of SIZES) {
    for (const mood of nubi.MOODS) assert.ok(!/F08DA0|8DB8FF/i.test(JSON.stringify(draw(mood, size).nodes)));
  }
});

test('small eyes sit on whole screen pixels, at least two wide, at 100, 125 and 150%', () => {
  const whole = (value) => Math.abs(value - Math.round(value)) < 0.06;
  for (const size of [20, 24, 28]) {
    for (const dpr of [1, 1.25, 1.5, 2]) {
      const pixels = (units) => (units * size * dpr) / 24;
      for (const mood of ['calm', 'listening', 'thinking', 'speaking']) {
        for (const [, eye] of group(draw(mood, size, dpr).nodes, 'nubi__face')) {
          for (const key of ['x', 'y', 'width', 'height']) {
            assert.ok(whole(pixels(eye[key])), `${mood} ${size}px at ${dpr}: ${key} is ${pixels(eye[key])} pixels`);
          }
          assert.ok(pixels(eye.width) > 1.9 && pixels(eye.height) > 1.9);
        }
      }
    }
  }
});

test('the drawing stays inside her square, so nothing around her moves', () => {
  for (const size of [20, 24, 28]) {
    for (const mood of nubi.MOODS) {
      for (const [, shape] of group(draw(mood, size).nodes, 'nubi__face')) {
        if (shape.x === undefined) continue;
        assert.ok(shape.x >= 0 && shape.x + shape.width <= 24 && shape.y >= 0 && shape.y + shape.height <= 24);
      }
    }
  }
});

test('gradient ids carry the caller\'s prefix, so two Nubis never share one', () => {
  for (const size of [24, 92]) {
    for (const mood of nubi.MOODS) {
      const picture = nubi.drawing({ mood, size, id: 'mine' });
      const ids = flat(picture.nodes).map(([, a]) => a.id).filter(Boolean);
      const used = [...JSON.stringify(picture.nodes).matchAll(/url\(#([^)]+)\)/g)].map((m) => m[1]);
      assert.ok(ids.length && ids.every((id) => id.startsWith('mine-')));
      for (const id of used) assert.ok(ids.includes(id), `${id} is used but not drawn`);
    }
  }
});

test('on the light theme the outline and the warning clear 3:1 against white', () => {
  const css = read('frontend', 'styles', 'globals.css');
  const luminance = (hex) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  for (const [part, property] of [['edge', 'stroke'], ['alert', 'fill']]) {
    const rule = new RegExp(`:root\\[data-theme="light"\\] \\.nubi__${part} \\{ ${property}: (#[0-9A-F]{6}); \\}`).exec(css);
    assert.ok(rule, `the light theme must set nubi__${part}`);
    const contrast = 1.05 / (luminance(rule[1]) + 0.05);
    assert.ok(contrast >= 3, `nubi__${part} is ${contrast.toFixed(2)}:1`);
  }
});

suite('Nubi, one drawing only');

test('the app and the island both use overlay/nubi.js, and draw nothing of their own', () => {
  const component = read('frontend', 'components', 'Nubi.tsx');
  assert.ok(component.includes('from "../../electron/overlay/nubi.js"'));
  const page = read('electron', 'overlay', 'overlay.html');
  assert.ok(page.indexOf('src="nubi.js"') > 0 && page.indexOf('src="nubi.js"') < page.indexOf('src="overlay.js"'),
    'the drawing must load before the page that uses it');
  for (const id of ['idle-nubi', 'pill-nubi']) {
    assert.ok(new RegExp(`<svg class="nubi" id="${id}"[^>]*></svg>`).test(page), `${id} must be an empty spot`);
  }
  for (const [name, source] of [['Nubi.tsx', component], ['overlay.html', page]]) {
    assert.ok(!/<(circle|ellipse|path)[^>]*(INK|#12203A|nubi)/i.test(source), `${name} draws her by itself`);
  }
});

test('every place that shows a face goes through NanoFace, which knows the switch', () => {
  const dir = path.join(ROOT, 'frontend', 'components');
  for (const file of fs.readdirSync(dir).filter((name) => name.endsWith('.tsx'))) {
    if (file === 'NanoFace.tsx' || file === 'Nubi.tsx') continue;
    assert.ok(!/<Nubi\b/.test(read('frontend', 'components', file)), `${file} must use NanoFace`);
  }
});
