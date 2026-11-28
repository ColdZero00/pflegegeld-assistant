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
local mask is applied; the external privacy filter runs only if the big model is an API.

**Seamless for the user:** tiers 1 and 2 use predefined warm sentences ("Gut zu hören, danke.",
"Danke, das notiere ich mir so.") before the fixed next question. If an answer takes longer than
2.5 s, the page plays a short filler ("Mhm, einen Moment.", "Danke, ich notiere mir das kurz.");
its voice is prepared at server start, and the reply follows right after it.

**Other speed changes:** the microphone sends after 1.2 s of silence (was 1.8 s); Ollama keeps the
models loaded (`OLLAMA_KEEP_ALIVE=30m`, set by `setup-local.ps1`, and `keep_alive` on each fast call).

## Logs and improving it

Each answer in `logs/sessions/` records `engine` (`rules`, `fast_model`, `large_model`), the model,
the time and the facts. `python scripts/analyse_sessions.py` shows the share and median time per
engine and lists the answers that still needed the big model, grouped by question: these are the
candidates for new rules (`_INDEPENDENT`, `_FREQUENCY`, `_HELP_WORDS` in `fast_path.py`) or for
examples in the small model's prompt. `--csv answers.csv` exports every answer.

## Settings and switching

| Setting | Default | |
| --- | --- | --- |
| `FAST_ENGINE` | `true` | Tiers 1 and 2 on/off |
| `FAST_LLM_MODEL` | `qwen3:1.7b` | Empty = rules only. `qwen3:4b` is more accurate but slower and may not fit in GPU memory next to the 8B model |
| `FAST_LLM_TIMEOUT_SECONDS` | `8` | Slower answers go to the big model |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long Ollama keeps the fast model loaded |

On `/dev`, the "Model and voice" panel has a "Fast path" checkbox and the fast model name, so tiers
can be compared live; the session log panel shows which engine answered each turn.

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

**Adding answers:** copy real test answers from the session logs (`scripts/analyse_sessions.py`
lists the ones that needed the big model) into the matching entry, or add an entry; then run the
evaluation script. Next step for reworded answers: a small multilingual embedding model
(for example multilingual-e5-small, about 120 MB) for meaning-based matching against the bank.
