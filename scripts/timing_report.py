"""Summarise logs/timing.jsonl: where time goes, and where requests fail.

Usage (from the repository root):
    python scripts/timing_report.py                 # whole log
    python scripts/timing_report.py --since 30      # last 30 minutes
    python scripts/timing_report.py --log path/to/timing.jsonl --failures 30

Standard library only. The log is content-free (see backend/app/debug_log.py).
"""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]


def load(paths: list[Path], since: datetime | None) -> list[dict]:
    entries = []
    for path in paths:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if since and datetime.fromisoformat(entry.get("ts", "1970-01-01T00:00:00")) < since:
                continue
            entries.append(entry)
    return sorted(entries, key=lambda item: item.get("ts", ""))


def fmt(ms: float | None) -> str:
    if ms is None:
        return "-"
    return f"{ms / 1000:.1f}s" if ms >= 1000 else f"{ms:.0f}ms"


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(share * (len(ordered) - 1))))]


def stats_row(label: str, values: list[float], width: int = 34) -> str:
    return (f"  {label:<{width}} n={len(values):<4} median={fmt(statistics.median(values)):>7} "
            f"p90={fmt(percentile(values, .9)):>7} max={fmt(max(values)):>7}")


def report(entries: list[dict], failure_limit: int):
    server = [entry for entry in entries if entry.get("source") == "server"]
    client = [entry for entry in entries if entry.get("source") == "client"]
    by_client_id = {entry["client_request_id"]: entry for entry in server if entry.get("client_request_id")}
    print(f"{len(server)} server requests, {len(client)} browser events\n")

    interactions = defaultdict(lambda: defaultdict(list))
    for event in client:
        if event.get("type") == "interaction" and str(event.get("outcome", "")).startswith("ok"):
            for key, value in event.get("durations", {}).items():
                interactions[event["name"]][key].append(value)
    if interactions:
        print("WHAT THE USER WAITS FOR (browser, successful exchanges)")
        print("  recorded = speaking time, reply_received = upload + server + download,")
        print("  voice_start = preparing the spoken reply (ElevenLabs + decode)")
        for name, durations in interactions.items():
            print(f" {name}")
            for key, values in durations.items():
                print(stats_row(key.removesuffix("_ms"), values))
        print()

    routes = defaultdict(list)
    steps = defaultdict(lambda: defaultdict(list))
    failed_steps = defaultdict(lambda: defaultdict(int))
    for entry in server:
        route = f"{entry['method']} {entry['route']}"
        routes[route].append(entry)
        totals = defaultdict(float)
        for step in entry.get("steps", []):
            totals[step["name"]] += step["ms"]
            if step.get("failed"):
                failed_steps[route][f"{step['name']} ({step.get('reason') or step.get('status_code') or step.get('error')})"] += 1
        for name, total in totals.items():
            steps[route][name].append(total)
    if routes:
        print("SERVER TIME PER ENDPOINT AND STEP")
        for route, items in sorted(routes.items(), key=lambda pair: -statistics.median(e["total_ms"] for e in pair[1])):
            errors = sum(1 for item in items if item["status"] >= 400)
            print(f" {route}   ({errors} of {len(items)} failed)")
            print(stats_row("total", [item["total_ms"] for item in items]))
            for name, values in sorted(steps[route].items(), key=lambda pair: -statistics.median(pair[1])):
                print(stats_row(name, values))
            for name, count in failed_steps[route].items():
                print(f"    failed step: {name} x{count}")
        print()

    request_events = [event for event in client if event.get("type") == "request" and event.get("outcome") == "ok"
                      and event.get("durations")]
    network = defaultdict(list)
    for event in request_events:
        if "network_ms" in event["durations"]:
            network[event["name"]].append(event["durations"]["network_ms"])
    if network:
        print("NETWORK / TUNNEL OVERHEAD (browser wait minus server time, successful requests)")
        for name, values in network.items():
            print(stats_row(name, values))
        print()

    failures = [event for event in client if event.get("type") == "request" and event.get("outcome") in {"network_error", "body_failed", "http_error"}]
    if failures:
        print(f"FAILED REQUESTS (last {failure_limit}) - browser view matched with server log")
        for event in failures[-failure_limit:]:
            waited = event.get("durations", {}).get("request_ms")
            print(f" {event.get('ts')} {event['name']} -> {event.get('status', event.get('outcome'))} after {fmt(waited)}"
                  f" (online={event.get('online')}, net={event.get('connection', '?')}) #{event.get('client_request_id')}")
            print(f"    -> {diagnose(event, by_client_id.get(event.get('client_request_id')))}")
        print()

    offline = [event for event in client if event.get("name") in {"browser_offline", "browser_online"}]
    if offline:
        print("BROWSER CONNECTIVITY CHANGES")
        for event in offline[-10:]:
            print(f" {event.get('ts')} {event['name']}")


def diagnose(event: dict, server: dict | None) -> str:
    waited = event.get("durations", {}).get("request_ms", 0)
    status = event.get("status")
    if server is None:
        if status and 520 <= status <= 530:
            return f"Cloudflare answered {status}; the request never reached the backend (tunnel or backend down)."
        if status in (502, 504):
            return f"Proxy answered {status} without reaching the backend."
        if event.get("outcome") == "network_error":
            return ("Never reached the server: connection failed in the browser, Wi-Fi/mobile network "
                    "or the tunnel (or the server log is from another run).")
        return "No matching server entry."
    steps = ", ".join(f"{step['name']} {fmt(step['ms'])}{' FAILED' if step.get('failed') else ''}"
                      for step in server.get("steps", []))
    summary = f"server: {server['status']} after {fmt(server['total_ms'])} [{steps}]"
    if server["status"] == 499:
        failed = next((step["name"] for step in server.get("steps", []) if step.get("failed")), "unknown step")
        return f"{summary}. The browser disconnected while the server was at '{failed}'."
    if event.get("outcome") in {"network_error", "body_failed"} and server["status"] < 400:
        hint = " Over ~100s: Cloudflare's response timeout (524) is the likely cause." if waited >= 95000 else ""
        return f"{summary}. The server finished, but the response was lost on the way back.{hint}"
    if status and 520 <= status <= 530:
        return f"{summary}. Cloudflare gave up waiting ({status}); the server was too slow for the tunnel."
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", type=Path, default=ROOT / "logs" / "timing.jsonl")
    parser.add_argument("--since", type=float, help="only the last N minutes")
    parser.add_argument("--failures", type=int, default=15, help="how many failed requests to list")
    args = parser.parse_args()
    paths = sorted(args.log.parent.glob(args.log.name + ".*"), reverse=True) + [args.log]
    since = datetime.now() - timedelta(minutes=args.since) if args.since else None
    entries = load(paths, since)
    if not entries:
        print(f"No entries in {args.log}. Start the server, use the app, then run this again.")
        return
    report(entries, args.failures)


if __name__ == "__main__":
    main()
