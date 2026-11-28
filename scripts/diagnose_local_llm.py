"""Check the local chat model end to end with one fictional answer.

Usage (repo root):  backend\\.venv\\Scripts\\python.exe scripts/diagnose_local_llm.py [--model qwen3:8b]
Prints: Ollama status, installed models, time per call, the raw tool arguments and whether
the backend accepts them. Uses only fictional text; nothing is stored.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402

from app.config import settings  # noqa: E402

ANSWER = "Meine Mutter braucht jeden Morgen Hilfe beim Anziehen, weil ihre Finger steif sind. Ich helfe ihr mit den Knöpfen."


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    parser.add_argument("--question", default="dressing", help="question id, e.g. body_care")
    parser.add_argument("--answer", default=ANSWER)
    args = parser.parse_args()
    settings.ai_profile = "local"
    settings.chat_provider = "local"
    if args.model:
        settings.local_llm_model = args.model
    base = settings.local_llm_base_url.rstrip("/")
    print(f"Base URL: {base}   model: {settings.local_llm_model}")
    try:
        version = httpx.get(base.replace("/v1", "") + "/api/version", timeout=5).json()
        tags = httpx.get(base.replace("/v1", "") + "/api/tags", timeout=5).json()
        print("Ollama:", version, "| models:", [m["name"] for m in tags.get("models", [])])
    except Exception as error:  # noqa: BLE001
        print("Ollama is NOT reachable:", type(error).__name__, error)
        return 1

    from app import assessment, chat_providers, conversation
    from app.assessment_models import Subject
    store = assessment.AssessmentStore()
    created = store.create("de")
    snapshot = store.choose_subject(created.session.id, created.access_token, 0, "subject",
                                    Subject(kind="other", relation="mother"), True)
    session = store._sessions[created.session.id]
    for section_index, section in enumerate(assessment.SECTIONS):
        for question_index, item in enumerate(section.questions):
            if item.id == args.question:
                session.section_index, session.question_index = section_index, question_index
    snapshot = store.get(created.session.id, created.access_token)
    question = assessment.QUESTIONS[snapshot.question_id]
    context = {"phase": snapshot.phase, "lang": snapshot.lang, "question": question.model_dump(),
               "subject": {"about": "another person", "phrase": "Ihre Mutter", "relation": "mother"},
               "interview_state": snapshot.interview_state, "clarifications_remaining": 1,
               "active_prompt": conversation.current_question(snapshot),
               "plain_explanation": conversation.plain_explanation(snapshot),
               "next_topic_if_complete": conversation._next_topic(snapshot),
               "missing_fields": snapshot.missing_fields, "next_observation": conversation.next_observation(snapshot),
               "known_facts": "{}"}
    tool = {"name": "record_interview_turn", "description": "Extract supported observations. The server controls questions and transitions.",
            "parameters": conversation.tool_schema()}
    for attempt in (1, 2):
        start = time.perf_counter()
        try:
            raw = chat_providers.call_tool(conversation.INSTRUCTIONS,
                                           "CONTEXT\n" + json.dumps(context, ensure_ascii=False) + "\nUSER ANSWER\n" + args.answer, tool)
            seconds = time.perf_counter() - start
            print(f"\nAttempt {attempt}: {seconds:.1f} s\nRaw arguments:\n{raw[:2000]}")
            try:
                proposal = conversation._parse_proposal(raw)
                print("Backend ACCEPTS it:", proposal.action, "|", proposal.facts.model_dump(exclude_none=True))
            except Exception as error:  # noqa: BLE001
                print("Backend REJECTS it:", type(error).__name__, str(error)[:1500])
        except httpx.HTTPStatusError as error:
            print(f"\nAttempt {attempt}: HTTP {error.response.status_code}: {error.response.text[:1500]}")
        except Exception:  # noqa: BLE001
            print(f"\nAttempt {attempt}: failed after {time.perf_counter() - start:.1f} s")
            traceback.print_exc()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
