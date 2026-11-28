"""Bounded, asynchronous, content-free telemetry. DEBUG_TIMING is the master switch.

Spans are written independently of request completion, including background work.
Only technical metadata is accepted; never pass text, audio, credentials or bodies.
"""
from contextlib import contextmanager
import contextvars
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
import math
from pathlib import Path
import queue
import re
import secrets
import threading
import time

from .config import REPO_ROOT, settings

_trace = contextvars.ContextVar("debug_trace", default=None)
_span = contextvars.ContextVar("debug_span", default=None)
SAFE_ID = re.compile(r"^[a-f0-9]{8,32}$")
_CODE = re.compile(r"^[A-Za-z0-9_.:/-]{1,100}$")
_queue = queue.Queue(maxsize=4096)
_worker = None
_worker_lock = threading.Lock()
_enqueue_lock = threading.Lock()
_logger = None
_logger_path = None
_dropped = 0

# Explicit keys stop accidental logging of arbitrary patient-derived fields.
_NUMBERS = frozenset("""audio_bytes audio_seconds speech_seconds speech_audio_seconds speech_characters
 elevenlabs_connect_ms elevenlabs_first_audio_ms elevenlabs_total_ms elevenlabs_after_send_ms
 elevenlabs_last_audio_ms elevenlabs_chunks chat_attempts attempt prompt_tokens completion_tokens
 openai_prompt_tokens openai_completion_tokens ollama_load_ms ollama_prompt_ms ollama_eval_ms
 ollama_total_ms ollama_prompt_tokens ollama_completion_tokens queued_ms input_characters
 output_characters response_bytes answer_bank_score stream_status""".split())
_CODES = frozenset("""profile chat_provider chat_model stt_provider stt_device tts_provider tts_model
 engine fast_model fast_model_failed usage_model usage_provider
 privacy_device speech_cache cache_layer prepared_work_id chat_failure fsm_event
 bridge_dropped purpose stream_failure""".split())


def enabled():
    return settings.debug_timing


def active():
    return enabled() and _trace.get() is not None


def clock():
    return time.perf_counter() if active() else 0.0


def new_id():
    return secrets.token_hex(8)


def _log_path():
    path = Path(settings.debug_log_path or "logs/timing.jsonl")
    return path if path.is_absolute() else REPO_ROOT / path


def _get_logger(path):
    global _logger, _logger_path
    if _logger is None or path != _logger_path:
        logger = logging.getLogger("pflegegeld.timing")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        _logger, _logger_path = logger, path
    return _logger


def _consume():
    while True:
        path, entry, console = _queue.get()
        try:
            _get_logger(path).info(json.dumps(entry, ensure_ascii=True, separators=(",", ":"), allow_nan=False))
            if console and entry.get("event") in {"request_end", "work_end"}:
                print(_console_line(entry), flush=True)
        except Exception:
            pass  # Disk/console failures must never break an interview.
        finally:
            _queue.task_done()


def write(entry):
    """Enqueue a metadata-only snapshot; never wait for disk or serialize on the request thread."""
    global _worker, _dropped
    if not enabled():
        return
    if _worker is None:
        with _worker_lock:
            if _worker is None:
                _worker = threading.Thread(target=_consume, name="timing-log", daemon=True)
                _worker.start()
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **entry}
    with _enqueue_lock:
        if _dropped:
            record["dropped_events"] = _dropped
        try:
            _queue.put_nowait((_log_path(), record, settings.debug_timing_console))
        except queue.Full:
            _dropped += 1
        else:
            _dropped = 0


def flush(timeout=2.0):
    """Shutdown/test helper; requests never call this."""
    if not _queue.unfinished_tasks:
        return True
    deadline = time.monotonic() + timeout
    while _queue.unfinished_tasks and time.monotonic() < deadline:
        time.sleep(.005)
    return not _queue.unfinished_tasks


def _console_line(entry):
    steps = " ".join(f"{s['name']}={s['ms']:.0f}ms{'!' if s.get('failed') else ''}" for s in entry.get("steps", []))
    return (f"[timing] {entry.get('method', 'WORK')} {entry['route']} -> {entry.get('status', entry.get('outcome'))} "
            f"in {entry['total_ms']:.0f}ms #{entry['request_id']} {steps}").rstrip()


