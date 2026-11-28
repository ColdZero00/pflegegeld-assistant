# 18 — Faster replies and the waiting indicator

For spoken answers, the waiting phrase starts only after speech recognition and display
privacy checks finish. The browser first shows the recognized answer, then starts the
2.5-second filler timer while answer analysis continues. Recognition itself stays silent.
The early transcript and final reply share one streamed request, avoiding a second upload
or request round trip. See [conversation style](19-conversation-style.md) and
[timing measurements](17-timing-logs.md).

What happens between the end of an answer and the assistant speaking, and what was done to shorten it.
Measure before and after with [the timing log](17-timing-logs.md) (`scripts/timing_report.py`).

## The pipeline

1. Upload the recording, local speech recognition (Whisper).
2. Privacy filter on the answer, chat model proposes facts and an optional warm bridge, privacy filter on its output. The session FSM chooses the next question.
3. The browser receives the reply text and asks `/speech` for audio: privacy filter, ElevenLabs (or the configured voice), verification filter.
4. Playback starts.

The interview order is unchanged: the backend still decides every next question after the answer was processed.

## What is prepared ahead of time (`backend/app/speech_cache.py`)

| Change | Effect |
| --- | --- |
| Speech for a reply starts on the server the moment the reply is known (`prefetch_reply`); the browser's `/speech` request joins that work | Saves a full network round trip plus queuing before synthesis starts |
| Fixed questions and follow-ups for the chosen person are synthesized in the background while the user is talking (`prewarm`), most likely next first, one at a time and only while no live reply is being synthesized | The usual next question plays immediately (Server-Timing `speech_prepared`, timing note `speech_cache=hit`) |
| Fixed prompts are kept in memory and in `.cache/speech/` (ignored by Git), keyed by voice settings and exact text | Later sessions and restarts reuse them; a new voice or wording simply misses the cache |
| Greetings and the first questions are prepared at server start | The first words of a session play at once |
| When an answer is incomplete, the activity's single fixed clarification is used instead of the model's question | That follow-up is already prepared; the next answer advances or records unknown |
| The answer is filtered once per turn (was twice); the facts known so far are filtered in a background thread right after the previous turn | One to two fewer privacy-filter runs on the critical path |
| Speech recognition and the privacy filter load at startup (`WARMUP_MODELS`) | The first answer does not pay for loading models |

Privacy is unchanged: every prepared utterance goes through the same filter, synthesis and verification
as before, and a cache hit returns audio only for exactly the requested text and the current session
revision. Only server-generated fixed prompts (and the browser greetings listed in `conversation._BROWSER_PHRASES`)
are shared between sessions or stored on disk; any other reply stays with its session in memory for five minutes.
A browser `/speech` request that finds nothing prepared runs exactly the previous code path.

Preparation has its own timing trace, linked to the originating request and to later cache joins.
The timing report includes queue wait and background work; these durations overlap the active
request and must not be added to it. Ending a session clears its prepared audio from memory.
Filler speech is tagged separately and never ends the measured wait for the actual answer.

Settings (`.env`): `SPEECH_PREPARE`, `SPEECH_PREWARM`, `SPEECH_CACHE_DISK`, `SPEECH_CACHE_DIR`, `WARMUP_MODELS` (all on by default).
Prewarming costs ElevenLabs characters once per voice and wording (about fifteen short prompts per person and language);
set `SPEECH_PREWARM=false` to only prepare replies on demand.

## Where waiting cannot be removed

Speech recognition and the chat model depend on the answer and run in sequence. While they run, and while
a reply's voice is still being prepared, the voice screen shows a liquid-glass orb (`frontend/src/GlassOrb.tsx`)
with a stage label: "Working on your answer …", then "Preparing the reply …", and "Just a moment longer …"
after six seconds. It fades in after 250 ms so instant replies do not flicker.
