// Exercise the real AssessmentApp handlers with delayed network/audio, without a browser or logging.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/AssessmentApp.tsx'), 'utf8');
const compile = text => ts.transpileModule(text, { compilerOptions: {
  target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX,
} }).outputText;
const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const copyModule = { exports: {} };
vm.runInNewContext(compile(fs.readFileSync(path.join(__dirname, '../src/voiceCopy.ts'), 'utf8')), {
  exports: copyModule.exports, module: copyModule,
});
const t = copyModule.exports.voiceCopy.en;

function harness({ holdFiller = false } = {}) {
  let slots = [], cursor = 0, dirty = true, effects = [], tree, timerId = 0, interaction = null;
  const timers = new Map(), requests = [], speeches = [], listeners = new Map();
  let recordingComplete, playingFiller, playingReply, holdReplies = false;
  let recordingStarts = 0, manualStops = 0, storedInput = 'voice';
  const element = (type, props) => ({ type, props: props ?? {} });
  const ChatLog = () => null;
  const same = (a, b) => a && b && a.length === b.length && a.every((item, i) => Object.is(item, b[i]));
  const react = {
    useState(initial) {
      const i = cursor++;
      if (!slots[i]) slots[i] = { value: typeof initial === 'function' ? initial() : initial };
      return [slots[i].value, update => {
        const value = typeof update === 'function' ? update(slots[i].value) : update;
        if (!Object.is(value, slots[i].value)) { slots[i].value = value; dirty = true; }
      }];
    },
    useRef(value) { const i = cursor++; return slots[i] ??= { current: value }; },
    useCallback(fn, deps) {
      const i = cursor++;
      if (!slots[i] || !same(slots[i].deps, deps)) slots[i] = { deps, fn };
      return slots[i].fn;
    },
    useEffect(fn, deps) {
      const i = cursor++;
      if (!slots[i] || !same(slots[i].deps, deps)) {
        const previous = slots[i]; slots[i] = { deps };
        effects.push(() => { previous?.cleanup?.(); slots[i].cleanup = fn(); });
      }
    },
  };
  const session = { id: 'invented-session', lang: 'en', revision: 0, phase: 'awaiting_ready',
    subject: null, question_id: null, answers: {}, missing_fields: [], interview_state: 'subject',
    sections: [{ id: 'personal', label: { en: 'Personal care', de: 'Körperpflege' }, questions: [
      { id: 'dressing', label: { en: 'Dressing', de: 'Anziehen' }, prompt: { en: 'How do you get dressed?', de: 'Wie ziehen Sie sich an?' } },
      { id: 'body_care', label: { en: 'Washing', de: 'Waschen' }, prompt: { en: 'How do you wash?', de: 'Wie waschen Sie sich?' } },
    ] }] };
  class NetworkFailure extends Error { constructor() { super('Synthetic connection failure'); this.stage = 'request'; } }
  class AssessmentError extends Error {}
  const api = {
    AssessmentError, NetworkFailure,
    async getAssessmentConfig() { return { assistant_available: true, speech_available: true, tts_available: true }; },
    async startAssessment() { return { session, access_token: 'invented-token' }; },
    async deleteAssessment() {},
    sendAudioTurn(access, revision, audio, signal, onTranscript) {
      const job = deferred(); job.transcribe = (text = 'Um, myself.') => onTranscript(text);
      requests.push(job); return job.promise;
    },
    sendConversationTurn() { const job = deferred(); requests.push(job); return job.promise; },
    confirmAssessmentSection() { const job = deferred(); requests.push(job); return job.promise; },
  };
  const speech = {
    unlock() {},
    stop() { playingFiller?.resolve(null); playingFiller = null; playingReply?.resolve(null); playingReply = null; },
    speak(text, options) {
      speeches.push({ text, options }); options.onMode('elevenlabs');
      if (options.purpose === 'filler' && holdFiller) { playingFiller = deferred(); return playingFiller.promise; }
      if (options.purpose === 'reply' && holdReplies) { playingReply = deferred(); return playingReply.promise; }
      return Promise.resolve('elevenlabs');
    },
  };
  function deliverRecording() {
    const complete = recordingComplete;
    recordingComplete = null; recorder.recording = false; dirty = true;
    complete?.(new Blob(['invented audio'], { type: 'audio/webm' }));
  }
  const recorder = { available: true, recording: false, starting: false, error: '',
    start(callback) { recordingStarts++; recordingComplete = callback; recorder.recording = true; dirty = true; return Promise.resolve(); },
    cancel() { recordingComplete = null; recorder.recording = false; dirty = true; },
    finish() { manualStops++; void Promise.resolve().then(deliverRecording); } };
  class Interaction {
    constructor() { this.id = '12345678'; interaction = this; }
    mark() {} end() { if (interaction === this) interaction = null; }
    playback(mode, purpose) { if (purpose === 'reply') this.end(); }
  }
  const exported = {};
  vm.runInNewContext(compile(source), { exports: exported,
    require(name) {
      if (name === 'react') return react;
      if (name === 'react/jsx-runtime') return { jsx: element, jsxs: element };
      if (name === './assessmentApi') return api;
      if (name === './useAssistantSpeech') return { useAssistantSpeech: () => speech };
      if (name === './useAudioRecorder') return { useAudioRecorder: () => recorder };
      if (name === './debugLog') return { currentInteraction: () => interaction, Interaction, logEvent() {} };
      if (name === './failure') return { classifyFailure: () => 'connection', repeatsQuestion: () => true, speakingTip: () => null };
      if (name === './voiceCopy') return copyModule.exports;
      if (name === './Chat') return { ChatLog, GehoertLogo() {}, MicGlyph() {}, Wave() {} };
      if (name === './Summary') return { SummarySheet() {} };
      if (name === './Progress') return { UserProgress() {} };
      if (name.endsWith('.css')) return {};
      throw new Error('Unexpected import: ' + name);
    },
    window: { location: { search: '', hash: '', href: 'https://invented.example/' }, history: { replaceState() {} },
      localStorage: { getItem: () => storedInput, setItem(key, value) { if (key === 'pflegegeld-input') storedInput = value; } },
      setTimeout(fn, ms) { const id = ++timerId; timers.set(id, { fn, ms }); return id; },
      clearTimeout(id) { timers.delete(id); },
      setInterval(fn, ms) { const id = ++timerId; timers.set(id, { fn, ms, interval: true }); return id; },
      clearInterval(id) { timers.delete(id); },
      addEventListener(name, fn) { listeners.set(name, fn); }, removeEventListener(name) { listeners.delete(name); } },
    document: { documentElement: {}, hidden: false }, navigator: { language: 'en' },
    URL, URLSearchParams, AbortController, Blob, Error,
  });
  function render() {
    cursor = 0; effects = []; dirty = false; tree = exported.default({});
    const run = effects; effects = []; run.forEach(fn => fn());
  }
  async function flush() {
    for (let i = 0; i < 25; i++) { await Promise.resolve(); if (dirty) render(); }
    assert.equal(dirty, false, 'component settles');
  }
  function nodes(node) {
    if (!node || typeof node !== 'object') return [];
    if (Array.isArray(node)) return node.flatMap(item => nodes(item));
    return [node, ...nodes(node.props?.children)];
  }
  function click(className) {
    const button = nodes(tree).find(node => node.type === 'button' && node.props.className?.split(' ').includes(className));
    assert.ok(button, 'button exists: ' + className); button.props.onClick();
  }
  return { requests, speeches, session, api, flush, nodes: () => nodes(tree), click,
    get fillerScheduled() { return [...timers.values()].some(timer => timer.ms === 2500); },
    get assistantTyping() { return nodes(tree).find(node => node.type === ChatLog)?.props.typing; },
    get recordingStarts() { return recordingStarts; }, get manualStops() { return manualStops; },
    get storedInput() { return storedInput; },
    holdReplies() { holdReplies = true; },
    async finishReply() { holdReplies = false; playingReply?.resolve('elevenlabs'); playingReply = null; await flush(); },
    async start() { render(); click('g-start-button'); await flush(); assert.equal(typeof recordingComplete, 'function'); },
    async record() { assert.equal(typeof recordingComplete, 'function'); deliverRecording(); await flush(); },
    type(value) {
      const input = nodes(tree).find(node => node.type === 'input');
      assert.ok(input && !input.props.disabled, 'keyboard stays editable'); input.props.onChange({ target: { value } });
    },
    tick(ms) { [...timers.values()].filter(timer => timer.interval && timer.ms === ms).forEach(timer => timer.fn()); },
    async playFiller() {
      const entry = [...timers].find(([, value]) => value.ms === 2500);
      assert.ok(entry, 'slow answer schedules a filler'); timers.delete(entry[0]); entry[1].fn(); await flush();
    },
    async finishFiller() { playingFiller?.resolve('elevenlabs'); playingFiller = null; await flush(); },
    get items() { return nodes(tree).find(node => node.type === ChatLog)?.props.items ?? []; },
    response(text = 'Um, myself.') { return { redacted_text: text,
      session: { ...session, subject: { kind: 'self' }, revision: 1, phase: 'interview', question_id: 'dressing' },
      reply: 'How do you get dressed?' }; },
  };
}