def route_template(path):
    # Never fall back to recording an arbitrary URL or path segment.
    if path in {"/", "/index.html", "/dev", "/dev/"}:
        return "/dev" if path.startswith("/dev") else "/"
    if path.startswith("/assets/"):
        return "/assets/{asset}"
    if path in {"/api/health", "/api/assessment/config", "/api/assessment/start", "/api/debug/models"}:
        return path
    match = re.fullmatch(r"/api/assessment/[^/]+(?:/(ready|turn|audio-turn|answer|unknown|skip|language|confirm-section|repeat-section|estimate|report|speech))?", path)
    if match:
        return "/api/assessment/{id}" + ("/" + match[1] if match[1] else "")
    return "/api/other" if path.startswith("/api/") else "/static"


def metadata():
    return dict(profile=settings.ai_profile, chat_provider=settings.chat,
                fast_model=settings.fast_llm_model,
                chat_model={"openai": settings.interview_model, "anthropic": settings.anthropic_chat_model,
                            "local": settings.local_llm_model}[settings.chat],
                stt_provider=settings.stt, stt_device=settings.speech_device, tts_provider=settings.tts,
                tts_model={"elevenlabs": settings.elevenlabs_model, "openai": settings.openai_tts_model,
                           "piper": "piper", "browser": "browser"}[settings.tts], privacy_device=settings.privacy_filter_device)


class Trace:
    def __init__(self, method, route, client_request_id=None, *, parent=None, request_id=None):
        self.request_id = request_id or new_id()
        self.method, self.route = method, route
        self.started = time.perf_counter()
        self.started_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        self.links = dict(parent or {})
        if client_request_id:
            self.links["client_request_id"] = client_request_id
        self.steps, self.notes, self.marks = [], {}, {}
        self.lock = threading.Lock()

    def elapsed_ms(self):
        return round((time.perf_counter() - self.started) * 1000, 3)

    def common(self):
        return {"source": "background" if self.method == "WORK" else "server", "request_id": self.request_id,
                "method": self.method, "route": self.route, "started_at": self.started_at, **self.links}

    def snapshot(self):
        with self.lock:
            return {"steps": list(self.steps), "notes": dict(self.notes), "marks": dict(self.marks)}


def capture_parent():
    trace = _trace.get() if enabled() else None
    return {**trace.links, "parent_request_id": trace.request_id} if trace else {}


def current_id():
    return _trace.get().request_id if active() else None


class Timer:
    def __init__(self, name):
        self.trace = _trace.get() if enabled() else None
        self.done = False
        if self.trace is None:
            return
        self.name = name if _CODE.fullmatch(name) else "invalid"
        self.started = time.perf_counter()
        self.offset = self.trace.elapsed_ms()
        self.span_id, self.parent_span_id = new_id(), _span.get()
        self.token = _span.set(self.span_id)
        write({**self.trace.common(), "event": "span_start", "name": self.name,
               "span_id": self.span_id, "parent_span_id": self.parent_span_id, "start_ms": self.offset})

    def stop(self, error=None):
        if self.done or self.trace is None:
            return
        self.done = True
        entry = {"name": self.name, "span_id": self.span_id, "parent_span_id": self.parent_span_id,
                 "start_ms": self.offset, "ms": round((time.perf_counter() - self.started) * 1000, 3)}
        if error is not None:
            entry.update(failed=True, error=type(error).__name__)
            status = getattr(error, "status_code", None)
            if isinstance(status, int):
                entry["status_code"] = status
            reason = getattr(error, "reason", None) or getattr(error, "code", None)
            if isinstance(reason, str) and re.fullmatch(r"[a-z_]{1,40}", reason):
                entry["reason"] = reason
        with self.trace.lock:
            self.trace.steps.append(entry)
        write({**self.trace.common(), "event": "span_end", **entry})
        _span.reset(self.token)


@contextmanager
def step(name):
    timer = Timer(name)
    try:
        yield timer
    except BaseException as error:
        timer.stop(error)
        raise
    finally:
        timer.stop()


def note(**values):
    trace = _trace.get() if enabled() else None
    if trace is None:
        return
    safe = {}
    for key, value in values.items():
        if key in _NUMBERS and type(value) in (int, float) and math.isfinite(value) and value >= 0:
            safe[key] = value
        elif key == "fast_model_unclear" and type(value) is bool:
            safe[key] = value
        elif key in _CODES and isinstance(value, str) and _CODE.fullmatch(value):
            safe[key] = value
    with trace.lock:
        trace.notes.update(safe)
    if safe:
        write({**trace.common(), "event": "metrics", "span_id": _span.get(), "start_ms": trace.elapsed_ms(), "notes": safe})


def mark(name):
    if active():
        trace = _trace.get()
        offset = trace.elapsed_ms()
        with trace.lock:
            trace.marks[name] = offset
        write({**trace.common(), "event": "milestone", "name": name, "start_ms": offset})


