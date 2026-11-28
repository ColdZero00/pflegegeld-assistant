// Exercise the real API decoder with fragmented/unfinished network responses.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ts = require('typescript');
const crypto = require('node:crypto').webcrypto;
const source = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/assessmentApi.ts'), 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS },
}).outputText;
const encoder = new TextEncoder(), line = event => encoder.encode(JSON.stringify(event) + '\n');
const flush = async () => { for (let i = 0; i < 25; i++) await Promise.resolve(); };
const result = { session: { id: 'invented-session', revision: 2 }, reply: 'How do you wash?', redacted_text: 'Ähm, ich selbst. 👋' };

function harness(response) {
  const api = {}, logs = [], requests = [];
  let clock = 0;
  vm.runInNewContext(source, { exports: api, crypto, Blob, Headers, TextEncoder, TextDecoder, DOMException,
    URLSearchParams, window: { location: { hash: '' } },
    fetch: async (url, init) => { requests.push({ url, init }); return response; },
    require(name) {
      assert.equal(name, './debugLog');
      return { timingEnabled: () => true, newRequestId: () => '1234567890abcdef', timingNow: () => ++clock,
        timingContext: () => ({ page_id: '11111111' }), configureTiming() {},
        parseServerTiming: () => ({}), resourceTimings: () => ({}), logEvent: event => logs.push(event) };
    },
  });
  return { api, logs, requests, send: callback => api.sendAudioTurn({ id: 'invented-session', token: 'PRIVATE token' }, 1,
    new Blob(['invented audio'], { type: 'audio/webm' }), undefined, callback) };
}

function streamHarness() {
  let controller;
  const stream = new ReadableStream({ start(value) { controller = value; } });
  return { ...harness(new Response(stream, { headers: { 'Content-Type': 'application/x-ndjson' } })), controller };
}

(async () => {
  const early = streamHarness(), seen = [];
  let settled = false;
  const pending = early.send(text => seen.push(text)); pending.then(() => { settled = true; }, () => { settled = true; });
  await flush();
  assert.equal(early.requests[0].init.headers.get('Accept'), 'application/x-ndjson');
  const bytes = line({ type: 'transcript', text: result.redacted_text });
  const split = bytes.indexOf(0xc3) + 1; // split a German letter inside its UTF-8 bytes
  early.controller.enqueue(bytes.slice(0, split)); await flush();
  assert.equal(seen.length, 0);
  early.controller.enqueue(bytes.slice(split, -1)); await flush();
  assert.equal(seen.length, 0, 'a partial frame is not displayed');
  early.controller.enqueue(bytes.slice(-1)); await flush();
  assert.deepEqual(seen, [result.redacted_text], 'transcript is delivered before the response completes');
  assert.equal(settled, false, 'answer analysis is still pending');
  early.controller.enqueue(line({ type: 'result', result })); early.controller.close();
  assert.deepEqual(JSON.parse(JSON.stringify(await pending)), result);
  assert.ok(!JSON.stringify(early.logs).includes('PRIVATE'));
  assert.ok(!JSON.stringify(early.logs).includes(result.redacted_text), 'telemetry never contains the transcript');

  for (const [status, reason, privacy] of [[503, 'ai_unavailable', null], [422, null, 'blocked']]) {
    const failed = streamHarness(), got = [];
    const task = failed.send(text => got.push(text));
    if (status === 503) failed.controller.enqueue(line({ type: 'transcript', text: 'A safe answer.' }));
    failed.controller.enqueue(line({ type: 'error', status, reason, privacy_status: privacy, detail: 'Please try again.' }));
    failed.controller.close();
    await assert.rejects(task, error => error instanceof failed.api.AssessmentError && error.status === status
      && error.reason === reason && error.privacyStatus === privacy && error.clientRequestId === '1234567890abcdef');
    assert.equal(got.length, status === 503 ? 1 : 0);
    assert.equal(failed.logs.find(event => event.outcome === 'http_error').status, status, 'application error is logged despite HTTP 200');
  }

  for (const frames of [
    [{ type: 'transcript', text: 'Recognized.' }], // connection ends before analysis
    [{ type: 'result', result }], // never got a transcript
    [{ type: 'transcript', text: 'One.' }, { type: 'transcript', text: 'Two.' }],
    [{ type: 'unknown', text: 'PRIVATE malformed content' }],
  ]) {
    const broken = streamHarness(), task = broken.send(() => {});
    frames.forEach(frame => broken.controller.enqueue(line(frame))); broken.controller.close();
    await assert.rejects(task, error => error instanceof broken.api.NetworkFailure && error.stage === 'response_body');
    assert.ok(!JSON.stringify(broken.logs).includes('PRIVATE'));
  }

  const abort = streamHarness(), aborted = abort.send(() => {}); await flush();
  abort.controller.error(new DOMException('Aborted', 'AbortError'));
  await assert.rejects(aborted, error => error.name === 'AbortError');

  const legacy = harness(new Response(JSON.stringify(result), { headers: { 'Content-Type': 'application/json' } })), legacyText = [];
  await legacy.send(text => legacyText.push(text)); assert.deepEqual(legacyText, [result.redacted_text]);
  const http = harness(new Response('{"detail":"No speech detected."}', {
    status: 422, headers: { 'Content-Type': 'application/json', 'X-Error-Reason': 'no_speech' },
  }));
  await assert.rejects(http.send(() => assert.fail('No text on STT failure')), error => error.status === 422 && error.reason === 'no_speech');
  console.log('Audio stream checks passed: early transcripts, fragmented UTF-8, failures, cancellation, retries-compatible JSON and content-free telemetry.');
})().catch(error => { console.error(error); process.exitCode = 1; });
