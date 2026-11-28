"""Content-free timing and failure log for slow or failing interview turns.

Every /api request produces one JSON line in `logs/timing.jsonl` (repository
root by default) with its route template, status, error reason, total duration
and the duration of each pipeline step (upload, local ASR, privacy filter,
OpenAI, ElevenLabs, ...). The browser posts its own measurements to
`/api/debug/client-log`, so both sides of a request share one file and the
`X-Client-Request-Id` the browser generated.

Privacy: entries contain only identifiers generated for logging, route
templates, numbers, status codes, fixed reason codes and exception class names.
Never text, transcripts, audio, provider bodies, headers, session ids or tokens.
"""
from contextlib import contextmanager
import contextvars
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import secrets
import threading
import time

from .config import REPO_ROOT, settings

_trace: contextvars.ContextVar["Trace | None"] = contextvars.ContextVar("debug_trace", default=None)
_logger_lock = threading.Lock()
_logger: logging.Logger | None = None
_logger_path: Path | None = None

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_SESSION_SEGMENT = re.compile(r"^(/api/assessment/)(?!config$|start$)[^/]+")
# Polling is only logged when it is slow or fails, to keep the log readable.
_QUIET_ROUTES = {("GET", "/api/assessment/{id}"), ("GET", "/api/health")}


class Trace:
    def __init__(self, method: str, route: str, client_request_id: str | None):
        self.request_id = secrets.token_hex(4)
        self.client_request_id = client_request_id
        self.method = method
        self.route = route
        self.started = time.perf_counter()
        self.steps: list[dict] = []
        self.notes: dict[str, float | int | str | bool] = {}
        self._lock = threading.Lock()

    def add(self, entry: dict):
        with self._lock:
            self.steps.append(entry)

    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self.started) * 1000, 1)


def enabled() -> bool:
    return bool(getattr(settings, "debug_timing", True))


def _log_path() -> Path:
    value = getattr(settings, "debug_log_path", "") or "logs/timing.jsonl"
    path = Path(value)
    return path if path.is_absolute() else REPO_ROOT / path


def _get_logger() -> logging.Logger:
    global _logger, _logger_path
    path = _log_path()
    with _logger_lock:
        if _logger is None or _logger_path != path:
            logger = logging.getLogger("pflegegeld.timing")
            logger.setLevel(logging.INFO)
            logger.propagate = False
            for handler in list(logger.handlers):
                logger.removeHandler(handler)
                handler.close()
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                handler: logging.Handler = RotatingFileHandler(path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
            except OSError:
                handler = logging.NullHandler()
            handler.setFormatter(logging.Formatter("%(message)s"))
            logger.addHandler(handler)
            _logger, _logger_path = logger, path
        return _logger


def write(entry: dict):
    if not enabled():
        return
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()), **entry}
    try:
        _get_logger().info(json.dumps(entry, ensure_ascii=False, separators=(",", ":")))
    except Exception:
        pass  # Diagnostics must never break an interview.
    if getattr(settings, "debug_timing_console", True) and entry.get("source") == "server":
        print(_console_line(entry), flush=True)


def _console_line(entry: dict) -> str:
    steps = " ".join(f"{step['name']}={step['ms']:.0f}ms{'!' if step.get('failed') else ''}" for step in entry.get("steps", []))
    reason = f" reason={entry['reason']}" if entry.get("reason") else ""
    client = f" client={entry['client_request_id']}" if entry.get("client_request_id") else ""
    return (f"[timing] {entry['method']} {entry['route']} -> {entry['status']} in {entry['total_ms']:.0f}ms"
            f"{reason}{client} {steps}").rstrip()


def route_template(path: str) -> str:
    return _SESSION_SEGMENT.sub(r"\1{id}", path)


class Timer:
    """Time one pipeline step; a failure records the exception class and reason, never its message."""
    def __init__(self, name: str):
        self.trace = _trace.get()
        self.name = name
        self.started = time.perf_counter()
        self.offset = self.trace.elapsed_ms() if self.trace else 0.0
        self.done = False

    def stop(self, error: BaseException | None = None):
        if self.done or self.trace is None:
            return
        self.done = True
        entry: dict = {"name": self.name, "start_ms": self.offset,
                       "ms": round((time.perf_counter() - self.started) * 1000, 1)}
        if error is not None:
            entry["failed"] = True
            entry["error"] = type(error).__name__
            for attribute in ("status_code", "reason", "code"):
                value = getattr(error, attribute, None)
                if isinstance(value, (int, str)) and value != "":
                    entry[attribute] = value
        self.trace.add(entry)


@contextmanager
def step(name: str):
    timer = Timer(name)
    try:
        yield timer
    except BaseException as error:
        timer.stop(error)
        raise
    finally:
        timer.stop()


def note(**values: float | int | str | bool):
    """Attach numbers such as byte counts or audio seconds to the current request."""
    trace = _trace.get()
    if trace is not None:
        trace.notes.update(values)


def server_timing(trace: Trace) -> str:
    totals: dict[str, float] = {}
    for entry in trace.steps:
        totals[entry["name"]] = totals.get(entry["name"], 0) + entry["ms"]
    parts = [f"{re.sub(r'[^A-Za-z0-9_]', '_', name)};dur={ms:.1f}" for name, ms in totals.items()]
    parts.append(f"total;dur={trace.elapsed_ms():.1f}")
    return ", ".join(parts)


class TimingMiddleware:
    """Pure ASGI middleware, so the trace survives thread pools and streamed bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/") or not enabled():
            await self.app(scope, receive, send)
            return
        headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope.get("headers", [])}
        client_id = headers.get("x-client-request-id", "")
        trace = Trace(scope["method"], route_template(scope["path"]), client_id if SAFE_ID.match(client_id) else None)
        token = _trace.set(trace)
        result = {"status": 500, "reason": None}

        async def timed_send(message):
            if message["type"] == "http.response.start":
                result["status"] = message["status"]
                response_headers = list(message.get("headers", []))
                for key, value in response_headers:
                    if key.lower() == b"x-error-reason":
                        result["reason"] = value.decode("latin-1")
                response_headers.append((b"server-timing", server_timing(trace).encode("latin-1")))
                response_headers.append((b"x-request-id", trace.request_id.encode("latin-1")))
                message = {**message, "headers": response_headers}
            await send(message)

        failure = None
        try:
            await self.app(scope, receive, timed_send)
        except BaseException as error:
            failure = type(error).__name__
            raise
        finally:
            _trace.reset(token)
            total = trace.elapsed_ms()
            quiet = (trace.method, trace.route) in _QUIET_ROUTES and result["status"] < 400 and total < 2000
            if not quiet and trace.route != "/api/debug/client-log":
                entry = {"source": "server", "request_id": trace.request_id, "method": trace.method,
                         "route": trace.route, "status": result["status"], "total_ms": total, "steps": trace.steps}
                if trace.client_request_id:
                    entry["client_request_id"] = trace.client_request_id
                if result["reason"]:
                    entry["reason"] = result["reason"]
                if failure:
                    entry["unhandled"] = failure
                if trace.notes:
                    entry["notes"] = trace.notes
                write(entry)
