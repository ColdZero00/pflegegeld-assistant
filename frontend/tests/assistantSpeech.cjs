const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ts = require('typescript');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../src/useAssistantSpeech.ts'), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS } }).outputText;
let requests = [], sources = [], contexts = [], localCalls = [], cleanups = [];
let frames = new Map(), timers = new Map(), deadlines = new Map(), nextId = 0, pendingLocal, decodePending;
const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const tick = () => new Promise(resolve => setImmediate(resolve));
class AssessmentErrorMock extends Error {
  constructor(status, message, privacyStatus = null, speechStatus = null) {
    super(message); this.status = status; this.privacyStatus = privacyStatus; this.speechStatus = speechStatus;
  }
}
class AudioContextMock {
  constructor() { this.currentTime = 10; this.state = 'running'; this.sampleRate = 24000; this.destination = {}; contexts.push(this); }
  resume() { return Promise.resolve(); }
  close() { this.state = 'closed'; return Promise.resolve(); }
  createBuffer() { return {}; }
  createBufferSource() {
    const item = { connect() {}, disconnect() { this.disconnected = true; }, start() { this.started = true; }, stop() { this.stopped = true; } };
    sources.push(item); return item;
  }
  decodeAudioData() { return decodePending?.promise ?? Promise.resolve({ duration: 2 }); }
}
const local = {
  stop() { pendingLocal?.resolve(false); pendingLocal = undefined; },
  speak(text, options) { const job = deferred(); pendingLocal = job; localCalls.push({ text, options, job }); return job.promise; },
};
const exportsMock = {};
const loggedEvents = [];
vm.runInNewContext(compiled, {
  require(name) {
    if (name === 'react') return { useRef: value => ({ current: value }), useCallback: fn => fn, useEffect: fn => { const done = fn(); if (done) cleanups.push(done); } };
    if (name === './useLocalSpeech') return { useLocalSpeech: () => local };
    if (name === './debugLog') return { logEvent: event => loggedEvents.push(event), timingContext: () => ({}), timingNow: () => performance.now() };
    if (name === './assessmentApi') return { AssessmentError: AssessmentErrorMock, getAssistantAudio(access, revision, text, signal, purpose) { const job = deferred(); requests.push({ access, revision, text, signal, purpose, job }); return job.promise; } };
    throw new Error(name);
  },
  exports: exportsMock, module: { exports: exportsMock }, AbortController, performance,
  atob: text => Buffer.from(text, 'base64').toString('binary'),
  window: {
    AudioContext: AudioContextMock,
    requestAnimationFrame(fn) { const id = ++nextId; frames.set(id, fn); return id; },
    cancelAnimationFrame(id) { frames.delete(id); },
    setInterval(fn) { const id = ++nextId; timers.set(id, fn); return id; },
    clearInterval(id) { timers.delete(id); },
    setTimeout(fn) { const id = ++nextId; deadlines.set(id, fn); return id; },
    clearTimeout(id) { deadlines.delete(id); },
  },
});
function fixture(text = 'Hi!') {
  const characters = Array.from(text);
  return { text, media_type: 'audio/wav', audio_base64: 'UklGRg==', alignment: {
    characters, character_start_times_seconds: characters.map((_, i) => i * .2),
    character_end_times_seconds: characters.map((_, i) => i * .2 + .1),
  } };
}
function callbacks(extra = {}) {
  const text = [], progress = [], modes = [], issues = [];
  return { text, progress, modes, issues, options: { access: { id: 'session', token: 'bearer' }, revision: 3, remote: true,
    onText: value => text.push(value), onProgress: value => progress.push(value), onMode: value => modes.push(value), onIssue: value => issues.push(value), ...extra } };
}
function frame() { const pending = [...frames.values()]; frames.clear(); pending.forEach(fn => fn()); }
function interval() { [...timers.values()].forEach(fn => fn()); }

