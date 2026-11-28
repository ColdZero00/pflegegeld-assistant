# 20 — Fast engine: rules, a small model, and the big model only when unclear

Questions are fixed text (prepared as speech in advance); the time per answer is spent on
understanding the answer. `backend/app/fast_path.py` tries the fast ways first.

| Tier | What | Typical time | Used when |
| --- | --- | --- | --- |
| 1. Rules | Word patterns in German and English | ~0 ms | Unambiguous short answers: "Sie zieht sich allein an, kein Problem", "jeden Tag" when frequency is asked, "weiß ich nicht" |
| 1b. Answer bank | `rules/answer_bank.yaml`: about 500 frequent answers in German and English, about oneself and about a relative, labelled like an assessor would | ~0 ms | The answer is almost word for word a known one ("Ich muss sie an die Tabletten erinnern", "Nein, das nicht.") |
| 2. Small model | `FAST_LLM_MODEL` (default `qwen3:1.7b`) in Ollama, native `/api/chat` with a strict JSON form (`format`), temperature 0, thinking off, `keep_alive` | ~1–2 s | Normal answers; the model also says whether the answer was clear |
| 3. Big model | The chat model (`qwen3:8b` locally, or OpenAI/Claude) | 5–15 s locally | Only when tiers 1 and 2 are not sure: help mentioned with doubt, contradictions, someone else described, vague answers |

All tiers only propose facts; the interview state machine validates them, asks at most one
clarification and records unknown exactly as before. Tiers 1 and 2 run on the laptop, so only the
local mask is applied for that analysis. The conversation adapter retains the privacy gate for configured external chat, and every external voice request is filtered before synthesis.

**Seamless for the user:** tiers 1 and 2 use predefined warm sentences ("Gut zu hören, danke.",
"Danke, das notiere ich mir so.") before the fixed next question. If an answer takes longer than
2.5 s, the page plays a short filler ("Mhm, einen Moment.", "Danke, ich notiere mir das kurz.");
its voice is prepared at server start, and the reply follows right after it.

**Other speed changes:** the microphone sends after 1.2 s of silence (was 1.8 s); Ollama keeps the
models loaded (`OLLAMA_KEEP_ALIVE=30m`, set by `setup-local.ps1`, and `keep_alive` on each fast call).

## Logs and improving it

Content-free timing records identify engine (rules, answer_bank, fast_model, large_model or local_rules), model,
request/analysis duration, local rules time, model time and transport phases. Native fast-model
responses also provide Ollama load/prompt/generation counters when available. No questions,
answers, facts or conversation text are retained.

~~~powershell
.\backend\.venv\Scripts\python.exe scripts\analyse_sessions.py --since 30
.\backend\.venv\Scripts\python.exe scripts\analyse_sessions.py --last 20 --csv timings.csv
.\backend\.venv\Scripts\python.exe scripts\timing_report.py --since 30
~~~

The CSV contains technical timing columns only. --last now selects the newest N completed
answer requests, not user sessions. Do not restore the former answer export or disk-based Q&A
log. Use invented examples in tests to improve rules/prompts. DEBUG_TIMING=false disables
collection on server and browser after restart/reload; details: [timing logs](17-timing-logs.md).

## Settings and switching

| Setting | Default | |
| --- | --- | --- |
| `FAST_ENGINE` | `true` | Tiers 1 and 2 on/off |
| `FAST_LLM_MODEL` | `qwen3:1.7b` | Empty = rules only. `qwen3:4b` is more accurate but slower and may not fit in GPU memory next to the 8B model |
| `FAST_LLM_TIMEOUT_SECONDS` | `8` | Slower answers go to the big model |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long Ollama keeps the fast model loaded |

On `/dev`, the "Model and voice" panel has a "Fast path" checkbox and the fast model name, so tiers
can be compared live; the timing/engine reports show which tier handled each answer.

Install the small model once: `ollama pull qwen3:1.7b` (about 1.4 GB), or re-run `scripts/setup-local.ps1`.


## Answer bank (`rules/answer_bank.yaml`, `backend/app/answer_bank.py`)

Synthetic, team-written answers (no real people), grouped by activity and by what was asked
(`ability`, `help_type`, `frequency`, `diagnosed_dementia`), each with the facts an assessor would note.
Labelling rules are at the top of the file (minor help is partial; habit is not a need; nothing
invented).

- **Instant match:** only near-identical answers, with the same negation words ("allein" never matches
  "nicht allein"), the same language and the same person. Word similarity cannot safely recognise
  reworded answers ("jemand erinnert mich" vs. "jemand ist in der Nähe" look alike), so this tier is strict.
- **Examples for the small model:** the three most similar, distinct bank answers are put into its
  prompt as "how similar answers are noted". This is where the bank helps most.
- **Test set:** `python scripts/eval_answer_bank.py` checks leave-one-out precision and a list of tricky
  answers that must never be decided instantly (it fails if one is). On the laptop,
  `backend\.venv\Scripts\python scripts\eval_answer_bank.py --model qwen3:1.7b --sample 60 --verbose`
  measures the small model against the bank (share decided, share right, time).

**Adding answers:** write invented, non-identifying examples for the matching entry, or add an
entry, then run the evaluation script. Discussion content is never recorded or exported for
training; `scripts/analyse_sessions.py` compares content-free engine timings only. Next step for reworded answers: a small multilingual embedding model
(for example multilingual-e5-small, about 120 MB) for meaning-based matching against the bank.

## Implications from earlier answers (`backend/app/implications.py`)

When earlier answers make an answer obvious, the question states the assumption and asks to
confirm it: after "he cannot move around the home / wheelchair", the household question becomes
"Da Ihr Vater sich in der Wohnung nicht allein fortbewegen kann, nehme ich an, dass jemand anderes
regelmäßig einkauft, putzt, die Wäsche macht und zum Arzt begleitet. Stimmt das so, oder macht er
davon noch etwas selbst?". A plain "Ja, genau" records it at once (engine `implication`); anything
else goes through the usual tiers with the assumption as context. Inside one activity, obvious
parts are completed (someone who must be fed cannot cook). All models also get a short summary of
the earlier answers (`earlier_answers`, no quotes or names), so "as I said, he can't" is read in context.

## End-to-end test with invented people (`demo/eval_cases.yaml`, `scripts/eval_cases.py`)

15 fictional people with a profile and the answers they would give, covering every level and the
borders: 63 h (just below level 1), 68 h, exactly 95 h (still level 1), 98 h, 123 h, 143 h (dementia
supplement), the same person without a diagnosis (98 h), 163 h, more than 180 h, occasional and
weekly help (not counted), help out of habit (not a need), minor help, German and English, about
oneself and about a relative. Each case has gold facts; their hours give the target level.

    python scripts/eval_cases.py --oracle          # gold facts instead of a model: checks cases and runner (seconds)
    python scripts/eval_cases.py                   # the configured engine (fast path + big model)
    python scripts/eval_cases.py --no-fast         # big model only, for comparison
    python scripts/eval_cases.py --case c11 --verbose   # one case, every question and answer

The runner sends the answers as text turns (no screen, no voice), answers follow-ups from the case,
confirms both sections and compares the estimate: level right, hours within 15 h of gold, the
engines used, and every activity where the recorded ability differs from gold. Reports contain
case IDs, scores and per-turn timings/statuses, without questions, answer text or model replies, and go to
`logs/eval/report-*.json`; which tier decided each answer is recorded in the runner itself, nothing
from real conversations is written to disk. With Qwen 8B locally,
all 15 cases take roughly 20–40 minutes; start with a few cases.
