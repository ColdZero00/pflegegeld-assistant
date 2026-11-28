"""Offline reports accept old/new timing formats and never export discussion fields."""
import json
from pathlib import Path
from datetime import datetime, timezone


def modules(monkeypatch):
    directory = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(directory))
    import timing_report
    import analyse_sessions
    return timing_report, analyse_sessions


def test_report_handles_utc_legacy_logs_retries_and_incomplete_requests(monkeypatch, tmp_path, capsys):
    report, _ = modules(monkeypatch)
    path = tmp_path / "timing.jsonl"
    common = {"source": "server", "request_id": "12345678", "route": "/api/assessment/{id}/turn", "method": "POST"}
    client = {"source": "client", "ts": "2026-11-28T12:00:00+00:00", "page_id": "12345678", "event_id": "87654321",
              "type": "request", "name": "turn", "outcome": "ok", "durations": {"headers_residual_ms": 20}}
    entries = [{**common, "event": "request_start", "ts": "2026-11-28T12:00:00+00:00"},
               {**common, "event": "request_end", "ts": "2026-11-28T12:00:01+00:00", "status": 200,
                "total_ms": 1000, "steps": [], "notes": {"engine": "rules"}}, client, client,
               {**common, "event": "request_start", "request_id": "abcdef12", "ts": "2026-11-28T12:00:02+00:00"},
               {**common, "request_id": "87654321", "ts": "2026-11-28T12:00:03", "status": 200, "total_ms": 30}]
    path.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
    loaded = report.load([path], datetime(2026, 11, 27, tzinfo=timezone.utc))
    assert len(loaded) == 5
    report.report(loaded)
    output = capsys.readouterr().out
    assert "2 completed requests" in output and "1 browser events" in output
    assert "NO COMPLETION" in output and "abcdef12" in output
    assert "not pure network" in output
    assert "Never reached" not in report.diagnose({"outcome": "network_error"}, None)


def test_engine_analysis_selects_only_technical_columns(monkeypatch):
    _, engine = modules(monkeypatch)
    row = {"source": "server", "event": "request_end", "route": "/api/assessment/{id}/turn",
           "request_id": "12345678", "status": 200, "total_ms": 42, "notes": {
               "engine": "fast_model", "fast_model": "qwen3:1.7b", "chat_model": "qwen3:8b"},
           "steps": [{"name": "fast_model", "ms": 20}, {"name": "conversation_turn", "ms": 35}],
           "answer": "PRIVATE invented answer", "asked": "PRIVATE invented question", "facts": {"reason": "PRIVATE"}}
    rows = list(engine.answer_rows([row]))
    assert rows[0]["model"] == "qwen3:1.7b" and rows[0]["analysis_ms"] == 35
    assert "PRIVATE" not in json.dumps(rows)
    assert not {"answer", "asked", "facts", "reply", "question_id", "session_id"} & rows[0].keys()
    row["notes"]["stream_status"] = 503
    assert list(engine.answer_rows([row]))[0]["status"] == 503, "engine failure counts use the streamed application status"


def test_stream_failure_is_identified_despite_successful_http_headers(monkeypatch):
    report, _ = modules(monkeypatch)
    server = {"status": 200, "total_ms": 2000, "notes": {"stream_status": 503, "stream_failure": "ai_unavailable"}}
    assert "streamed answer failed with application status 503" in report.diagnose({"outcome": "http_error"}, server)
