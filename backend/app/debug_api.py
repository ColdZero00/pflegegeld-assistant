"""Receives only allowlisted, content-free browser telemetry."""
import json
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, StringConstraints, ValidationError, field_validator

from . import debug_log
from .assessment_models import Model
from .config import REPO_ROOT

router = APIRouter(prefix="/api/debug", tags=["debug"])
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{8,32}$")]
Millis = Annotated[float, Field(ge=0, le=1_000_000_000_000, allow_inf_nan=False)]
Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,40}$")]
# Shared with the browser: no arbitrary labels or content-bearing metadata.
_VOCABULARY = json.loads((REPO_ROOT / "shared" / "timing-vocabulary.json").read_text(encoding="utf-8"))
NAMES, CODES, DURATION_KEYS, COUNT_KEYS = (frozenset(_VOCABULARY[key]) for key in ("names", "codes", "durations", "counts"))


class ClientEvent(Model):
    type: Literal["request", "interaction", "failure", "speech", "lifecycle", "action", "milestone"]
    event_id: Identifier | None = None
    name: str
    at_ms: Millis
    started_ms: Millis | None = None
    request_id: Identifier | None = None
    client_request_id: Identifier | None = None
    interaction_id: Identifier | None = None
    purpose: Literal["reply", "filler"] | None = None
    status: int | None = Field(default=None, ge=0, le=999)
    outcome: str | None = None
    reason: str | None = None
    error: str | None = None
    durations: dict[Key, Millis] = Field(default_factory=dict, max_length=40)
    server_timing: dict[Key, Millis] = Field(default_factory=dict, max_length=100)
    counts: dict[Key, Annotated[int, Field(ge=0, le=100_000_000)]] = Field(default_factory=dict, max_length=10)
    online: bool | None = None
    connection: Literal["slow-2g", "2g", "3g", "4g"] | None = None

    @field_validator("name")
    @classmethod
    def known_name(cls, value):
        if value not in NAMES:
            raise ValueError("Unknown event")
        return value

    @field_validator("outcome", "reason", "error")
    @classmethod
    def known_code(cls, value):
        if value is not None and value not in CODES:
            raise ValueError("Unknown code")
        return value

    @field_validator("durations")
    @classmethod
    def known_durations(cls, value):
        if not value.keys() <= DURATION_KEYS:
            raise ValueError("Unknown duration")
        return value

    @field_validator("counts")
    @classmethod
    def known_counts(cls, value):
        if not value.keys() <= COUNT_KEYS:
            raise ValueError("Unknown count")
        return value

    @field_validator("server_timing")
    @classmethod
    def known_server_timings(cls, value):
        # Server durations are duplicated in server records; accept only the fixed stages.
        allowed = frozenset("""total fast_rules fast_model fast_decode answer_bank answer_bank_match answer_bank_examples answer_bank_load upload asr asr_decode asr_model_load asr_model_wait asr_inference
 conversation conversation_turn privacy_filter privacy_filter_wait privacy_model_load privacy_inference
 privacy_rebuild privacy_nearai local_mask chat_input_privacy chat_context_privacy chat_output_privacy chat_parse
 chat_attempt openai chat_local chat_anthropic chat_http chat_decode chat_client
 provider_connect provider_tls provider_send_headers provider_send_body provider_wait_headers
 provider_receive_body speech_prepared speech_cache_lookup tts_privacy_input tts_privacy_output tts_queue
 elevenlabs tts_openai tts_piper tts_encode report_build response_serialize""".split())
        if not value.keys() <= allowed:
            raise ValueError("Unknown server stage")
        return value


class ClientLog(Model):
    page_id: Identifier
    time_origin_ms: Annotated[float, Field(ge=0, le=10_000_000_000_000, allow_inf_nan=False)] = 0
    events: list[ClientEvent] = Field(max_length=100)


@router.get("/timing-config")
def timing_config():
    return Response(content='{"enabled":' + str(debug_log.enabled()).lower() + '}', media_type="application/json",
                    headers={"Cache-Control": "no-store"})


@router.post("/client-log", status_code=204)
async def client_log(request: Request):
    # Disabled means no body decoding, validation, queue, file or console work.
    if not debug_log.enabled():
        return Response(status_code=204)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 64 * 1024:
            raise HTTPException(413, "Timing batch too large")
        data.extend(chunk)
    try:
        batch = ClientLog.model_validate_json(data)
    except ValidationError:
        raise HTTPException(422, "Invalid timing metadata") from None
    for event in batch.events:
        debug_log.write({"source": "client", "page_id": batch.page_id, "time_origin_ms": batch.time_origin_ms,
                         **event.model_dump(exclude_none=True, exclude_defaults=True), "type": event.type})
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
