"""Compare answer-engine tiers using timing metadata only. Never reads discussion logs.

    python scripts/analyse_sessions.py --since 30
    python scripts/analyse_sessions.py --last 20 --csv timings.csv
"""
import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from timing_report import ROOT, completed, load


def answer_rows(entries):
    for event in entries:
        if event.get("source") != "server" or not completed(event) or event.get("route") not in {
                "/api/assessment/{id}/turn", "/api/assessment/{id}/audio-turn"}:
            continue
        notes = event.get("notes", {})
        engine = notes.get("engine", "unknown")
        model = engine if engine == "answer_bank" else "rules" if engine in {"rules", "local_rules"} else notes.get(
            "fast_model" if engine == "fast_model" else "chat_model", "unknown")
        steps = defaultdict(float)
        for step in event.get("steps", []):
            steps[step["name"]] += step["ms"]
        yield {"ts": event.get("ts"), "request_id": event.get("request_id"), "engine": engine, "model": model,
               "status": notes.get("stream_status", event.get("status")), "request_ms": event["total_ms"],
               "analysis_ms": steps.get("conversation_turn", steps.get("conversation", event["total_ms"])),
               "rules_ms": steps.get("fast_rules", 0), "fast_model_ms": steps.get("fast_model", 0),
               "answer_bank_ms": steps.get("answer_bank", 0),
               "large_model_ms": steps.get("openai", 0) + steps.get("chat_local", 0) + steps.get("chat_anthropic", 0)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", type=Path, default=ROOT / "logs" / "timing.jsonl")
    parser.add_argument("--last", type=int, help="latest N completed answer requests (not user sessions)")
    parser.add_argument("--since", type=float, help="last N minutes")
    parser.add_argument("--csv", type=Path, help="export technical timing columns only")
    args = parser.parse_args()
    paths = sorted(args.log.parent.glob(args.log.name + ".*"), reverse=True) + [args.log]
    since = datetime.now(timezone.utc) - timedelta(minutes=args.since) if args.since else None
    rows = list(answer_rows(load(paths, since)))
    if args.last:
        rows = rows[-args.last:]
    if not rows:
        print("No answer timings recorded.")
        return
    groups = defaultdict(list)
    for row in rows:
        groups[(row["engine"], row["model"])].append(row)
    print("Engine selection and analysis duration (no answers or facts are retained)")
    for (engine, model), items in sorted(groups.items()):
        times = [item["analysis_ms"] for item in items]
        failures = sum((item["status"] or 500) >= 400 for item in items)
        print(f"{engine:15} {model:24} n={len(items):4} share={len(items)/len(rows):.0%} "
              f"median={median(times)/1000:.3f}s max={max(times)/1000:.3f}s failures={failures}")
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"Wrote content-free timing columns to {args.csv}")


if __name__ == "__main__":
    main()
