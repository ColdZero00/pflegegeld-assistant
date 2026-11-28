# Backend (FastAPI)

The current application keeps validated interview sessions in RAM, transcribes recordings locally with Whisper, asks OpenAI for structured proposals after local privacy filtering, and uses ElevenLabs v4 Turbo for filtered assistant speech. Section confirmation and progression belong to the backend. The six-question interview produces a reviewed-facts PDF without calculating hours or a care level.

The structured form works without API keys or local models. The conversational screen needs OpenAI plus the local Privacy Filter; local Whisper recognition and ElevenLabs playback are separately configured features. See [implementation and privacy setup](../docs/10-interview-implementation.md), [laptop hosting/restart](../docs/11-laptop-hosting.md), and [ElevenLabs setup](../docs/12-elevenlabs-voice.md).

## Development

Python 3.11+. From the repository root, in PowerShell:

```powershell
python -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload --no-access-log
```

Run a **single worker**: sessions are process-local and are lost on server restart. Vite can proxy `/api` from port 5173 to this server; when `frontend/dist` exists at server startup, FastAPI also serves the built frontend. For one-server laptop hosting, use [the root scripts](../README.md#start-stop-and-restart-on-windows).

The backend loads the root `.env` through Pydantic Settings. Virtual-environment activation and VS Code terminal environment injection are not required for the commands above. Existing process environment variables take precedence over `.env`. Restart after changing credentials or model paths. Never commit or print keys.

Interactive API docs: <http://127.0.0.1:8000/docs> when invitation protection is disabled. With `DEMO_ACCESS_TOKEN` set, `/docs`, `/redoc` and `/openapi.json` return 404. `/api/health` remains public; other API routes require `X-Demo-Access`. Individual sessions additionally require their own bearer token.

## Current modules

| File | Responsibility |
|---|---|
| `app/assessment_models.py` | Interview contracts; mirrored in `frontend/src/assessmentTypes.ts`. |
| `app/assessment.py` | Question catalog, validation, readiness, revisions, repetition, section confirmation, expiry and RAM storage. |
| `app/assessment_api.py` | Lifecycle, availability flags, language switch and report routes under `/api/assessment`. |
| `app/conversation.py`, `app/conversation_api.py` | Local readiness replies, focused follow-up questions, filtered OpenAI proposals and retry cache. |
| `app/privacy_guard.py` | Mandatory local OpenAI Privacy Filter boundary before external text processing; rejects uncertain filtering. |
| `app/privacy.py` | Additional deterministic masking; insufficient on its own for an external provider request. |
| `app/transcription.py`, `app/transcription_api.py` | RAM-only decoding and local faster-whisper transcription, then the readiness/conversation adapter. |
| `app/synthesis.py`, `app/synthesis_api.py` | Server-authenticated ElevenLabs dialogue WebSocket, verified character timing, RAM-only WAV response and cancellation. |
| `app/assessment_report.py` | PDF from confirmed interview observations. |
| `app/sharing.py` | Invitation guard, independent of session ownership and provider API keys. |
| `app/config.py`, `app/main.py` | Environment configuration, routers, no-store responses, expiry cleanup and frontend serving. |

The original card calculator remains in `schemas.py`, `api.py`, `llm.py`, `engine.py`, `voice_commands.py` and `report.py`. Its frontend contracts are in `frontend/src/types.ts`; it uses Anthropic or mock extraction. The rule table remains unverified and is not used to calculate a level in the current interview.

## Dependencies and checks

`requirements-dev.txt` includes runtime requirements plus pytest. Install `requirements-privacy.txt` and provision its local checkpoint to enable external conversation. Install `requirements-speech.txt` and provision Whisper to enable microphone answers. ElevenLabs uses the WebSocket dependency in the ordinary runtime requirements; its model runs at the provider, not on the laptop.

From the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests
```

Tests cover the lifecycle, stale/retried commands, section/PDF validation, local readiness, privacy failures before provider access, audio limits, TTS protocol/alignment and cancellation, and legacy calculations. Provider calls are mocked; these tests do not establish account credits, live model/voice access, German filtering accuracy or device microphone compatibility.

New external text-processing paths must use `privacy_guard.sanitize_for_external` (or the guarded payload helper) before constructing a provider connection. Never log user text, recordings, provider response bodies or credentials. The LLM never calculates hours, approves sections or decides entitlement.
