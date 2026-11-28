# Section-based interview: implementation and privacy setup

This technical slice extends the existing React/TypeScript and FastAPI app. It uses six representative adult questions: dressing, hygiene, medication, meal preparation, indoor mobility and obtaining necessities. It does not claim complete legal coverage or calculate hours from these partial observations.

## Run without external AI

Follow the root README's Python and Node setup. Start FastAPI on port 8000 and Vite on port 5173, or build the frontend and serve it through FastAPI. The default page is the new interview; `/?demo=legacy` opens the original card demo.

The detailed form at `/?demo=forms`, readiness check, review/corrections, unknown answers, report and deletion work without any API key or model download. The default page is now a minimal conversational screen and needs the configured assistant. Unanswered booleans are not defaulted to false. Partial facts stay on the active question; explicit unknown answers retain their reason and source.

## Minimal conversation UI

The default screen has one large green Start bubble that gently changes shape. The button disappears and the assistant asks a short opening question, then waits for an affirmative typed or spoken reply before the first care question. Refusals and ambiguous replies leave the session awaiting readiness. Each turn asks one short question; the remaining missing fields are a checklist for subsequent turns. No questionnaire dashboard or structured fields appear during the conversation. A DE/EN switch changes language without clearing facts, including in section review. Language initially follows the browser or `?lang=en` / `?lang=de`.

After speech finishes, the microphone and a simple text field appear. Browser MediaRecorder records audio in memory and submits it to the application's server after a pause or a second tap. WebM/Ogg Opus and Safari MP4 are negotiated according to browser support. The backend decodes and transcribes locally before privacy filtering. Cancel, closing the interview, and stale recording events never submit. Text answers use Send or Enter. Recognition does not need a browser language pack.

ElevenLabs v4 Turbo generates assistant speech after another local Privacy Filter check. Character timestamps drive letter-by-letter fades from the audio playback clock, including pauses; text does not advance while awaiting the server. Each growing visible line stays centered and completed lines retain their position. If remote synthesis is unconfigured or fails, local voice/text playback is available with approximate timing and a fallback notice. See [ElevenLabs voice setup](12-elevenlabs-voice.md).

At a section boundary the assistant announces review, then a compact modal shows each question and recorded observations. Continue confirms the section. Checking incorrect answers changes the action to Repeat these steps, which clears and repeats only the selected questions in questionnaire order. The other answers remain intact. When those questions are answered, the same section review appears again. The backend enforces this flow, including stale requests and retries. The final confirmed section offers PDF download and deletion.

