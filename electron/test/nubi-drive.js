#!/usr/bin/env node
/**
 * NANO's face, measured where a person sees it: the shipped app bundle and the
 * real island page, in Electron's own Chromium.
 *
 *     npx electron test/nubi-drive.js                 # JSON on stdout
 *     npx electron test/nubi-drive.js <output-dir>    # and a PNG of each place
 *
 * What only a rendered page can answer, and nubi.test.js cannot:
 *   - Nubi and the N take the same room AND look the same size, on the home
 *     screen, in the chat and in voice mode (measured on the painted pixels);
 *   - every phase of a turn shows its face, with the state written next to it;
 *   - she moves only when large, only a blink at rest, and not at all with
 *     "Reduzir animações", in the app and on the island;
 *   - the island keeps the microphone while it listens, mascot on or off.
 *
 * With an output directory, run it again with --force-device-scale-factor=1.25
 * and =1.5 to see the small faces as Windows shows them at 125% and 150%.
 */
'use strict';

const { app, BrowserWindow } = require('electron');
// The UI copy checked here is the Portuguese original.
app.commandLine.appendSwitch('lang', 'pt-PT');
const fs = require('fs');
const http = require('http');
const path = require('path');
const island = require('../lib/island');
const overlayState = require('../lib/overlay-state');
const { resolveStaticPath } = require('./lib/static-root');
const { watchdog } = require('./lib/watchdog');

const OUT_DIR = path.join(__dirname, '..', '..', 'frontend', 'out');
const PAGE_READY = fs.readFileSync(path.join(__dirname, 'lib', 'page-ready.js'), 'utf8');
const SHOTS = (() => {
  const last = process.argv[process.argv.length - 1];
  return last.endsWith('nubi-drive.js') || last.startsWith('--') ? '' : path.resolve(last);
})();
const guard = watchdog({ label: 'nubi-drive', ms: 120000 });

const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.png': 'image/png',
};

/** Runs before the app's own scripts: the shell, the backend and the clock. */
const STAGE = String.raw`
(() => {
  const ask = new URLSearchParams(location.search);
  window.nanoApp = { isDesktop: true, getDesktopStatus: async () => ({ mascot: ask.get('mascot') !== '0' }),
    getWindowState: async () => ({ maximized: false, focused: true, fullScreen: false }), onWindowState: () => () => {},
    getUpdateStatus: async () => null, onUpdateState: () => () => {} };
  const answers = {
    get_preferences: () => ({ theme: ask.get('theme') || 'dark', reduceMotion: ask.get('still') === '1',
                              displayName: 'Ana', advancedMode: false }),
    get_providers: () => ({ mode: 'AUTO', modes: ['AUTO'], preferredCloud: 'google', cloudProviders: ['google'],
      google: { id: 'google', name: 'Google', kind: 'cloud', role: 'cloud', state: 'READY', model: 'm', models: ['m'], records: [],
        secret: { configured: true, masked: '', source: 'encrypted_store', encrypted: true }, tiers: { fast: 'm', complex: 'm' }, detail: '' },
      cooldowns: {}, route: { provider: 'google', model: 'm', usable: true, fallback: false, mode: 'AUTO', alternatives: [], reason: '' } }),
    list_conversations: () => ({ ok: true, conversations: [], activeId: 'c1' }),
    get_conversation_history: () => [],
    get_system_readiness: () => ({ agent: { state: 'READY', pending_permissions: 0 },
      voice: { state: ask.get('voice') || 'READY', blockers: [], enabled: true, canSpeak: true },
      wakeWord: { state: 'DISABLED', modelStatus: '' }, wakePhrase: { state: 'DISABLED' },
      model: { state: 'READY', local: { model: '', online: false, modelReady: false, enabled: false },
               cloud: { model: 'm', configured: true }, provider: 'google' },
      worker: { state: 'READY', running: true, queue_size: 0, poll_interval: 5 },
      providers: {}, emergencyStop: false, autonomyMode: 'SAFE', browser: { state: 'DISABLED' }, vision: { state: 'DISABLED' } }),
    get_command_center_state: () => ({ activities: [], tasks: [], counts: {} }),
    send_message: () => ({ ok: true }),
    read_aloud: (id) => ({ ok: true, id }),
  };
  window.eel = new Proxy({}, { get: (_t, name) => (typeof name === 'string'
    ? (...args) => (cb) => { if (typeof cb === 'function') setTimeout(() => cb(answers[name] ? answers[name](...args) : null), 0); }
    : undefined) });
  // Every timer the page keeps, so a nine-second blink can be asked for now.
  window.__timers = new Map();
  const set = window.setInterval.bind(window), clear = window.clearInterval.bind(window);
  window.setInterval = (run, ms, ...rest) => { const id = set(run, ms, ...rest); window.__timers.set(id, { run, ms }); return id; };
  window.clearInterval = (id) => { window.__timers.delete(id); clear(id); };
})();`;

