"""Switch the chat model and the voice while the server runs (testing and debugging only).

Shown in the browser only with ?debug=1, and behind the same invitation guard as every
other /api route. A switch applies to the whole server from the next answer and lasts
until the server restarts; `.env` is never changed. Turn it off with MODEL_SWITCH=false.
"""
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Response
from pydantic import Field

from . import assessment, chat_providers, session_log
from .assessment_api import NO_STORE, Token
from .assessment_models import Model
from .config import settings
from .privacy_guard import ready_for
from .synthesis import tts_configured

router = APIRouter(prefix="/api/debug/models", tags=["debug"])

# Suggestions for the drop-down; any other model name can be typed in.
SUGGESTED = {
    "openai": ["gpt-4.1-mini", "gpt-4.1", "gpt-4o", "gpt-4o-mini"],
    "anthropic": ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5", "claude-sonnet-4-5"],
}
_MODEL_FIELD = {"openai": "interview_model", "anthropic": "anthropic_chat_model", "local": "local_llm_model"}


class ProviderState(Model):
    id: str
    configured: bool
    models: list[str]


class ModelState(Model):
    enabled: bool
    chat: str
    model: str
    tts: str
    assistant_available: bool
    tts_available: bool
    chat_providers: list[ProviderState]
    tts_providers: list[ProviderState]
    fast_engine: bool
    fast_model: str


class ModelChoice(Model):
    chat: Literal["openai", "anthropic", "local"]
    model: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._:/-]+$")
    tts: Literal["elevenlabs", "openai", "piper", "browser"]
    fast_engine: bool | None = None
    fast_model: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9._:/-]*$")


def _local_models() -> list[str]:
    """Models installed in Ollama (empty when it is not running)."""
    base = settings.local_llm_base_url.rstrip("/").removesuffix("/v1")
    try:
        with httpx.Client(timeout=2) as client:
            tags = client.get(base + "/api/tags").json().get("models", [])
        return sorted(str(item["name"]) for item in tags if isinstance(item, dict) and item.get("name"))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return []


def _state() -> ModelState:
    from . import voice_providers
    local = _local_models()
    current = getattr(settings, _MODEL_FIELD[settings.chat])
    chat = [
        ProviderState(id="openai", configured=bool(settings.openai_api_key.strip()), models=SUGGESTED["openai"]),
        ProviderState(id="anthropic", configured=bool(settings.anthropic_api_key.strip()), models=SUGGESTED["anthropic"]),
        ProviderState(id="local", configured=bool(local), models=local or [settings.local_llm_model]),
    ]
    voices = [
        ProviderState(id="elevenlabs", configured=bool(settings.elevenlabs_api_key.strip()), models=[]),
        ProviderState(id="openai", configured=voice_providers.openai_configured(), models=[]),
        ProviderState(id="piper", configured=voice_providers.piper_configured(), models=[]),
        ProviderState(id="browser", configured=True, models=[]),
    ]
    return ModelState(enabled=settings.model_switch, chat=settings.chat, model=current, tts=settings.tts,
                      assistant_available=chat_providers.configured() and ready_for("chat"),
                      tts_available=tts_configured(), chat_providers=chat, tts_providers=voices,
                      fast_engine=settings.fast_engine, fast_model=settings.fast_llm_model)


@router.get("", response_model=ModelState)
def current_models():
    if not settings.model_switch:
        raise HTTPException(404, "Not found")
    return _state()


@router.post("", response_model=ModelState)
def switch_models(choice: ModelChoice):
    if not settings.model_switch:
        raise HTTPException(404, "Not found")
    settings.chat_provider = choice.chat
    setattr(settings, _MODEL_FIELD[choice.chat], choice.model)
    settings.tts_provider = choice.tts
    if choice.fast_engine is not None:
        settings.fast_engine = choice.fast_engine
    if choice.fast_model is not None:
        settings.fast_llm_model = choice.fast_model
    return _state()


session_router = APIRouter(prefix="/api/debug/sessions", tags=["debug"])


@session_router.get("/{session_id}/log")
def session_events(session_id: str, token: Token, response: Response):
    """The exact questions and answers of the caller's own session (developer page only)."""
    if not settings.model_switch or not settings.session_log:
        raise HTTPException(404, "Not found")
    try:
        assessment.store.get(session_id, token)
    except assessment.AssessmentError as error:
        raise HTTPException(error.status_code, error.detail) from None
    response.headers.update(NO_STORE)
    return {"events": session_log.read(session_id)}
