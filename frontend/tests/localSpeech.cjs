const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ts = require('typescript');
const source = fs.readFileSync(require('node:path').join(__dirname, '../src/useLocalSpeech.ts'), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS } }).outputText;
let active, created = [], pendingAvailability = null, availableStatus = 'available', utterances = [];
const voices = [
  { name: 'Cloud Neural', lang: 'en-GB', localService: false, default: true, voiceURI: 'cloud' },
  { name: 'Samantha Enhanced', lang: 'en-GB', localService: true, default: false, voiceURI: 'local' },
];
class Recognition {
  static available() { return pendingAvailability ?? Promise.resolve(availableStatus); }
  constructor() { created.push(this); }
  start() { this.started = true; }
  stop() { this.stopped = true; this.onend?.(); }
  abort() { this.aborted = true; }
}
Recognition.prototype.processLocally = false;
const windowMock = {
  SpeechRecognition: Recognition,
  speechSynthesis: {
    getVoices: () => voices,
    addEventListener() {}, removeEventListener() {},
    cancel() {}, speak(utterance) { utterances.push(utterance); },
  },
};
const react = {
  useState(initial) {
    const state = active, index = state.values.length;
    state.values.push(initial);
    return [initial, value => { state.values[index] = typeof value === 'function' ? value(state.values[index]) : value; }];
  },
  useRef(value) { return { current: value }; },
  useCallback(fn) { return fn; },
  useEffect(fn) { const cleanup = fn(); if (cleanup) active.cleanups.push(cleanup); },
};
const moduleMock = { exports: {} };
vm.runInNewContext(compiled, {
  require: name => { assert.equal(name, 'react'); return react; },
  module: moduleMock, exports: moduleMock.exports, window: windowMock,
  SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
  setTimeout, clearTimeout,
});
const tick = () => new Promise(resolve => setImmediate(resolve));
function mount() { active = { values: [], cleanups: [] }; const state = active; return { hook: moduleMock.exports.useLocalSpeech('en'), state }; }
function result(instance, index, text) {
  const results = Array.from({ length: index + 1 }, (_, i) => ({ isFinal: false, 0: { transcript: '' } }));
  results[index] = { isFinal: true, 0: { transcript: text } };
  instance.onresult?.({ resultIndex: index, results });
}
(async () => {
  const { hook, state } = mount(); await tick();
  assert.equal(state.values[3], true, 'local voice available');
  const words = [];
  const spoken = hook.speak('Hello, kind friend.', { onWord: index => words.push(index) });
  const utterance = utterances.at(-1);
  assert.equal(utterance.voice.localService, true);
  assert.equal(utterance.voice.name, 'Samantha Enhanced');
  assert.equal(state.values[2], true);
  utterance.onstart();
  utterance.onboundary({ name: 'sentence', charIndex: 13 });
  assert.equal(words.join(','), '0', 'sentence events must not masquerade as word boundaries');
  utterance.onboundary({ name: 'word', charIndex: 7 }); utterance.onboundary({ charIndex: 13 }); utterance.onend();
  assert.equal(await spoken, true);
  assert.equal(words.join(','), '0,1,2');
  assert.equal(state.values[2], false);

  const cancelled = hook.speak('This gets cancelled.');
  hook.stop(); assert.equal(await cancelled, false, 'cancel settles waiting UI');

  const answers = [];
  await hook.listen(text => answers.push(text));
  const recognition = created.at(-1);
  assert.equal(recognition.processLocally, true);
  result(recognition, 0, 'She needs'); result(recognition, 0, 'She needs'); result(recognition, 1, 'daily help');
  assert.equal(answers.length, 0, 'does not submit before recording ends');
  const ended = recognition.onend;
  ended(); ended();
  assert.equal(answers.join('|'), 'She needs daily help', 'transcript delivered exactly once, no repeated segment');

  await hook.listen(text => answers.push(text));
  const manual = created.at(-1); result(manual, 0, 'Another answer');
  hook.finishRecording(); hook.finishRecording();
  assert.equal(manual.stopped, true);
  assert.equal(answers.at(-1), 'Another answer');

  await hook.listen(text => answers.push(text));
  const aborted = created.at(-1); result(aborted, 0, 'Do not submit'); const staleEnd = aborted.onend;
  const count = answers.length; hook.stop(); staleEnd();
  assert.equal(answers.length, count, 'review/unmount abort cannot auto-submit');

  await hook.listen(text => answers.push(text));
  const denied = created.at(-1); result(denied, 0, 'Do not send after an error');
  const deniedEnd = denied.onend;
  denied.onerror({ error: 'not-allowed' }); deniedEnd();
  assert.equal(answers.length, count, 'recognition errors must not auto-submit a partial result');
  assert.equal(state.values[4], 'permission');

  const interrupted = hook.speak('Do not record the assistant.');
  await hook.listen(() => {});
  assert.equal(await interrupted, false, 'microphone startup cancels TTS');
  hook.stop();

  let resolveAvailable;
  pendingAvailability = new Promise(resolve => { resolveAvailable = resolve; });
  const previousCount = created.length;
  const pending = hook.listen(() => assert.fail('cancelled preflight submitted'));
  hook.stop(); resolveAvailable('available'); await pending;
  assert.equal(created.length, previousCount, 'cancelled capability preflight cannot open microphone');
  pendingAvailability = null;

  availableStatus = 'unavailable';
  await hook.listen(() => assert.fail('unavailable local speech submitted'));
  assert.equal(created.length, previousCount, 'never falls back to remote recognition');
  availableStatus = 'available';

  const savedVoices = voices.splice(1, 1);
  assert.equal(await hook.speak('No remote voice.'), false, 'remote-only voices are refused');
  voices.push(...savedVoices);

  const failed = hook.speak('Failure ends the speaking state.');
  const previousRecognitionError = state.values[4];
  utterances.at(-1).onerror(); assert.equal(await failed, false);
  assert.equal(state.values[4], previousRecognitionError, 'TTS failure must not be presented as a microphone failure');
  assert.equal(state.values[5], 'failed');
  for (const cleanup of state.cleanups) cleanup();
  console.log('Speech lifecycle checks passed: local-only voice and microphone, subtitles, final-result delivery, manual finish, cancellation, stale events and errors.');
})().catch(error => { console.error(error); process.exitCode = 1; });
