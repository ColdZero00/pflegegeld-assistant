"""Read content-free timings, including background work and incomplete requests.

    python scripts/timing_report.py --since 30
    python scripts/timing_report.py --trace <interaction-or-request-id>
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
        # Legacy logs used the server's local timezone without an offset.
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)


def load(paths, since=None):
    entries, seen = [], set()
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict) or since and timestamp(entry.get("ts")) < since.astimezone(timezone.utc):
                    continue
                # Retried browser batches retain event_id. Count them once.
                event_id = (entry.get("page_id"), entry.get("event_id"))
                if event_id[1]:
                    if event_id in seen:
                        continue
                    seen.add(event_id)
                entries.append(entry)
    return sorted(entries, key=lambda e: timestamp(e.get("ts")))


def fmt(ms):
    if ms is None:
        return "-"
    return f"{ms / 1000:.2f}s" if ms >= 1000 else f"{ms:.1f}ms"


def stats_row(label, values):
    ordered = sorted(values)
    p90 = ordered[min(len(ordered) - 1, round(.9 * (len(ordered) - 1)))]
    return f"  {label:<39} n={len(values):<4} median={fmt(statistics.median(values)):>9} p90={fmt(p90):>9} max={fmt(max(values)):>9}"


def completed(entry):
    return entry.get("event") in {"request_end", "work_end"} or (
        entry.get("event") is None and entry.get("source") == "server" and "total_ms" in entry)


def diagnose(event, server):
    if server is None:
        return "No matching completion. Connection loss, an in-flight request, restart, disabled logging or rotation are possible."
    summary = f"server status {server['status']} after {fmt(server['total_ms'])}"
    stream_status = server.get("notes", {}).get("stream_status")
    if isinstance(stream_status, int) and stream_status >= 400:
        return summary + f"; the streamed answer failed with application status {stream_status}."
    if server["status"] == 499:
        return summary + "; cancellation/disconnection was observed. Its physical cause is unknown."
    if event.get("outcome") in {"network_error", "body_failed", "parse_failed"} and server["status"] < 400:
        return summary + "; backend completed, but the browser did not consume a usable response. Delivery is not proven."
    if 520 <= (event.get("status") or 0) <= 530:
        return summary + "; Cloudflare reported an error. This does not identify a specific network hop or prove a timeout."
    return summary


def report(entries, failure_limit=15):
    ends = [e for e in entries if completed(e)]
    server = [e for e in ends if e["source"] == "server"]
    background = [e for e in ends if e["source"] == "background"]
    client = [e for e in entries if e.get("source") == "client"]
    by_client = {e["client_request_id"]: e for e in server if e.get("client_request_id")}
    print(f"{len(server)} completed requests, {len(background)} background jobs, {len(client)} browser events")
    print("Durations are monotonic. Nested/overlapping spans must not be added together.\n")

    phases = defaultdict(list)
    outcomes = Counter()
    for event in client:
        if event.get("type") == "interaction":
            outcomes[(event["name"], event.get("outcome", "unknown"))] += 1
        for key, value in event.get("durations", {}).items():
            purpose = f"[{event['purpose']}]" if event.get("purpose") else ""
            phases[f"{event.get('type')}/{event['name']}{purpose} {key}"].append(value)
    if phases:
        print("BROWSER: navigation, capture, requests, decoding, playback and exchanges (including failures)")
        for label, values in sorted(phases.items()):
            print(stats_row(label, values))
        print("  headers_residual_ms mixes network/proxy/browser delay until headers; it is not pure network time.")
        print("  body_ms excludes JSON parsing; resource_* are browser transport observations when available.\n")
        print("  Audio streaming: transcript_received_ms ends at recognized text; reply_received_ms then measures answer processing.")
        print("  Its body_ms includes server processing after headers; use backend spans to separate it from transport.\n")
    if outcomes:
        print("EXCHANGE OUTCOMES")
        for (name, outcome), count in sorted(outcomes.items()):
            print(f"  {name}: {outcome} x{count}")
        print()

    groups = defaultdict(list)
    for entry in ends:
        notes = entry.get("notes", {})
        engine = notes.get("engine", "-")
        model = engine if engine == "answer_bank" else "rules" if engine in {"rules", "local_rules"} else notes.get("fast_model" if engine == "fast_model" else "chat_model", "?")
        profile = f"engine={engine} chat={notes.get('chat_provider', '?')}/{model} tts={notes.get('tts_provider', '?')} purpose={notes.get('purpose', '-')}"
        cache = notes.get("speech_cache", "-") + "/" + notes.get("cache_layer", "-")
        groups[(entry["source"], entry["method"], entry["route"], profile, cache)].append(entry)
    for (source, method, route, profile, cache), items in sorted(groups.items()):
        print(f"{source.upper()} {method} {route} [{profile}; cache={cache}]")
        metrics = defaultdict(list)
        for entry in items:
            metrics["total_ms"].append(entry["total_ms"])
            totals = defaultdict(float)
            for step in entry.get("steps", []):
                totals[step["name"]] += step["ms"]
            for name, value in totals.items():
                metrics[name].append(value)
            marks = entry.get("marks", {})
            if "response_body_sent" in marks and "response_headers" in marks:
                metrics["response_send_ms"].append(marks["response_body_sent"] - marks["response_headers"])
            if "response_render_start" in marks and "response_ready" in marks:
                metrics["response_prepare_ms"].append(max(0, marks["response_render_start"] - marks["response_ready"]))
        for name, values in sorted(metrics.items()):
            print(stats_row(name, values))
        print()

    # Immediate metric events preserve repeated calls/attempts, even after the parent completed.
    numbers = defaultdict(list)
    for entry in entries:
        if entry.get("event") == "metrics" or completed(entry) and entry.get("event") is None:
            for key, value in entry.get("notes", {}).items():
                if type(value) in (int, float):
                    notes = entry.get("notes", {})
                    label = f"{notes.get('usage_provider', 'pipeline')}/{notes.get('usage_model', '-')} {key}"
                    numbers[label].append(value)
    if numbers:
        print("PROVIDER / QUEUE METRICS (token/byte/character counts are counts, not milliseconds)")
        for key, values in sorted(numbers.items()):
            if key.endswith("_ms"):
                print(stats_row(key, values))
            else:
                print(f"  {key}: n={len(values)} median={statistics.median(values):.2f} max={max(values):.2f}")
        print()

    starts = {e["request_id"]: e for e in entries if e.get("event") in {"request_start", "work_start"}}
    finished = {e["request_id"] for e in ends}
    unfinished = {key: e for key, e in starts.items() if key not in finished}
    if unfinished:
        print("NO COMPLETION IN THIS LOG WINDOW (in flight, crash, disabled logging or rotation)")
        ended_spans = {e.get("span_id") for e in entries if e.get("event") == "span_end"}
        for key, entry in unfinished.items():
            open_spans = [e["name"] for e in entries if e.get("request_id") == key and
                          e.get("event") == "span_start" and e.get("span_id") not in ended_spans]
            print(f"  #{key} {entry['route']} open={','.join(open_spans) or 'none'}")
        print()

    failures = [e for e in client if e.get("type") == "request" and
                e.get("outcome") in {"network_error", "body_failed", "parse_failed", "http_error", "aborted"}]
    if failures:
        print("FAILED REQUESTS")
        for event in failures[-failure_limit:]:
            print(f"  {event['name']} #{event.get('client_request_id')} {event.get('outcome')} after "
                  f"{fmt(event.get('durations', {}).get('request_ms'))}: {diagnose(event, by_client.get(event.get('client_request_id')))}")
    dropped = sum(e.get("dropped_events", 0) + e.get("counts", {}).get("dropped_events", 0) +
                  e.get("counts", {}).get("rejected_events", 0) for e in entries)
    if dropped:
        print(f"\nTelemetry delivery losses/rejections reported: {dropped}")


def trace_view(entries, identifier):
    linked = {identifier}
    fields = ("request_id", "parent_request_id", "client_request_id", "interaction_id")
    # Follow parent/child work and the prepared speech that a request joined.
    changed = True
    while changed:
        changed = False
        for entry in entries:
            ids = {entry.get(key) for key in fields} | {entry.get("notes", {}).get("prepared_work_id")}
            ids.discard(None)
            if ids & linked and not ids <= linked:
                linked.update(ids)
                changed = True
    print("TRACE: ts is server observation/receipt time; client at_ms uses its own time_origin_ms.")
    for entry in entries:
        if identifier != entry.get("page_id") and not any(entry.get(key) in linked for key in fields):
            continue
        name = entry.get("name") or entry.get("route", "")
        duration = entry.get("ms", entry.get("total_ms", entry.get("durations", {}).get("request_ms")))
        offset = entry.get("at_ms", entry.get("start_ms"))
        print(f"{entry.get('ts')} {entry.get('source')} {entry.get('event', entry.get('type'))} "
              f"{name} #{entry.get('request_id', entry.get('client_request_id', ''))} offset={fmt(offset)} "
              f"duration={fmt(duration)} {entry.get('outcome', '')}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", type=Path, default=ROOT / "logs" / "timing.jsonl")
    parser.add_argument("--since", type=float, help="last N minutes")
    parser.add_argument("--failures", type=int, default=15)
    parser.add_argument("--trace", help="request, interaction, page or preparation id")
    args = parser.parse_args()
    paths = sorted(args.log.parent.glob(args.log.name + ".*"), reverse=True) + [args.log]
    since = datetime.now(timezone.utc) - timedelta(minutes=args.since) if args.since else None
    entries = load(paths, since)
    if not entries:
        print(f"No timing entries in {args.log}.")
    elif args.trace:
        trace_view(entries, args.trace)
    else:
        report(entries, args.failures)


if __name__ == "__main__":
    main()
