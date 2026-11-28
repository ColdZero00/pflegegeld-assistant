# 19 - Conversation style and the fixed interview FSM

The people using the assistant may be older, tired or worried. It should sound like a kind helper and explain unfamiliar questions in everyday words.

## What a turn sounds like

The model proposes supported facts and an optional `bridge`: one or two warm statements before the question, without questions, names or repeated personal details. The backend adds its fixed, bilingual question. The model's `reply` field is accepted for compatibility but never controls the spoken question or interview progression.

`CONTEXT.next_topic_if_complete` names the actual next unanswered activity or section review, including during selected repeats. A bridge can lead to that topic. `WARM_REPLIES=false` omits bridge statements and uses the fixed wording directly, which is faster to prepare as speech.

## One clarification per activity

`AssessmentStore.interview_turn` enforces the user's finite state machine:

1. Remember who the interview is about and ask an activity question.
2. A complete answer is recorded and advances immediately, even if the model chooses `clarify`.
3. An incomplete or contradictory answer gets **one clarification for the whole activity**.
4. After that reply, record the complete answer or mark the activity `unknown`, retain supported partial facts, and advance.
5. At each section boundary, require the user's review. After the final confirmation, offer the report.

The limit also includes helper/person checks and explanations. It does not restart when a different field becomes missing, the language changes or a reply cache is cleared. Only an explicit selected repeat starts a new attempt. `UNCLEAR_ATTEMPTS` no longer changes the limit.

When the person is confused (`explain` or `answer_question`), the server adds a fixed explanation from `_PLAIN` / `_PLAIN_FIELDS` to that single clarification. It keeps one question and ignores extra model questions. Missing fields are never filled with invented frequency or reasons to make a record look complete. Unknown entries explain that the assessor can clarify them at the visit.

## When the model fails

Malformed received output is retried once quietly. If still unusable, it counts as one unclear answer: the assistant apologizes kindly on the first turn and records unknown after the clarification turn. Repeated formatting failures cannot create an endless loop.

Transport failures, timeouts, missing credentials, exhausted credits and privacy refusals leave the FSM unchanged for retry. The browser displays a calm localized message. Only content-free error categories and attempt counts enter the timing log; no answer text, provider output or arbitrary validation keys are logged. See [timing logs](17-timing-logs.md).

## Settings (`.env`)

| Setting | Default | Effect |
| --- | --- | --- |
| `WARM_REPLIES` | `true` | Speak the filtered bridge statement before the fixed question. |
| `CHAT_TEMPERATURE` | `0.7` | Vary model wording; applied to OpenAI (except o-series/GPT-5), Claude and local models. |

The activity order and one-clarification limit are enforced in code for every AI profile. Speech prefetching, fixed-prompt caching and the waiting orb work with this flow; see [faster replies](18-faster-replies.md).

## Opening

After the person says who the interview is about, the assistant first introduces what comes next:
"Danke! Ich stelle Ihnen jetzt ein paar kurze Fragen zu ganz alltäglichen Dingen. Es gibt keine
falschen Antworten …". Only then does it ask the first, gentle question ("Wie kommen Sie morgens mit
dem Anziehen zurecht?"). The text is fixed (`_intro`, `opening_prompt`), so its speech is prepared in advance.

## Skip question / "I don't know"

Two buttons in one rounded figure at the top right of the user page. Both record the current question
as unknown and move on (`POST /api/assessment/{id}/skip` with `kind` `skip` or `dont_know`):

| Button | Reason in the report | What the assistant says |
| --- | --- | --- |
| Frage überspringen / Skip question | "Frage übersprungen – bitte beim Begutachtungstermin klären." | "In Ordnung, diese Frage lassen wir aus." + next question |
| Weiß ich nicht / I don't know | "Die befragte Person wusste es nicht – bitte beim Begutachtungstermin klären." | "Kein Problem, das ist völlig in Ordnung." + next question |

## User page and developer page

- `/` is for users: start bubble, subtitles, microphone and text field, a thin progress bar
  ("Frage 3 von 8"), and the skip buttons. No technical notes.
- `/dev` is the same interview with developer panels at the bottom left: the model and voice switch
  (folds itself after Apply), a progress tab per question (status, ability, frequency, missing items,
  clarification used), and the timings. All of them can be folded.

The round arrow in the header ends and deletes the current session and returns to Start.
Its accessible label is “Start again” / “Neu beginnen”.

