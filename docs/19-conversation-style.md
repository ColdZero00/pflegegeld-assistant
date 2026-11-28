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
