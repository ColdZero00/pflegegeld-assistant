// Actual telemetry + API helper, with deterministic clocks and a fake network.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ts = require('typescript');
const crypto = require('node:crypto').webcrypto;
const vocabulary = require('../../shared/timing-vocabulary.json');
const compile = name => ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src', name), 'utf8'), {
  compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, esModuleInterop: true, resolveJsonModule: true },
}).outputText;
const telemetrySource = compile('debugLog.ts'), apiSource = compile('assessmentApi.ts');

function harness(flag = true) {
  const state = { now: 100, clocks: 0, sent: [], timers: new Map(), listeners: {}, nextId: 0, reject: false, status: 204 };
  const exported = {};
  const response = (status, value, headers = {}) => {
    const bytes = new TextEncoder().encode(JSON.stringify(value));
    return { ok: status >= 200 && status < 300, status, headers: new Headers(headers),
      async json() { return value; },
      async arrayBuffer() { state.now += 15; return bytes.buffer; },
      async blob() { return new Blob([bytes]); } };
  };
  const fetch = async (url, init) => {
    state.sent.push({ url, init });
    if (state.reject) throw new TypeError('Private network diagnostic never logged');
    if (url === '/api/debug/client-log') return response(state.status, {});
    state.now += 40;
    return response(200, { reply: 'Invented PRIVATE reply' }, { 'Server-Timing': 'total;dur=30',
      'X-Timing-Enabled': flag ? 'true' : 'false', 'X-Request-ID': '0123456789abcdef' });
  };
  const listen = (name, fn) => { (state.listeners[name] ??= []).push(fn); };
  const shared = {
    exports: exported, crypto, console, URL, URLSearchParams, AbortController, Blob, Headers, TextEncoder, TextDecoder, DOMException,
    performance: { now() { state.clocks++; return state.now; }, timeOrigin: 1_800_000_000_000,
      getEntriesByType: () => [], getEntriesByName: () => [] },
    navigator: { onLine: true },
    document: { readyState: 'complete', hidden: false, addEventListener: listen,
      querySelector(selector) { return selector.includes('timing-enabled') ? { content: String(flag) } : null; } },
    window: { location: { pathname: '/', search: '', hash: '', href: 'https://invented.example/' }, addEventListener: listen,
      setTimeout(fn) { const id = ++state.nextId; state.timers.set(id, fn); return id; },
      clearTimeout(id) { state.timers.delete(id); } },
    fetch,
  };
  vm.runInNewContext(telemetrySource, { ...shared, require(name) {
    assert.equal(name, '../../shared/timing-vocabulary.json'); return vocabulary;
  } });
  const api = {};
  vm.runInNewContext(apiSource, { ...shared, exports: api, require(name) {
    assert.equal(name, './debugLog'); return exported;
  } });
  return { state, log: exported, api };
}

