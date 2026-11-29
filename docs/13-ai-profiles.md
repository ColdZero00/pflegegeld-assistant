# AI profiles: api, hybrid, local

The assistant has three AI parts: **chat** (understands answers, asks follow-ups), **speech-to-text** (your voice to text) and **voice** (the assistant speaks). Each part can run through an online API or locally on the laptop. A profile picks all three at once; each part can also be overridden.

The hours estimate and the level are **always computed by plain code** (`backend/app/assessment_rules.py`), never by an AI, in every profile.

| Profile | Chat | Speech-to-text | Voice | Needs |
|---|---|---|---|---|
| `api` | OpenAI (`INTERVIEW_MODEL`, default gpt-4.1-mini) | OpenAI (`gpt-4o-mini-transcribe`) | ElevenLabs | `OPENAI_API_KEY`, `ELEVENLABS_API_KEY` + `ELEVENLABS_VOICE_ID`, Privacy Filter |
| `hybrid` (default) | OpenAI | local Whisper | ElevenLabs | as `api`, plus the Whisper model |
| `local` | Ollama + Qwen (`LOCAL_LLM_MODEL`, default `qwen3:8b`) | local Whisper | local Piper | Ollama, Whisper model, Piper voices. **No keys, works offline** |

Overrides in `.env` (leave empty to follow the profile):

```dotenv
CHAT_PROVIDER=anthropic     # openai | anthropic (Claude) | local
STT_PROVIDER=               # openai | local
TTS_PROVIDER=openai         # elevenlabs | openai | piper | browser
```

