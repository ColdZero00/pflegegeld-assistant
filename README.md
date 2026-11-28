# Pflegegeld Assistant

AAU AI Hackathon 2026, University Challenge **"The $15-an-Hour Expert"**.

A voice assistant that helps families **prepare for the Pflegegeld assessment visit**, so the assessor hears the complete picture of the care they provide.

> **Principle:** we don't decide anything. The assessor and the PVA decide. This is a preparation aid.

## How it works

1. Tap the single **Start a conversation** button. The assistant greets you and speaks one question at a time, with word-by-word subtitles. The interview covers **two sections with three representative questions each**, in German or English.
2. Tap the microphone to answer; the transcript is sent automatically when recording finishes. Or type an answer and press Send. The assistant clarifies incomplete answers; the backend distinguishes independence, partial assistance, dependence and unknown information.
3. At each section boundary, a compact review lists the questions and recorded observations. Press **Continue** to confirm, or mark incorrect answers and press **Repeat these steps** to re-answer only those questions.
4. After both sections are confirmed, the user can download a factual preparation PDF and delete the temporary session. This subset does not calculate a legal care level.
5. Conversation uses OpenAI only after the **local OpenAI Privacy Filter** has removed identifiers. Speech recognition and playback use on-device services only; unsupported browsers retain the typed path. The detailed offline form remains at `/?demo=forms`. Choose a language with `?lang=en` or `?lang=de`.

Privacy: sessions and filtered conversation replies live temporarily in backend RAM, with inactivity expiry and explicit deletion. No patient files, browser storage or transcript logs are created. External AI is blocked if local filtering is missing, fails, or cannot preserve a useful description. Demo uses fictional adults only. Filtered care descriptions remain sensitive; redaction is not a guarantee of anonymity.

The original ten-question card/calculator demo is preserved at **`/?demo=legacy`**. Its deterministic rule engine and PDF remain available; its rule table is still unverified. Both legacy Anthropic call paths now require local privacy filtering too.

## Quick start (local)

Requirements: Python 3.11+, Node 20+, Chrome or Edge (for browser speech recognition).

```bash
# 1) Backend (terminal 1)
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# 2) Frontend (terminal 2)
cd frontend
npm install
npm run dev                       # http://localhost:5173  (proxies /api to port 8000)
```

**No API key needed** for the structured interview at `/?demo=forms`, section reviews and PDF. The legacy demo also supports mock extraction without a key. The default conversational screen requires configured AI and local privacy filtering.

For optional conversational clarification, copy `.env.example` to `.env`, configure `OPENAI_API_KEY`, install and provision the local Privacy Filter, and restart the backend. See [interview implementation and privacy setup](docs/10-interview-implementation.md). Merely setting an API key does not enable unfiltered external processing. `ANTHROPIC_API_KEY` is used only by the legacy flow.

**One-process mode (what we host):** `cd frontend && npm run build`, then start the backend. It serves the built frontend at http://localhost:8000.

Windows shortcut after dependencies are installed: `.\scripts\run-local.ps1` builds and serves the complete app at `http://127.0.0.1:8000`. It also recognizes a portable Node installation in the ignored `.tools/` folder.

Shortcut: `.\scripts\dev.ps1` (Windows) or `./scripts/dev.sh` starts both.

Tests: `cd backend && pytest -q` and `cd frontend && npm run build`. CI runs both on every push.

## Hosted demo

Link: _TBD (add before submission)_

## Repo layout

```
backend/    FastAPI app: schemas (the card contract), rule engine, LLM wrapper, privacy filter, PDF, tests
rules/      einstv.yaml (activity hours, levels, amounts), questions.yaml, SOURCES.md  <- domain owner edits here
frontend/   React + Vite + TypeScript (skeleton: one screen with the full loop)
demo/       fictional persona + scripted demo answers
docs/       research, plan, MVP spec, review notes, pitch/
scripts/    dev start scripts
.github/    CI workflow, PR template
```

How we work (ownership, git rules): see `CONTRIBUTING.md`.

## API (all under /api)

`GET /health` · `GET /questions` · `POST /extract` · `POST /calculate` · `POST /explain` · `POST /voice-command` · `POST /report` (PDF) · `GET /demo/persona`

The new session API lives under `/api/assessment`: `/config`, `/start`, and bearer-scoped `/{id}`, `/{id}/ready`, `/{id}/answer`, `/{id}/unknown`, `/{id}/turn`, `/{id}/confirm-section`, `/{id}/report`. Delete `/{id}` to finish and clear the session. See the implementation guide for contracts.

## Status

- Rule table is a **draft** from the team MVP doc and is **not yet verified** against the Einstufungsverordnung (see `rules/SOURCES.md` and `docs/08-mvp-review-notes.md`).
- Default frontend: section-based interview, review corrections, unknowns, PDF and deletion are implemented. Natural conversation requires a locally provisioned Privacy Filter and API key; local speech depends on browser/language-pack support.
- Full legal questionnaire coverage and professional validation remain outside this technical slice. Email sending is not implemented.

## Team and ownership

| Area | Folder | Owner |
|---|---|---|
| Rules and domain | `rules/`, `backend/app/engine.py` | TBD |
| Backend and LLM | `backend/app/` | TBD |
| Frontend | `frontend/` | TBD |
| Voice, PDF, deploy, README | `backend/app/report.py`, `frontend/src/useSpeech.ts` | TBD |

Team: Vlad, Sergei, Pavel, Ibrahim.