(async () => {
  const off = harness(false);
  await off.log.initializeTiming();
  const interaction = new off.log.Interaction('text_answer');
  interaction.mark('reply_received'); interaction.end('failed');
  off.log.logEvent({ type: 'speech', name: 'decode', durations: { decode_ms: 99 } });
  await off.log.flush();
  await off.api.sendConversationTurn({ id: 'invented', token: 'PRIVATE bearer' }, 0, 'PRIVATE answer');
  assert.equal(off.state.clocks, 0, 'disabled logging performs no clock reads');
  assert.equal(off.state.sent.length, 1, 'only the real interview request is sent');
  assert.equal(off.state.timers.size, 0, 'disabled logging schedules no timers');
  assert.equal(off.state.sent[0].init.headers.has('X-Client-Request-ID'), false);
  assert.equal(off.log.recentEvents().length, 0);

  const on = harness(true);
  await on.log.initializeTiming();
  const first = new on.log.Interaction('text_answer');
  on.state.now += 5000; first.end('network_error');
  assert.equal(on.log.recentEvents().find(e => e.type === 'interaction').durations.total_ms, 5000);
  const second = new on.log.Interaction('text_answer');
  on.state.now += 2000; second.mark('reply_received'); on.state.now += 5000; second.end('failed');
  const measured = on.log.recentEvents().filter(e => e.type === 'interaction').at(-1);
  assert.equal(measured.durations.total_ms, 7000);
  assert.equal(measured.durations.remaining_ms, 5000);

  const third = new on.log.Interaction('text_answer');
  await on.api.sendConversationTurn({ id: 'invented', token: 'PRIVATE bearer' }, 0, 'PRIVATE answer');
  const request = on.state.sent.at(-1);
  assert.equal(request.init.headers.get('X-Interaction-ID'), third.id);
  const event = on.log.recentEvents().find(e => e.type === 'request');
  assert.equal(event.client_request_id, request.init.headers.get('X-Client-Request-ID'));
  assert.equal(event.request_id, '0123456789abcdef');
  assert.equal(event.durations.body_ms, 15, 'body download is separate from parsing');
  assert.equal(event.durations.headers_residual_ms, 10);
  assert.ok(!('network_ms' in event.durations), 'residual is not labelled pure network time');
  third.end('ok');
  const fillerWait = new on.log.Interaction('text_answer');
  on.state.now += 2500;
  fillerWait.playback('elevenlabs', 'filler');
  assert.equal(on.log.currentInteraction(), fillerWait, 'filler must not finish the wait for the actual answer');
  on.state.now += 6500;
  fillerWait.playback('elevenlabs', 'reply');
  assert.equal(on.log.currentInteraction(), null);
  assert.equal(on.log.recentEvents().filter(e => e.type === 'interaction').at(-1).durations.total_ms, 9000);

  // Age is relative to navigation, not limited to the duration of one interview.
  on.state.now = 9 * 3600 * 1000;
  on.log.logEvent({ type: 'speech', name: 'decode', error: 'PRIVATE_IDENTIFIER', transcript: 'PRIVATE transcript',
    counts: { patient_name: 123 }, durations: { decode_ms: 12, patient_age: 80 } });
  await on.log.flush();
  const batches = on.state.sent.filter(e => e.url === '/api/debug/client-log').map(e => JSON.parse(e.init.body));
  const payload = JSON.stringify(batches);
  for (const forbidden of ['PRIVATE', 'patient_name', 'patient_age', 'transcript', 'bearer', 'Invented']) {
    assert.equal(payload.includes(forbidden), false, 'telemetry must not contain ' + forbidden);
  }
  assert.equal(batches[0].time_origin_ms, 1_800_000_000_000);
  assert.ok(batches[0].events.some(e => e.at_ms === 9 * 3600 * 1000));
  for (const batch of batches) for (const e of batch.events) {
    assert.ok(vocabulary.names.includes(e.name));
    for (const key of ['outcome', 'error', 'reason']) if (e[key]) assert.ok(vocabulary.codes.includes(e[key]), key + ': ' + e[key]);
    for (const key of Object.keys(e.durations ?? {})) assert.ok(vocabulary.durations.includes(key), key);
  }

  const retry = harness(true);
  await retry.log.initializeTiming();
  retry.state.reject = true; await retry.log.flush();
  const original = JSON.parse(retry.state.sent.at(-1).init.body).events.map(e => e.event_id);
  retry.state.reject = false; await retry.log.flush();
  assert.deepEqual(JSON.parse(retry.state.sent.at(-1).init.body).events.map(e => e.event_id), original,
    'retry preserves event ids so the report can deduplicate');
  retry.log.logEvent({ type: 'speech', name: 'decode' }); retry.state.status = 422; await retry.log.flush();
  assert.ok(retry.log.recentEvents().some(e => e.name === 'telemetry_rejected'), 'rejection is visible');
  retry.log.configureTiming(false);
  const count = retry.state.sent.length;
  await retry.log.flush();
  assert.equal(retry.state.sent.length, count);
  assert.equal(retry.state.timers.size, 0);
  if (process.argv.includes('--fixture')) process.stdout.write(JSON.stringify(batches));
  else console.log('Timing checks passed: disabled overhead, failure totals, correlation, privacy, long tabs, retries and rejection reporting.');
})().catch(error => { console.error(error); process.exitCode = 1; });
