"""Receives the browser's content-free timing events and writes them next to server timings.

The schema only admits identifiers, fixed codes and numbers, so no answer text,
transcript or session credential can reach the log through this endpoint.
"""
from typing import Annotated, Literal

from fastapi import APIRouter, Response
from pydantic import Field, StringConstraints

from . import debug_log
from .assessment_models import Model

router = APIRouter(prefix="/api/debug", tags=["debug"])

Code = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_./{}:-]{1,64}$")]
Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,40}$")]
Millis = Annotated[float, Field(ge=0, le=3_600_000)]


class ClientEvent(Model):
    type: Literal["request", "interaction", "failure", "speech"]
    name: Code
    at_ms: Millis
    client_request_id: Code | None = None
    interaction_id: Code | None = None
    status: int | None = Field(default=None, ge=0, le=999)
    outcome: Code | None = None
    reason: Code | None = None
    error: Code | None = None
    durations: dict[Key, Millis] = Field(default_factory=dict, max_length=30)
    server_timing: dict[Key, Millis] = Field(default_factory=dict, max_length=30)
    counts: dict[Key, Annotated[int, Field(ge=0, le=100_000_000)]] = Field(default_factory=dict, max_length=10)
    online: bool | None = None
    connection: Code | None = None


class ClientLog(Model):
    page_id: Code
    events: list[ClientEvent] = Field(max_length=100)


@router.post("/client-log", status_code=204)
def client_log(batch: ClientLog):
    for event in batch.events:
        debug_log.write({"source": "client", "page_id": batch.page_id,
                         **event.model_dump(exclude_none=True, exclude_defaults=True), "type": event.type})
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
