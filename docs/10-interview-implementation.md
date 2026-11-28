# Section-based interview: implementation and privacy setup

This technical slice extends the existing React/TypeScript and FastAPI app. It uses eight adult activities in two sections: dressing, hygiene, medication, toilet, meals, indoor mobility, household tasks and supervision. Each activity accepts an initial answer and at most one clarification. Confirmed observations feed the deterministic preparation estimate and PDF; they do not establish legal entitlement. Earlier ten-card plans and the team MVP document describe the retained legacy flow rather than the default screen.

## Run without external AI

Follow the root README's Python and Node setup. Start FastAPI on port 8000 and Vite on port 5173, or build the frontend and serve it through FastAPI. The default page is the new interview; `/?demo=legacy` opens the original card demo.

The detailed form at `/?demo=forms`, readiness check, review/corrections, unknown answers, report and deletion work without any API key or model download. The default page is now a minimal conversational screen and needs the configured assistant. Unanswered booleans are not defaulted to false. Partial facts stay on the active question; explicit unknown answers retain their reason and source.

`MOCK_LLM=true` enables canned legacy extraction and disables the default conversational assistant; it does not replace OpenAI conversation with canned replies. Recognition and synthesis are independent: without local Whisper, type answers; without ElevenLabs, use the local voice/text fallback. The browser calls our FastAPI backend for all current interview provider operations.

## Configuration and availability

