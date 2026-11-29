# Guide for AI coding agents (and new teammates)

Read this before changing code. Architecture: [docs/15-how-it-works.md](docs/15-how-it-works.md). Commands: [docs/16-commands.md](docs/16-commands.md).

## What this is

A voice/text assistant that helps Austrian families prepare for the Pflegegeld (care allowance) assessment visit. FastAPI backend (`backend/app`), React + Vite frontend (`frontend/src`), rule data (`rules/`).

## Invariants: do not break these

1. **No AI arithmetic.** Hours, bands and levels come only from `backend/app/assessment_rules.py` and `rules/einstv.yaml`. Never let a model compute or decide them.
2. **The backend owns the interview.** Models only propose facts and phrase one question. Phase changes, section approval and report generation are validated in `assessment.py`. The user authorized automatic section continuation after the visible countdown; marking a card for editing pauses it, and Continue can also be clicked.
3. **Privacy gate.** Any text sent to an external provider goes through `sanitize_for_external`: the OpenAI Privacy Filter, locally (`PRIVACY_FILTER=opf`) or at NEAR AI in an enclave (`nearai`, used on the live site), or fixed patterns (`patterns`, fallback). It fails closed. Local providers use `mask_local`. Never log user text, transcripts or audio, except the opt-in `SESSION_LOG=true` answer log for test sessions with invented answers (off by default, never on the live site). Never store sessions outside RAM.
4. **Only confirmed answers count** in the estimate and the report.
5. **Wording:** "estimate", "in the range of level X", "preparation aid". Never "you qualify" or "you will get".
6. **Fictional data only.** Tests and demos use invented cases (`demo/case_maria.json`).

## Where to change what

| Change | Files | Also update |
|---|---|---|
| A question, its wording or sub-steps | `backend/app/assessment.py` (`SECTIONS`) | `conversation.py` `_FOLLOW_UPS`, `rules/einstv.yaml` `questions`, frontend labels in `voiceCopy.ts`, `assessment_report.py` `TASK_LABELS` |
| Hours, bands, levels | `rules/einstv.yaml` | `rules/SOURCES.md`, `demo/case_maria.json` + `backend/tests/test_assessment_rules.py` if demo numbers change |
| A fact field | `assessment_models.py` `Facts` | `frontend/src/assessmentTypes.ts`, `missing_fields()` in `assessment.py` |
| A chat/voice/speech provider | `chat_providers.py`, `voice_providers.py`, `transcription.py`, `config.py` | `.env.example`, `docs/13-ai-profiles.md`, `tests/test_providers.py` |
| Prompt behaviour | `conversation.py` `INSTRUCTIONS` | Run a real turn with `scripts/diagnose_local_llm.py` when using a local model |
| Report layout | `assessment_report.py` | Check visually with `scripts/render_sample_report.py` |
| Reply latency, prepared speech | `speech_cache.py`, `synthesis_api.py` (`prefetch_reply`, `prewarm`), `conversation.py` (`prompts_for`, `_BROWSER_PHRASES`) | `docs/18-faster-replies.md`; keep `_BROWSER_PHRASES` in step with `voiceCopy.ts` |
| Tone, explanations, model failures | `conversation.py` (`INSTRUCTIONS`, `_PLAIN`, `_FOLLOW_UPS`, `_spoken_reply`, `propose`); `assessment.py` (`interview_turn`, one clarification per activity) | `docs/19-conversation-style.md`; user-facing errors never mention servers, APIs or providers |
| Switch chat model / voice at runtime (debug) | `model_switch.py`, `frontend/src/ModelSwitch.tsx` (inside `DebugPanel`, `?debug=1`) | `docs/13-ai-profiles.md`; never writes `.env`; `MODEL_SWITCH=false` turns it off |
| Developer page vs user page | `frontend/src/main.tsx` (`/dev`), `AssessmentApp.tsx` (`developer` prop), `Progress.tsx`, `DebugPanel.tsx` | User page stays minimal: no technical notes, providers or debug panels |
| Skip question / "I don't know" | `conversation.py` (`skip`, `_SKIP_REASONS`), `conversation_api.py` (`/skip`), `AssessmentApp.tsx` (`.voice-skip`) | Recorded as unknown with a reason for the assessor |
| Timing telemetry | `debug_log.py`, `debug_api.py`, `frontend/src/debugLog.ts`, `shared/timing-vocabulary.json` | `docs/17-timing-logs.md`, `scripts/timing_report.py`, `scripts/analyse_sessions.py`; `DEBUG_TIMING=false` disables server and browser. Answer content only in the opt-in `SESSION_LOG` (test data), analysed with `scripts/analyse_answers.py` |
| Privacy filter backend | `privacy_guard.py` (`sanitize_for_external`, `filter_configured`), `privacy_near.py` (NEAR AI), `privacy.py` (patterns) | `docs/21-hosting.md`, `.env.example`; every new backend must fail closed and check spans against the text |
| Live site (Fly.io) | `Dockerfile`, `fly.toml`, `.dockerignore` | `docs/21-hosting.md`; keep exactly one machine (sessions are in RAM) |
| Conversation quality on test cases | `demo/eval_cases.yaml`, `scripts/eval_cases.py`, `implications.py` | Run `python scripts/eval_cases.py` (real model) after prompt or rule changes; `--oracle` checks the cases themselves |
| Answer analysis speed (tiers) | `fast_path.py` (rules, small model), `answer_bank.py`, `rules/answer_bank.yaml`, `conversation.py` (`_turn`, `_engine`, `FILLERS`), `scripts/analyse_sessions.py` | `docs/20-fast-engine.md`; keep `FILLERS` identical to `voiceCopy.ts` `fillers`; engine statistics contain timings only |

## Working rules

- **Run before every push:** `pytest -q` in `backend/`, plus `npm test` and `npm run build` in `frontend/`. CI runs the same, plus a PowerShell syntax check.
- **Tool schema for models:** `conversation.tool_schema()` (flat, no `$ref`). Small local models fail on nested schemas.
- **Model output is untrusted.** `_parse_proposal` keeps valid facts and drops invalid ones. The backend still validates everything.
- **PowerShell scripts must work in Windows PowerShell 5.1.** Run native programs through `Run` in `setup-local.ps1`, or set `$ErrorActionPreference = 'Continue'` around them, because stderr output is otherwise fatal.
- **Secrets:** never commit `.env`, keys or model files (`.models/` is ignored).
- **Ownership:** see `CONTRIBUTING.md`. Discuss contract changes (`assessment_models.py` and `assessmentTypes.ts`) with the team.