(async () => {
  const slow = harness({ holdFiller: true }); await slow.start(); await slow.record();
  assert.equal(slow.items.filter(item => item.kind === 'say').length, 0, 'no placeholder quote during STT');
  assert.equal(slow.fillerScheduled, false, 'no filler timer while STT is pending');
  assert.equal(slow.assistantTyping, false, 'assistant is not shown as thinking before the transcript');
  assert.ok(slow.nodes().some(node => node.props.role === 'status' && node.props.children === t.transcribingAnswer));
  slow.requests[0].transcribe(); await slow.flush();
  const pending = slow.items.find(item => item.kind === 'say');
  assert.equal(pending.text, 'Um, myself.', 'actual recognized words appear before analysis finishes');
  assert.equal(slow.fillerScheduled, true, 'filler timer starts only after the transcript arrives');
  await slow.playFiller();
  const fillerIndex = slow.items.findIndex(item => t.fillers.includes(item.text));
  assert.ok(slow.items.indexOf(pending) < fillerIndex, 'user position precedes filler');
  slow.requests[0].resolve(slow.response()); await slow.flush();
  assert.equal(slow.items.find(item => item.id === pending.id).text, 'Um, myself.');
  assert.equal(slow.items.find(item => item.id === pending.id).pending, false);
  assert.ok(!slow.items.some(item => item.text === 'How do you get dressed?'), 'reply waits for filler to finish');
  await slow.finishFiller();
  const lines = slow.items.filter(item => item.kind !== 'card').map(item => item.text);
  assert.ok(lines.indexOf('Um, myself.') < lines.indexOf(t.fillers[0]));
  assert.ok(lines.indexOf('Um, myself.') < lines.indexOf('How do you get dressed?'));
  assert.equal(slow.items.filter(item => item.kind === 'say').length, 1, 'no second transcript bubble');
  // Render the actual ChatLog too: the DOM preserves that same chronological order.
  const React = require('react'), { renderToStaticMarkup } = require('react-dom/server');
  const chatExports = {};
  vm.runInNewContext(compile(fs.readFileSync(path.join(__dirname, '../src/Chat.tsx'), 'utf8')), {
    exports: chatExports, require(name) { return name === './voiceCopy' ? copyModule.exports : require(name); },
  });
  const html = renderToStaticMarkup(React.createElement(chatExports.ChatLog, {
    items: slow.items, session: slow.response().session, lang: 'en', decisions: {}, onDecide() {},
    typing: false, speakingId: null, locked: false,
  }));
  assert.ok(html.indexOf('Um, myself.') < html.indexOf(t.fillers[0]));
  assert.ok(html.indexOf('Um, myself.') < html.indexOf('How do you get dressed?'));

  const fast = harness(); await fast.start(); await fast.record(); fast.requests[0].transcribe();
  fast.requests[0].resolve(fast.response()); await fast.flush();
  assert.equal(fast.items.filter(item => item.kind === 'say').length, 1);
  assert.ok(fast.items.findIndex(item => item.text === 'Um, myself.') < fast.items.findIndex(item => item.text === 'How do you get dressed?'));

  const omitted = harness(); await omitted.start(); await omitted.record(); omitted.requests[0].transcribe('');
  omitted.requests[0].resolve(omitted.response('')); await omitted.flush();
  assert.equal(omitted.items.find(item => item.kind === 'say').text, t.answerReceived, 'no silent disappearance for a protected opening');

  const failed = harness(); await failed.start(); await failed.record(); failed.requests[0].transcribe('I need some help.'); await failed.flush(); await failed.playFiller();
  failed.requests[0].reject(new failed.api.NetworkFailure()); await failed.flush();
  const message = failed.items.find(item => item.kind === 'say');
  assert.equal(message.text, 'I need some help.', 'an analysis failure keeps the recognized answer visible');
  assert.equal(message.failed, undefined);

  const noTranscript = harness(); await noTranscript.start(); await noTranscript.record();
  noTranscript.requests[0].reject(new noTranscript.api.NetworkFailure()); await noTranscript.flush();
  assert.equal(noTranscript.items.filter(item => item.kind === 'say').length, 0, 'STT failure does not invent a user quote');
  assert.equal(noTranscript.speeches.some(entry => t.fillers.includes(entry.text)), false, 'STT failure has no filler');

  const closed = harness({ holdFiller: true }); await closed.start(); await closed.record(); closed.requests[0].transcribe(); await closed.flush(); await closed.playFiller();
  closed.requests[0].resolve(closed.response()); await closed.flush();
  closed.click('g-reset'); await closed.flush(); await closed.finishFiller();
  assert.equal(closed.items.length, 0, 'finishing while a filler plays cannot bring old messages back');

  const late = harness(); await late.start(); await late.record();
  late.click('g-reset'); await late.flush(); late.requests[0].transcribe(); late.requests[0].resolve(late.response()); await late.flush();
  assert.equal(late.items.length, 0, 'late responses cannot restore a finished conversation');
  assert.equal(late.fillerScheduled, false, 'late transcripts cannot start fillers after reset');

  const typed = harness(); await typed.start(); typed.click('g-input-switch'); await typed.flush();
  typed.nodes().find(node => node.type === 'input').props.onChange({ target: { value: 'I get dressed on my own.' } });
  await typed.flush(); typed.nodes().find(node => node.type === 'form').props.onSubmit({ preventDefault() {} });
  await typed.flush(); await typed.playFiller();
  typed.requests[0].resolve(typed.response()); await typed.flush();
  assert.equal(typed.items.filter(item => item.kind === 'say').length, 1, 'typed replies are shown once');
  assert.ok(typed.items.findIndex(item => item.text === 'I get dressed on my own.') < typed.items.findIndex(item => t.fillers.includes(item.text)));
  const drafts = harness({ holdFiller: true }); await drafts.start(); drafts.click('g-input-switch'); await drafts.flush();
  drafts.type('About me.'); await drafts.flush();
  drafts.nodes().find(node => node.type === 'form').props.onSubmit({ preventDefault() {} }); await drafts.flush();
  assert.equal(drafts.nodes().find(node => node.type === 'input').props.value, '', 'submitted draft clears immediately');
  drafts.type('My next answer'); await drafts.flush(); await drafts.playFiller();
  drafts.type('My next answer is ready.'); await drafts.flush();
  assert.equal(drafts.nodes().find(node => node.props.className === 'g-send').props.disabled, true, 'send waits for current turn');
  drafts.nodes().find(node => node.type === 'form').props.onSubmit({ preventDefault() {} }); await drafts.flush();
  assert.equal(drafts.requests.length, 1, 'writing during processing cannot send competing answers');
  drafts.holdReplies(); drafts.requests[0].resolve(drafts.response('About me.')); await drafts.flush();
  await drafts.finishFiller();
  drafts.type('Still writing while you speak.'); await drafts.flush();
  assert.equal(drafts.nodes().find(node => node.props.className === 'g-send').props.disabled, true);
  drafts.nodes().find(node => node.type === 'form').props.onSubmit({ preventDefault() {} }); await drafts.flush();
  assert.equal(drafts.requests.length, 1, 'speech does not enable a conflicting send');
  await drafts.finishReply();
  assert.equal(drafts.nodes().find(node => node.type === 'input').props.value, 'Still writing while you speak.');
  assert.equal(drafts.nodes().find(node => node.props.className === 'g-send').props.disabled, false);

  const manual = harness(); await manual.start();
  const resetButton = manual.nodes().find(node => node.props.className === 'g-reset');
  assert.equal(resetButton.props['aria-label'], t.restart);
  assert.ok(manual.nodes().some(node => node.type === 'svg' && node.props['aria-hidden'] === 'true'), 'reset uses an accessible arrow icon');
  manual.click('g-mic'); await manual.flush();
  assert.equal(manual.manualStops, 1);
  assert.equal(manual.requests.length, 1, 'manual stop submits the recording exactly once');
  assert.equal(manual.storedInput, 'text', 'manual stop remembers keyboard preference');
  manual.type('Draft after stopping'); await manual.flush(); manual.holdReplies();
  manual.requests[0].resolve(manual.response()); await manual.flush();
  manual.type('Draft during the spoken reply'); await manual.flush(); await manual.finishReply();
  assert.equal(manual.recordingStarts, 1, 'microphone stays off after the reply to a manual stop');
  assert.equal(manual.nodes().find(node => node.type === 'input').props.value, 'Draft during the spoken reply');
  assert.equal(manual.storedInput, 'text');
  manual.click('g-input-switch'); await manual.flush();
  assert.equal(manual.recordingStarts, 2, 'explicitly choosing voice starts listening again');
  assert.equal(manual.storedInput, 'voice');
  await manual.record();
  const next = manual.response('I manage.'); next.session.revision = 2;
  manual.requests[1].resolve(next); await manual.flush();
  assert.equal(manual.recordingStarts, 3, 'silence/automatic stop keeps voice mode for the next answer');

  const failedDraft = harness(); await failedDraft.start(); failedDraft.click('g-mic'); await failedDraft.flush();
  failedDraft.type('A typed retry'); await failedDraft.flush();
  failedDraft.requests[0].reject(new failedDraft.api.NetworkFailure()); await failedDraft.flush();
  assert.equal(failedDraft.nodes().find(node => node.type === 'input').props.value, 'A typed retry');
  assert.equal(failedDraft.recordingStarts, 1, 'failure after manual stop also stays in keyboard mode');

  const reviewDraft = harness(); await reviewDraft.start(); reviewDraft.click('g-input-switch'); await reviewDraft.flush();
  reviewDraft.type('About me.'); await reviewDraft.flush();
  reviewDraft.nodes().find(node => node.type === 'form').props.onSubmit({ preventDefault() {} }); await reviewDraft.flush();
  reviewDraft.type('Keep this new draft'); await reviewDraft.flush();
  const reviewResponse = reviewDraft.response();
  reviewResponse.session = { ...reviewResponse.session, phase: 'section_review', question_id: null, section_id: 'personal' };
  reviewDraft.requests[0].resolve(reviewResponse); await reviewDraft.flush();
  assert.equal(reviewDraft.nodes().find(node => node.type === 'input').props.value, 'Keep this new draft', 'draft remains visible at review');
  for (let i = 0; i < 9; i++) { reviewDraft.tick(1000); await reviewDraft.flush(); }
  assert.equal(reviewDraft.requests.length, 1, 'draft pauses automatic continuation');
  reviewDraft.type(''); await reviewDraft.flush();
  for (let i = 0; i < 7; i++) { reviewDraft.tick(1000); await reviewDraft.flush(); }
  reviewDraft.tick(1000); reviewDraft.type('Typing on the last countdown tick'); await reviewDraft.flush();
  assert.equal(reviewDraft.requests.length, 1, 'typing at zero prevents automatic continuation');
  reviewDraft.type(''); await reviewDraft.flush();
  for (let i = 0; i < 8; i++) { reviewDraft.tick(1000); await reviewDraft.flush(); }
  assert.equal(reviewDraft.requests.length, 2, 'automatic continuation still works once the draft is cleared');
  console.log('Chat checks passed: voice ordering, editable keyboard and drafts, manual-stop keyboard mode, reset and countdown races.');
})().catch(error => { console.error(error); process.exitCode = 1; });