In keyboard mode the field stays editable while the assistant thinks or speaks. Sending waits
until the current turn finishes. Incoming replies preserve any new draft; a draft remains visible
at section review and pauses the automatic countdown. Continue can still be clicked explicitly.

Pressing the microphone's Stop button submits the recording and switches to keyboard mode,
which is remembered until “Speak instead” is chosen. It does not cancel the recording or reopen
the microphone after the reply. Automatic stops after silence or the recording time limit keep
voice mode, so listening can resume normally after the assistant speaks.

## Content-free diagnostics

Recording upload and transcription are silent: a small status near the input says that speech
is being converted to text. There is no placeholder user quote or assistant waiting phrase.
With `Accept: application/x-ndjson`, the audio request sends a `transcript` event containing
safe `text`, then a `result` event containing the usual turn response (or an `error` event
containing a safe status/reason). Existing JSON clients still receive the complete turn response.
Only after the transcript arrives does the user's chat bubble appear and the 2.5-second filler
timer start. A quick answer cancels the timer; a slower extraction may speak a filler before
the real reply. There is no second upload or separate transcription request.
The opening returns short, safe phrases such as "Um, myself" locally; descriptions containing
names or other free-form details use a non-identifying subject summary. Empty protected
display text uses a received-answer acknowledgment. Recognition failures ask for another
answer without inventing a user quote; later analysis failures keep the recognized text visible.
These messages exist in the active UI session only and work with timing logging disabled.

Conversation-content logging has been removed. Questions, answers, transcripts, facts and replies
stay in the active UI/RAM session and are never written to logs or exported as a diagnostic CSV.
The old SESSION_LOG flag and /api/debug/sessions/{id}/log endpoint no longer enable content capture.
Use the content-free [timing log](17-timing-logs.md) and engine statistics instead.
DEBUG_TIMING=false disables timing collection on both server and browser after restart/reload.

## Follow-up questions invite a story

The clarification for "how well does it work" and "what kind of help" is specific to each activity
(`_STORY` in `conversation.py`). It asks the person to tell how it goes and gives concrete examples
that matter for the assessment, for example "Brauchen Sie zum Beispiel Hilfe beim Einsteigen in die
Dusche oder beim Waschen der Beine und Füße?". It never offers "allein / ein bisschen / viel Hilfe"
as choices. The model is told to judge help like an assessor: help with one minor part (drying the
back after showering) is partial with a note, never dependent; help out of habit is not a care need.

## One language per conversation

The model is told to write only in the session language. In addition, the server checks the warm
sentence with a simple word test (`_in_language`) and drops it if it is in the other language; the
fixed question is always in the right language. Timing note: `bridge_dropped=wrong_language`.

## Microphone first

After the start button, answers are spoken by default: as soon as the assistant finishes speaking, the
microphone opens and a short pause sends the answer. If nobody speaks for 25 seconds, the microphone
closes quietly and a tap on it starts again. "Lieber schreiben / Type instead" switches to the keyboard
for the rest of the conversation (remembered in the browser), and "Lieber sprechen / Speak instead" switches back.
Without microphone permission the page switches to the keyboard by itself.


## gehört interface (design from the team's demo mock-up)

- **Brand:** gehört logo, warm white `#FAF8F5`, navy `#1F2A44`, teal `#3BA99C` (confirmed), coral `#E85D4A`
  (for the assessor), DM Sans (bundled with `@fontsource/dm-sans`, no request to Google). Styles: `frontend/src/gehoert.css`.
- **Start screen:** logo, "gehört", a large navy microphone button. Then the chat opens.
- **Chat** (`Chat.tsx`): the assistant's questions on the left, the person's own words on the right
  (spoken answers appear as the filtered transcript). A card appears for every answered activity:
  title, short summary, the person's quote and a status chip (to confirm, confirmed ✓, ⚑ for the
  assessor for unknown or occasional, or will be repeated).
- **Confirming:** ✓ Stimmt / ✎ Korrigieren on each card, at any time. At the end of a section the
  assistant asks to look over the cards, and one button continues: "Alles stimmt – weiter", or "Markierte
  noch einmal besprechen" when a card is marked ✎ (those questions are asked again).
- **Summary sheet** (`Summary.tsx`): slides up at the end. Hours only appear here, so the interview never
  feels like a score. It has the PDF download and "Teilen / per E-Mail senden": phones open the share
  menu with the PDF attached; otherwise the mail app opens with the summary as text.
- **Developer page `/dev`** (`DevShell.tsx`): the real app in a phone frame, with foldable panels next to it:
  model and voice, progress per question and content-free timings. On a phone the panels sit below the app.
