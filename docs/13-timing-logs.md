# 13 — Timing and failure logs

Use these to see where a slow answer spends its time and at which step a request fails
(for example the "check your internet connection" message).

## What is recorded

Every `/api` request writes one JSON line to `logs/timing.jsonl` (repository root, ignored by Git,
rotated at 5 MB × 3) and prints a short `[timing]` line in the server terminal:

```
[timing] POST /api/assessment/{id}/audio-turn -> 200 in 7412ms client=3f9a1c02 upload=210ms asr=3120ms asr_decode=95ms asr_inference=2980ms conversation=4050ms privacy_filter=640ms privacy_filter_wait=0ms openai=3310ms
```

Server steps:

| Step | Meaning |
| --- | --- |
| `upload` | Receiving the recording (includes phone → tunnel → laptop transfer) |
| `asr`, `asr_decode`, `asr_model_load`, `asr_inference` | Local Whisper: whole step, decoding, first-time model load, recognition |
| `conversation` | Everything after transcription: privacy filter, OpenAI, saving |
| `privacy_filter` / `privacy_filter_wait` | Local OpenAI Privacy Filter (each call), and time queued behind another request |
| `openai` | The OpenAI request; notes add prompt/completion token counts |
| `elevenlabs` | Speech synthesis; notes add `elevenlabs_connect_ms`, `elevenlabs_first_audio_ms`, audio seconds |

A failing step is marked `"failed": true` with its status and reason code (`!` in the console).

The browser sends its own measurements to `POST /api/debug/client-log`, written to the same file
with `"source": "client"`:

- **request**: each API call with total wait, time until headers, body download, `network_ms`
  (browser wait minus server time = network/tunnel overhead) and the server's steps from the
  `Server-Timing` header. Failures are `network_error` (no response at all), `body_failed`
  (response cut off while downloading) or `http_error` with status and reason.
- **interaction**: one user-visible exchange. For a spoken answer: `recorded` (speaking time),
  `reply_received` (upload + server + download), `voice_start` (ElevenLabs + audio decoding until
  the reply is heard) and `total`.
- **speech**: audio decode time and why ElevenLabs fell back to the local voice.
- **failure**: what the user was told (`connection`, `not_understood`, …), linked by request id.

Browser and server lines share the `client_request_id` (`X-Client-Request-Id`), so a browser
failure can be matched with what the server did for that same request. Queued browser events are
re-sent after a network drop.

**Privacy:** entries hold only generated ids, route templates (`{id}` instead of the session),
numbers, status/reason codes and exception class names. No answer text, transcripts, audio,
provider responses, tokens or session ids. The client-log endpoint rejects anything else.

## Reading it

```powershell
.\backend\.venv\Scripts\python.exe scripts\timing_report.py            # whole log
.\backend\.venv\Scripts\python.exe scripts\timing_report.py --since 30 # last 30 minutes
```

The report shows median/p90/max wait per interaction phase, server time per endpoint and step,
network overhead per endpoint, and every failed request with a diagnosis, e.g.:

- *Never reached the server*: the browser could not connect (mobile network, Wi-Fi, tunnel down).
- *The server finished, but the response was lost on the way back*: the server log shows success.
  Over ~100 s this is Cloudflare's response timeout.
- *Cloudflare answered 52x*: the tunnel could not reach the backend, or the backend was too slow.
- *The browser disconnected while the server was at 'asr'*: the page was closed, the phone slept
  or the connection dropped mid-request.

Add `?debug=1` to the app URL (before the `#invite=…` part) to see the latest timings in a small
panel on screen; the browser console also prints each event.

## Settings

`DEBUG_TIMING=false` turns the log off, `DEBUG_TIMING_CONSOLE=false` silences the terminal lines,
`DEBUG_LOG_PATH` moves the file. Restart the server after changing them. Successful session polling
is not logged unless it takes over 2 s.
