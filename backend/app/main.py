import asyncio
import threading
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from .api import router
from . import assessment
from .assessment_api import router as assessment_router
from .conversation import conversation
from .conversation_api import router as conversation_router
from .transcription_api import router as transcription_router
from .synthesis_api import router as synthesis_router
from .transcription import audio_turns
from .config import settings
from .debug_api import router as debug_router
from .model_switch import router as model_switch_router
from .debug_log import TimingMiddleware
from . import debug_log
from . import speech_cache
from .conversation import startup_phrases
from .synthesis_api import prewarm
from .sharing import demo_access_guard


def _warm_up_models():
    with debug_log.work("model_warmup"):
        _load_models()


def _load_models():
    """First answer should not pay for loading speech recognition or the privacy filter."""
    from . import transcription
    from .privacy_guard import filter_configured, sanitize_for_external
    if settings.stt == "local":
        transcription.warm_up()
    try:
        if filter_configured() and any(settings.is_external(part) for part in ("chat", "tts", "stt")):
            sanitize_for_external("Guten Tag")
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    async def expire_sessions():
        while True:
            assessment.store.cleanup()
            conversation.cleanup()
            audio_turns.cleanup()
            speech_cache.cleanup()
            await asyncio.sleep(15)

    expiry = asyncio.create_task(expire_sessions())
    speech_cache.bind(asyncio.get_running_loop())
    prewarm(startup_phrases())
    if settings.warmup_models:
        threading.Thread(target=_warm_up_models, name="warm-up", daemon=True).start()
    try:
        yield
    finally:
        await speech_cache.unbind()
        expiry.cancel()
        with suppress(asyncio.CancelledError):
            await expiry
        conversation.clear()
        audio_turns.clear()
        # No patient state survives server shutdown.
        assessment.store.clear()
        await asyncio.to_thread(debug_log.flush)


class TimedJSONResponse(JSONResponse):
    def render(self, content):
        debug_log.mark("response_render_start")
        with debug_log.step("response_serialize"):
            rendered = super().render(content)
        debug_log.mark("response_render_end")
        return rendered


app = FastAPI(title="Pflegegeld Assistant", version="0.2.0", lifespan=lifespan,
              default_response_class=TimedJSONResponse)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(assessment_router)
app.include_router(conversation_router)
app.include_router(transcription_router)
app.include_router(synthesis_router)
app.include_router(debug_router)
app.include_router(model_switch_router)
app.middleware("http")(demo_access_guard)


@app.middleware("http")
async def private_api_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Timing-Enabled"] = "true" if debug_log.enabled() else "false"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "on-device-speech-recognition=(self)"
    return response


# Outermost, so total time includes every other middleware.
app.add_middleware(TimingMiddleware)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    # Pydantic's default response includes invalid input, which can contain PII.
    details = [{"loc": item["loc"], "msg": "Invalid or missing field", "type": item["type"]}
               for item in error.errors()]
    return JSONResponse(status_code=422, content={"detail": details}, headers={"Cache-Control": "no-store"})

# One-process hosting: if the frontend was built (frontend/dist), serve it from the same server.
if settings.frontend_dist.exists():
    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    @app.get("/dev", include_in_schema=False)
    @app.get("/dev/", include_in_schema=False)
    def developer_page():
        """Same app with the developer panels (model switch, progress, timings)."""
        html = (settings.frontend_dist / "index.html").read_text(encoding="utf-8")
        # The flag is available before JavaScript runs: disabled clients never start telemetry.
        bootstrap = '<meta name="timing-enabled" content="' + str(debug_log.enabled()).lower() + '">'
        if debug_log.current_id():
            bootstrap += '<meta name="timing-request-id" content="' + debug_log.current_id() + '">'
        return HTMLResponse(html.replace("</head>", bootstrap + "</head>"), headers={"Cache-Control": "no-store"})

    app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
