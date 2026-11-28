# 17 — Timing and failure logs

The timing log measures the path from opening the page to hearing a reply. It contains
technical metadata only. **Questions, answers, transcripts, facts, audio, provider bodies,
credentials, invitation links, IP addresses and browser fingerprints are never logged.**

## One switch, both sides

In the project's local .env:

~~~dotenv
DEBUG_TIMING=true
DEBUG_TIMING_CONSOLE=false
DEBUG_LOG_PATH=logs/timing.jsonl
~~~

Set **DEBUG_TIMING=false**, restart the server, and reload browser tabs to disable all timing
collection. The timing middleware bypasses tracing; stages do not read profiling clocks or
allocate traces; nothing enters the logging queue, file or console. The browser does not
collect events, schedule telemetry timers, add correlation headers or upload telemetry.
Speech/recording clocks required for the app itself continue to work.

FastAPI serves an enabled/disabled flag in the HTML before JavaScript starts, so there is
no extra configuration round trip in the hosted app. With the separate Vite development
server only, the browser reads /api/debug/timing-config once. API responses also carry
X-Timing-Enabled, allowing an old tab to stop collecting after a server restart.

The former SESSION_LOG setting is ignored. The disk-based conversation logger, its developer
panel and its API endpoint have been removed. The visible conversation remains in session
memory. Ending a session also clears its prepared speech; fixed server-written prompts may
still be cached on disk, since they contain no discussion content.

## Pipeline coverage

| Stage | Measurement |
| --- | --- |
| Website access | Server request arrival/completion for HTML and assets; navigation DNS, connection/TLS, response wait, download, DOM/load and app-ready milestones in the browser |
| Actions | Button-click and form-submit timestamps; allowlisted action codes, never button labels, text or DOM paths. Automatic review continuation is marked auto instead of manual |
| Recording | Microphone request/permission, recorder start, first detected speech, stop reason (manual/silence/duration), silence tail, final Blob readiness and bytes |
| Backend receipt | Immediate request_start; first body read, body completion, bytes and observed disconnection |
| Speech recognition | upload, asr, asr_decode, asr_model_wait, asr_model_load, asr_inference |
| Privacy | chat_input_privacy, chat_context_privacy, chat_output_privacy, tts_privacy_input/output; within OPF: privacy_filter_wait, privacy_model_load, privacy_inference and privacy_rebuild. Local providers use local_mask |
| Answer engine | fast_rules, answer_bank (load, matching and example selection), fast_model, fast_decode, openai/chat_local/chat_anthropic, chat_client, chat_http, chat_decode, chat_parse and conversation_turn. Engine/model tags identify rules, answer_bank, fast_model, large_model or local_rules |
| Provider transport | TCP connect (including resolution), TLS, sending headers/body, waiting for headers and receiving body through httpcore trace events. Event payloads are discarded |
| Ollama internals | Native fast-model replies supply load, prompt-evaluation, generation and total durations, plus token counts, when supplied by Ollama. Missing values stay absent |
| ElevenLabs | Connection, input sent, first audio from connection start and from input sent, last audio, final completion, chunks, audio seconds and WAV/base64 encoding |
| Preparation/cache | Independent context_prepare, speech_prefetch, speech_prewarm and model_warmup jobs; dispatch and synthesis-slot waits; memory/disk cache hit, miss or joined work |
| Backend output | response_ready, response_render_start/end, response_serialize, response headers, first response body and final body handed to the ASGI server; response byte count |
| Browser output | Headers, body receipt and separate JSON parsing; browser Resource Timing where available; validation, base64 conversion, audio decoding/resume, playback start/end/cancellation |
| User-visible exchange | Start, intermediate milestones and the actual finish time, including failed/cancelled exchanges. A spoken filler is tagged filler and cannot finish the wait for the real reply |

Stages are **inclusive**: privacy_filter includes its lock wait; conversation includes nested
filtering/model calls. They can overlap with preparation. Do not add nested or parallel durations
to estimate total latency. Follow span_id and parent_span_id to reconstruct the nesting.

Audio replies use one streamed request: recognition finishes first, then a privacy-checked
transcript is sent, followed by the analysis result. `transcript_sent` marks preparation of
that early event on the server; `transcript_received` marks its arrival in the browser.
In an audio interaction, `transcript_received_ms` is the gap after `recorded`, and
`reply_received_ms` is now the subsequent gap until the analyzed reply. Typed interactions
still measure reply arrival from their preceding milestone.

