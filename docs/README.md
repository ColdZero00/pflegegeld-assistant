# Docs

Start with the [project README](../README.md) for installation and daily startup. These are the current implementation guides:

| Guide | Use it for |
| --- | --- |
| [10 — Interview implementation](10-interview-implementation.md) | Current workflow, environment settings, local Privacy Filter/Whisper setup, availability flags, API contracts and validation limits. |
| [11 — Laptop hosting](11-laptop-hosting.md) | Phone HTTPS access, start/stop/restart, reboot behavior, new invitations and hidden-process/port-conflict recovery. |
| [12 — ElevenLabs voice](12-elevenlabs-voice.md) | Website key/voice selection, `.env` settings, v4 Turbo playback, aligned letter captions and fallback troubleshooting. |
| [13 — AI profiles](13-ai-profiles.md) | Choose api / hybrid / local (OpenAI, Claude, Ollama + Qwen, Whisper, Piper) in `.env`; Windows setup script. |
| [14 — Rules and levels](14-rules-and-levels.md) | The 8 questions, EinstV hours, the 4 bands and the demo case. |
| [15 — How it works](15-how-it-works.md) | Architecture: flow, components, privacy, API. |
| [16 — Commands](16-commands.md) | Every command: setup, run, phone link, tests, troubleshooting. |
| [17 — Timing and failure logs](17-timing-logs.md) | Where answer time goes and at which step requests fail: `logs/timing.jsonl`, `?debug=1` panel and `scripts/timing_report.py`. |
| [20 — Fast engine](20-fast-engine.md) | Rules, small local model, big model only when unclear; fillers; log analysis. |
| [19 — Conversation style](19-conversation-style.md) | How the assistant talks: warm bridge sentences, explanations when someone is unsure, the skip rule, calm handling of model failures, and the settings. |
| [18 — Faster replies](18-faster-replies.md) | What is prepared ahead of time (speech, models, filtering), the speech cache settings and the waiting indicator. |

For development, see the [backend](../backend/README.md), [frontend](../frontend/README.md) and [contribution](../CONTRIBUTING.md) guides. The default eight-question interview (see guide 14), structured form and legacy card calculator are separate flows. Earlier plans/specifications below are preserved as historical material; their proposed browser speech, ten-card workflow and hours/level demo are not the current default architecture. Research tables and legal figures in those documents are not newly verified by this documentation update.

## Document catalog

| File | Content |
|---|---|
| `00-hackathon-overview.md` | Early overview: both challenges, decisions log |
| `01-challenge-analysis.md` | Challenge 01 vs 02 comparison |
| `02-ideas-challenge-01.md`, `03-ideas-challenge-02.md` | Idea lists |
| `04-plan-48h.md` | Generic 48 h plan |
| `05-research-local-ideas.md` | Carinthia/agriculture idea research |
| `06-research-accounting-ai.md` | Accounting-AI market research (fallback idea) |
| `07-plan-pflegegeld.md` | Historical build plan (initial stack, voice, split, timeline); current implementation is in guide 10 |
| `08-mvp-review-notes.md` | Historical review of the original card/calculator MVP; unresolved domain/rule notes |
| `09-mvp-spec-from-team.md` | Original team MVP spec (Markdown copy of `team/Pflegegeld_Assistant_MVP.docx`), preserved for reference |
| `10-interview-implementation.md` | Implemented section-based interview, local Privacy Filter setup, API and validation |
| `11-laptop-hosting.md` | Host on your laptop, test from a phone, and share a protected temporary HTTPS invitation |
| `12-elevenlabs-voice.md` | Create an ElevenLabs key, choose a voice, and enable v4 Turbo with synchronized letter subtitles |
| `team/` | Original documents from teammates |
| `pitch/` | Pitch outline, facts with sources, demo script |
| `html/` | HTML copies of early research/plans; current setup guides are Markdown 10–12 above |
| `13-ai-profiles.md` | **AI profiles** api / hybrid / local, Windows setup script, team testing rules |
| `14-rules-and-levels.md` | **Rules, 8 questions, bands and the demo case** |
| `15-how-it-works.md` | **Architecture overview**: flow, components, profiles, privacy, API |
| `16-commands.md` | **All commands**: setup, run, phone link, tests, troubleshooting |
| `17-timing-logs.md` | Content-free timing and failure logs |
| `18-faster-replies.md` | Speech prepared ahead of time, model warm-up, waiting indicator |
| `19-conversation-style.md` | Tone, explanations, skip rule, model-failure handling |