Keep secrets in the root `.env`, created from `.env.example` only when it does not already exist. Preserve existing values when adding new settings. Pydantic Settings reads `.env` and `../.env` relative to the process working directory; the supplied hosting scripts use the repository root. Run manual commands from the root or `backend` so the project settings can be found. The VS Code `python.terminal.useEnvFile` setting is optional for this workflow. Process environment variables override file values. Restart the backend after editing `.env`; see [restart and reboot instructions](11-laptop-hosting.md#restart-after-editing-env).

| Settings | Default / role |
| --- | --- |
| `OPENAI_API_KEY`, `INTERVIEW_MODEL`, `MOCK_LLM` | Server-side OpenAI key; model `gpt-4.1-mini`; mock switch defaults to `false`. |
| `PRIVACY_FILTER_CHECKPOINT`, `PRIVACY_FILTER_DEVICE` | Explicit local original checkpoint directory; device `cpu` or `cuda` (default `cpu`). |
| `SPEECH_MODEL_PATH`, `SPEECH_DEVICE` | Explicit local faster-whisper checkpoint; device defaults to `cpu`. |
| `SPEECH_MAX_SECONDS`, `SPEECH_MAX_BYTES` | Backend recording limits: 90 seconds and 8,388,608 bytes by default. Browser capture independently uses these fixed defaults. |
| `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` | Separate server-side synthesis credential and selected voice; supported model is exactly `eleven_v4_turbo`. |
| `ASSESSMENT_TTL_SECONDS`, `ASSESSMENT_MAX_SESSIONS` | 1,800 seconds of inactivity and at most 128 simultaneous RAM sessions by default. |
| `DEMO_ACCESS_TOKEN` | Optional invitation guard. The laptop-sharing launcher generates a fresh per-run value in process memory. |

`GET /api/assessment/config` exposes the question catalog and these flags. Under sharing protection, it requires the invitation header like other API routes.

| Flag | Meaning |
| --- | --- |
| `privacy_filter_configured` | Local package and asset checks pass; no inference/accuracy certification. |
| `assistant_available` | OpenAI key is present, mock mode is off, and local privacy filtering is configured. |
| `speech_available` | Local speech packages and model assets are present. |
| `tts_available` | ElevenLabs key/voice/exact supported model and WebSocket package are configured, and local privacy filtering is configured. |
| `realtime_available` | Always `false`; no direct browser/provider Realtime connection. |

These checks do not contact providers or prove credit, rate limits, model/voice access, successful local inference or browser permissions. Do not paste real credentials into diagnostics or commit `.env`.

## Minimal conversation UI

The default screen has one large green Start bubble that gently changes shape. The button disappears and the assistant asks who the interview is about before the first care question. Refusals and ambiguous subject choices leave the session awaiting that choice. The welcome screen shows only the Start bubble; the interview has no decorative indicator above the captions. Each turn asks one short, server-defined question addressed to the selected person. The assistant does not recap or confirm answers; section review handles confirmation. No questionnaire dashboard or structured fields appear during the conversation. A DE/EN switch changes language without clearing facts or the current clarification, including in section review; it is temporarily disabled while requests, speech or recording are active. Language initially follows the browser or `?lang=en` / `?lang=de`.

The opening asks who the interview is about: “Hello! Are we talking about you, or about someone you care for?” / “Hallo! Geht es um Sie selbst oder um jemanden, den Sie betreuen?”, with two tap buttons (“About me” / “About someone I care for”). The backend classifies the answer locally (`app/subject.py`): `About me`, `Ich selbst` → the user; `my mother`, `meinen Vater`, `my grandma` → that relative (a closed list of relationships plus a generic “the person you care for”); `someone else` → “Who is it, for example your mother…?”, after which any answer starts. Mixed answers such as `Me, my daughter helps me` get “Just to be sure: are we talking about you, or about your daughter?”. Only the relationship key is stored (`session.subject`), never a name or the raw words, and nothing is sent to a provider before the first question.

Every question, follow-up, the on-screen question list and the PDF are phrased for that person: “How do you manage…?” / “Wie kommen Sie…?” or “How does your mother manage…?” / “Wie kommt Ihre Mutter… zurecht?” (`THIRD_PERSON_PROMPTS` in `assessment.py`, `_FOLLOW_UPS_OTHER` in `conversation.py`). The answer source follows from it (self, relative, caregiver). The model receives `CONTEXT.subject` and is told that anyone else mentioned is a helper (“my daughter buys my groceries” means the user needs that help).

Two safeguards protect against mixing people up. Before recording “manages alone”, the server checks whether the answer names someone else doing it (a relative, a carer, or “I” when the interview is about someone else). It can ask “Just to check: do you do this yourself, or does your daughter do it for you?”. If the model sees an answer about a different person's own needs, it returns `check_subject`; the session can ask “Just to be sure: are we talking about you, or about your mother?”. These checks share the activity's **single** clarification budget; they cannot add extra rounds after an ordinary follow-up. A person confirmation without usable care facts records the activity as unknown and advances. An explicit change to a different person restarts the interview and clears earlier answers. The explicit `/ready` button (structured form) assumes the user themselves.

Per activity the backend requires ability; and when help is needed, at least one kind of help (`help_type`: physical, reminders/guidance or supervision), frequency and reason; plus source derived from the selected person and the server-attached filtered statement. Supervision also asks whether a doctor has diagnosed dementia or severe psychological impairment. Subtasks, aids and notes are optional detail. An answer that needs no help is complete: `_implied` in `assessment.py` sets the kinds of help to no and frequency to not applicable. For an incomplete answer the server asks **one** question about the first missing observation. If any required observations remain missing after that reply, the whole activity is marked `unknown` and the next activity begins. Supported partial details and both filtered statements are retained; unknowns do not become assumed independence or guessed help needs.

### Finite state machine

`AssessmentStore.interview_turn` applies these transitions atomically under the session lock:

```text
Choose person -> Activity question
Activity question -- complete --> Record answer -> Next activity
Activity question -- unclear --> One clarification
One clarification -- complete --> Record answer -> Next activity
One clarification -- still unclear --> Record unknown -> Next activity
Next activity -- section finished --> User review -> Next section / Report
```

An explicit unknown can be recorded immediately. The LLM extracts facts and may supply a short, locally filtered `bridge` statement: its question in `reply` is ignored and `clarify` cannot hold complete facts on the same activity. All spoken interview questions use fixed bilingual wording. `explain` and `answer_question` add a fixed plain-language explanation to the single clarification; they cannot add turns. The single clarification is stored in the session, exposed as `interview_state`, `clarification_used` and `active_prompt`, and survives reply-cache eviction, polling and language changes. The frontend uses `active_prompt` when refreshing or switching language. Command IDs and revisions prevent duplicate advances. An explicit section repeat clears only selected answers and gives those activities a fresh single clarification. The detailed form retains its incremental editing workflow; it does not use conversational turn limits. See [conversation style](19-conversation-style.md) and [prepared speech](18-faster-replies.md).

Provider/network errors, recognition failures and privacy refusals do not consume an answer or a clarification; the same active prompt remains available for retry. Received but unusable model JSON is treated as unclear, so formatting failures cannot create endless retry requests. Section confirmation remains an explicit user action.

After speech finishes, the microphone and a simple text field appear. Browser MediaRecorder records audio in memory and submits it to the application's server after a pause or a second tap. WebM/Ogg Opus and Safari MP4 are negotiated according to browser support. The backend decodes and transcribes locally before privacy filtering. Cancel, closing the interview, and stale recording events never submit. Text answers use Send or Enter. Recognition does not need a browser language pack.

ElevenLabs v4 Turbo generates assistant speech after another local Privacy Filter check. Character timestamps drive letter-by-letter fades from the audio playback clock, including pauses; text does not advance while awaiting the server. Each growing visible line stays centered and completed lines retain their position. If remote synthesis is unconfigured or fails, local voice/text playback is available with approximate timing and a fallback notice. See [ElevenLabs voice setup](12-elevenlabs-voice.md).

At a section boundary the assistant announces review, then a compact modal shows each question and recorded observations. Continue confirms the section. Checking incorrect answers changes the action to Repeat these steps, which clears and repeats only the selected questions in questionnaire order. The other answers remain intact. When those questions are answered, the same section review appears again. The backend enforces this flow, including stale requests and retries. The final confirmed section offers PDF download and deletion.

The backend owns `awaiting_ready → interview → section_review → interview/completed`, with `question` and `clarification` as substates of `interview`. Choosing the person or pressing the form's Ready button starts the interview; review buttons confirm a section. The AI only proposes facts; it cannot approve sections, set hours, choose the next question, or finalize a report.

## Privacy boundary

The user's requested policy permits de-identified care descriptions to be sent for AI clarification. Personal identifiers must pass the **local OpenAI Privacy Filter before every provider request**. The same rule applies to legacy Anthropic extraction and explanation, including caller-supplied calculation notes and labels.

The pipeline is:

```text
Typed answer / browser audio recording
    → trusted FastAPI backend → local speech transcription for recordings
    → local OpenAI Privacy Filter + deterministic pattern masking
    → filtered text and re-filtered previously entered facts
    → OpenAI structured proposal
    → local output filtering and backend validation
    → temporary observations → explicit user review → PDF

Assistant utterance → local OpenAI Privacy Filter again
    → ElevenLabs v4 Turbo (server-side dialogue WebSocket)
    → in-memory PCM + character timing → WAV assembly
    → local output privacy verification → WAV/JSON response
    → browser playback and letter fades
```

Readiness replies are handled locally before the external-care-description path. ElevenLabs output text is verified before audio is returned to the browser; if filtering would change it, the entire generated clip is refused rather than replacing captions while leaving identifiers in the audio.

In the current conversation there is no direct browser-to-provider Realtime/WebRTC connection or external speech-to-text request. Raw recordings reach the trusted backend, are decoded/transcribed in RAM, and are discarded after processing. They are not persisted to audio files or application logs. For synthesis, the server sends locally filtered assistant text to ElevenLabs and returns in-memory audio with alignment. Keys remain on the server. Local fallback playback selects only voices with `localService === true`. Browsers need microphone permission and a secure page context (HTTPS or localhost). Typing remains available when recording is unsupported. The optional [Cloudflare laptop tunnel](11-laptop-hosting.md) relays traffic including unfiltered audio and is a separate third-party transport boundary. The original `?demo=legacy` browser recognition path is separate and can use a browser vendor's remote service.

## Server speech recognition

Provision speech dependencies and the multilingual local model once. From the repository root in PowerShell, use the backend's Python directly (activation is optional):

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-speech.txt
.\backend\.venv\Scripts\python.exe scripts/setup_speech_model.py --directory .models/faster-whisper-base
```

Copy the printed `SPEECH_MODEL_PATH` line into the untracked `.env` and set `SPEECH_DEVICE=cpu`. The base model is about 145 MB. Its `model.bin`, `config.json` and `tokenizer.json` must be present locally. No missing model or tokenizer is downloaded during a recording request. CPU inference uses int8. Restart the backend after setup. `speech_available` in the configuration endpoint reports installed assets/packages; runtime failures still return a safe error.

The authenticated `POST /api/assessment/{id}/audio-turn` takes a raw audio body, not a multipart file, with `Content-Type`, `X-Session-Revision` and `X-Command-Id`. It validates ownership and the `awaiting_ready`/`interview` phase before reading the body, limits audio to 8 MiB and 90 seconds by default, decodes using PyAV from memory, then calls the same readiness/conversation adapter as typed answers. Stale/deleted sessions and disconnected requests are rejected before external model calls. Up to four uploads and one decoder/transcriber are admitted concurrently. Retry caches contain hashes and filtered/static reply text, never recordings or raw transcripts. The app creates no patient audio files; synthetic QA fixtures are separate developer artifacts.

The browser finishes manually on a second microphone tap or after about 1.8 seconds of silence following detected speech when the optional audio analyser is available. A 90-second/8-MiB browser limit remains in force. Cancel/end/unmount and stale recording callbacks discard the capture rather than submitting it. Audio formats accepted by the backend are WebM, MP4, Ogg, WAV/x-WAV and MPEG, subject to successful decoding.

`POST /api/assessment/{id}/language` accepts the usual revision and command ID plus `lang`. It changes only session language, preserves observations and progression, and invalidates older recording revisions. It does not translate original reported statements. New questions, replies and final PDF use the selected language.

If the filter is unavailable, its output is inconsistent, inference fails, or redaction leaves no useful description, the request stops before creating an external API client. The user is asked to rephrase or use the structured form; the active question and stored facts do not advance. Requests never download missing model/tokenizer assets automatically. Invalid request responses omit submitted values.

Privacy Filter detects identifiers, not all sensitive health information. It can miss identifiers and is primarily trained for English. German/domain accuracy needs evaluation. Filtered care descriptions can still be sensitive; this is not guaranteed anonymization or a production compliance claim.

## Provision OpenAI Privacy Filter locally

The optional dependency is pinned to the official [openai/privacy-filter](https://github.com/openai/privacy-filter) repository. Its original checkpoint is approximately 2.8 GB, with additional runtime memory requirements. Provision assets during setup, before processing any interview data.

From the repository root in PowerShell:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-privacy.txt
.\backend\.venv\Scripts\python.exe scripts/setup_privacy_filter.py --directory .models/privacy-filter
```

The script downloads only `original/*` from the official `openai/privacy-filter` Hugging Face repository, plus the public tokenizer vocabulary. For a frozen checkpoint, pass `--revision <Hugging-Face-commit-SHA>`. Model files stay in ignored `.models/`. Set the printed absolute checkpoint path in the untracked `.env`:

```dotenv
OPENAI_API_KEY=<your-key>
INTERVIEW_MODEL=gpt-4.1-mini
PRIVACY_FILTER_CHECKPOINT=C:/path/to/project/.models/privacy-filter/original
PRIVACY_FILTER_DEVICE=cpu
ASSESSMENT_TTL_SECONDS=1800
ASSESSMENT_MAX_SESSIONS=128
```

Restart the backend. `GET /api/assessment/config` exposes `assistant_available` and `privacy_filter_configured`; these are asset/package checks, not an inference or accuracy certification. A runtime failure still blocks the request. For a local synthetic smoke check, run:

```powershell
cd backend
.\.venv\Scripts\python.exe -c "from app.privacy_guard import sanitize_for_external; print(sanitize_for_external('My name is Alice Example. I need help getting dressed.'))"
cd ..
```

The guard explicitly loads the local checkpoint using OPF's supported Python API. It preloads the `o200k_base` tokenizer from locally available, SHA-256-verified bytes so tiktoken cannot download vocabulary during inference. The guard accepts only exact input round trips, a known output schema and valid non-overlapping detection spans; it reconstructs masking from those spans rather than trusting generated replacement text. Missing or unsupported assets disable provider calls.

Local Privacy Filter package/weights and actual inference are separate from the normal mock-based test suite. Test doubles validate control flow and egress prevention; they do not measure model recall or German accuracy.

## Session/API contracts

`POST /api/assessment/start` accepts `{lang: "de"|"en", consent: true}` and returns `{access_token, session}` in phase `awaiting_ready`. Keep this session capability token in browser memory; never in URLs or localStorage. Every individual-session endpoint requires `Authorization: Bearer <access_token>`.

When `DEMO_ACCESS_TOKEN` is set, all API routes except `/api/health` additionally require `X-Demo-Access`. This invitation is distinct from the session bearer and provider keys. The UI reads the invitation from `#invite=...`, which is not part of the initial HTTP request, then supplies the header. Query-string invitations do not authorize requests. Public static HTML alone does not grant API or session access.

| Endpoint under `/api/assessment` | Purpose |
| --- | --- |
| `GET /config` | Bilingual questionnaire and optional assistant availability |
| `GET /{id}` | Canonical snapshot, current phase/question, missing fields, revision and remaining lifetime |
| `POST /{id}/ready` | Explicit readiness confirmation |
| `POST /{id}/answer` | Merge validated observations into the active question |
| `POST /{id}/unknown` | Record an unavailable answer with reason/source |
| `POST /{id}/turn` | Privacy-gated conversational clarification; no raw audio |
| `POST /{id}/audio-turn` | In-memory transcription, then privacy-gated conversation; optional NDJSON sends the safe transcript before analysis ([details](19-conversation-style.md)) |
| `POST /{id}/speech` | Locally filtered ElevenLabs assistant speech and character timestamps |
| `POST /{id}/language` | Switch DE/EN without clearing facts |
| `POST /{id}/confirm-section` | Apply validated corrections atomically and confirm the reviewed section |
| `POST /{id}/repeat-section` | Clear and repeat selected questions from the section under review |
| `GET /{id}/report` | Download only after both sections are confirmed |
| `DELETE /{id}` | Delete assessment and filtered conversation retry cache |

Lifecycle commands after start and text `/turn` use `{revision, command_id, ...fields}`. `/turn` also requires `text` (up to 4,000 characters); it accepts both readiness and interview phases. Audio turns supply revision and command ID in the headers described above. Retries of the same command do not advance twice; reused IDs with changed data and stale revisions are rejected. The client refreshes state after conflicts instead of silently resubmitting. State is isolated per bearer-scoped session. There is no client-provided hours or level field.

### Assistant speech contract

`POST /{id}/speech` accepts `{revision, text}` (up to 2,400 input characters). It does not mutate the session, take a `command_id`, or use a replay cache. Ownership and current revision are checked before/after filtering and during synthesis; cancellation drops obsolete output. Its response is:

```json
{
  "audio_base64": "<base64-encoded WAV bytes>",
  "media_type": "audio/wav",
  "text": "Hi",
  "alignment": {
    "characters": ["H", "i"],
    "character_start_times_seconds": [0.0, 0.08],
    "character_end_times_seconds": [0.08, 0.16]
  }
}
```

The example illustrates the shape only. The backend uses `eleven_v4_turbo` on `/v1/text-to-dialogue/stream-input` with `sync_alignment=true`, `apply_text_normalization=off` and `pcm_24000`. Provider credentials go in the server-side `xi-api-key` header. Dialogue timing segments have their own relative clocks and can arrive after several audio packets. Their millisecond timestamps are accumulated from preceding timing-segment ends and converted to utterance-relative seconds, independently of transport packet sizes. Audio without accompanying alignment can contain speech whose timing arrives later; it is not assumed to be silence. Alignment-only packets are accepted too. The full timeline is checked against the final PCM duration with 250 ms of tail tolerance for provider frame rounding. Whitespace/punctuation remain in the aligned text; missing/substituted alphanumeric content, malformed timing or failed output privacy checks reject the clip.

The service buffers the full utterance in RAM, limits PCM to 90 seconds, provider time to 45 seconds, aligned output to 12,000 characters, and simultaneous syntheses to two. Browser playback uses decoded WAV and the AudioContext clock; the 120-ms letter fade does not run ahead during fetch or a frozen audio clock. A 60-second preparation deadline, cancellation and local/text fallback keep the UI usable. See [voice setup and troubleshooting](12-elevenlabs-voice.md).

### Lifetime and errors

Sessions live only in process RAM. User mutations and successful conversational replies refresh inactivity expiry; polling and cached retries do not. Expired sessions are inaccessible immediately and a periodic cleanup removes abandoned objects. Finish, page exit (best effort), and server shutdown clear temporary state. If the browser disappears without a successful finish request, expiry is the fallback. Downloaded PDFs remain on the user's device. Use a **single backend worker**; RAM sessions are not shared between workers.

No patient data or PDF bytes are intentionally written to server disk, application logs or browser storage. The `#invite` link is deliberately shareable access information, not patient content. Keep reverse-proxy/body logging and third-party analytics disabled if hosting later. The app's cleanup does not delete downloaded PDFs or establish provider-side erasure. OpenAI requests use `store: false`; provider retention is a separate configuration.

Missing bearer credentials return 401; wrong ownership returns 404; expired sessions return 410; stale revisions or paused-phase commands return 409. Local privacy refusals use fixed safe errors with `X-Privacy-Status: blocked` or `unavailable`; invalid request responses omit submitted values. OpenAI credential/model failures and provider HTTP 429 usage-limit failures are mapped to safe 503 messages rather than echoing provider bodies. The UI distinguishes the usage-limit message. API account credits/limits are separate from ChatGPT message allowance. Speech errors trigger the documented local/text fallback; they do not confirm or advance the interview.

Silent recordings never become answers, because Whisper-family models (local and OpenAI) invent text for silence, e.g. "I'm sorry." or "Untertitel im Auftrag des ZDF". The browser does not upload a recording whose measured level stayed near silence (`SILENT_RMS` in `useAudioRecorder.ts`, only when Web Audio really measured). The server checks for voice before transcription on both STT paths (`_require_speech`: Silero VAD from faster-whisper, else frame energy; at least 0.3 s, unknown never blocks), drops low-confidence or repetitive Whisper segments and rejects known invented phrases (`_ghost`); all answer as `no_speech`. In the opening, "I"/"ich" count as "about me" only as the whole answer, not inside a sentence.

Failed turns also carry a stable `X-Error-Reason` code: `no_speech` (silence, empty recording or muted microphone), `not_understood` (speech detected but not recognisable, or an undecodable recording), `too_long`, `unsupported_audio`, `speech_busy`/`busy`, `speech_unavailable`, `assistant_failed` (OpenAI timeout or malformed output), `ai_limit` and `ai_unavailable`. The voice screen (`frontend/src/failure.ts`) maps the code, or the status for responses without one, to a specific spoken DE/EN apology, for example “Sorry, I didn't get you. Could you please repeat?” or “Sorry, I faced an issue on my side. Could you please answer again?”. Unreachable servers and tunnel 502/530 responses become a connection message. The last assistant question is then shown again in small grey text without being spoken, with a speaking tip for `no_speech`/`not_understood`. If the backend rejects facts proposed by the model (for example a contradiction with earlier observations), rejected facts are discarded and the same single-clarification rule applies. Earlier supported facts and filtered statements remain; a second unclear reply records unknown and advances.

Known ElevenLabs WebSocket errors are mapped to a fixed `X-Speech-Status` category (`voice_plan`, `billing`, `access` or `unavailable`) with a safe description. `voice_plan` identifies the provider's Free-plan restriction on library voices. The frontend uses that category for a bilingual explanation beside the local/text fallback notice, without displaying the provider's raw error message. `tts_available=true` remains a configuration check rather than proof of successful generation.

## Validation and remaining scope

From the repository root, run:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests
npm --prefix frontend test
npm --prefix frontend run build
```

CI runs backend tests, frontend tests and the TypeScript/production build. Backend coverage includes isolation, readiness/review enforcement, focused follow-ups, incomplete/unknown facts, atomic corrections, retries/stale commands, expiry/deletion, confirmed-only PDF, privacy failures, earlier-state filtering, local ASR boundaries, invitation protection and ElevenLabs protocol/timing/cancellation. Frontend mocks cover local-only voice selection, recorder cleanup/races, media-clock caption synchronization, stale fetch/decode cancellation, preparation timeout and fallback. Existing calculator threshold tests remain unchanged.

Mocked provider/audio checks do not prove live model access, billing/credits, speech quality, German/dialect accuracy or performance on a physical phone. The latest voice-change browser visual check was blocked by Firefox's renderer sandbox; do not treat earlier UI screenshots as validation of the aligned-letter implementation. Live ElevenLabs generation requires configured account credentials and a selected accessible voice. Verify microphone permission, recording, playback and caption layout on target devices separately.

A live synthetic check on 28 November 2026 verified English and German ElevenLabs audio after correcting delayed timing-segment assembly: both requests passed input/output local privacy checks and returned WAV audio with monotonic character timestamps. This verifies the backend generation path for that configured account/voice; it does not establish browser playback or microphone behavior on a physical device.

The new PDF includes confirmed observations, respondent source, unknowns, date, questionnaire version, purpose and unresolved follow-up. It deliberately omits a legal hours/level estimate because the questionnaire is a subset and the existing rules are unverified. Full legal rule validation, broader questionnaire coverage, special classifications and clinical/privacy review remain future work.

References: [OpenAI Privacy Filter announcement](https://openai.com/index/introducing-openai-privacy-filter/), [official implementation and API](https://github.com/openai/privacy-filter), [on-device speech recognition](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/processLocally), [local speech synthesis voices](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesisVoice/localService).
