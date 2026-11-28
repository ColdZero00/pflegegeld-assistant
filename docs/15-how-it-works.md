# How the Pflegegeld Assistant works

A one-page technical overview for teammates, reviewers and AI coding agents. Commands are in [16-commands.md](16-commands.md).

## Purpose

Families in Austria apply for Pflegegeld (care allowance). An assessor visits for 30-60 minutes and sets the level from the monthly care hours. Families often forget things during that visit (night help, medication, bad days), so the level comes out too low.

The assistant interviews the family beforehand, by voice or text. It records only what they confirm, estimates the care hours with the official reference values, and produces a PDF to take to the visit.

**It prepares, it does not decide.** Every screen and the report say this.

## The flow

```text
Start (consent) -> choose who the interview is about (locally, no AI)
  -> 8 questions in 2 sections, one short question per turn
       answer by voice (recorded in the browser) or by typing
       -> speech-to-text -> privacy filter -> chat model proposes facts
       -> backend validates and stores them in RAM
       -> clear: next activity; unclear: ONE clarification for the whole activity
       -> after that reply: next activity, recording unknown if still unclear
  -> section review after each section: countdown continues automatically; Edit pauses it for repetition
  -> estimate (hours, band, official level) + PDF report + delete session
```

The **backend owns the interview**. The AI extracts proposed facts and may supply a short warm statement before the question. The server supplies all questions and enforces the finite state machine in `AssessmentStore.interview_turn`: a complete answer advances even if the model requests more clarification. Missing or contradictory facts get at most one follow-up per activity, then become unknown if unresolved. Confusion gets a plain-language explanation within that same follow-up. Explicit "I don't know" answers can advance immediately. Supported partial observations remain attached to unknown entries; missing facts are never guessed.

Helper and person checks share that same single follow-up budget. Confirming a different person explicitly restarts a new interview and clears earlier facts. As authorized by the user, section review continues after a visible countdown, or Continue can be clicked immediately. Marking a card for editing pauses the countdown. Repeating selected activities starts a fresh attempt.

`SessionSnapshot.interview_state` exposes `subject`, `question`, `clarification`, `section_review` or `completed`. `clarification_used` and the bilingual `active_prompt` come from the RAM session, so retries, cache cleanup, polling and language changes cannot reset the limit or repeat the main question during clarification. Transport, privacy-filter and recognition failures leave this state unchanged. A received but malformed extraction is treated as unclear, within the same limit.

## Components

| Part | Code | Notes |
|---|---|---|
| Frontend | `frontend/src/AssessmentApp.tsx` (voice conversation), `Progress.tsx`, `ModelSwitch.tsx` (developer page `/dev`), `EstimateCard.tsx` | React + Vite + TypeScript. Served by FastAPI after `npm run build` |
| Interview state | `backend/app/assessment.py` | 8 questions (`SECTIONS`), required fields, phases, revisions, review/repeat, RAM sessions with expiry |
| Data contract | `backend/app/assessment_models.py` | `Facts`, `Answer`, `SessionSnapshot`. Mirrored in `frontend/src/assessmentTypes.ts` |
| Conversation | `backend/app/conversation.py` | Facts-only prompt, one tool call per turn, tolerant parsing, fixed localized questions, subject detection |
| Chat providers | `backend/app/chat_providers.py` | OpenAI, Claude, or a local OpenAI-compatible server (Ollama + Qwen) |
| Speech-to-text | `backend/app/transcription.py` | Local faster-whisper or OpenAI |
| Voice | `backend/app/synthesis.py`, `voice_providers.py` | ElevenLabs (exact letter timing), OpenAI TTS or Piper (approximate timing), or the browser's voice |
| Privacy | `backend/app/privacy_guard.py`, `privacy.py` | Local OpenAI Privacy Filter before every external call; pattern masking for local calls |
| Rules | `rules/einstv.yaml`, `backend/app/assessment_rules.py` | Official hours per activity, question mapping, bands. **Plain code, no AI** |
| Report | `backend/app/assessment_report.py` | PDF in RAM: estimate, overview, notes for the assessor, details, checklist, care diary |
| Sharing | `scripts/start-laptop.ps1`, `share-local.ps1`, `backend/app/sharing.py` | Cloudflare HTTPS tunnel plus an invitation token, for phones and teammates |
| Legacy backend | `backend/app/engine.py`, `api.py`, `report.py` | API of the first card prototype; its web page was removed |

