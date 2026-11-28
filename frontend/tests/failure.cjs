// Every failed request must map to one specific, explainable failure kind.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/failure.ts'), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS },
}).outputText;
const loaded = { exports: {} };
new Function("module", "exports", compiled)(loaded, loaded.exports);
const { classifyFailure, repeatsQuestion, speakingTip } = loaded.exports;
const failure = (status, fields = {}) => ({ status, message: '', reason: null, privacyStatus: null, ...fields });

// Backend reason codes take priority over the status.
assert.equal(classifyFailure(failure(422, { reason: 'not_understood' })), 'not_understood');
assert.equal(classifyFailure(failure(422, { reason: 'no_speech' })), 'no_speech');
assert.equal(classifyFailure(failure(413, { reason: 'too_long' })), 'too_long');
assert.equal(classifyFailure(failure(429, { reason: 'speech_busy' })), 'busy');
assert.equal(classifyFailure(failure(503, { reason: 'speech_unavailable' })), 'speech_unavailable');
assert.equal(classifyFailure(failure(502, { reason: 'assistant_failed' })), 'server_issue');
assert.equal(classifyFailure(failure(503, { reason: 'ai_limit' })), 'ai_limit');
// Privacy and session state.
assert.equal(classifyFailure(failure(422, { privacyStatus: 'blocked' })), 'blocked');
assert.equal(classifyFailure(failure(503, { privacyStatus: 'unavailable' })), 'filter_unavailable');
for (const status of [401, 404, 410]) assert.equal(classifyFailure(failure(status)), 'expired');
assert.equal(classifyFailure(failure(409)), 'stale');
// Responses without a code (older backend, proxy, tunnel).
assert.equal(classifyFailure(failure(503, { message: "The AI service's usage or credit limit has been reached." })), 'ai_limit');
assert.equal(classifyFailure(failure(502)), 'connection');
assert.equal(classifyFailure(failure(530)), 'connection');
assert.equal(classifyFailure(failure(500)), 'server_issue');
assert.equal(classifyFailure(failure(422, { reason: 'unrecognised_future_code' })), 'server_issue');
assert.equal(classifyFailure(new TypeError('Failed to fetch')), 'connection');
assert.equal(classifyFailure(new Error('Unexpected')), 'server_issue');
// What the screen shows afterwards.
assert.equal(repeatsQuestion('not_understood'), true);
assert.equal(repeatsQuestion('server_issue'), true);
assert.equal(repeatsQuestion('stale'), false);
assert.equal(speakingTip('no_speech'), 'no_speech');
assert.equal(speakingTip('server_issue'), null);
console.log('failure classification tests passed');
