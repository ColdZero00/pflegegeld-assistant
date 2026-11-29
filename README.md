<p align="center"><img src="assets/brand/gehoert-icon.svg" alt="gehört logo" width="128" height="128" /></p>

# Pflegegeld Assistant

AAU AI Hackathon 2026, University Challenge **"The $15-an-Hour Expert"**.

A voice assistant that helps families **prepare for the Pflegegeld assessment visit**, so the assessor hears the complete picture of the care they provide.

> **Principle:** we don't decide anything. The assessor and the PVA decide. This is a preparation aid.

## Start here

**Live demo:** https://gehoert.fly.dev (open to everyone). How it is hosted and deployed: [docs/21-hosting.md](docs/21-hosting.md).

| I want to | Read |
|---|---|
| Deploy or debug the live site (Fly.io) | [docs/21-hosting.md](docs/21-hosting.md) |
| Run it (laptop, phone, profiles, tests) | [docs/16-commands.md](docs/16-commands.md) |
| Understand how it works | [docs/15-how-it-works.md](docs/15-how-it-works.md) |
| Change code with an AI coding agent | [AGENTS.md](AGENTS.md) |
| Rules, questions and levels | [docs/14-rules-and-levels.md](docs/14-rules-and-levels.md) |
| AI profiles (api / hybrid / local) | [docs/13-ai-profiles.md](docs/13-ai-profiles.md) |

Fastest path on Windows: `.\scripts\setup-local.ps1` once, then `.\scripts\run-local.ps1 -AiProfile local` and open http://127.0.0.1:8000. For a phone: `.\scripts\start-laptop.ps1 -Port 8010 -AiProfile local` and open the printed `https://...trycloudflare.com#invite=...` link.

## How it works

1. Tap the single **Start a conversation** button. The assistant asks whether you are ready, waits for your reply, then speaks one question at a time. Letters fade in with the spoken audio. The interview covers **8 questions in two sections** (personal care, everyday support), in German or English.
2. Tap the microphone to answer; the recording is sent to your server when it finishes and transcribed there locally. Or type an answer and press Send. The assistant clarifies incomplete answers; the backend distinguishes independence, partial assistance, dependence and unknown information.
3. At each section boundary, a compact review lists the questions and recorded observations. Press **Continue** to confirm, or mark incorrect answers and press **Repeat these steps** to re-answer only those questions.
4. After both sections are confirmed, the app shows the **estimated care need**: hours per month, a simplified band (no Pflegegeld / levels 1-2 / levels 3-4 / level 4+) and the exact official level in small print. The estimate uses the official reference values of the Einstufungsverordnung, computed by plain code, never by AI ([rules and levels](docs/14-rules-and-levels.md)). The user downloads the preparation PDF and deletes the temporary session.
5. **AI profiles:** `api`, `hybrid` (default) or fully `local` (Ollama + Qwen, Whisper, Piper; no keys, works offline), see [AI profiles](docs/13-ai-profiles.md). In API profiles, conversation uses OpenAI or Claude after the **local OpenAI Privacy Filter**. Speech recognition runs locally on your server; ElevenLabs v4 Turbo speaks locally filtered assistant text with character timestamps. A local voice/text fallback remains available. Recordings are processed in RAM without audio files or transcript logs. The detailed offline form remains at `/?demo=forms`. Switch DE/EN on screen, including during an interview, without losing recorded facts.

Privacy: sessions and filtered conversation replies live temporarily in backend RAM, with inactivity expiry and explicit deletion. No patient files, browser storage or transcript logs are created. External AI is blocked if local filtering is missing, fails, or cannot preserve a useful description. Filtered care descriptions remain sensitive; redaction is not a guarantee of anonymity.

There are two pages: **`/`** is the minimal, friendly interview for users, and **`/dev`** is the same interview with developer panels (model and voice switch, progress per question, timings). The earlier typed form and card prototype were removed from the website.

## Setup once

