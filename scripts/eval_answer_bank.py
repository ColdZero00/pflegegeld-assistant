"""Check the answer bank: leave-one-out accuracy and answers that must NOT be decided instantly.

Leave-one-out: each phrasing is removed and matched against the rest. A match must give the same
facts as its own entry (precision); coverage is how many phrasings find a match at all. The tricky
list holds answers that look similar but mean something else; none of them may match.

    python scripts/eval_answer_bank.py             # summary
    python scripts/eval_answer_bank.py --verbose   # every wrong or missing match
    python scripts/eval_answer_bank.py --model qwen3:1.7b --sample 60   # small model vs. the bank (needs Ollama)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import answer_bank as bank  # noqa: E402
from app.assessment_models import Subject  # noqa: E402

TRICKY = [  # (question, focus, lang, person, answer) that must go to a model
    ("dressing", "ability", "de", "other", "Sie zieht sich allein an, nur die Knöpfe nicht."),
    ("dressing", "ability", "de", "other", "Früher hat sie sich allein angezogen."),
    ("dressing", "ability", "en", "other", "She gets dressed on her own, except for her shoes."),
    ("dressing", "ability", "en", "self", "I used to dress myself."),
    ("body_care", "ability", "de", "other", "Sie duscht allein, aber ich bin immer dabei."),
    ("moving_inside", "ability", "de", "self", "Ich bewege mich in der Wohnung nicht ohne Hilfe."),
    ("moving_inside", "ability", "en", "other", "She can't walk around the flat on her own."),
    ("medication", "ability", "de", "other", "Ihre Tabletten nimmt sie nicht selbst."),
    ("supervision", "ability", "en", "other", "She can't stay alone just fine, she needs someone."),
    ("toilet", "ability", "de", "other", "Sie geht nicht allein auf die Toilette."),
    ("*", "frequency", "de", "other", "Jeden Tag, aber nur wenn es ihr schlecht geht."),
    ("*", "diagnosed_dementia", "de", "other", "Nein, aber der Arzt vermutet es."),
]


def snapshot_for(question, focus, lang, person):
    from types import SimpleNamespace
    subject = Subject(kind="self") if person == "self" else Subject(kind="other", relation="mother")
    return SimpleNamespace(phase="interview", question_id=None if question == "*" else question, subject_check=False,
                           missing_fields=[focus], lang=lang, subject=subject)


def evaluate_model(model: str, sample: int, verbose: bool):
    """Run the small model on bank phrasings (each without itself as an example) and compare the facts."""
    import random
    import time
    from app import assessment, fast_path
    from app.config import settings
    settings.fast_engine, settings.fast_llm_model = True, model
    examples = [example for example in bank.load() if example.focus in ("ability", "help_type")]
    random.Random(7).shuffle(examples)
    examples = examples[:sample]
    store = assessment.AssessmentStore(max_sessions=10_000)
    keys = ("ability", "physical_help", "guidance", "supervision")
    right = unclear = 0
    times = []
    for example in examples:
        created = store.create(example.lang)
        subject = Subject(kind="self") if example.person == "self" else Subject(kind="other", relation="mother")
        question = example.question_id if example.question_id != "*" else "dressing"
        snap = store.get(created.session.id, created.access_token).model_copy(update={
            "phase": "interview", "question_id": question, "missing_fields": [example.focus], "subject": subject})
        everything = bank.load()
        bank.load = lambda path=None, rest=tuple(other for other in everything if other.text != example.text): rest
        started = time.monotonic()
        try:
            result = fast_path.fast_model(snap, example.text, None)
        finally:
            bank.load = lambda path=None, everything=everything: everything
        times.append(time.monotonic() - started)
        if result is None:
            unclear += 1
            if verbose:
                print(f"  unclear  “{example.text}”")
            continue
        got = result.facts.model_dump(exclude_none=True)
        wanted = {key: value for key, value in example.facts.items() if key in keys}
        ok = all(got.get(key) == value for key, value in wanted.items())
        right += ok
        if verbose and not ok:
            print(f"  WRONG    “{example.text}” wanted {wanted} got { {k: got.get(k) for k in keys if k in got} }")
    decided = len(examples) - unclear
    times.sort()
    print(f"{model}: {len(examples)} answers · decided {decided} ({decided / len(examples):.0%}) · "
          f"right {right} of {decided} ({right / max(1, decided):.0%}) · unclear -> big model {unclear} · "
          f"median {times[len(times) // 2]:.1f} s, slowest {times[-1]:.1f} s")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--model", help="also test this small Ollama model against the bank")
    parser.add_argument("--sample", type=int, default=60)
    args = parser.parse_args()
    if args.model:
        evaluate_model(args.model, args.sample, args.verbose)
        return
    examples = bank.load()
    matched = correct = 0
    problems = []
    for example in examples:
        rest = tuple(other for other in examples if other.text != example.text or other.question_id != example.question_id)
        original = bank.load
        bank.load = lambda path=None, rest=rest: rest
        try:
            snap = snapshot_for(example.question_id, example.focus, example.lang, example.person)
            if example.question_id == "*":
                snap.question_id = "dressing"
            found = bank.match(snap, example.text)
        finally:
            bank.load = original
        if found:
            matched += 1
            if found[0].facts == example.facts:
                correct += 1
            else:
                problems.append(f"WRONG  {example.question_id}/{example.focus} “{example.text}” -> “{found[0].text}” {found[0].facts}")
        elif args.verbose:
            problems.append(f"miss   {example.question_id}/{example.focus} “{example.text}”")
    print(f"{len(examples)} phrasings · leave-one-out: {matched} matched ({matched / len(examples):.0%}), "
          f"{correct} with the right facts ({correct / max(1, matched):.0%} precision)")
    false = []
    for question, focus, lang, person, answer in TRICKY:
        snap = snapshot_for(question, focus, lang, person)
        if question == "*":
            snap.question_id = "dressing"
        found = bank.match(snap, answer)
        if found:
            false.append(f"TRICKY “{answer}” matched “{found[0].text}” {found[0].facts}")
    print(f"tricky answers: {len(TRICKY) - len(false)} of {len(TRICKY)} correctly left to a model")
    for line in problems + false:
        print(" ", line)
    sys.exit(1 if false or any(line.startswith("WRONG") for line in problems) else 0)


if __name__ == "__main__":
    main()
