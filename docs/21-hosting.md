# Hosting: gehoert.fly.dev

The public demo runs on [Fly.io](https://fly.io) at **https://gehoert.fly.dev** (app `gehoert`, region
Frankfurt `fra`). It is open to everyone: no invitation code (`DEMO_ACCESS_TOKEN` is not set), so every
visit uses our API credit.

## What runs where

| Part | Where | Notes |
|---|---|---|
| Website + FastAPI server | Fly machine, `shared-cpu-1x`, 1 GB, one machine | sessions live in RAM, so **always exactly one machine** |
| Privacy filter | NEAR AI Cloud, `openai/privacy-filter` in a TEE (`PRIVACY_FILTER=nearai`) | ~0.4 s; fails closed: if NEAR fails, nothing is sent on |
| Speech to text | OpenAI (`AI_PROFILE=api`) | raw audio goes to OpenAI |
| AI model for unclear answers | OpenAI `gpt-4.1-mini` (`INTERVIEW_MODEL`) | receives only masked text |
| Voice | ElevenLabs `eleven_v4_turbo` | fixed prompts are cached |
| Rules, answer bank, hours, PDF | on the server, plain code | no AI |

Measured on the live site: clear answer 0.6 s, unclear answer (AI) 2.4 s, voice 1.0 s, spoken answer 1.2 s.

## Deploy a change

From the project folder on a machine with [flyctl](https://fly.io/docs/flyctl/install/) and access to the
Fly organisation:

```
git pull
fly deploy
```

Fly builds the image on its own builders (no Docker needed locally). `fly.toml` and `Dockerfile` in the
repo root define everything. The first request after an idle period wakes the machine in about a second
(`auto_stop_machines = "stop"`); set `min_machines_running = 1` in `fly.toml` while recording a demo if
you want it always on.

## Secrets (set once, never in git)

`fly secrets list -a gehoert` shows names only; the short hex next to a name is a fingerprint, **not**
the value. Needed: `OPENAI_API_KEY`, `NEARAI_API_KEY`, `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`,
`ELEVENLABS_MODEL`, `INTERVIEW_MODEL`. Optional: `DEMO_ACCESS_TOKEN` (turns the invitation link back on:
`https://gehoert.fly.dev/#invite=<token>`).

Copy them from a working `.env` instead of pasting by hand (pasted spaces, quotes or line breaks break
keys silently):

```
Get-Content .env | Select-String '^(OPENAI_API_KEY|ELEVENLABS_API_KEY|ELEVENLABS_VOICE_ID|ELEVENLABS_MODEL|INTERVIEW_MODEL)=' | ForEach-Object { $_.Line.Trim() } | fly secrets import -a gehoert
fly secrets set NEARAI_API_KEY=sk-... -a gehoert
```

## Privacy filter options (`PRIVACY_FILTER`)

| Value | What | Needs |
|---|---|---|
| `opf` (default) | local OpenAI Privacy Filter model | `PRIVACY_FILTER_CHECKPOINT`, ~6 GB RAM (more than Fly shared machines allow) |
| `nearai` (Fly) | the same model at NEAR AI Cloud, in an attested enclave | `NEARAI_API_KEY` |
| `patterns` | fixed patterns only (emails, phone, insurance, account numbers), no names | nothing; emergency fallback |

Switch on Fly with `fly secrets set PRIVACY_FILTER=patterns -a gehoert` (back: `fly secrets unset PRIVACY_FILTER -a gehoert`).

## Check and debug

- `fly status -a gehoert`: one machine, `started` (or `stopped` when idle).
- `fly logs -a gehoert`: timing lines per request. A failing privacy check logs a text-free
  `privacy_failure=<reason>` (http status, shape, span check), never the text.
- `https://gehoert.fly.dev/api/assessment/config`: which providers are active and available.
- Developer page: `https://gehoert.fly.dev/dev`.

## Costs

Per second while the machine runs (1 GB shared: roughly $0.009/hour), nothing for compute while stopped.
API usage (OpenAI, ElevenLabs, NEAR) is billed by each provider; set spending limits there, since the
site is open.

## Laptop hosting (still works)

`scripts/start-laptop.ps1` + Cloudflare quick tunnel, see [11-laptop-hosting.md](11-laptop-hosting.md).
That path uses the local privacy filter (`opf`) and, with `AI_PROFILE=local`, no external services at all.
