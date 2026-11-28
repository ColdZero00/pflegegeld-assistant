# Build plan: Pflegegeld assistant (Challenge 02)

> Historical plan from 27 November 2026. The current default uses a six-activity, section-reviewed interview with local server transcription, OpenAI after local filtering, and ElevenLabs v4 Turbo letter-aligned playback. See [current implementation](10-interview-implementation.md), [hosting/restart](11-laptop-hosting.md) and [voice setup](12-elevenlabs-voice.md). The card/calculator plan below remains relevant to `?demo=legacy`; it is not the current setup guide.

Decision: we build the voice-based Pflegegeld assessment-prep assistant. Status of this doc: draft v1, 27.11.2026. Items marked **verify** need a quick check before we rely on them.

## 1. Jury criteria (30 points) and what they mean for us

| Criterion | Points | How we score it |
|---|---|---|
| Creativity of solution | 10 | Voice interview instead of forms; every answer becomes a "card" with the spoken sentence as proof; live level change on screen |
| Quality of user interaction | 10 | Calm, phone-first UI; one question at a time; confirm/correct a card in one tap; typed fallback; big text; German + English |
| Problem fit & practical impact | 10 | Real rules (official hours table), a family can use the PDF at the assessment visit; clear € impact |
| **Project access (gate)** | – | Jury must be able to run it: README with setup + run steps, or a hosted link. A broken demo costs more than any missing feature |

The old "reliability / human in the loop" criteria are gone from the list, but they still make the product trustworthy and the pitch safer. Keep them, but spend the polish time on **interaction** and **impact**.

## 2. Product scope (MVP, must work live)

1. **Start screen**: pick persona (fictional "Frau Huber, 82") or start fresh. Language toggle DE/EN.
2. **Voice interview**: tap to talk, assistant asks one question at a time (body care, meals, toilet, medication, mobility, night, supervision, dementia).
3. **Cards**: each answer becomes a card: activity, frequency, minutes, quote of what was said. Buttons: confirm / edit / delete.
4. **Live total**: rule engine recalculates hours after every confirmed card; shows level, distance to next level, and what it would unlock (24h care subsidy conditions).
5. **Explanation**: plain-language summary of why the total is what it is, with the rule used for each line.
6. **Output PDF**: assessment-visit checklist + care diary template + summary of confirmed cards.
7. **Bonus (only if time)**: appeal letter draft when a decision is lower than the estimate.

Out of scope: real user accounts, storing health data, submitting anything to authorities, predicting the official result.

## 3. Architecture

```
Browser (React + Vite + TS, mobile-first)
  ├─ mic -> speech-to-text (browser API now, upgradeable)
  ├─ cards UI, live total, PDF download
  └─ text-to-speech for the assistant's questions
        │ HTTPS/JSON
FastAPI backend (Python)
  ├─ /interview/next   -> picks next missing topic from the rule engine; LLM phrases the question
  ├─ /interview/extract-> LLM turns the answer into typed cards (JSON schema), with the quote
  ├─ /calculate        -> rule engine (pure code, no LLM), returns hours, level, breakdown
  ├─ /explain          -> LLM explains the breakdown in plain language
  └─ /pdf              -> builds checklist + diary
Rules data: rules/einstv.yaml (activities, minimum values, supplements) + pytest tests
```

**Hard design rules**
- The LLM never calculates hours or decides a level. It only (a) phrases questions, (b) extracts structured cards from speech, (c) explains results.
- The next question comes from the rule engine ("which topic is still missing?"), not from LLM improvisation. This keeps the interview short and predictable.
- Every card stores `source_quote`; every hour value stores `rule_id` + source paragraph.
- Output is an **indicative range**, never "you will get level X".

## 4. Tech choices

| Part | Choice | Why / alternative |
|---|---|---|
| Frontend | React + Vite + TypeScript + Tailwind | Fast to build a polished mobile UI. Fallback: plain HTML + HTMX if nobody knows React |
| Backend | Python 3.11+, FastAPI, Pydantic, `uv` or `venv` | Matches the team's Python tooling; Pydantic gives typed card schemas |
| LLM | Claude via the Anthropic API (tool use / JSON schema for extraction) | **verify** we have an API key and credits for 48 h; if the organisers provide another provider, swap behind one `llm.py` wrapper |
| Rule engine | Plain Python + YAML data + pytest | Deterministic and testable; this is the part we can prove correct |
| Speech-to-text | MVP: browser `SpeechRecognition` (de-AT / en). Upgrade: hosted STT or local `faster-whisper` | Browser API is free and zero setup but Chrome/Edge only and audio goes to the browser vendor. Local Whisper keeps audio on the machine (nice privacy story) but needs CPU/GPU time. **Test German + Carinthian-accent speech early** |
| Text-to-speech | MVP: browser `speechSynthesis` (German voice). Upgrade: a hosted TTS voice | Browser voices vary by device; test on the demo laptop |
| Voice interaction style | **Push-to-talk, turn-based** | Much more robust than full-duplex streaming agents (LiveKit, Pipecat, realtime APIs). Revisit only if everything else is done |
| PDF | reportlab (pure Python) | WeasyPrint needs system libraries that are painful on Windows |
| Hosting | Frontend on Vercel/Netlify, backend on Render/Fly/Railway (**verify** free tiers) | The jury can try it without installing. Mic needs HTTPS (localhost is fine for local runs) |
| Safety net | `MOCK_LLM=1` mode with canned responses; recorded demo video | Works without API keys, offline, and if the venue Wi-Fi dies |

