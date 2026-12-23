/**
 * Nubi, NANO's mascot (2026-11-26, chosen by Simão from three proposals).
 *
 * She is a small cloud with a face. On the island she takes the place of the
 * N mark, and her face follows the island's real state. The listening state
 * keeps the microphone, because an open microphone is a privacy sign and must
 * stay unmistakable. The drawing itself is checked in nubi.test.js.
 *
 * One switch (Settings > Geral > Modo desktop, "Mascote") turns her off
 * everywhere; the shell remembers it in desktop-state.json.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { assert, loadFresh, stubElectron, suite, test } = require('./harness');

function bootedShell() {
  const stub = stubElectron();
  const shell = loadFresh(path.join(__dirname, '..', 'main.js'));
  stub.restore();
  const api = shell.__test;
  api.reset();
  api.createMainWindow(51234);
  api.createOverlayWindow();
  const overlay = api.state().overlayWindow;
  overlay.finishLoad();
  api.setIslandReady(true);
  api.renderIsland();
  return { api, overlay, main: api.state().mainWindow };
}

const lastState = (overlay) => overlay.sent.filter((m) => m.channel === 'nano:overlay-state').at(-1).payload;

suite('mascot in the shell');

test('Nubi is on the island by default', () => {
  const { api, overlay, main } = bootedShell();
  main.hide();
  api.onBackendEvent('chat_activity', { phase: 'thinking' });
  assert.strictEqual(lastState(overlay).mascot, true);
  assert.strictEqual(api.state().shellState.mascot, true);
  assert.strictEqual(api.desktopStatus().mascot, true, 'the page learns the switch from the desktop status');
});

test('switching Nubi off takes her off the island at once', () => {
  const { api, overlay, main } = bootedShell();
  main.hide();
  api.onBackendEvent('chat_activity', { phase: 'thinking' });
  assert.strictEqual(api.setMascot(false), false);
  assert.strictEqual(lastState(overlay).mascot, false, 'the visible island is redrawn without her');
  assert.strictEqual(api.state().shellState.mascot, false);
  assert.strictEqual(api.desktopStatus().mascot, false);
  assert.strictEqual(api.setMascot('yes'), true, 'the value is reduced to a boolean');
  assert.strictEqual(lastState(overlay).mascot, true);
});

test('a saved "mascot": false is read back; anything else means on', () => {
  const { api } = bootedShell();
  assert.strictEqual(api.parseShellState({ mascot: false }).mascot, false);
  assert.strictEqual(api.parseShellState({}).mascot, true, 'older files have no key: she appears');
  assert.strictEqual(api.parseShellState({ mascot: 'no' }).mascot, true, 'only a real false turns her off');
  // The other keys are still read exactly as before.
  const state = api.parseShellState({ overlayEnabled: false, islandMode: 'always', autoUpdate: false });
  assert.strictEqual(state.overlayEnabled, false);
  assert.strictEqual(state.islandMode, 'always');
  assert.strictEqual(state.autoUpdate, false);
});

/* ── The island page draws her ─────────────────────────────────────────── */

suite('mascot on the island page');

const OVERLAY_DIR = path.join(__dirname, '..', 'overlay');
const html = fs.readFileSync(path.join(OVERLAY_DIR, 'overlay.html'), 'utf8');

/** A tiny stand-in for the DOM overlay.js touches, enough to run its render(). */
function fakeElement(tag = '') {
  const attrs = {};
  return {
    tag, children: [], dataset: {}, style: {}, textContent: '', disabled: false, title: '', offsetWidth: 0,
    classList: { add() {}, remove() {} },
    setAttribute(name, value) { attrs[name] = String(value); },
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(attrs, name) ? attrs[name] : null; },
    removeAttribute(name) { delete attrs[name]; },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    addEventListener() {},
  };
}