@contextmanager
def work(name, parent=None, *, work_id=None, queued_at=0):
    if not enabled():
        yield
        return
    trace = Trace("WORK", name, parent=parent, request_id=work_id)
    token, span_token = _trace.set(trace), _span.set(None)
    note(**metadata())
    if queued_at:
        note(queued_ms=round((time.perf_counter() - queued_at) * 1000, 3))
    write({**trace.common(), "event": "work_start"})
    outcome, failure = "ok", None
    try:
        yield
    except BaseException as error:
        outcome = "failed"
        failure = type(error).__name__
        raise
    finally:
        write({**trace.common(), "event": "work_end", "outcome": outcome,
               "error": failure, "total_ms": trace.elapsed_ms(), **trace.snapshot()})
        _span.reset(span_token)
        _trace.reset(token)


def server_timing(trace):
    totals = {}
    for entry in trace.snapshot()["steps"]:
        totals[entry["name"]] = totals.get(entry["name"], 0) + entry["ms"]
    return ", ".join([f"{name};dur={ms:.3f}" for name, ms in totals.items()] + [f"total;dur={trace.elapsed_ms():.3f}"])


def http_extensions():
    """httpcore emits transport boundaries; deliberately ignore all event payloads."""
    if not active():
        return {}
    phases, timers = {"connect_tcp": "provider_connect", "start_tls": "provider_tls",
        "send_request_headers": "provider_send_headers", "send_request_body": "provider_send_body",
        "receive_response_headers": "provider_wait_headers", "receive_response_body": "provider_receive_body"}, {}
    def observe(event, info):
        parts = event.split(".")
        if len(parts) < 3 or parts[-2] not in phases:
            return
        phase, state = phases[parts[-2]], parts[-1]
        if state == "started":
            timers[phase] = Timer(phase)
        elif phase in timers:
            timers.pop(phase).stop(RuntimeError() if state == "failed" else None)
    return {"trace": observe}


class TimingMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not enabled() or scope["path"].startswith("/api/debug/timing") or scope["path"] == "/api/debug/client-log":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        links = {field: headers[header] for field, header in (("page_id", "x-page-id"), ("interaction_id", "x-interaction-id"),
                 ("client_request_id", "x-client-request-id")) if SAFE_ID.fullmatch(headers.get(header, ""))}
        trace = Trace(scope["method"], route_template(scope["path"]), parent=links)
        token = _trace.set(trace)
        write({**trace.common(), "event": "request_start"})
        note(**metadata())
        if headers.get("x-speech-purpose") in {"reply", "filler"}:
            note(purpose=headers["x-speech-purpose"])
        result = {"status": 500}
        request_bytes, response_bytes = 0, 0
        first_receive = False

        async def timed_receive():
            nonlocal request_bytes, first_receive
            message = await receive()
            if message["type"] == "http.request":
                if not first_receive:
                    first_receive = True
                    mark("request_body_first")
                request_bytes += len(message.get("body", b""))
                if not message.get("more_body", False):
                    mark("request_body_end")
            elif message["type"] == "http.disconnect":
                mark("client_disconnect")
            return message

        async def timed_send(message):
            nonlocal response_bytes
            kind = message["type"]
            if kind == "http.response.start":
                result["status"] = message["status"]
                response_headers = list(message.get("headers", []))
                for key, value in response_headers:
                    if key.lower() == b"x-error-reason" and re.fullmatch(rb"[a-z_]{1,40}", value):
                        result["reason"] = value.decode("ascii")
                mark("response_headers")
                response_headers.extend([(b"server-timing", server_timing(trace).encode("ascii")),
                                         (b"x-request-id", trace.request_id.encode("ascii"))])
                message = {**message, "headers": response_headers}
            elif kind == "http.response.body":
                if "response_body_first" not in trace.marks:
                    mark("response_body_first")
                response_bytes += len(message.get("body", b""))
            await send(message)
            if kind == "http.response.body" and not message.get("more_body", False):
                mark("response_body_sent")  # Handed to ASGI server, not proof of client delivery.

        try:
            await self.app(scope, timed_receive, timed_send)
        except BaseException as error:
            result["unhandled"] = type(error).__name__
            raise
        finally:
            write({**trace.common(), "event": "request_end", **result, "total_ms": trace.elapsed_ms(),
                   "request_bytes": request_bytes, "response_bytes": response_bytes, **trace.snapshot()})
            _trace.reset(token)