/** Shared by both pages: what is on screen, and what is moving. */
const EYES = String.raw`
  const q = (selector) => document.querySelector(selector);
  const box = (selector) => {
    const r = q(selector)?.getBoundingClientRect();
    return r ? { x: r.x, y: r.y, width: r.width, height: r.height } : null;
  };
  const seen = (selector) => {
    const el = q(selector);
    return Boolean(el && el.checkVisibility() && el.getBoundingClientRect().width > 0);
  };
  const moving = (inside) => document.getAnimations()
    .filter((a) => a.playState === 'running' && (!inside || a.effect.target.closest(inside)))
    .map((a) => (a.animationName || a.transitionProperty) + (a.effect.getTiming().iterations === Infinity ? '*' : ''));
  const { waitFor, sleep, nextFrame } = window.__ready;`;

function serve() {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const page = req.url.split('?')[0];
      const file = resolveStaticPath(OUT_DIR, page === '/' ? '/index.html' : page);
      if (file === null || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); res.end(); return; }
      let body = fs.readFileSync(file);
      if (file.endsWith('index.html')) body = body.toString('utf8').replace('<head>', () => `<head><script>${STAGE}</script>`);
      res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' });
      res.end(body);
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => resolve(server));
  });
}

const steps = [];
const ok = (label, pass, detail = '') => steps.push({
  label, pass: Boolean(pass), detail: typeof detail === 'string' ? detail : JSON.stringify(detail),
});
/** A value written into page code: JSON, with nothing left that ends a script or a line. */
const literal = (value) => JSON.stringify(value).replace(/[<>\u2028\u2029]/g,
  (char) => '\\u' + char.charCodeAt(0).toString(16).padStart(4, '0'));
const same = (a, b, slack = 0.5) => Boolean(a && b) && ['x', 'y', 'width', 'height'].every((key) => Math.abs(a[key] - b[key]) <= slack);

app.disableHardwareAcceleration();
// The app's window closes before the island's opens; that is not the end.
app.on('window-all-closed', () => {});