The backend owns `awaiting_ready → interview → section_review → interview/completed`. An explicit affirmative readiness reply or the form's Ready button starts the interview; review buttons confirm a section. The AI can propose facts and ask for clarification; it cannot approve sections, set hours, choose the next question, or finalize a report.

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
```

There is no direct browser-to-provider Realtime/WebRTC connection or external speech-to-text request. Raw recordings reach the trusted backend, are decoded/transcribed in RAM, and are discarded after processing. They are not persisted to audio files or application logs. For synthesis, the server sends locally filtered assistant text to ElevenLabs and returns in-memory audio with alignment. Keys remain on the server. Local fallback playback selects only voices with `localService === true`. Browsers need microphone permission and a secure page context (HTTPS or localhost). Typing remains available when recording is unsupported. The optional [Cloudflare laptop tunnel](11-laptop-hosting.md) relays traffic including unfiltered audio and is a separate third-party transport boundary.

## Server speech recognition

Provision speech dependencies and the multilingual local model once, from the repository root with the backend environment activated:

```powershell
python -m pip install -r backend/requirements-speech.txt
python scripts/setup_speech_model.py --directory .models/faster-whisper-base
```

Copy the printed `SPEECH_MODEL_PATH` line into the untracked `.env` and set `SPEECH_DEVICE=cpu`. The base model is about 145 MB. Its `model.bin`, `config.json` and `tokenizer.json` must be present locally. No missing model or tokenizer is downloaded during a recording request. CPU inference uses int8. Restart the backend after setup. `speech_available` in the configuration endpoint reports installed assets/packages; runtime failures still return a safe error.

The authenticated `POST /api/assessment/{id}/audio-turn` takes an audio body with `Content-Type`, `X-Session-Revision` and `X-Command-Id`. It validates ownership and interview phase before reading the body, limits audio to 8 MiB and 90 seconds, decodes using PyAV from memory, then calls the same privacy-gated conversation adapter as typed answers. Stale/deleted sessions and disconnected requests are rejected before external model calls. Up to four uploads and one decoder/transcriber are admitted concurrently. Retry caches contain hashes and filtered reply text, never recordings or raw transcripts. The app creates no patient audio files; synthetic QA fixtures are separate developer artifacts.

`POST /api/assessment/{id}/language` accepts the usual revision and command ID plus `lang`. It changes only session language, preserves observations and progression, and invalidates older recording revisions. It does not translate original reported statements. New questions, replies and final PDF use the selected language.

If the filter is unavailable, its output is inconsistent, inference fails, or redaction leaves no useful description, the request stops before creating an external API client. The user is asked to rephrase or use the structured form; the active question and stored facts do not advance. Requests never download missing model/tokenizer assets automatically. Invalid request responses omit submitted values.

Privacy Filter detects identifiers, not all sensitive health information. It can miss identifiers and is primarily trained for English. German/domain accuracy needs evaluation. Filtered care descriptions can still be sensitive; this is not guaranteed anonymization or a production compliance claim.

## Provision OpenAI Privacy Filter locally

The optional dependency is pinned to the official [openai/privacy-filter](https://github.com/openai/privacy-filter) repository. Its original checkpoint is approximately 2.8 GB, with additional runtime memory requirements. Provision assets during setup, before processing any interview data.

From the repository root with the backend virtual environment activated:

```powershell
python -m pip install -r backend/requirements-privacy.txt
python scripts/setup_privacy_filter.py --directory .models/privacy-filter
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
python -c "from app.privacy_guard import sanitize_for_external; print(sanitize_for_external('My name is Alice Example. I need help getting dressed.'))"
```

The guard explicitly loads the local checkpoint using OPF's supported Python API. It preloads the `o200k_base` tokenizer from locally available, SHA-256-verified bytes so tiktoken cannot download vocabulary during inference. The guard accepts only exact input round trips, a known output schema and valid non-overlapping detection spans; it reconstructs masking from those spans rather than trusting generated replacement text. Missing or unsupported assets disable provider calls.

Local Privacy Filter package/weights and actual inference are separate from the normal mock-based test suite. Test doubles validate control flow and egress prevention; they do not measure model recall or German accuracy.

## Session/API contracts

`POST /api/assessment/start` accepts `{lang: "de"|"en", consent: true}` and returns `{access_token, session}`. Keep the capability token in browser memory; never in URLs or localStorage. Every session endpoint requires `Authorization: Bearer <access_token>`.

| Endpoint under `/api/assessment` | Purpose |
| --- | --- |
| `GET /config` | Bilingual questionnaire and optional assistant availability |
| `GET /{id}` | Canonical snapshot, current phase/question, missing fields, revision and remaining lifetime |
| `POST /{id}/ready` | Explicit readiness confirmation |
| `POST /{id}/answer` | Merge validated observations into the active question |
| `POST /{id}/unknown` | Record an unavailable answer with reason/source |
| `POST /{id}/turn` | Privacy-gated conversational clarification; no raw audio |
| `POST /{id}/audio-turn` | In-memory local transcription, then readiness or privacy-gated conversation |
| `POST /{id}/speech` | Locally filtered ElevenLabs assistant speech and character timestamps |
| `POST /{id}/language` | Switch DE/EN without clearing facts |
| `POST /{id}/confirm-section` | Apply validated corrections atomically and confirm the reviewed section |
| `POST /{id}/repeat-section` | Clear and repeat selected questions from the section under review |
| `GET /{id}/report` | Download only after both sections are confirmed |
| `DELETE /{id}` | Delete assessment and filtered conversation retry cache |

Mutating commands include `revision` and `command_id`. Retries of the same command do not advance twice; reused IDs with changed data and stale revisions are rejected. The client refreshes state after conflicts instead of silently resubmitting. State is isolated per bearer-scoped session. There is no client-provided hours or level field.

Sessions live only in process RAM. User mutations and successful conversational replies refresh inactivity expiry; polling and cached retries do not. Expired sessions are inaccessible immediately and a periodic cleanup removes abandoned objects. Finish, page exit (best effort), and server shutdown clear temporary state. If the browser disappears without a successful finish request, expiry is the fallback. Downloaded PDFs remain on the user's device. Use a **single backend worker**; RAM sessions are not shared between workers.

No patient data or PDF bytes are intentionally written to server disk, application logs or browser storage. Keep reverse-proxy/body logging and third-party analytics disabled if hosting later. The app's cleanup does not delete downloaded PDFs or establish provider-side erasure. OpenAI requests use `store: false`; provider retention is a separate configuration.

## Validation and remaining scope

Run `cd backend; python -m pytest -q` and `cd frontend; npm run build`. The automated suite covers session isolation, readiness/review enforcement, incomplete/unknown facts, atomic corrections, retries/stale commands, expiry/deletion, confirmed-only PDF generation, pre-request privacy failures, malformed filter results and filtering of earlier state. Existing calculator threshold tests remain unchanged.

The new PDF includes confirmed observations, respondent source, unknowns, date, questionnaire version, purpose and unresolved follow-up. It deliberately omits a legal hours/level estimate because the questionnaire is a subset and the existing rules are unverified. Full legal rule validation, broader questionnaire coverage, special classifications and clinical/privacy review remain future work.

References: [OpenAI Privacy Filter announcement](https://openai.com/index/introducing-openai-privacy-filter/), [official implementation and API](https://github.com/openai/privacy-filter), [on-device speech recognition](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/processLocally), [local speech synthesis voices](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesisVoice/localService).
