// Exercise the actual hook against deterministic browser media APIs. No audio
// devices, network, browser speech engine, or additional test packages needed.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/useAudioRecorder.ts'), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS },
}).outputText;

function harness(options = {}) {
  const state = { values: [], cleanups: [], devices: [], streams: [], contexts: [], attempts: [],
    intervals: new Map(), timeouts: new Map(), now: 1000, amplitude: 0, timerId: 0, mediaRequests: 0, events: [] };
  const makeStream = () => {
    const track = { stops: 0, stop() { this.stops++; } };
    const stream = { getTracks: () => [track], track };
    state.streams.push(stream);
    return stream;
  };
  class Recorder {
    static isTypeSupported(type) { return (options.types ?? ['audio/webm;codecs=opus']).includes(type); }
    constructor(stream, config) {
      state.attempts.push(config);
      if (options.rejectBitrate && config?.audioBitsPerSecond) throw new Error('Unsupported bitrate');
      this.stream = stream; this.mimeType = config?.mimeType ?? 'audio/webm';
      this.state = 'inactive'; this.stopCalls = 0;
      state.devices.push(this);
    }
    start(slice) {
      this.state = 'recording'; this.slice = slice;
      if (options.startError) this.onerror?.();
    }
    stop() { this.stopCalls++; this.state = 'inactive'; }
    data(size = 16, type = this.mimeType) { this.ondataavailable?.({ data: new Blob([new Uint8Array(size)], { type }) }); }
    end() { this.onstop?.(); }
  }
  class Audio {
    constructor() { this.closed = 0; this.state = options.contextState ?? 'running'; state.contexts.push(this); }
    close() { this.closed++; return Promise.resolve(); }
    resume() { return Promise.resolve(); }
    createMediaStreamSource() { return { connect() {} }; }
    createAnalyser() { return { fftSize: 1024, getFloatTimeDomainData(array) { array.fill(state.amplitude); } }; }
  }
  const windowMock = {
    isSecureContext: options.secure !== false,
    setTimeout(callback, ms) { const id = ++state.timerId; state.timeouts.set(id, { callback, ms }); return id; },
    clearTimeout(id) { state.timeouts.delete(id); },
    setInterval(callback, ms) { const id = ++state.timerId; state.intervals.set(id, { callback, ms }); return id; },
    clearInterval(id) { state.intervals.delete(id); },
    ...(options.audio === false ? {} : { AudioContext: Audio }),
  };
  const navigatorMock = { mediaDevices: { getUserMedia(constraints) {
    state.mediaRequests++; state.constraints = constraints;
    if (options.permissionError) return Promise.reject(new DOMException('Denied', 'NotAllowedError'));
    if (options.pendingPermission) return options.pendingPermission;
    return Promise.resolve(makeStream());
  } } };
  const react = {
    useState(value) { const index = state.values.length; state.values.push(value); return [value, next => { state.values[index] = typeof next === 'function' ? next(state.values[index]) : next; }]; },
    useRef(value) { return { current: value }; },
    useCallback(callback) { return callback; },
    useEffect(callback) { const cleanup = callback(); if (cleanup) state.cleanups.push(cleanup); },
  };
  const moduleMock = { exports: {} };
  vm.runInNewContext(compiled, {
    require(name) {
      if (name === './debugLog') return { currentInteraction: () => null, logEvent: event => state.events.push(event), timingNow: () => state.now };
      assert.equal(name, 'react'); return react;
    },
    module: moduleMock, exports: moduleMock.exports,
    window: windowMock, navigator: navigatorMock,
    ...(options.recorder === false ? {} : { MediaRecorder: Recorder }),
    Blob, DOMException, Date: { now: () => state.now },
  });
  return { hook: moduleMock.exports.useAudioRecorder(), state, makeStream };
}