(async () => {
  const hook = exportsMock.useAssistantSpeech('en');
  hook.unlock();
  const first = callbacks();
  const spoken = hook.speak('Unfiltered source.', first.options);
  assert.equal(first.progress.length, 0, 'no captions move during the server request');
  assert.equal(requests.at(-1).revision, 3);
  requests.at(-1).job.resolve(fixture());
  await tick();
  assert.equal(first.text.at(-1), 'Hi!', 'captions use filtered spoken response, not submitted text');
  assert.equal(first.modes.at(-1), 'elevenlabs');
  assert.equal(first.progress.at(-1).time, 0);
  const audio = contexts.at(-1), player = sources.at(-1);
  audio.currentTime = 10.15; frame();
  assert.ok(Math.abs(first.progress.at(-1).time - .15) < 1e-9, 'captions read the playback clock');
  audio.state = 'suspended'; frame(); await tick(); frame();
  assert.ok(Math.abs(first.progress.at(-1).time - .15) < 1e-9, 'paused audio cannot move captions on wall time');
  audio.state = 'running'; audio.currentTime = 10.7; frame();
  assert.ok(Math.abs(first.progress.at(-1).time - .7) < 1e-9);
  player.onended();
  assert.equal(await spoken, 'elevenlabs');
  assert.equal(frames.size, 0, 'ending playback releases animation work');
  assert.equal(deadlines.size, 0, 'the preparation watchdog ends before playback');
  assert.equal(player.disconnected, true);

  const fillerData = callbacks({ purpose: 'filler' });
  const fillerPlayback = hook.speak('Invented filler.', fillerData.options);
  assert.equal(requests.at(-1).purpose, 'filler');
  requests.at(-1).job.resolve(fixture()); await tick();
  assert.equal(loggedEvents.filter(event => event.name === 'playback_start').at(-1).purpose, 'filler');
  sources.at(-1).onended();
  assert.equal(await fillerPlayback, 'elevenlabs');

  const cancelled = callbacks();
  const waiting = hook.speak('Cancelled request.', cancelled.options);
  const cancelledRequest = requests.at(-1), previousSources = sources.length;
  hook.stop();
  assert.equal(await waiting, null, 'cancel settles immediately before a response arrives');
  assert.equal(cancelledRequest.signal.aborted, true);
  cancelledRequest.job.resolve(fixture()); await tick();
  assert.equal(sources.length, previousSources, 'late response cannot play after cancellation');
  assert.equal(cancelled.progress.length, 0);
  assert.equal(cancelled.issues.length, 0, 'cancellation does not report a spurious provider failure');

  decodePending = deferred();
  const decoding = hook.speak('Cancelled decoding.', callbacks().options);
  requests.at(-1).job.resolve(fixture()); await tick();
  hook.stop(); assert.equal(await decoding, null);
  const beforeDecode = sources.length;
  decodePending.resolve({ duration: 2 }); decodePending = undefined; await tick();
  assert.equal(sources.length, beforeDecode, 'late decoder completion cannot start playback');

  const old = hook.speak('First turn.', callbacks().options);
  const oldRequest = requests.at(-1);
  const newerData = callbacks(), newer = hook.speak('Second turn.', newerData.options);
  assert.equal(await old, null, 'a newer turn settles and aborts the old one');
  oldRequest.job.resolve(fixture('Old')); requests.at(-1).job.resolve(fixture('New')); await tick();
  assert.equal(newerData.text.at(-1), 'New');
  const activePlayer = sources.at(-1), lateEnd = activePlayer.onended;
  hook.stop(); assert.equal(await newer, null); lateEnd();
  assert.equal(activePlayer.stopped, true);
  assert.equal(frames.size, 0);

  const fallbackData = callbacks(), fallback = hook.speak('Local backup.', fallbackData.options);
  requests.at(-1).job.reject(new Error('provider unavailable')); await tick();
  assert.equal(fallbackData.modes.length, 0, 'queued backup speech is not counted as playback');
  assert.equal(fallbackData.issues.at(-1), 'unavailable');
  localCalls.at(-1).options.onWord(0); interval();
  assert.equal(fallbackData.modes.at(-1), 'local', 'first speech callback starts playback timing');
  assert.ok(fallbackData.progress.at(-1).time > 0);
  for (let i = 0; i < 10; i++) interval();
  assert.ok(fallbackData.progress.at(-1).time > .2, 'backup captions continue smoothly without further native boundary events');
  localCalls.at(-1).job.resolve(true); await tick();
  assert.equal(await fallback, 'local');
  assert.equal(timers.size, 0);

  for (const status of ['voice_plan', 'billing', 'access', 'untrusted-provider-detail']) {
    const failure = callbacks(), backup = hook.speak('Hello.', failure.options);
    requests.at(-1).job.reject(new AssessmentErrorMock(503, 'Untrusted provider text must never become UI copy.', null, status));
    await tick();
    assert.equal(failure.issues.at(-1), status === 'untrusted-provider-detail' ? 'unavailable' : status,
      'safe account/permission categories survive the fallback');
    localCalls.at(-1).options.onWord(0);
    assert.equal(failure.modes.at(-1), 'local');
    assert.equal(JSON.stringify(failure.issues).includes('Untrusted'), false);
    localCalls.at(-1).job.resolve(true); await tick();
    assert.equal(await backup, 'local');
  }

  const timeoutData = callbacks(), timedOut = hook.speak('Slow request.', timeoutData.options);
  const slowRequest = requests.at(-1);
  [...deadlines.values()].forEach(fn => fn()); await tick();
  assert.equal(slowRequest.signal.aborted, true, 'stalled preparation aborts its network request');
  localCalls.at(-1).options.onWord(0);
  assert.equal(timeoutData.modes.at(-1), 'local');
  slowRequest.job.resolve(fixture('Late')); await tick();
  assert.notEqual(timeoutData.text.at(-1), 'Late', 'a response after timeout cannot replace backup speech');
  localCalls.at(-1).job.resolve(true); await tick();
  assert.equal(await timedOut, 'local');

  const textData = callbacks({ remote: false });
  const count = requests.length, textOnly = hook.speak('Hello', textData.options);
  localCalls.at(-1).job.resolve(false); await tick();
  assert.equal(requests.length, count, 'unconfigured TTS never calls the provider endpoint');
  assert.equal(textData.modes.at(-1), 'text');
  for (let i = 0; i < 20; i++) interval();
  assert.equal(await textOnly, 'text');
  assert.equal(timers.size, 0);

  const invalid = fixture(); invalid.alignment.character_start_times_seconds[1] = -1;
  assert.throws(() => exportsMock.validateAssistantAudio(invalid));
  const mismatched = fixture(); mismatched.alignment.characters[0] = 'x';
  assert.throws(() => exportsMock.validateAssistantAudio(mismatched));
  cleanups.forEach(fn => fn()); await tick();
  assert.equal(contexts.at(-1).state, 'closed', 'unmount closes the private in-memory audio context');
  assert.equal(frames.size + timers.size + deadlines.size, 0);
  console.log('Assistant speech playback, alignment clock, cancellation and fallback checks passed.');
})().catch(error => { console.error(error); process.exitCode = 1; });