/** The island page's own scripts, in the order overlay.html loads them. */
function runOverlay({ systemReduces = false } = {}) {
  const nodes = {};
  let render = null;
  const page = fakeElement('html');
  const document = {
    documentElement: page,
    getElementById: (id) => (nodes[id] = nodes[id] || fakeElement()),
    createElement: (tag) => fakeElement(tag),
    createElementNS: (_ns, tag) => fakeElement(tag),
    createTextNode: () => ({}),
  };
  const window = {
    nanoOverlay: { onState: (fn) => { render = fn; } },
    devicePixelRatio: 1,
    matchMedia: (query) => ({ matches: systemReduces && query.includes('reduced-motion'), addEventListener() {} }),
  };
  const context = vm.createContext({
    window, document, Element: function Element() {}, setInterval: () => 0, clearInterval: () => {}, Date,
  });
  for (const [, file] of html.matchAll(/<script src="([^"]+)"/g)) {
    vm.runInContext(fs.readFileSync(path.join(OVERLAY_DIR, file), 'utf8'), context);
  }
  return { island: nodes.island, nodes, page, render: (view) => render(view) };
}

const island = require('../lib/island');
const overlayState = require('../lib/overlay-state');
const shown = (view, extra = {}) => ({ ...island.translate({ visible: true, ...view }, 'pt'), mascot: true, reduceMotion: false, ...extra });
const voice = (state) => island.fromVoiceView(state).view;
const chat = (phase, extra = {}) => island.fromChatActivity({ phase, ...extra }).view;

test('the island page marks whether Nubi is shown', () => {
  const page = runOverlay();
  page.render(shown(chat('thinking')));
  assert.strictEqual(page.island.dataset.mascot, 'true');
  assert.strictEqual(page.island.dataset.icon, 'nubi');
  page.render(shown(chat('thinking'), { mascot: false }));
  assert.strictEqual(page.island.dataset.mascot, 'false');
  assert.strictEqual(page.island.dataset.icon, 'mark', 'off, the N is back');
  page.render(shown(chat('thinking'), { mascot: undefined }));
  assert.strictEqual(page.island.dataset.mascot, 'false', 'a view that does not say so shows the plain N');
});

test('Nubi sits where the N mark sits, at rest and in the pill', () => {
  for (const layout of ['l-idle', 'l-pill']) {
    const start = html.indexOf(`id="${layout}"`);
    const end = html.indexOf('class="layout"', start + 1);
    const block = html.slice(start, end === -1 ? undefined : end);
    assert.ok(/<svg[^>]*class="[^"]*\bnubi\b/.test(block), `${layout} must hold Nubi`);
  }
});

test('each state has its face, and the written state is always there with it', () => {
  const states = [
    [voice(overlayState.fromPhase('TRANSCRIBING')), 'thinking', 'A transcrever…'],
    [voice(overlayState.fromPhase('PROCESSING')), 'thinking', 'A pensar…'],
    [voice(overlayState.fromPhase('SPEAKING')), 'speaking', 'A falar…'],
    [voice(overlayState.fromTurnEnd({ ok: true })), 'done', 'Pronto'],
    // The turn ran, but what NANO said is why there is no answer: not "Pronto".
    [voice(overlayState.fromTurnEnd({ ok: true, answered: false })), 'error', 'Não consegui responder'],
    [voice(overlayState.fromTurnEnd({ ok: true, answered: true })), 'done', 'Pronto'],
    [voice(overlayState.fromTurnEnd({ ok: false, error: 'microphone_failed' })), 'error', 'Sem acesso ao microfone'],
    [voice(overlayState.fromTurnEnd({ cancelled: true, error: 'no_speech' })), 'calm', 'Não ouvi nada'],
    [voice(overlayState.busyView({ active_source: 'wake' })), 'calm', 'O Nano já está ocupado'],
    [chat('thinking'), 'thinking', 'A pensar…'],
    [chat('done'), 'done', 'Pronto'],
    [chat('error'), 'error', 'Não consegui responder'],
    [chat('question'), 'calm', 'Qual delas?'],
  ];
  const page = runOverlay();
  for (const [view, face, label] of states) {
    page.render(shown(view));
    assert.strictEqual(page.island.dataset.icon, 'nubi', label);
    assert.ok(page.nodes['pill-nubi'].dataset.drawn.startsWith(`${face} `), `"${label}" must show the ${face} face`);
    assert.ok(page.nodes['pill-nubi'].children.length > 0, 'and she is really drawn');
    assert.strictEqual(page.nodes['pill-label'].textContent, label);
  }
});

