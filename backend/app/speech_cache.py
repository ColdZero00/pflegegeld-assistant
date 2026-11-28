"""Prepare assistant speech before the browser asks for it.

Three ways this shortens the wait after an answer:

1. As soon as the server knows its reply, synthesis starts in the background.
   The browser's /speech request for the same text then joins that work instead
   of starting from zero after a full network round trip.
2. The fixed questions and follow-ups for the chosen person are synthesized in
   the background while the user is still talking, so the usual "next question"
   plays immediately.
3. Fixed questions are kept in memory and on disk (`.cache/speech/`), keyed by
   voice and text, so later sessions and restarts reuse them.

Every entry passes the same privacy steps as before: filter the text, synthesize,
verify the provider's text again. A cache hit can only return audio produced
for exactly the requested text. Only server-generated fixed prompts are shared
between sessions or written to disk; any other reply is scoped to its session
and kept in memory for a few minutes.
"""
import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from hashlib import sha256
import json
from pathlib import Path
import threading
import time

from . import debug_log
from .config import REPO_ROOT, settings

SESSION_TTL_SECONDS = 300
MAX_MEMORY_ENTRIES = 160
_lock = threading.Lock()
_results: "OrderedDict[str, tuple[float, object]]" = OrderedDict()
_inflight: dict[str, asyncio.Future] = {}
_loop: asyncio.AbstractEventLoop | None = None
_synth_slots: asyncio.Semaphore | None = None
_live = 0
_prewarm_queue: asyncio.Queue | None = None
_prewarm_task: asyncio.Task | None = None
_queued: set[str] = set()
_scopes: dict[str, str] = {}
_closed_scopes: dict[str, float] = {}

Synthesizer = Callable[[str, str], Awaitable[object]]
Filter = Callable[[str], str]


def enabled() -> bool:
    return bool(getattr(settings, "speech_prepare", True))


def bound() -> bool:
    return _loop is not None


def _voice_signature() -> str:
    return "|".join(str(getattr(settings, name, "")) for name in
                    ("tts", "elevenlabs_voice_id", "elevenlabs_model", "openai_tts_model", "openai_tts_voice",
                     "piper_voice_de", "piper_voice_en"))


def _key(text: str, lang: str, scope: str) -> str:
    return sha256(f"{_voice_signature()}\n{lang}\n{scope}\n{text}".encode()).hexdigest()


def _disk_dir() -> Path:
    value = getattr(settings, "speech_cache_dir", "") or ".cache/speech"
    path = Path(value)
    return path if path.is_absolute() else REPO_ROOT / path


def bind(loop: asyncio.AbstractEventLoop):
    """Called once at startup; background work runs on the server's event loop."""
    global _loop, _synth_slots, _prewarm_queue, _prewarm_task
    _loop = loop
    _synth_slots = asyncio.Semaphore(2)
    _prewarm_queue = asyncio.Queue()
    _prewarm_task = loop.create_task(_prewarm_worker())


async def unbind():
    global _loop, _prewarm_task
    if _prewarm_task:
        _prewarm_task.cancel()
        try:
            await _prewarm_task
        except (asyncio.CancelledError, Exception):
            pass
    for future in list(_inflight.values()):
        future.cancel()
    _inflight.clear()
    _queued.clear()
    _loop, _prewarm_task = None, None
    clear_memory()


def clear_memory():
    with _lock:
        _results.clear()
        _scopes.clear()
        _closed_scopes.clear()


def delete_session(session_id: str):
    """Drop session audio immediately; an in-flight task cannot put it back."""
    scope = f"session:{session_id}"
    with _lock:
        _closed_scopes[scope] = time.monotonic() + SESSION_TTL_SECONDS
        keys = [key for key, value in _scopes.items() if value == scope]
        for key in keys:
            _results.pop(key, None)
            _scopes.pop(key, None)
    def cancel():
        for key in keys:
            if key in _inflight:
                _inflight[key].cancel()
    if _loop:
        _loop.call_soon_threadsafe(cancel)


def cleanup():
    now = time.monotonic()
    with _lock:
        for key in [key for key, (expires, _) in _results.items() if expires < now]:
            _results.pop(key, None)
            _scopes.pop(key, None)
        for scope in [scope for scope, expires in _closed_scopes.items() if expires < now]:
            _closed_scopes.pop(scope, None)


def _remember(key: str, response, scope: str):
    expires = float("inf") if scope == "global" else time.monotonic() + SESSION_TTL_SECONDS
    with _lock:
        if scope in _closed_scopes:
            return
        _results[key] = (expires, response)
        _scopes[key] = scope
        _results.move_to_end(key)
        while len(_results) > MAX_MEMORY_ENTRIES:
            evicted, _ = _results.popitem(last=False)
            _scopes.pop(evicted, None)
    if scope == "global" and getattr(settings, "speech_cache_disk", True):
        try:
            directory = _disk_dir()
            directory.mkdir(parents=True, exist_ok=True)
            temporary = directory / f"{key}.tmp"
            temporary.write_text(response.model_dump_json(), encoding="utf-8")
            temporary.replace(directory / f"{key}.json")
        except OSError:
            pass


def _lookup(key: str, scope: str, model):
    with _lock:
        found = _results.get(key)
        if found:
            if found[0] >= time.monotonic():
                _results.move_to_end(key)
                debug_log.note(cache_layer="memory")
                return found[1]
            del _results[key]
            _scopes.pop(key, None)
    if scope == "global" and getattr(settings, "speech_cache_disk", True):
        path = _disk_dir() / f"{key}.json"
        try:
            response = model.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        with _lock:
            _results[key] = (float("inf"), response)
            _scopes[key] = scope
            while len(_results) > MAX_MEMORY_ENTRIES:
                evicted, _ = _results.popitem(last=False)
                _scopes.pop(evicted, None)
        debug_log.note(cache_layer="disk")
        return response
    return None


