"""Summarise the OPT-IN answer logs (logs/sessions/*.jsonl, SESSION_LOG=true) to improve the fast path.

(Timing-only logs are summarised by scripts/analyse_sessions.py.)

Shows per engine (rules, fast_model, large_model) how many answers it handled and how long they
took, and lists the answers that still needed the big model, grouped by question: those are the
candidates for new rules or examples for the small model.

    python scripts/analyse_answers.py                 # all sessions
    python scripts/analyse_answers.py --last 3        # the three newest sessions
    python scripts/analyse_answers.py --csv answers.csv   # every answer as a table
"""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]


def load(directory: Path, last: int | None):
    files = sorted(directory.glob("*.jsonl"))
    if last:
        files = files[-last:]
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            event["session_file"] = file.name
            yield event


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", default=str(ROOT / "logs" / "sessions"))
    parser.add_argument("--last", type=int)
    parser.add_argument("--csv")
    args = parser.parse_args()
    turns = [event for event in load(Path(args.dir), args.last)
             if event.get("event") == "turn" and event.get("question_id")]
    if not turns:
        print("No answers logged yet.")
        return
    by_engine = defaultdict(list)
    for turn in turns:
        by_engine[turn.get("engine") or "unknown"].append(turn.get("ms") or 0)
    print(f"{len(turns)} answers in {len({t['session_file'] for t in turns})} sessions\n")
    print(f"{'engine':28} {'answers':>8} {'share':>7} {'median s':>9} {'max s':>7}")
    for engine, times in sorted(by_engine.items(), key=lambda item: -len(item[1])):
        print(f"{engine:28} {len(times):8} {len(times) / len(turns):7.0%} {median(times) / 1000:9.1f} {max(times) / 1000:7.1f}")
    slow = defaultdict(list)
    for turn in turns:
        if (turn.get("engine") or "large_model") == "large_model":
            slow[turn["question_id"]].append(turn)
    if slow:
        print("\nAnswers that needed the big model (ideas for rules / small-model examples):")
        for question_id, items in sorted(slow.items()):
            print(f"\n  {question_id} ({len(items)})")
            for turn in items[:8]:
                facts = {k: v for k, v in (turn.get("facts") or {}).items() if k in ("ability", "frequency", "physical_help", "guidance", "supervision")}
                print(f"    {turn.get('ms', 0) / 1000:5.1f} s  “{(turn.get('answer') or '')[:90]}”  -> {facts}")
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["session", "ts", "question_id", "engine", "model", "ms", "asked", "answer", "status", "facts", "reply"])
            for turn in turns:
                writer.writerow([turn["session_file"], turn.get("ts"), turn.get("question_id"), turn.get("engine"), turn.get("model"),
                                 turn.get("ms"), turn.get("asked"), turn.get("answer"), turn.get("status"),
                                 json.dumps(turn.get("facts"), ensure_ascii=False), turn.get("reply")])
        print(f"\nWrote {args.csv}")


if __name__ == "__main__":
    main()