(async () => {
  // Colleague's silence gate must suppress only measured silence; quiet speech or
  // unavailable/suspended measurement still reaches server-side recognition.
  for (const sample of [
    { amplitude: 0, silent: true }, { amplitude: 0.008, silent: false },
    { amplitude: 0, contextState: 'suspended', silent: false }, { amplitude: 0, audio: false, silent: false },
  ]) {
    const check = harness(sample), blobs = [];
    let silent = 0;
    await check.hook.start(blob => blobs.push(blob), { onSilent: () => { silent++; } });
    check.state.amplitude = sample.amplitude;
    for (let i = 0; i < 6; i++) {
      check.state.now += 100;
      [...check.state.intervals.values()].forEach(timer => timer.callback());
    }
    check.state.devices[0].data(); check.hook.finish(); check.state.devices[0].end();
    assert.equal(silent, sample.silent ? 1 : 0);
    assert.equal(blobs.length, sample.silent ? 0 : 1);
    assert.equal(check.state.streams[0].track.stops, 1);
    if (sample.silent) {
      const event = check.state.events.find(event => event.name === 'recording_silent');
      assert.equal(event.counts.max_level_permille, 0);
      const vocabulary = require('../../shared/timing-vocabulary.json');
      assert.ok(vocabulary.names.includes(event.name));
      assert.ok(Object.keys(event.counts).every(key => vocabulary.counts.includes(key)));
    }
  }
  // The browser captures into RAM, hands over a supported Blob once after the
  // final recorder event, and releases microphone/context/timers first.
  const { hook, state } = harness();
  const answers = [];
  await hook.start(blob => answers.push(blob));
  const device = state.devices[0];
  assert.equal(state.constraints.video, false);
  assert.equal(device.mimeType, 'audio/webm;codecs=opus');
  assert.equal(device.slice, 250);
  device.data(); assert.equal(answers.length, 0);
  hook.finish(); hook.finish(); assert.equal(device.stopCalls, 1);
  device.data(); // Final dataavailable may arrive after stop() made it inactive.
  const end = device.onstop; end(); end();
  assert.equal(answers.length, 1); assert.equal(answers[0].size, 32);
  assert.equal(state.values[0], false); assert.equal(state.values[1], false);
  assert.equal(state.streams[0].track.stops, 1); assert.equal(state.contexts[0].closed, 1);
  assert.equal(state.intervals.size, 0); assert.equal(state.timeouts.size, 0);

  // Safari MP4 and Firefox Ogg negotiation, including an encoder rejecting
  // bitrate options while accepting the requested container.
  for (const mime of ['audio/mp4', 'audio/ogg;codecs=opus']) {
    const local = harness({ types: [mime], rejectBitrate: true, audio: false });
    const received = [];
    await local.hook.start(blob => received.push(blob));
    const recorder = local.state.devices[0];
    assert.equal(recorder.mimeType, mime);
    assert.equal(local.state.attempts.length, 2);
    assert.equal(local.state.attempts[1].audioBitsPerSecond, undefined);
    recorder.data(); local.hook.finish(); recorder.end();
    assert.equal(received[0].type, mime);
    assert.equal(local.state.timeouts.size, 0);
  }

  // Cancel/unmount must never submit captured or late-arriving audio.
  const canceled = harness(); const canceledAnswers = [];
  await canceled.hook.start(blob => canceledAnswers.push(blob));
  const old = canceled.state.devices[0]; old.data();
  const lateData = old.ondataavailable, lateEnd = old.onstop;
  canceled.hook.cancel(); lateData({ data: new Blob(['late']) }); lateEnd();
  assert.equal(canceledAnswers.length, 0);
  assert.equal(canceled.state.streams[0].track.stops, 1);
  assert.equal(canceled.state.contexts[0].closed, 1);
  assert.equal(canceled.state.intervals.size, 0); assert.equal(canceled.state.timeouts.size, 0);
  await canceled.hook.start(blob => canceledAnswers.push(blob));
  const unmounted = canceled.state.devices[1]; unmounted.data();
  canceled.state.cleanups.forEach(cleanup => cleanup()); unmounted.end();
  assert.equal(canceledAnswers.length, 0);

  // A permission prompt may outlive the interview; granting it after cancel
  // must release that stream without opening a recorder.
  let resolvePermission;
  const pending = harness({ pendingPermission: new Promise(resolve => { resolvePermission = resolve; }) });
  const starting = pending.hook.start(() => assert.fail('Canceled permission request submitted'));
  assert.equal(pending.state.values[1], true);
  pending.hook.cancel(); const lateStream = pending.makeStream(); resolvePermission(lateStream); await starting;
  assert.equal(lateStream.track.stops, 1); assert.equal(pending.state.devices.length, 0);
  assert.equal(pending.state.values[1], false);

  const denied = harness({ permissionError: true });
  await denied.hook.start(() => assert.fail('Permission denied submitted'));
  assert.equal(denied.state.values[2], 'permission');
  for (const options of [{ secure: false }, { recorder: false }]) {
    const unavailable = harness(options);
    assert.equal(unavailable.hook.available, false);
    assert.equal(unavailable.hook.availabilityReason, options.secure === false ? 'secure' : 'unsupported');
    await unavailable.hook.start(() => assert.fail('Unavailable microphone submitted'));
    assert.equal(unavailable.state.mediaRequests, 0);
  }

  // Limits and error paths drop audio rather than uploading truncated data.
  const oversized = harness(); const failedAnswers = [];
  await oversized.hook.start(blob => failedAnswers.push(blob));
  const tooBig = oversized.state.devices[0]; const tooBigEnd = tooBig.onstop;
  tooBig.data(8 * 1024 * 1024 + 1); tooBigEnd();
  assert.equal(oversized.state.values[2], 'too_large'); assert.equal(failedAnswers.length, 0);
  assert.equal(oversized.state.streams[0].track.stops, 1);
  const empty = harness(); await empty.hook.start(blob => failedAnswers.push(blob)); empty.hook.finish(); empty.state.devices[0].end();
  assert.equal(empty.state.values[2], 'empty'); assert.equal(failedAnswers.length, 0);
  const broken = harness({ startError: true }); await broken.hook.start(blob => failedAnswers.push(blob));
  assert.equal(broken.state.values[2], 'failed'); assert.equal(broken.state.values[0], false);
  assert.equal(broken.state.intervals.size, 0); assert.equal(broken.state.timeouts.size, 0);

  // Silence after detected speech ends the recording. Initial silence does not
  // submit an empty turn; the duration deadline still bounds every recording.
  const quiet = harness(); const quietAnswers = [];
  await quiet.hook.start(blob => quietAnswers.push(blob)); const quietDevice = quiet.state.devices[0];
  const sample = [...quiet.state.intervals.values()][0].callback;
  sample(); assert.equal(quietDevice.stopCalls, 0);
  quiet.state.amplitude = 0.1; sample(); quiet.state.amplitude = 0;
  quiet.state.now += 1199; sample(); assert.equal(quietDevice.stopCalls, 0);
  quiet.state.now++; sample(); sample(); assert.equal(quietDevice.stopCalls, 1);
  quietDevice.data(); quietDevice.end(); assert.equal(quietAnswers.length, 1);

  // A queued timer from a previous recording cannot stop a newer recording.
  const deadline = harness({ audio: false }); await deadline.hook.start(() => {});
  const timer = [...deadline.state.timeouts.values()][0]; assert.ok(timer.ms <= 120000);
  deadline.hook.cancel(); await deadline.hook.start(() => {});
  timer.callback(); assert.equal(deadline.state.devices[1].stopCalls, 0);
  const currentDeadline = [...deadline.state.timeouts.values()][0]; currentDeadline.callback();
  assert.equal(deadline.state.devices[1].stopCalls, 1); deadline.hook.cancel();

  console.log('Recorder checks passed: compatible MIME capture, single final submission, privacy cleanup, permission/cancel races, silence and bounded recording.');
})().catch(error => { console.error(error); process.exitCode = 1; });