test('a question ("Qual delas?") is not a finished job: she does not smile at it', () => {
  const view = voice(overlayState.fromTurnEnd({ ok: true, clarification: { options: ['Spotify', 'Edge'] } }));
  assert.strictEqual(shown(view).label, 'Qual delas?');
  assert.strictEqual(shown(view).face, 'calm');
});

test('the microphone, a tool and an approval keep their own icon, with or without Nubi', () => {
  const states = [
    [voice(overlayState.fromPhase('COMMAND_LISTENING')), 'mic'],
    [voice(overlayState.fromPhase('WAKE_DETECTED')), 'mic'],
    [chat('working', { tools: ['web_search'] }), 'gear'],
    [island.fromNotice({ kind: 'battery', title: 'Bateria fraca', text: '18%' }).view, 'battery'],
  ];
  const stack = new island.IslandStack();
  stack.approvalRequested('r1', { action: 'FECHAR JANELA', target: 'Discord' });
  states.push([stack.current(), 'shield']);
  for (const mascot of [true, false]) {
    const page = runOverlay();
    for (const [view, icon] of states) {
      page.render(shown(view, { mascot }));
      assert.strictEqual(page.island.dataset.icon, icon);
    }
  }
});

/* ── "Reduzir animações" ───────────────────────────────────────────────── */

suite('reduced motion on the island');

test('the setting reaches the island when the backend starts, and each time it changes', () => {
  const { api, overlay, main } = bootedShell();
  main.hide();
  api.onBackendEvent('chat_activity', { phase: 'thinking' });
  assert.strictEqual(lastState(overlay).reduceMotion, false);
  api.onBackendEvent('ui_motion', { reduceMotion: true });
  assert.strictEqual(lastState(overlay).reduceMotion, true, 'the visible island hears it at once');
  api.onBackendEvent('ui_motion', { reduceMotion: false });
  assert.strictEqual(lastState(overlay).reduceMotion, false);
  api.onBackendEvent('backend_started', { port: 1, lang: 'pt-PT', reduceMotion: true });
  assert.strictEqual(lastState(overlay).reduceMotion, true, 'and it knows from the start, with no window open');
});

test('an event that does not say it plainly changes nothing', () => {
  const { api, overlay, main } = bootedShell();
  main.hide();
  api.onBackendEvent('ui_motion', { reduceMotion: true });
  for (const payload of [null, undefined, {}, { reduceMotion: 'no' }, { reduceMotion: 0 }]) api.onBackendEvent('ui_motion', payload);
  api.onBackendEvent('backend_started', { port: 1, lang: 'pt-PT' });
  api.onBackendEvent('chat_activity', { phase: 'thinking' });
  assert.strictEqual(lastState(overlay).reduceMotion, true);
});

test('either switch stills the page: NANO\'s or Windows\' own', () => {
  const still = (page) => page.page.dataset.reduceMotion;
  const calm = runOverlay();
  assert.strictEqual(still(calm), 'false');
  calm.render(shown(chat('thinking'), { reduceMotion: true }));
  assert.strictEqual(still(calm), 'true');
  calm.render(overlayState.HIDDEN);
  assert.strictEqual(still(calm), 'true', 'also while it slides away');
  calm.render(shown(chat('thinking')));
  assert.strictEqual(still(calm), 'false');
  const windows = runOverlay({ systemReduces: true });
  assert.strictEqual(still(windows), 'true', 'before anything is shown');
  windows.render(shown(chat('thinking')));
  assert.strictEqual(still(windows), 'true', 'NANO\'s switch being off does not undo Windows\' one');
});
