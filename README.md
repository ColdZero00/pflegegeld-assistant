# Pflegegeld Assistant

AAU AI Hackathon 2026, University Challenge **"The $15-an-Hour Expert"**.

A voice assistant that helps families **prepare for the Pflegegeld assessment visit**, so the assessor hears the complete picture of the care they provide.

> **Principle:** we don't decide anything. The assessor and the PVA decide. This is a preparation aid.

## How it works

1. The assistant asks 10 simple questions (German or English). The user answers by voice or by typing.
2. Each answer becomes a **card**: activity + the user's own sentence as source. Nothing counts until the user confirms it (voice: "Ja, stimmt" / correction / "streichen"; buttons as fallback).
3. A **rule engine** (plain code, official reference values, **no AI math**) adds up the hours of confirmed cards and shows the estimate live.
4. The LLM only phrases questions, extracts cards from speech and explains the numbers in plain language.
5. The user downloads a preparation summary (PDF): checklist for the visit + care diary.

Privacy: a filter removes phone numbers, insurance numbers and e-mails before text reaches the LLM. No data is stored. Demo uses fictional personas only.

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

**No API key needed:** without `ANTHROPIC_API_KEY` the backend runs in **mock mode** (keyword extraction, template explanation). That is enough to try the full flow. Click **Demo** to load the fictional case.

With a key: copy `.env.example` to `.env`, fill in `ANTHROPIC_API_KEY`, restart the backend.

**One-process mode (what we host):** `cd frontend && npm run build`, then start the backend. It serves the built frontend at http://localhost:8000.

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

## Status

- Rule table is a **draft** from the team MVP doc and is **not yet verified** against the Einstufungsverordnung (see `rules/SOURCES.md` and `docs/08-mvp-review-notes.md`).
- Skeleton frontend: voice read-back, correction flow, polish and e-mail sending are still TODO.

## Team and ownership

| Area | Folder | Owner |
|---|---|---|
| Rules and domain | `rules/`, `backend/app/engine.py` | TBD |
| Backend and LLM | `backend/app/` | TBD |
| Frontend | `frontend/` | TBD |
| Voice, PDF, deploy, README | `backend/app/report.py`, `frontend/src/useSpeech.ts` | TBD |

Team: Vlad, Sergei, Pavel, Ibrahim.
