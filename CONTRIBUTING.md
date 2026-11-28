# How we work

## Ownership (avoids merge conflicts)
| Area | Folder |
|---|---|
| Rules and domain | `rules/`, `backend/app/engine.py` |
| Backend and LLM | `backend/app/` |
| Frontend | `frontend/` |
| Voice, PDF, hosting, README | `frontend/src/useAudioRecorder.ts`, `frontend/src/useAssistantSpeech.ts`, `frontend/src/WordSubtitles.tsx`, `backend/app/transcription*.py`, `backend/app/synthesis*.py`, `backend/app/assessment_report.py`, `scripts/`, `README.md` |

## Git
- `main` must always run. Pull before you start: `git pull --rebase`.
- Small changes in your own folder: commit and push to `main` directly.
- Changes to API contracts or `rules/`: open a short PR or tell the team in chat first. Current interview contracts are `backend/app/assessment_models.py` <-> `frontend/src/assessmentTypes.ts`, with conversation/speech contracts in `conversation.py` and `synthesis.py`. Legacy card contracts remain `backend/app/schemas.py` <-> `frontend/src/types.ts`.
- Never commit `.env` or API keys. Share keys via a password manager.
- Commit messages: imperative, short ("Add medication card", "Fix level threshold").

## Before you push
- Backend: `.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests` from the repo root (or `cd backend`, then `python -m pytest -q` in the activated environment).
- Frontend: `npm --prefix frontend test` and `npm --prefix frontend run build`.
- For documentation changes, verify relative links and commands against the current scripts/API. Never put a temporary invitation link, session bearer or provider key in committed examples.

## Current architecture and privacy boundary

The default six-activity interview is separate from the retained legacy calculator. Backend session validation controls readiness, progression and explicit section review. The LLM may propose observations; it must not decide hours/entitlement or confirm a section.

Before an external text-processing request, use the local `privacy_guard.sanitize_for_external` boundary (or its guarded payload helper). Deterministic `privacy.redact` alone does not satisfy this requirement. The same boundary covers OpenAI, legacy Anthropic calls and ElevenLabs speech. Recordings are transcribed locally on the trusted server; the current UI never sends audio to a speech-recognition provider. Keep recording, transcript, provider-body and credential logging disabled.

Mocked tests verify control flow and cleanup; live provider credentials, actual model inference quality and physical-device audio need separate checks. Do not describe passing mocks as successful live voice verification. Update [the implementation guide](docs/10-interview-implementation.md) for API/workflow changes, [hosting](docs/11-laptop-hosting.md) for launcher changes, and [voice setup](docs/12-elevenlabs-voice.md) for synthesis changes. Keep early plans/specs explicitly historical.

## Freeze
Last 3 hours before submission: no new features, only fixes. Record the backup demo video before the freeze.