app.whenReady().then(async () => {
  const server = await serve();
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });

  /* The system's own "reduce motion" is said here, never left to the machine:
     GitHub's Windows runners have animations off, and there every step that
     expects her to move failed while the app did exactly the right thing. */
  const system = (win, motion) => win.webContents.debugger.sendCommand('Emulation.setEmulatedMedia',
    { features: [{ name: 'prefers-reduced-motion', value: motion }] });
  const open = async (width, height, extra = {}) => {
    const win = new BrowserWindow({
      width, height, show: false, useContentSize: true, frame: false, ...extra,
      webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, backgroundThrottling: false,
                        ...(extra.webPreferences || {}) },
    });
    await win.loadURL('about:blank');  // the command below never answers without a page
    win.webContents.debugger.attach('1.3');
    await system(win, 'no-preference');
    return win;
  };
  const run = (win, body) => win.webContents.executeJavaScript(`(async () => { ${PAGE_READY}\n${EYES}\n${body} })()`, true);
  const shot = async (win, name) => {
    if (SHOTS) fs.writeFileSync(path.join(SHOTS, `${name}.png`), (await win.webContents.capturePage()).toPNG());
  };

  /** How wide the painted face is, in screen pixels: what an eye compares. */
  const painted = async (win, rect) => {
    const image = await win.webContents.capturePage({
      x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) });
    const across = image.getSize().width, data = image.toBitmap();
    let left = across, right = -1;
    for (let i = 0; i < data.length; i += 4) {
      if (Math.abs(data[i] - data[0]) + Math.abs(data[i + 1] - data[1]) + Math.abs(data[i + 2] - data[2]) < 60) continue;
      const x = (i / 4) % across;
      if (x < left) left = x;
      if (x > right) right = x;
    }
    return right - left + 1;
  };

  /* ── The app ─────────────────────────────────────────────────────────── */

  const win = await open(1280, 800);
  // A page that broke says why, instead of only "the home screen did not appear".
  win.webContents.on('console-message', (event) => { if (event.level === 'error' && !/404/.test(event.message)) console.error('page: ' + event.message); });
  win.showInactive();
  const visit = async (query, mascot = true) => {
    guard.phase(`the app with ${query}`);
    await win.loadURL(`http://127.0.0.1:${server.address().port}/?${query}`);
    const ready = await run(win, `
      const face = await waitFor(() => q('.chat-hero [data-face="${mascot ? 'nubi' : 'mark'}"]') && window.__nanoHandlers?.on_stream_end);
      await document.fonts.ready; await sleep(400);
      return Boolean(face);`);
    if (!ready) throw new Error(`the home screen did not appear for ${query}`);
  };
  const say = (name, ...args) => run(win, `window.__nanoHandlers[${literal(name)}](...${literal(args)}); await sleep(250);`);
  const answer = `[...document.querySelectorAll('.msg--assistant')].at(-1)`;
  const openVoice = () => run(win, `
    (await waitFor(() => q('button[aria-label^="Modo de voz"]')))?.click();
    await waitFor(() => q('.voice-mode__orb .nano-face')); await sleep(400);`);

  const measure = async (mascot) => {
    const look = {};
    const kind = mascot ? 'nubi' : 'n';
    await visit(`mascot=${mascot ? 1 : 0}&still=1`, mascot);
    look.home = await run(win, `return { face: box('.chat-hero .nano-face'), title: box('.chat-hero__title') };`);
    look.home.ink = await painted(win, look.home.face);
    await shot(win, `inicio-escuro-${kind}`);
    await say('on_stream_start', 'm1', 'Que horas são em Tóquio?');
    look.thinking = await run(win, `return { face: box('.msg--assistant .msg__avatar'), name: box('.msg--assistant .msg__author') };`);
    await say('on_stream_end', 'm1', { msg_id: 'm1', text: 'Em Tóquio são 21:40.', ok: true, status: [], meta: {} });
    look.chat = await run(win, `return { face: box('.msg--assistant .msg__avatar'), name: box('.msg--assistant .msg__author') };`);
    look.chat.ink = await painted(win, look.chat.face);
    await visit(`mascot=${mascot ? 1 : 0}&still=1`, mascot);
    await openVoice();
    look.voice = await run(win, `return { face: box('.voice-mode__orb .nano-face'), orb: box('.voice-mode__orb'),
      status: box('.voice-mode__status') };`);
    look.voice.ink = await painted(win, look.voice.face);
    await shot(win, `voz-escuro-${kind}`);
    return look;
  };
  const nubi = await measure(true), mark = await measure(false);
  for (const [place, parts] of [['home', ['face', 'title']], ['thinking', ['face', 'name']], ['chat', ['face', 'name']],
                                ['voice', ['face', 'orb', 'status']]]) {
    ok(`Nubi and the N take the same room: ${place}`, parts.every((part) => same(nubi[place][part], mark[place][part])),
      { nubi: nubi[place], mark: mark[place] });
  }
  for (const place of ['home', 'chat', 'voice']) {
    // The N's own edge fades out, so its solid part measures a little narrower.
    const [a, b] = [nubi[place].ink, mark[place].ink];
    ok(`Nubi and the N look the same size: ${place}`, a > 10 && Math.abs(a - b) <= 0.08 * a, `nubi ${a}px, N ${b}px`);
  }

  /* Each phase of a voice turn: its face, its words, and no jump between them. */
  await visit('theme=dark');
  await openVoice();
  const phases = [
    ['WAKE_DETECTED', 'listening', 'A acordar…'], ['COMMAND_LISTENING', 'listening', 'A ouvir…'],
    ['TRANSCRIBING', 'thinking', 'A transcrever…'], ['PROCESSING', 'thinking', 'A pensar…'],
    ['SPEAKING', 'speaking', 'A falar…'], ['IDLE', 'calm', 'Carrega no botão ou em Espaço para falar'],
  ];
  const places = [];
  for (const [phase, mood, words] of phases) {
    await say('on_voice_phase', phase, '');
    const now = await run(win, `return { face: q('.voice-mode .nubi')?.getAttribute('class'), words: q('.voice-mode__status')?.textContent,
      at: box('.voice-mode .nubi'), moving: moving('.nubi') };`);
    places.push(now.at);
    ok(`voice mode, ${phase}: the ${mood} face and the words`, now.face?.includes(`nubi--${mood} `) && now.words === words, now);
    ok(`voice mode, ${phase}: ${mood === 'speaking' ? 'only the mouth moves' : 'she is still'}`,
      JSON.stringify(now.moving) === (mood === 'speaking' ? '["nubi-speak*"]' : '[]'), now.moving);
    await shot(win, `voz-escuro-${phase.toLowerCase()}`);
  }
  ok('voice mode: the face stays in one place through the whole turn', places.every((at) => same(at, places[0])), places);

  /* A turn that ends well, and one that does not. */
  await visit('theme=dark');
  await say('on_stream_start', 'm1', 'Que horas são em Tóquio?');
  const faceOf = `${answer}?.querySelector('.msg__avatar .nubi')?.getAttribute('class')`;
  ok('chat: she thinks while the answer is pending', (await run(win, `return ${faceOf};`))?.includes('nubi--thinking '));
  await say('on_stream_end', 'm1', { msg_id: 'm1', text: 'Em Tóquio são 21:40.', ok: true, status: [], meta: {} });
  ok('chat: the "done" face when the answer arrives', (await run(win, `return ${faceOf};`))?.includes('nubi--done '));
  ok('chat: and then she is calm again', await run(win, `return waitFor(() => ${faceOf}.includes('nubi--calm '));`));
  await run(win, `${answer}.querySelector('button[aria-label="Ler em voz alta"]').click(); await sleep(250);`);
  ok('chat: she speaks while the answer is read aloud', (await run(win, `return ${faceOf};`))?.includes('nubi--speaking '));
  await say('on_stream_start', 'm2', 'E em Lisboa?');
  await say('on_stream_error', 'm2', { code: 'provider_unavailable', detail: 'sem ligação' });
  const broken = await run(win, `return { face: ${faceOf}, amber: getComputedStyle(${answer}.querySelector('.nubi__alert')).fill,
    said: ${answer}.textContent, small: moving('.nubi--small') };`);
  ok('chat: a failed answer has the problem face, in amber, and says so',
    broken.face?.includes('nubi--error ') && broken.amber === 'rgb(242, 193, 78)' && /não foi possível responder/i.test(broken.said), broken);
  ok('chat: the small face never moves', broken.small.length === 0, broken.small);
  await shot(win, 'chat-escuro-erro');

  /* A reply that explains why there is no answer (no key, no internet) ends
     well for the backend. Her face must not read it as a job done. */
  await visit('theme=dark');
  const apology = 'O modelo local ainda não está disponível.';
  await say('on_stream_start', 'm4', 'Olá');
  await say('on_stream_end', 'm4', { msg_id: 'm4', text: apology, ok: true, status: [], meta: { provider: 'ollama', model: 'm', unanswered: true } });
  const explained = await run(win, `return { face: ${faceOf}, said: ${answer}.textContent };`);
  ok('chat: a reply that says why there is no answer has the problem face',
    explained.face?.includes('nubi--error ') && explained.said.includes(apology), explained);
  await say('on_stream_start', 'm5', 'Fecha a janela');
  await say('on_stream_end', 'm5', { msg_id: 'm5', text: 'Qual delas?', ok: true, status: [], meta: {},
    clarification: { question: 'Qual delas?', options: [{ label: 'Spotify', reply: 'Spotify' }] } });
  const asked = await run(win, `return ${faceOf};`);
  ok('chat: a question back is calm, not pleased', asked?.includes('nubi--calm '), asked);
  await openVoice();
  const spoken = async (id, text, answered) => {
    await say('on_voice_exchange', id, 'Olá', text, answered);
    return run(win, `return { face: q('.voice-mode .nubi')?.getAttribute('class'), shown: q('.voice-mode__answer')?.textContent };`);
  };
  const unsaid = await spoken('v1', apology, false), said = await spoken('v2', 'Olá, Ana.', true);
  ok('voice mode: a spoken "I cannot" has the problem face, a real answer the calm one',
    unsaid.face?.includes('nubi--error ') && unsaid.shown.includes(apology) && said.face?.includes('nubi--calm '), [unsaid, said]);

  /* A typed answer still on its way is not "voice is not set up": no problem face. */
  await visit('theme=dark');
  await say('on_stream_start', 'm3', 'Resume este texto.');
  await run(win, `document.dispatchEvent(new KeyboardEvent('keydown', { key: 'M', code: 'KeyM', ctrlKey: true, shiftKey: true, bubbles: true }));
    await sleep(400);`);
  const waiting = await run(win, `return { face: q('.voice-mode .nubi')?.getAttribute('class'), words: q('.voice-mode__status')?.textContent };`);
  ok('voice mode: opened while an answer is on its way, she thinks and says so',
    waiting.face?.includes('nubi--thinking ') && waiting.words === 'A pensar…', waiting);

  /* The blink: large and calm only, every nine seconds, never with motion off. */
  const blink = `
    const timer = [...window.__timers.values()].find((t) => t.ms === 9000);
    const before = moving('.nubi');
    timer?.run(); await waitFor(() => /nubi--blink/.test(q('.chat-hero .nubi').getAttribute('class')), 400); await nextFrame();
    return { timer: Boolean(timer), before, after: moving('.nubi'), others: [...window.__timers.values()].filter((t) => t.ms < 1000).length };`;
  await visit('theme=dark');
  const lively = await run(win, blink);
  ok('home: at rest nothing on her moves, then one blink every nine seconds',
    lively.timer && lively.before.length === 0 && lively.after.length > 0 && lively.after.every((name) => /^nubi-blink-[ab]$/.test(name)), lively);
  await visit('theme=dark&still=1');
  const still = await run(win, blink);
  ok('home: with "Reduzir animações" she does not even blink', still.after.length === 0, still);
  await openVoice();
  await say('on_voice_phase', 'SPEAKING', '');
  const mute = await run(win, `return moving('.nubi');`);
  ok('voice mode: with "Reduzir animações" the mouth is still', mute.length === 0, mute);
  // The switch in NANO is off, but Windows itself asks for less motion.
  await system(win, 'reduce');
  await visit('theme=dark');
  const systemStill = await run(win, blink);
  await openVoice();
  await say('on_voice_phase', 'SPEAKING', '');
  const quiet = await run(win, `return moving('.nubi');`);
  ok('app: she is as still when the system asks for less motion', systemStill.after.length === 0 && quiet.length === 0, [systemStill, quiet]);
  await system(win, 'no-preference');

  /* Voice that cannot start is a problem, not a smile. */
  await visit('theme=dark&voice=NOT_CONFIGURED');
  await run(win, `document.dispatchEvent(new KeyboardEvent('keydown', { key: 'M', code: 'KeyM', ctrlKey: true, shiftKey: true, bubbles: true }));
    await sleep(500);`);
  const unable = await run(win, `return { open: seen('.voice-mode'), face: q('.voice-mode .nubi')?.getAttribute('class'), words: q('.voice-mode__status')?.textContent };`);
  ok('voice mode: voice that is not ready has the problem face and says why',
    unable.open && unable.face?.includes('nubi--error ') && /A voz não está pronta/.test(unable.words), unable);
  await shot(win, 'voz-escuro-sem-voz');

  /* The light theme: the outline is there. */
  await visit('theme=light');
  const light = await run(win, `return { theme: document.documentElement.dataset.theme, edge: getComputedStyle(q('.chat-hero .nubi__edge')).stroke };`);
  ok('light theme: she has a visible outline', light.theme === 'light' && light.edge === 'rgb(106, 146, 209)', light);
  if (SHOTS) {
    await shot(win, 'inicio-claro-nubi');
    await say('on_stream_start', 'm1', 'Que horas são em Tóquio?');
    await say('on_stream_end', 'm1', { msg_id: 'm1', text: 'Em Tóquio são 21:40, mais nove horas do que em Lisboa.', ok: true, status: [], meta: {} });
    await run(win, 'await sleep(1700);');
    await shot(win, 'chat-claro');
    await say('on_stream_start', 'm2', 'E em Lisboa?');
    await say('on_stream_error', 'm2', { code: 'provider_unavailable', detail: 'sem ligação' });
    await shot(win, 'chat-claro-erro');
    await visit('theme=light');
    await openVoice();
    for (const [phase] of phases) { await say('on_voice_phase', phase, ''); await shot(win, `voz-claro-${phase.toLowerCase()}`); }
  }
  win.destroy();

  /* ── The island ──────────────────────────────────────────────────────── */

  guard.phase('the island');
  const pill = await open(560, 220, { backgroundColor: '#2b3040',
    webPreferences: { preload: path.join(__dirname, '..', 'overlay', 'preload.js') } });
  pill.showInactive();
  await pill.loadFile(path.join(__dirname, '..', 'overlay', 'overlay.html'));
  await pill.webContents.insertCSS('html, body { background: linear-gradient(120deg, #3b4a6b, #20242f) !important; }');
  const voice = (state) => island.fromVoiceView(state).view;
  const chat = (phase, tools) => island.fromChatActivity({ phase, tools }).view;
  const states = {
    ouvir: voice(overlayState.fromPhase('COMMAND_LISTENING')), pensar: voice(overlayState.fromPhase('PROCESSING')),
    falar: voice(overlayState.fromPhase('SPEAKING')), feito: voice(overlayState.fromTurnEnd({ ok: true })),
    problema: chat('error'), trabalhar: chat('working', ['web_search']),
    parada: new island.IslandStack().current({ alwaysVisible: true }),
  };
  const present = async (view, { mascot = true, still: reduceMotion = false } = {}) => {
    pill.webContents.send('nano:overlay-state', { ...island.translate(view, 'pt'), mascot, reduceMotion });
    return run(pill, `await sleep(700);
      const icons = [...document.querySelectorAll('#island .tile svg, #island .lead svg')].filter((el) => el.checkVisibility())
        .map((el) => el.id || el.getAttribute('class'));
      return { icon: q('#island').dataset.icon, icons, words: q('#pill-label').textContent, label: box('#pill-label'), pill: box('#island'),
        edge: q('#pill-nubi').dataset.drawn || '', moving: moving(), nubi: moving('.nubi'), still: document.documentElement.dataset.reduceMotion };`);
  };
  for (const mascot of [true, false]) {
    const heard = await present(states.ouvir, { mascot });
    ok(`island: listening shows the microphone, mascot ${mascot ? 'on' : 'off'}, and says so`,
      heard.icon === 'mic' && heard.icons.some((name) => /mic/.test(name)) && !heard.icons.some((name) => /nubi/.test(name))
        && heard.words === 'A ouvir…', heard);
  }
  const faces = { pensar: ['thinking', 'A pensar…'], falar: ['speaking', 'A falar…'], feito: ['done', 'Pronto'],
                  problema: ['error', 'Não consegui responder'] };
  for (const [name, [mood, words]] of Object.entries(faces)) {
    const on = await present(states[name]);
    ok(`island, ${name}: the ${mood} face, still, with the state in words`,
      on.icons.includes('pill-nubi') && on.edge.startsWith(`${mood} `) && on.words === words && on.nubi.length === 0, on);
    const off = await present(states[name], { mascot: false });
    ok(`island, ${name}: switching to the N moves nothing`, same(on.pill, off.pill) && same(on.label, off.label)
      && !off.icons.includes('pill-nubi') && off.words === words, { on: [on.pill, on.label], off: [off.pill, off.label] });
  }
  for (const [name, view] of Object.entries(states)) {
    const calm = await present(view, { still: true });
    ok(`island, ${name}: nothing moves with "Reduzir animações"`, calm.still === 'true' && calm.moving.length === 0, calm.moving);
  }
  const lit = await present(states.ouvir);
  ok('island: without it, the open microphone still pulses', lit.still === 'false' && lit.moving.length > 0, lit.moving);
  await system(pill, 'reduce');
  const hushed = await present(states.ouvir);
  ok('island: the microphone stays, still, when the system asks for less motion',
    hushed.icon === 'mic' && hushed.words === 'A ouvir…' && hushed.moving.length === 0, hushed);
  await system(pill, 'no-preference');
  if (SHOTS) {
    for (const [name, view] of Object.entries(states)) { await present(view, { still: true }); await shot(pill, `ilha-${name}`); }
  }
  pill.destroy();

  const failed = steps.filter((step) => !step.pass);
  for (const step of steps) console.error(`  [${step.pass ? 'PASS' : 'FAIL'}] ${step.label}${step.pass ? '' : ` - ${step.detail}`}`);
  process.stdout.write(JSON.stringify({ ok: failed.length === 0, steps }, null, 2));
  guard.disarm();
  server.close();
  app.exit(failed.length ? 1 : 0);
}).catch((err) => { guard.disarm(); console.error(err); app.exit(1); });