**Everything at once (Windows, all profiles incl. local models, ~9 GB):** `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1`, then start with `.\scripts\run-local.ps1 -AiProfile local` (or `hybrid` / `api`). Details and team testing rules: [docs/13-ai-profiles.md](docs/13-ai-profiles.md).

Manual setup:

Requirements: Python 3.11+, Node 20+, a modern browser with microphone recording support. Phone microphone access requires HTTPS; see laptop sharing below.

From the repository root in PowerShell:

```powershell
python -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
npm --prefix frontend ci
```

**No API key needed** with the `local` profile (Ollama + Qwen, Whisper, Piper). With OpenAI or Claude, the local privacy filter must be set up as well.

If `.env` does not exist yet, copy `.env.example` to `.env`. If it already exists, keep it and fill in missing settings; do not overwrite your keys or model paths. The backend reads `.env` itself, regardless of VS Code's terminal environment-injection setting. `.env` is ignored by Git; `.env.example` is the shared template. Configuration changes require a server restart.

| Feature | Setup | Configuration in `.env` |
| --- | --- | --- |
| Conversational interview | OpenAI API account and locally installed Privacy Filter package/checkpoint | `OPENAI_API_KEY`, `INTERVIEW_MODEL`, `PRIVACY_FILTER_CHECKPOINT`, `PRIVACY_FILTER_DEVICE`, `MOCK_LLM=false` |
| Microphone answers | `backend/requirements-speech.txt` and locally provisioned faster-whisper model | `SPEECH_MODEL_PATH`, `SPEECH_DEVICE` |
| Aligned assistant voice | ElevenLabs API key with Text to Speech permission and an API-eligible voice for the account's plan; Voice Library API use requires a paid plan | `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL=eleven_v4_turbo` |
| Structured form, review and PDF | Ordinary backend/frontend dependencies | No API key or downloaded model required |

Follow [Privacy Filter and local transcription setup](docs/10-interview-implementation.md), then [ElevenLabs key/voice setup](docs/12-elevenlabs-voice.md). Setting a key alone does not bypass filtering or prove provider account access. `MOCK_LLM=true` provides canned extraction in the legacy demo and disables the current conversational assistant; it does not create a mock conversation on `/`. `ANTHROPIC_API_KEY` is used only by the legacy flow.

## Start, stop and restart on Windows

For phone access and a shareable HTTPS link, install `cloudflared` as described in [laptop hosting](docs/11-laptop-hosting.md), then run from the project folder:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-laptop.ps1 -Port 8010
```

This builds the frontend, starts FastAPI on loopback and starts an invitation-protected Cloudflare tunnel. Open/share the complete printed `https://...trycloudflare.com#invite=...` link. Cloudflare proxies traffic, including recordings before local transcription. Keep this terminal open and the laptop awake. The script's default port is 8000; the explicit 8010 above keeps the shared demo separate from ordinary development.

To restart after editing `.env`, press **Ctrl+C in that same terminal**, then run the command again. A laptop reboot stops the app and tunnel; they do not start automatically. After reboot, open a terminal in the project folder and run the same command. Each run creates a new invitation and hostname: use/share the new link. In-progress sessions are lost when the server stops; setup files and model assets remain installed.