For streamed responses, `Server-Timing` headers describe work completed before those headers;
the complete analysis/filtering spans remain in the server's `request_end` log. Browser
`body_ms` also includes time waiting for the server to finish analysis, minus frame parsing;
it is not pure download time. If processing fails after headers, the HTTP status is already
200: a terminal error event carries the actual application status. Browser telemetry records
that status, and server notes record only `stream_status` and `stream_failure`. The timing
report identifies this case without logging the transcript or error response content.
Engine statistics use that application status too, so an HTTP 200 cannot hide a failed answer.

Silence rejection records only numeric measurements: server `speech_seconds` and browser
`recording_silent` with `audio_bytes` and `max_level_permille`. Neither contains audio or text.

## Records and correlation

The single JSONL file is logs/timing.jsonl, ignored by Git, with 5 MiB rotation and three backups.
Writes and JSON encoding happen on one background writer, not on the request thread. Its queue
holds at most 4096 records; overload drops telemetry rather than blocking the interview, and the
next accepted record reports dropped_events. A graceful shutdown drains the queue for up to two
seconds. Forced termination can lose queued events.

Records have UTC timestamps with milliseconds. Server durations use a monotonic clock.
Browser records include time_origin_ms and navigation-relative at_ms; this is not limited to
one hour. The server ts on a browser event means ingestion time, not when the browser event occurred.

Server records:
- request_start / request_end: request_id, safe route template, method, status, byte counts,
  milestones and a final summary of steps/technical notes.
- span_start / span_end: stage, generated span id, parent span, relative offset, duration,
  and fixed error class/reason when a step fails.
- work_start / work_end: background jobs with their own request_id and parent_request_id.
- milestone / metrics: intermediate timestamps and numeric/technical metadata.

Browser records share page_id, interaction_id and client_request_id with request headers.
The server responds with X-Request-ID, also recorded by the browser. The initial page's request id
is supplied in a meta tag. A prepared speech response notes prepared_work_id, linking a cache
join/hit with its generation. Disk cache hits from a previous process may have no preparation id.

Browser events are held only in RAM (maximum 200), sent in batches below 48 KiB and retried after
connection failures. Retries preserve event_id so the report can deduplicate. Rejected batches
produce a telemetry_rejected diagnostic instead of silently stopping logging. The frontend and
backend share an allowlisted vocabulary in shared/timing-vocabulary.json. The ingestion endpoint
rejects extra fields, arbitrary text, unknown codes/metrics and invalid identifiers.

## Read the measurements

From the project folder:

~~~powershell
.\backend\.venv\Scripts\python.exe scripts\timing_report.py --since 30
.\backend\.venv\Scripts\python.exe scripts\timing_report.py --trace REPLACE_WITH_GENERATED_ID
.\backend\.venv\Scripts\python.exe scripts\analyse_sessions.py --since 30
.\backend\.venv\Scripts\python.exe scripts\analyse_sessions.py --last 20 --csv timings.csv
~~~

The main report shows median/p90/max, separates model/cache combinations and filler/reply playback,
includes background work and provider metrics, and lists arrivals without a completion in the
selected log window. --trace follows a request/exchange and its background jobs. The engine report
compares tier share and analysis duration; its CSV contains technical timings only, never answers.

The /dev page shows recent browser timings. DEBUG_TIMING_CONSOLE=true prints a short [timing]
line at each request/job completion. start-laptop.ps1 runs the backend hidden, so those lines do
not appear in the launcher terminal: use the file, report or developer page.

## Interpretation limits

- Server-Timing is captured when response headers are prepared. The file's request_end also
  covers sending the body. response_body_sent proves handoff to the ASGI server, not delivery.
- headers_residual_ms is browser wait to headers minus server processing to headers. It mixes
  network, proxy and browser scheduling delay; it excludes the later body download and cannot
  isolate Cloudflare, Wi-Fi or a particular network hop.
- Browser/laptop wall clocks can differ. Compare monotonic durations and linked ids; subtracting
  their wall timestamps does not give an accurate one-way network latency.
- Remote playback_start means audio was scheduled through Web Audio, not proof of physical
  speaker output. Browser fallback starts on the first native speech callback. Device output
  latency and leading silence can remain.
- The large model's OpenAI-compatible endpoint may not expose internal load/prompt/generation
  statistics. Its wall and transport timings are recorded; the system does not invent a split.
- Missing completion/telemetry can mean a request is still running, a tab closed, a crash,
  logging was disabled, overload or rotation. A status or elapsed time alone cannot prove a
  Cloudflare timeout or that a request never reached the laptop.
