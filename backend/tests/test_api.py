import json

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

client = TestClient(app)
settings.mock_llm = True


def test_health():
    r = client.get("/api/health").json()
    assert r["status"] == "ok" and r["llm"] == "mock"


def test_questions_has_ten():
    assert len(client.get("/api/questions").json()) == 10


def test_demo_flow_end_to_end():
    persona = client.get("/api/demo/persona").json()
    cards = persona["start_cards"]
    assert client.post("/api/calculate", json={"cards": cards}).json()["total_hours"] == 105

    for step in persona["script"]:
        ex = client.post("/api/extract", json={"question_id": step["question_id"], "answer": step["answer"]}).json()
        assert ex["cards"], step
        new = ex["cards"][0]
        new["status"] = "confirmed"
        cards = cards + [new]
        calc = client.post("/api/calculate", json={"cards": cards}).json()
        assert calc["total_hours"] == step["expect_total_after_confirm"], step
        if "expect_level_range" in step:
            assert calc["level_range"] == step["expect_level_range"]
        if "expect_assessor_note" in step:
            assert [n["activity_id"] for n in calc["assessor_notes"]] == [step["expect_assessor_note"]]
    text = client.post("/api/explain", json={"calculation": calc, "lang": "en"}).json()["text"]
    assert "123" in text and "assessor" in text


def test_report_is_pdf():
    persona = client.get("/api/demo/persona").json()
    r = client.post("/api/report", json={"cards": persona["start_cards"], "lang": "de", "persona_label": "Maria K."})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_unknown_activity_is_422():
    bad = [{"id": "1", "activity_id": "nope", "source_quote": "x", "status": "confirmed"}]
    assert client.post("/api/calculate", json={"cards": bad}).status_code == 422
