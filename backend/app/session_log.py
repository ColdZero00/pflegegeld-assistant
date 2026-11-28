"""OPT-IN question-and-answer log per session, for analysing TEST conversations afterwards.

Off by default (real users' words are never written to disk). Turn it on only for test runs with
invented answers: SESSION_LOG=true in .env.

Each session gets one JSON-lines file in `logs/sessions/` (ignored by Git), named
`<UTC date>_<time>_<session prefix>.jsonl`. It records what the assistant asked,
the person's EXACT words (typed text or the speech transcript), the model's action,
the reply and how long it took. This is personal data: it stays on the machine that
runs the server, is meant for test sessions, and is turned off with SESSION_LOG=false.
Access tokens, audio and invitation codes are never written.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import threading

from .config import REPO_ROOT, settings

_lock = threading.Lock()
_files: dict[str, Path] = {}
_last_prompt: dict[str, str] = {}


def _directory() -> Path:
    path = Path(settings.session_log_dir or "logs/sessions")
    return path if path.is_absolute() else REPO_ROOT / path


def _path(session_id: str) -> Path:
    if session_id not in _files:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
        _files[session_id] = _directory() / f"{stamp}_{session_id[:8]}.jsonl"
    return _files[session_id]


def write(session_id: str, event: str, **fields) -> None:
    """Append one event. Never raises: logging must not break an interview."""
    if not settings.session_log or not session_id:
        return
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, **fields}
    try:
        with _lock:
            path = _path(session_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def model_info() -> dict:
    model = {"openai": settings.interview_model, "anthropic": settings.anthropic_chat_model,
             "local": settings.local_llm_model}.get(settings.chat, "")
    return {"profile": settings.ai_profile, "chat": settings.chat, "model": model,
            "stt": settings.stt, "tts": settings.tts}


def asked(session_id: str, prompt: str) -> None:
    """Remember what the assistant said last, so the next answer is logged next to it."""
    with _lock:
        _last_prompt[session_id] = prompt


def last_prompt(session_id: str) -> str | None:
    with _lock:
        return _last_prompt.get(session_id)


def forget(session_id: str) -> None:
    with _lock:
        _last_prompt.pop(session_id, None)
        _files.pop(session_id, None)


def read(session_id: str) -> list[dict]:
    """Events of one session (for the developer page). Empty when nothing was written."""
    path = _files.get(session_id)
    if not path or not path.exists():
        return []
    events = []
    with _lock, path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    return events