If port 8010 is already in use and no server terminal is visible, see [port-conflict recovery](docs/11-laptop-hosting.md#port-already-in-use-or-no-visible-terminal). The backend launched by the sharing script is hidden, so there is no separate Python window to close.

For laptop-only use, without a tunnel:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-local.ps1
```

Open <http://127.0.0.1:8000>, or <http://127.0.0.1:8000/dev> for the developer page. Ctrl+C stops this local server. Both scripts use `backend/.venv` directly and recognize a portable Node installation under ignored `.tools/`; activating the virtual environment is optional.

## Development and validation

For separate FastAPI/Vite development servers with reload, follow the [backend](backend/README.md) and [frontend](frontend/README.md) READMEs. Vite runs on port 5173 and proxies `/api` to backend port 8000. `scripts/dev.ps1` / `scripts/dev.sh` are shortcuts for that two-server workflow; they do not create a phone HTTPS invitation.

From the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests
npm --prefix frontend test
npm --prefix frontend run build
```

Slow answers or connection errors: see [timing and failure logs](docs/17-timing-logs.md) (`logs/timing.jsonl`, `?debug=1`, `scripts/timing_report.py`). CI runs these checks. Provider/audio lifecycle tests use mocks; successful tests do not certify live account access, local filtering accuracy or every phone/browser. See [validation and limits](docs/10-interview-implementation.md#validation-and-remaining-scope). Temporary demo links and invitation tokens are not recorded in source control.

## Repo layout

```
backend/    FastAPI: RAM interview, OpenAI adapter, local filtering/ASR, ElevenLabs TTS, PDF, tests; legacy calculator
rules/      einstv.yaml (activity hours, levels, amounts), questions.yaml, SOURCES.md  <- domain owner edits here
frontend/   React + Vite + TypeScript: the voice interview (/ for users, /dev for developers)
demo/       fictional persona + scripted demo answers
docs/       current setup/implementation guides; historical research, plans, MVP spec and pitch/
scripts/    local/dev/sharing launchers, model-asset setup, eval and log analysis
Dockerfile, fly.toml   the live site on Fly.io (docs/21-hosting.md)
.github/    CI workflow, PR template
```

How we work (ownership, git rules): see `CONTRIBUTING.md`.

## API (all under /api)

`GET /health` · `GET /questions` · `POST /extract` · `POST /calculate` · `POST /explain` · `POST /voice-command` · `POST /report` (PDF) · `GET /demo/persona`

The current session API lives under `/api/assessment`: `/config`, `/start`, and bearer-scoped `/{id}`, `/{id}/ready`, `/{id}/answer`, `/{id}/unknown`, `/{id}/turn`, `/{id}/audio-turn`, `/{id}/speech`, `/{id}/language`, `/{id}/confirm-section`, `/{id}/repeat-section`, `/{id}/report`. Delete `/{id}` to finish and clear the session. Sharing additionally requires the invitation header. See [API contracts](docs/10-interview-implementation.md#sessionapi-contracts).

## Status

- Rule values are taken from the Einstufungsverordnung (version 05.11.2025) with a paragraph per value, but are **not yet confirmed by a domain expert** (see `rules/SOURCES.md`, `docs/14-rules-and-levels.md`).
- Voice interview with cards, review, skip / "I don't know", estimate, PDF and deletion. Answers are read by fixed rules and an answer bank first; only unclear answers go to the AI model (OpenAI `gpt-4.1-mini` online).
- Privacy filter before any external AI: local OpenAI Privacy Filter on the laptop, the same model at NEAR AI Cloud (enclave) on the live site. Speech to text: OpenAI online, local Whisper on the laptop. Voice: ElevenLabs.
- 15 fictional test cases (`demo/eval_cases.yaml`, `scripts/eval_cases.py`): 14/15 levels right with the real model on the last run.
- Full legal questionnaire coverage and professional validation remain outside this technical slice. Email sending is not implemented.

## Team and ownership

| Area | Folder | Owner |
|---|---|---|
| Rules, levels and report | `rules/`, `backend/app/assessment_rules.py`, `backend/app/assessment_report.py` | Vlad |
| Conversation engine, fast path, eval, hosting | `backend/app/conversation.py`, `fast_path.py`, `implications.py`, `privacy_near.py`, `scripts/eval_cases.py`, `Dockerfile`, `fly.toml` | Vlad |
| Interview flow, frontend, timing | `backend/app/assessment.py`, `frontend/`, `debug_log.py` | Sergei |
| Business, branding, pitch | `docs/pitch/`, `assets/brand/` | Ibrahim |

Team: Vlad, Sergei, Pavel, Ibrahim.
