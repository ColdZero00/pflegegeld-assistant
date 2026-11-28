"""Play the invented cases (demo/eval_cases.yaml) through the interview engine and compare levels.

No screen and no voice: each case's answers are sent as text turns to the real backend (in this
process, with the settings from .env), sections are confirmed, and the resulting estimate is
compared with the case's target level and with the hours its gold facts give.

    python scripts/eval_cases.py                 # all cases with the configured engine
    python scripts/eval_cases.py --case c11      # one case, with every turn printed
    python scripts/eval_cases.py --oracle        # gold facts instead of a model: checks cases and runner
    python scripts/eval_cases.py --no-fast       # big model only (fast path off), for comparison
    python scripts/eval_cases.py --profile hybrid   # big model via OpenAI (OPENAI_API_KEY in .env), rest local

Writes a JSON report (case answers are fictional) to logs/eval/. Needs the configured chat model (for example Ollama with
qwen3:8b); the oracle mode needs none.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import assessment  # noqa: E402
from app.assessment import SECTIONS  # noqa: E402
from app.assessment_models import Answer, Facts, SessionSnapshot  # noqa: E402
from app.assessment_rules import estimate  # noqa: E402
from app.config import settings  # noqa: E402
import app.conversation as chat  # noqa: E402

CASES = ROOT / "demo" / "eval_cases.yaml"
RELATION_TEXT = {"de": {"mother": "Meine Mutter.", "father": "Mein Vater.", "husband": "Mein Mann.", "wife": "Meine Frau."},
                 "en": {"mother": "My mother.", "father": "My father.", "husband": "My husband.", "wife": "My wife."}}
GENERIC = {"de": "Das weiß ich nicht genau.", "en": "I'm not sure."}


def level_label(result) -> str:
    return "4+" if result.total_hours > 180 else str(result.official_level)


def gold_facts(case: dict, question_id: str) -> Facts:
    gold = dict(case["answers"][question_id]["gold"])
    if gold.get("ability") in ("partial", "dependent") and not gold.get("reason"):
        gold["reason"] = case.get("defaults", {}).get("reason", "-")
    return Facts(**gold)


def gold_estimate(case: dict):
    answers = {}
    for question_id in case["answers"]:
        facts = gold_facts(case, question_id).model_copy(update={"source": "self", "source_quote": case["answers"][question_id]["say"]})
        answers[question_id] = Answer(question_id=question_id, facts=facts, status="confirmed", confirmed=True)
    session = SessionSnapshot(id="gold", lang=case["lang"], revision=1, phase="completed", section_id=None, question_id=None,
                              sections=SECTIONS, answers=answers, missing_fields=[], expires_in_seconds=0)
    return estimate(session)


def choose_answer(case: dict, snapshot: dict, asked: dict, reply: str) -> str:
    question_id = snapshot["question_id"]
    entry = case["answers"][question_id]
    asked[question_id] = asked.get(question_id, 0) + 1
    if asked[question_id] == 1:
        assumed = "nehme ich an" in reply or "I assume" in reply
        return entry.get("confirm") if assumed and entry.get("confirm") else entry["say"]
    field = (snapshot.get("missing_fields") or ["ability"])[0]
    followups = {**case.get("defaults", {}), **entry.get("followups", {})}
    if field in followups:
        return followups[field]
    if field == "ability":
        return entry["say"]
    return GENERIC[case["lang"]]


def run_case(case: dict, verbose: bool) -> dict:
    turns, engines, started = [], [], time.monotonic()
    with TestClient(chat_app()) as client:
        created = client.post("/api/assessment/start", json={"consent": True, "lang": case["lang"]}).json()
        session, headers = created["session"], {"Authorization": f"Bearer {created['access_token']}"}

        def turn(text):
            nonlocal session
            begun = time.monotonic()
            response = client.post(f"/api/assessment/{session['id']}/turn", headers=headers,
                                   json={"revision": session["revision"], "command_id": f"t{len(turns)}", "text": text})
            body = response.json()
            ms = round((time.monotonic() - begun) * 1000)
            turns.append({"question_id": session.get("question_id"), "answer": text, "status": response.status_code,
                          "reply": body.get("reply") or body.get("detail"), "ms": ms})
            if verbose:
                print(f"    [{session.get('question_id') or 'start'}] {ms / 1000:5.1f}s  > {text}\n{'':18}< {turns[-1]['reply']}")
            if response.status_code == 200:
                session = body["session"]
            elif response.status_code == 503:
                raise RuntimeError(f"assistant unavailable: {body.get('detail')}")
            return body.get("reply") or ""

        try:
            reply = turn(case["subject_answer"])
        except RuntimeError:
            return {"turns": turns, "estimate": None, "answers": {}, "engines": [], "seconds": 0, "completed": False}
        for _ in range(3):  # "about someone else" without saying who: name the relationship
            if session["phase"] != "awaiting_ready":
                break
            reply = turn(RELATION_TEXT[case["lang"]].get(case["subject"], case["subject_answer"]))
        asked: dict[str, int] = {}
        for _ in range(60):
            if session["phase"] == "completed":
                break
            if session["phase"] == "section_review":
                session = client.post(f"/api/assessment/{session['id']}/confirm-section", headers=headers, json={
                    "revision": session["revision"], "command_id": f"c{len(turns)}", "section_id": session["section_id"],
                    "corrections": {}}).json()
                continue
            if session["phase"] != "interview" or asked.get(session["question_id"], 0) >= 4:
                break
            try:
                reply = turn(choose_answer(case, session, asked, reply))
            except RuntimeError as error:
                print(f"    stopped: {error}")
                break
        result = client.get(f"/api/assessment/{session['id']}/estimate", headers=headers).json() \
            if session["phase"] == "completed" else None
        engines = list(TIER_LOG)
        TIER_LOG.clear()
        answers = session.get("answers", {})
    return {"turns": turns, "estimate": result, "answers": answers, "engines": engines,
            "seconds": round(time.monotonic() - started, 1), "completed": session["phase"] == "completed"}


_APP = None
# Which tier decided each answer, recorded in this process only (no conversation is written to disk).
TIER_LOG: list[str] = []


def watch_tiers():
    from app import fast_path, implications
    def wrap(module, name, label):
        original = getattr(module, name)
        def watched(*args, **kwargs):
            result = original(*args, **kwargs)
            if result is not None:
                TIER_LOG.append(label)
            return result
        setattr(module, name, watched)
    wrap(implications, "confirmed", "implication")
    wrap(fast_path, "rules", "rules")
    wrap(fast_path, "bank", "answer_bank")
    wrap(fast_path, "fast_model", "fast_model")
    wrap(chat, "propose", "large_model")


def chat_app():
    global _APP
    if _APP is None:
        from app.main import app
        _APP = app
    return _APP


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", action="append", help="only this case id (repeatable)")
    parser.add_argument("--oracle", action="store_true", help="gold facts instead of a model")
    parser.add_argument("--no-fast", action="store_true", help="fast path off (big model only)")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--profile", choices=["api", "hybrid", "local"], help="override AI_PROFILE from .env")
    parser.add_argument("--chat", choices=["openai", "anthropic", "local"], help="override the big model provider")
    args = parser.parse_args()
    if args.profile:
        settings.ai_profile = args.profile
        settings.chat_provider = ""
    if args.chat:
        settings.chat_provider = args.chat
    cases = yaml.safe_load(CASES.read_text(encoding="utf-8"))["cases"]
    if args.case:
        cases = [case for case in cases if case["id"] in args.case]
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    settings.warmup_models = settings.speech_prepare = settings.speech_prewarm = False
    settings.debug_timing_console = False
    if args.no_fast or args.oracle:
        settings.fast_engine = False
    current_case: dict = {}
    if args.oracle:
        settings.mock_llm = False
        settings.chat_provider = "local"
        chat.chat_providers.configured = lambda: True
        chat.propose = lambda snapshot, text: chat.Proposal(action="save", facts=gold_facts(current_case, snapshot.question_id))
    watch_tiers()
    if not args.oracle:
        from app import chat_providers, model_switch
        from app.privacy_guard import ready_for
        external = settings.is_external("chat")
        print(f"big model: {chat_providers.describe()}{' (external: privacy filter on)' if external else ' (local)'}")
        if settings.fast_engine:
            installed = model_switch._local_models()
            have = settings.fast_llm_model in installed or f"{settings.fast_llm_model}:latest" in installed
            print(f"fast path: rules + answer bank + {settings.fast_llm_model or 'no small model'}"
                  f"{'' if have or not settings.fast_llm_model else '  (NOT installed in Ollama: run  ollama pull ' + settings.fast_llm_model + ')'}")
        if not chat_providers.configured() or not ready_for("chat"):
            why = ("the API key for " + settings.chat + " is empty in .env") if settings.chat != "local" else "the local model is not configured"
            if chat_providers.configured() and not ready_for("chat"):
                why = "the local privacy filter is not ready (needed for an external model)"
            print(f"\nThe big model is not available: {why}. Fix .env or use --profile local, then run again.")
            sys.exit(2)
    # Own timing log: the website server may hold logs/timing.jsonl open (Windows can't rotate it).
    settings.debug_log_path = f"logs/eval/{stamp}/timing.jsonl"
    settings.debug_timing_console = False
    # The runner's own answer log (fictional answers) for analysing the run afterwards.
    settings.session_log = True
    settings.session_log_dir = str(ROOT / "logs" / "eval" / stamp)

    print(f"{'case':5} {'target':>6} {'gold':>9} {'agent':>11}  {'ok':3} {'time':>6}  engines / differences")
    rows = []
    for case in cases:
        current_case.clear(); current_case.update(case)
        gold = gold_estimate(case)
        if args.verbose:
            print(f"\n{case['id']} {case['title']}")
        outcome = run_case(case, args.verbose)
        got = outcome["estimate"]
        agent_level = ("4+" if got and got["total_hours"] > 180 else str(got["official_level"])) if got else "-"
        target = str(case["target_level"])
        differences = []
        for question_id in case["answers"]:
            wanted = gold_facts(case, question_id)
            facts = (outcome["answers"].get(question_id) or {}).get("facts", {})
            if facts.get("ability") != wanted.ability:
                differences.append(f"{question_id}: {facts.get('ability')}≠{wanted.ability}")
        engine_counts = {name: outcome["engines"].count(name) for name in sorted(set(outcome["engines"]) - {None})}
        row = {"id": case["id"], "title": case["title"], "target": target, "gold_level": level_label(gold),
               "gold_hours": gold.total_hours, "agent_level": agent_level,
               "agent_hours": got["total_hours"] if got else None, "ok": agent_level == target,
               "seconds": outcome["seconds"], "engines": engine_counts, "differences": differences,
               "completed": outcome["completed"], "turns": outcome["turns"]}
        rows.append(row)
        flag = "✓" if row["ok"] else "✗"
        gold_note = "" if row["gold_level"] == target else "  (gold gives a different level: fix the case)"
        print(f"{case['id']:5} {target:>6} {gold.total_hours:5.0f}h/{row['gold_level']:<3} "
              f"{(str(round(row['agent_hours'])) + 'h') if got else '-':>6}/{agent_level:<4} {flag:3} {outcome['seconds']:5.0f}s  "
              f"{engine_counts} {'; '.join(differences)}{gold_note}")
    ok = sum(row["ok"] for row in rows)
    close = sum(1 for row in rows if row["agent_hours"] is not None and abs(row["agent_hours"] - row["gold_hours"]) <= 15)
    answered = [turn for row in rows for turn in row["turns"] if turn["question_id"]]
    print(f"\nlevel right: {ok}/{len(rows)} · hours within 15 h of gold: {close}/{len(rows)} · "
          f"median time per answer: {sorted(t['ms'] for t in answered)[len(answered) // 2] / 1000 if answered else 0:.1f}s")
    out = ROOT / "logs" / "eval" / f"report-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"mode": "oracle" if args.oracle else "no-fast" if args.no_fast else "engine",
                               "chat": settings.chat, "fast": settings.fast_engine, "fast_model": settings.fast_llm_model,
                               "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