async def _produce(text: str, lang: str, synthesize: Synthesizer, filter_text: Filter):
    """Filter, synthesize and verify: the same privacy steps as the /speech endpoint."""
    from starlette.concurrency import run_in_threadpool
    from .privacy_guard import PrivacyBlocked
    with debug_log.step("tts_privacy_input"):
        safe = await run_in_threadpool(filter_text, text)
    with debug_log.step("tts_queue"):
        await _synth_slots.acquire()
    try:
        with debug_log.step("elevenlabs" if settings.tts == "elevenlabs" else f"tts_{settings.tts}"):
            result = await synthesize(safe, lang)
    finally:
        _synth_slots.release()
    # The provider's text is normally exactly what was sent (already filtered): no second pass then.
    with debug_log.step("tts_privacy_output"):
        verified = result.text if result.text == safe else await run_in_threadpool(filter_text, result.text)
    if verified != result.text:
        raise PrivacyBlocked("privacy_filter_failed")
    return result


def find(text: str, lang: str, scope: str, model):
    """A finished response, a running future for the same text, or None (then the caller synthesizes)."""
    if not enabled() or _loop is None:
        return None
    key = _key(text, lang, scope)
    with debug_log.step("speech_cache_lookup"):
        cached = _lookup(key, scope, model)
    if cached is not None:
        debug_log.note(speech_cache="hit")
        debug_log.note(prepared_work_id=getattr(cached, "_timing_work_id", None))
        return cached
    running = _inflight.get(key)
    if running is not None and not running.cancelled():
        debug_log.note(speech_cache="joined")
        debug_log.note(prepared_work_id=getattr(running, "_timing_work_id", None))
        return running
    debug_log.note(speech_cache="miss")
    return None


def store(text: str, lang: str, scope: str, response):
    if enabled() and _loop is not None:
        _remember(_key(text, lang, scope), response, scope)


def get(text: str, lang: str, scope: str, synthesize: Synthesizer, filter_text: Filter, model,
        *, parent=None, work_name="speech_prefetch", queued_at=0) -> asyncio.Future:
    """Return a future for this utterance: finished (cache hit), running, or newly started.

    Must be called on the event loop. Failures are never cached.
    """
    key = _key(text, lang, scope)
    cached = _lookup(key, scope, model)
    loop = asyncio.get_running_loop()
    if cached is not None:
        debug_log.note(speech_cache="hit")
        future = loop.create_future()
        future.set_result(cached)
        return future
    running = _inflight.get(key)
    if running is not None and not running.cancelled():
        debug_log.note(speech_cache="joined")
        return running
    debug_log.note(speech_cache="miss")
    work_id = debug_log.new_id() if debug_log.enabled() else None
    task = loop.create_task(_tracked(key, scope, text, lang, synthesize, filter_text,
                                    parent, work_id, work_name, queued_at))
    task._timing_work_id = work_id
    with _lock:
        _scopes[key] = scope
    _inflight[key] = task
    return task


async def _tracked(key, scope, text, lang, synthesize, filter_text, parent, work_id, work_name, queued_at):
    global _live
    _live += 1
    try:
        with debug_log.work(work_name, parent, work_id=work_id, queued_at=queued_at):
            result = await _produce(text, lang, synthesize, filter_text)
            result._timing_work_id = work_id
            _remember(key, result, scope)
            return result
    finally:
        _live -= 1
        _inflight.pop(key, None)
        with _lock:
            if key not in _results:
                _scopes.pop(key, None)


def prefetch(text: str, lang: str, scope: str, synthesize: Synthesizer, filter_text: Filter, model):
    """Start preparing a reply from any thread; never raises and never blocks the turn."""
    if not enabled() or _loop is None or not text or not text.strip():
        return
    parent, queued_at = debug_log.capture_parent(), time.perf_counter() if debug_log.enabled() else 0
    def start():
        try:
            future = get(text, lang, scope, synthesize, filter_text, model, parent=parent, queued_at=queued_at)
            future.add_done_callback(lambda done: done.cancelled() or done.exception())
        except Exception:
            pass
    try:
        _loop.call_soon_threadsafe(start)
    except RuntimeError:
        pass


def prewarm(items: list[tuple[str, str]], synthesize: Synthesizer, filter_text: Filter, model):
    """Queue fixed prompts (global scope) for background synthesis, one at a time,
    only while no live reply is being synthesized."""
    if not enabled() or not getattr(settings, "speech_prewarm", True) or _loop is None:
        return
    parent, queued_at = debug_log.capture_parent(), time.perf_counter() if debug_log.enabled() else 0
    def enqueue():
        for text, lang in items:
            key = _key(text, lang, "global")
            if key in _queued or _lookup(key, "global", model) is not None:
                continue
            _queued.add(key)
            _prewarm_queue.put_nowait((key, text, lang, synthesize, filter_text, model, parent, queued_at))
    try:
        _loop.call_soon_threadsafe(enqueue)
    except RuntimeError:
        pass


async def _prewarm_worker():
    while True:
        key, text, lang, synthesize, filter_text, model, parent, queued_at = await _prewarm_queue.get()
        try:
            while _live:  # a person is waiting for a reply: let it go first
                await asyncio.sleep(0.15)
            if _lookup(key, "global", model) is None and key not in _inflight:
                future = get(text, lang, "global", synthesize, filter_text, model,
                             parent=parent, work_name="speech_prewarm", queued_at=queued_at)
                try:
                    await future
                except Exception:
                    pass  # e.g. provider limit: the live request will report it
        finally:
            _queued.discard(key)
