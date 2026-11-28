# 19 — Conversation style

How the assistant talks, and the settings that change it. The people using it are often older,
tired or worried, and have no technical knowledge, so it should sound like a kind helper, not a form.

## What a turn sounds like

Every model reply has two parts (`backend/app/conversation.py`, `Proposal`):

| Part | What it is | Example |
| --- | --- | --- |
| `bridge` | One or two warm sentences: empathy, encouragement or a lead-over to the next topic. No names or details from the answer are repeated. | "Das klingt nach einem anstrengenden Alltag für Sie beide." |
| `reply` | Exactly one simple question, or an explanation followed by one question. | "Wie oft ist das ungefähr nötig – jeden Tag oder eher ab und zu?" |

The backend still decides the next question. When an answer completes a point, it asks its own
fixed question for the next item, and the model's `bridge` is spoken before it. The model is told
the next topic (`CONTEXT.next_topic_if_complete`) so that a lead-over never names the wrong topic.

## When the person is unsure

- The model uses action `explain` when someone hesitates, says they don't understand, or answers
  off-topic. It explains in plain words with one everyday example (`_PLAIN` per question and
  `_PLAIN_FIELDS` per missing item), reassures them, and asks again more simply. Nothing is saved.
- **Skip rule:** if a point stays unclear twice (`UNCLEAR_ATTEMPTS`, default 2), the backend
  leaves it open and moves on: "Kein Problem, das lassen wir einfach offen …". The report shows
  "Im Gespräch offen geblieben – bitte beim Begutachtungstermin klären."
  - Only the details (how often, why) are open: the known help is kept, frequency becomes "unknown".
  - The whole point is open: the question is marked unknown with that note.
- A turn where the model failed does not count as unclear.

## When the model fails

Users never see technical errors. Malformed model output is retried once. If that fails too, the
assistant says "Entschuldigung, das habe ich gerade nicht ganz mitbekommen." and asks again.
Only when the model server is unreachable, rejects the credentials or is out of credit does the
browser show "Ich bin gerade leider nicht erreichbar …". The reason is written to the timing log
as content-free notes: `chat_failure`, `chat_failure_fields` (field names only) and `chat_attempts`.
See [timing logs](17-timing-logs.md).

## Settings (`.env`)

| Setting | Default | Effect |
| --- | --- | --- |
| `WARM_REPLIES` | `true` | Speak the model's bridge sentence before each question. `false` = fixed questions only (fastest, because every question is prepared as speech in advance). |
| `CHAT_TEMPERATURE` | `0.7` | Higher means more varied, natural wording. Applied to OpenAI (not o-series or GPT-5), Claude and local models. |
| `UNCLEAR_ATTEMPTS` | `2` | Unclear answers on one point before it is left open. |

Quality: API models (GPT-4.1 mini, Claude) sound clearly more natural in German than Qwen3 8B.
For a demo, use `AI_PROFILE=api` or `hybrid`; `local` remains the private option.