**What we need to start (checklist)**
- [ ] One API key for the LLM (+ optional STT/TTS) in a shared password manager, never in git
- [ ] A laptop with a good microphone for the demo; test the venue noise level
- [ ] Node 20+, Python 3.11+, Git on every machine
- [ ] Chrome or Edge on the demo machine (browser speech API)

## 5. GitHub repo: yes

One shared repo (monorepo), so everyone sees the same code and the jury gets one link. **verify** whether the organisers want a specific submission method (repo link, zip, etc.).

- Create `pflegegeld-assistant` (or similar) on GitHub; add the other three as collaborators; make it **public at submission** (or add the jury if private).
- Structure:
```
/backend        FastAPI app, llm.py, rules engine, tests
/rules          einstv.yaml + sources.md (paragraph references)
/frontend       React app
/docs           research, plan, pitch notes (our existing docs/)
/demo           persona data, demo script, backup video
README.md       what it is, setup, run, env vars, MOCK mode, hosted link
.env.example    variable names only, no secrets
```
- Workflow: short-lived branches, small PRs or direct pushes to `main` for docs; **folder ownership** avoids conflicts (see split). Commit often; the last 3 hours are "no new features, only fixes".
- `.gitignore` for `.env`, `node_modules`, `__pycache__`, generated PDFs. Add a LICENSE (MIT).
- README is part of the score (project access): include a 3-command quick start, a "no API key" mock mode, and a link to the hosted demo.

## 6. Work split (adjust to real strengths)

| Person | Owns | First deliverable |
|---|---|---|
| A: Domain/rules | `/rules`, rule engine, tests, demo personas, pitch facts | Verified activity table + 2-3 test cases that reproduce a level change (e.g. 112h -> 128h) |
| B: Backend/LLM | FastAPI, extraction schema, question phrasing, explanation, mock mode | `/extract` returns valid cards from 5 sample sentences |
| C: Frontend | Cards UI, live total, flow, mobile layout, PDF button | Clickable prototype with fake data |
| D: Voice + glue | STT/TTS, deploy, PDF, README, demo video | Speak a sentence -> text on screen, on the demo laptop |

Vlad, you may want to take the integration/lead role (keeps the contract between frontend and backend stable). Agree on the JSON card schema in hour 1; it is the contract everyone codes against.

## 7. Timeline (relative hours; adapt to the real start/end)

| Phase | Hours | Goal |
|---|---|---|
| Gate: validate rules | H0-3 | Read the regulation (Einstufungsverordnung), list the activities and minimum values, build 2-3 hand-calculated cases. If the mapping cannot be made defensible, we switch to the fallback idea (Kleinunternehmer-Wächter) |
| Contract + skeleton | H1-4 | Repo, card schema, empty FastAPI + React app talking to each other, mock mode |
| Core loop | H4-16 | Voice -> extraction -> cards -> engine -> live total, end to end for ONE persona |
| Interaction polish | H16-28 | Confirm/correct flow, explanation text, DE/EN, errors, mobile look |
| Output + deploy | H24-34 | PDF, hosted demo, README with run steps |
| Freeze + rehearse | H34+ | Feature freeze, record backup video, rehearse the 60-90 s demo 5 times, fix only bugs |

## 8. Demo script (60-90 s)

1. Mid-interview start, most cards already filled (persona loaded).
2. Assistant asks about night help -> answer by voice -> new card with quote appears.
3. User confirms one card, corrects one (human in the loop).
4. Live total moves from level 2 to level 3; screen shows what it unlocks and what is still required (income limit, medical confirmation).
5. Plain-language explanation, then PDF checklist + diary. Bonus: appeal draft.
6. Backup: same flow as a screen recording.

## 9. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Hour mapping from the regulation is wrong or too vague | Gate at H0-3; sanity check with a care professional (Hilfswerk, Caritas, AK) by phone; show ranges, not promises |
| Speech recognition fails in a noisy hall or with dialect | Typed fallback always visible; demo uses a headset mic; recorded backup |
| API key missing / rate limit / Wi-Fi down | Mock mode; local fallbacks; key stored once and shared safely |
| Jury cannot run it | Hosted link + README quick start + mock mode; test on a clean machine in the last 4 hours |
| Seen as coaching families to inflate their level | Wording everywhere: "document what really happens"; no suggestions of answers; engine shows only what the person confirmed |
| Health data and GDPR | Fictional personas only in the demo; nothing stored server-side; say so on a slide |
| Unverified pitch numbers (recipients, total spend, court win rate, competitors) | Get a second source for each or drop them from the slides |