## AI profiles

Set in `.env` as `AI_PROFILE`, or per run with `-AiProfile`. Details are in [13-ai-profiles.md](13-ai-profiles.md).

| Profile | Chat | Speech-to-text | Voice |
|---|---|---|---|
| `api` | OpenAI | OpenAI | ElevenLabs |
| `hybrid` (default) | OpenAI | local Whisper | ElevenLabs |
| `local` | Ollama + Qwen (`qwen3:8b`) | local Whisper | Piper |

Each part can be overridden: `CHAT_PROVIDER=anthropic|openai|local`, `STT_PROVIDER`, `TTS_PROVIDER=elevenlabs|openai|piper|browser`. `/api/health` shows what is active.

## Questions, rules and the estimate

There are 8 questions: dressing, washing, medication, toilet and incontinence, meals (cooking and eating), moving in the home, household (5 tasks), and supervision with a yes/no **medical** dementia finding.

- **Only confirmed answers count.** A daily help need gets the fixed official value (Einstufungsverordnung). Help only on some days, or unknown answers, become notes for the assessor.
- **The total maps to 4 bands:** no Pflegegeld, levels 1-2, levels 3-4, level 4+. The exact level and amount are shown in small print.

Full table and demo case: [14-rules-and-levels.md](14-rules-and-levels.md). The rule values are not yet confirmed by a domain expert (`meta.verified: false`).

## Privacy model

- **Storage:** sessions live only in RAM and expire (30 minutes). There is no database, and no audio files, transcripts or logs of user text.
- **Diagnostics:** content-free timings cover browser, requests, model tiers, filtering, preparation and playback. `DEBUG_TIMING=false` disables collection on both sides. See [timing logs](17-timing-logs.md). The former disk-based session Q&A logger has been removed.
- **External services** (OpenAI, Claude, ElevenLabs): text first passes the **local** OpenAI Privacy Filter. The request is blocked if the filter is missing or unsure.
- **Local services:** text never leaves the laptop. Only pattern masking runs (phone and insurance numbers, e-mails).
- **Known gap:** in the `api` profile, voice recordings go to OpenAI as audio, which cannot be text-filtered. Use fictional cases only.
- **Sharing:** the Cloudflare tunnel relays all traffic, including audio, and is protected by a per-run invitation token.

## API (under `/api/assessment`)

| Route | What it does |
|---|---|
| `GET /config` | Questions plus the availability flags `assistant_available`, `speech_available`, `tts_available`, and the active providers |
| `POST /start` | Creates a session (`consent: true` required). Returns a bearer token |
| `POST /{id}/ready`, `POST /{id}/turn`, `POST /{id}/audio-turn` | Conversation turns |
| `POST /{id}/answer`, `POST /{id}/unknown` | Typed form |
| `POST /{id}/confirm-section`, `POST /{id}/repeat-section` | Section review |
| `POST /{id}/speech` | Assistant voice |
| `POST /{id}/language` | Switch DE/EN |
| `GET /{id}/estimate` | Hours, band and level from confirmed answers |
| `GET /{id}/report` | The PDF |
| `DELETE /{id}` | Ends and deletes the session |

Every command carries a `revision` and a `command_id`, so retries and stale requests are rejected safely.

## Tests

- **Backend:** `pytest` in `backend/tests`. Covers the bounded interview FSM (including all eight unclear activities, repeats, retries and language changes), review gates, privacy routing, provider protocols (mocked), rules and bands, the PDF and the demo case.
- **Frontend:** checks for the speech, recorder and playback logic.
- **CI:** runs both, plus a Windows syntax check of all PowerShell scripts.
