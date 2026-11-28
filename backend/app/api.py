import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from . import engine, llm, privacy, report, voice_commands
from .config import settings
from .privacy_guard import PrivacyBlocked
from .schemas import (CalculateRequest, Calculation, ExplainRequest, ExplainResponse, ExtractRequest,
                      ExtractResponse, ReportRequest, VoiceCommand, VoiceCommandRequest)

router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> dict:
    from . import chat_providers
    return {"status": "ok", "llm": "mock" if settings.use_mock else settings.llm_model,
            "profile": settings.ai_profile, "chat": chat_providers.describe(),
            "stt": settings.stt, "tts": settings.tts,
            "rules_verified": bool(engine.load_rules()["meta"].get("verified", False))}


@router.get("/questions")
def questions() -> list[dict]:
    return engine.load_questions()


@router.post("/extract", response_model=ExtractResponse)
def extract(req: ExtractRequest) -> ExtractResponse:
    redacted = privacy.redact(req.answer)             # BEFORE anything reaches the LLM
    try:
        cards = llm.extract_cards(req.question_id, redacted, req.lang)
    except PrivacyBlocked as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail,
                            headers={"Cache-Control": "no-store", "X-Privacy-Status": "blocked" if error.status_code == 422 else "unavailable"}) from None
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return ExtractResponse(cards=cards, redacted_answer=redacted)


@router.post("/calculate", response_model=Calculation)
def calculate(req: CalculateRequest) -> Calculation:
    try:
        return engine.calculate(req.cards, lang=req.lang)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/explain", response_model=ExplainResponse)
def explain(req: ExplainRequest) -> ExplainResponse:
    try:
        return ExplainResponse(text=llm.explain(req.calculation, req.lang))
    except PrivacyBlocked as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail,
                            headers={"Cache-Control": "no-store", "X-Privacy-Status": "blocked" if error.status_code == 422 else "unavailable"}) from None


@router.post("/voice-command", response_model=VoiceCommand)
def voice_command(req: VoiceCommandRequest) -> VoiceCommand:
    return voice_commands.classify(req.text)


@router.post("/report")
def make_report(req: ReportRequest) -> Response:
    calc = engine.calculate(req.cards, lang=req.lang)
    pdf = report.build_pdf(req.cards, calc, req.lang, req.persona_label)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="pflegegeld-vorbereitung.pdf"'})


# TODO(email): POST /api/report/email via a transactional email service. Send only on explicit user request, store nothing.


@router.get("/demo/persona")
def demo_persona() -> dict:
    path = settings.demo_dir / "persona_maria.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="demo persona missing")
    return json.loads(path.read_text(encoding="utf-8"))