Examples: Claude instead of OpenAI for chat: `CHAT_PROVIDER=anthropic` + `ANTHROPIC_API_KEY`. No ElevenLabs account: `TTS_PROVIDER=openai` (uses the OpenAI key) or `browser` (the browser's own voice).

## Switching for a demo

The profile is read at server start. Pick it per run without editing `.env`:

```powershell
.\scripts\run-local.ps1 -AiProfile local                  # this laptop only
.\scripts\run-local.ps1 -AiProfile api
.\scripts\start-laptop.ps1 -Port 8010 -AiProfile local    # shareable HTTPS link for teammates/jury
```

Stop with Ctrl+C and start again with another profile (about 10 seconds). Check what is running: <http://127.0.0.1:8000/api/health> shows `profile`, `chat`, `stt` and `tts`. `/api/assessment/config` shows the same plus which parts are available.

Suggested pitch sequence: show the interview in `api` (best voice), then restart with `local` and pull the network cable or switch off Wi-Fi: it still works.

## Privacy per profile

| Data | Local part | API part |
|---|---|---|
| Typed / transcribed answers to chat | stay on the laptop; names, phone and insurance numbers, e-mails are masked by patterns | pass the **OpenAI Privacy Filter** first (local model, or at NEAR AI in an enclave with `PRIVACY_FILTER=nearai`, as on the live site); blocked if the filter is missing or unsure |
| Assistant sentences to the voice | stay on the laptop | pass the Privacy Filter first; audio is refused if its text changed |
| Recordings (speech-to-text) | transcribed in RAM on the laptop | **sent to OpenAI as audio** in the `api` profile. Audio cannot be text-filtered: this is the one unfiltered boundary, so use fictional cases only |

Nothing is stored: sessions live in RAM and expire; no audio files, transcripts or logs of user text (except the opt-in `SESSION_LOG=true` answer log for test sessions with invented answers). Privacy filter options: [21-hosting.md](21-hosting.md#privacy-filter-options-privacy_filter).

## One-time setup on Windows (all profiles)

```powershell
cd D:\Hackathon
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1
```

The script is safe to re-run. It installs:
- **Python packages:** dev, speech, Piper and the Privacy Filter.
- **Frontend packages.**
- **Ollama** via winget, plus `qwen3:8b`.
- **Whisper base model,** Piper voices (German Thorsten, English Lessac) and the Privacy Filter, about 9 GB in total under `.models\`.

It then fills the empty model paths in `.env`. It never overwrites values you already set.

Requirements: Python 3.11+, Node 20+, winget (Windows 10/11), about 10 GB free disk.

Options: `-Model qwen3:14b` (needs 12 GB+ VRAM), `-SkipPrivacyFilter` (local profile only), `-SkipOllama`.

### Which Qwen fits which GPU

| GPU memory | Model | Notes |
|---|---|---|
| 8 GB (RTX 4070 laptop) | `qwen3:8b` (default) | good German; expect a few seconds per turn (not yet measured) |
| 12-16 GB (RTX 4070 desktop and up) | `qwen3:14b` | better structured answers |
| CPU only | `qwen2.5:3b` | slow; demo only |

Ollama uses the NVIDIA GPU automatically. Whisper and the Privacy Filter run on the CPU by default (`SPEECH_DEVICE=cpu`, `PRIVACY_FILTER_DEVICE=cpu`); the i9 is fast enough. Change the model in `.env` (`LOCAL_LLM_MODEL=...`) after `ollama pull <model>`.

## Rules for testing on your own machine

1. **Never commit `.env` or keys.** Share keys only through the team password manager. Everyone keeps their own `.env`.
2. **Pick the lightest profile that tests your change:**
   - Rules or report only: no keys and no models are needed. Run `python scripts/render_sample_report.py`.
   - Chat behaviour: `api` with your own OpenAI key, or `CHAT_PROVIDER=anthropic` with a Claude key.
   - Fully local: run `setup-local.ps1` and use the `local` profile. This needs a GPU laptop.
3. **Fictional cases only.** Never enter real patients' data, in any profile.
4. **Before pushing:** `.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests`, `npm --prefix frontend test` and `npm --prefix frontend run build`. CI runs the same, plus a syntax check of all PowerShell scripts.
5. **When something fails, report three things:** the profile, the `/api/health` output and the error message. Never paste keys or patient text.

## Code map

| File | Role |
|---|---|
| `backend/app/config.py` | `AI_PROFILE`, per-part overrides, `settings.chat / stt / tts`, `is_external()` |
| `backend/app/chat_providers.py` | one forced tool call: OpenAI, Claude, or local OpenAI-compatible server (Ollama). Qwen3 thinking is switched off; JSON in the message text is accepted as a fallback |
| `backend/app/transcription.py` | local Whisper or OpenAI transcription |
| `backend/app/synthesis.py`, `voice_providers.py` | ElevenLabs (exact timing), OpenAI TTS and Piper (approximate letter timing) |
| `backend/app/privacy_guard.py` | Privacy Filter for external parts; `mask_local` for local parts |
| `backend/tests/test_providers.py` | profiles, overrides, each provider protocol, privacy routing |

## Known limits

- **The local chat model is untested on real hardware.** The automated tests check the request format against Ollama's OpenAI-compatible API, but not answer quality. Try 3-4 interviews in German before the pitch. If Qwen often fails to fill the structured answer, try `qwen3:14b` or switch chat back to `openai`.
- **Piper and OpenAI voices use approximate caption timing.** Only ElevenLabs gives exact per-letter timing.
- **No live switching in the UI** (team decision): you restart the server with another profile.

## Switching the model on the website (testing only)

Open the developer page `/dev`, for example `https://….trycloudflare.com/dev#invite=…`
(`?debug=1` on the normal page works too). The panel at the bottom left shows:

- **Model:** OpenAI, Claude or local (Ollama), plus the model name. Suggestions are listed and any
  name can be typed. For local, the list shows the models installed in Ollama.
- **Voice:** ElevenLabs, OpenAI voice, Piper (local) or browser voice.
- **Apply:** switches for the whole server from the next answer, until the server restarts. `.env` is not changed.
- **New conversation:** reloads the page, so a new conversation starts with the new voice too.

Providers without a key are marked "(no key)". Switching to OpenAI or Claude still runs the local
privacy filter before anything leaves the laptop. The endpoint is `GET/POST /api/debug/models`
(`backend/app/model_switch.py`). It sits behind the invitation like every other API route.
Turn it off with `MODEL_SWITCH=false`.

### Using Claude

The app needs an Anthropic **API key**; a claude.ai subscription can't be used. Create the key at
console.anthropic.com under API Keys, then put it in `.env` as `ANTHROPIC_API_KEY=`. Either pick
Claude in the debug panel, or set `CHAT_PROVIDER=anthropic` (model: `ANTHROPIC_CHAT_MODEL`,
default `claude-sonnet-5-5`).



## Timing provider comparisons

[Timing telemetry](17-timing-logs.md) records the configured chat/voice models, local devices,
actual answer-engine tier, request/transport spans, cache state and native Ollama counters when
available. Compare like model/cache combinations. Browser fillers are measured separately from
the real reply. DEBUG_TIMING=false turns off collection on both sides after restart/reload.
Discussion content is never recorded; the former SESSION_LOG option is ignored.
