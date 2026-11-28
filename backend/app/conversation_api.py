"""The browser submits text only; raw audio is never proxied to a provider."""
from fastapi import APIRouter, HTTPException, Response

from .assessment_api import NO_STORE, Token, _call
from .conversation import TurnRequest, TurnResponse, conversation
from .privacy_guard import PrivacyBlocked

router = APIRouter(prefix="/api/assessment", tags=["conversation"])


@router.post("/{session_id}/turn", response_model=TurnResponse)
def turn(session_id: str, req: TurnRequest, token: Token, response: Response):
    try:
        return _call(response, lambda: conversation.turn(session_id, token, req))
    except PrivacyBlocked as error:
        raise HTTPException(error.status_code, error.detail, headers={
            **NO_STORE, "X-Privacy-Status": "blocked" if error.status_code == 422 else "unavailable",
        }) from None
