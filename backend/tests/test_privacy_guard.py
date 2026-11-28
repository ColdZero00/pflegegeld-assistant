"""Fail-closed egress tests using synthetic OPF results, never model downloads."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from types import SimpleNamespace
from threading import RLock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app import engine, llm, privacy_guard as guard
from app.api import router
from app.config import settings
from app.schemas import AssessorNote, CalcLine


def result(text, spans=(), **changes):
    return {"schema_version": 1, "summary": {"decoded_mismatch": False, "span_count": len(spans)},
            "text": text, "detected_spans": spans, "redacted_text": "untrusted generated text",
            "warning": None, **changes}


def span(text, word, label="private_person"):
    start = text.index(word)
    return {"start": start, "end": start + len(word), "label": label, "text": word,
            "placeholder": "DO NOT TRUST THIS: leaked private details"}


def install_detector(monkeypatch, callback):
    monkeypatch.setattr(guard, "_detector", lambda: SimpleNamespace(redact=callback))


def test_rebuilds_spans_without_trusting_generated_output_and_adds_regex_layer(monkeypatch):
    text = "Alice Example needs help dressing. Email alice@example.com. Insurance 1234 010150."
    install_detector(monkeypatch, lambda value: result(value, [span(value, "Alice Example")]))
    safe = guard.sanitize_for_external(text)
    assert safe == "[PRIVATE_PERSON] needs help dressing. Email [EMAIL] Insurance [VERS-NR]."
    assert "leaked" not in safe and "untrusted" not in safe


@pytest.mark.parametrize("label", sorted(guard.LABELS))
def test_all_supported_labels_have_static_placeholders(monkeypatch, label):
    text = "SecretIdentifier needs care assistance."
    install_detector(monkeypatch, lambda value: result(value, [span(value, "SecretIdentifier", label)]))
    assert guard.sanitize_for_external(text) == f"[{label.upper()}] needs care assistance."


@pytest.mark.parametrize("change", [
    {"schema_version": 2}, {"schema_version": True}, {"summary": {}},
    {"summary": {"decoded_mismatch": True}}, {"summary": {"decoded_mismatch": 0}},
    {"summary": {"decoded_mismatch": False, "span_count": 1}},
    {"warning": "Tokenizer warning includes private input"}, {"text": "A different source"},
    {"detected_spans": None},
])
def test_uncertain_or_malformed_results_block_without_echoing_source(monkeypatch, change):
    text = "Alice Example needs help dressing."
    install_detector(monkeypatch, lambda value: result(value, **change))
    with pytest.raises(guard.PrivacyBlocked) as blocked:
        guard.sanitize_for_external(text)
    assert blocked.value.status_code == 503
    assert "Alice" not in blocked.value.detail and "Tokenizer" not in blocked.value.detail


@pytest.mark.parametrize("change", [
    {"start": -1}, {"start": True}, {"end": 999}, {"end": 0},
    {"label": "invented"}, {"text": "Incorrect source slice"},
])
def test_invalid_span_data_blocks_instead_of_partially_redacting(monkeypatch, change):
    text = "Alice Example needs help."
    invalid = {**span(text, "Alice Example"), **change}
    install_detector(monkeypatch, lambda value: result(value, [invalid]))
    with pytest.raises(guard.PrivacyBlocked):
        guard.sanitize_for_external(text)


def test_overlap_or_out_of_order_spans_are_rejected(monkeypatch):
    text = "Alice Example needs help."
    install_detector(monkeypatch, lambda value: result(value, [span(value, "Alice Example"), span(value, "Example")]))
    with pytest.raises(guard.PrivacyBlocked):
        guard.sanitize_for_external(text)


def test_inference_error_blank_and_all_private_text_are_safe_failures(monkeypatch):
    def fail(value):
        raise RuntimeError("Private input Alice Example must not enter error responses")
    install_detector(monkeypatch, fail)
    with pytest.raises(guard.PrivacyBlocked) as blocked:
        guard.sanitize_for_external("Alice Example needs help.")
    assert "Alice" not in str(blocked.value)
    with pytest.raises(guard.PrivacyBlocked) as blank:
        guard.sanitize_for_external("  ")
    assert blank.value.status_code == 422
    install_detector(monkeypatch, lambda value: result(value, [span(value, "Alice Example")]))
    with pytest.raises(guard.PrivacyBlocked) as private:
        guard.sanitize_for_external("Alice Example")
    assert private.value.status_code == 422


def test_static_empty_json_context_is_allowed_after_local_filter(monkeypatch):
    install_detector(monkeypatch, lambda value: result(value))
    assert guard.sanitize_for_external("{}") == "{}"


def test_missing_assets_block_without_importing_opf_or_trying_download(monkeypatch):
    monkeypatch.setattr(settings, "privacy_filter_checkpoint", "")
    monkeypatch.setitem(sys.modules, "opf", SimpleNamespace(OPF=lambda **kwargs: pytest.fail("OPF must not load")))
    assert guard.filter_configured() is False
    with pytest.raises(guard.PrivacyBlocked):
        guard.sanitize_for_external("The person needs help.")


def local_assets(tmp_path, monkeypatch):
    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    (checkpoint / "config.json").write_text('{"encoding":"o200k_base"}', encoding="utf-8")
    (checkpoint / "model.safetensors").write_bytes(b"synthetic fixture, not weights")
    monkeypatch.setattr(settings, "privacy_filter_checkpoint", str(checkpoint))
    monkeypatch.setattr(settings, "privacy_filter_device", "cpu")
    monkeypatch.setattr(guard, "_cached_detector", None)
    monkeypatch.setattr(guard, "_cached_key", None)
    return checkpoint


def test_missing_or_corrupt_local_tokenizer_blocks_before_opf(tmp_path, monkeypatch):
    checkpoint = local_assets(tmp_path, monkeypatch)
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(tmp_path / "missing-cache"))
    calls = []
    monkeypatch.setitem(sys.modules, "opf", SimpleNamespace(OPF=lambda **kwargs: calls.append(kwargs)))
    with pytest.raises(guard.PrivacyBlocked):
        guard.sanitize_for_external("The person needs help.")
    assert calls == []
    (checkpoint / "o200k_base.tiktoken").write_bytes(b"corrupt vocabulary")
    with pytest.raises(guard.PrivacyBlocked):
        guard.sanitize_for_external("The person needs help.")
    assert calls == []


def test_explicit_local_model_is_cached_and_inference_is_serialized(tmp_path, monkeypatch):
    checkpoint = local_assets(tmp_path, monkeypatch)
    (checkpoint / "o200k_base.tiktoken").write_bytes(b"preload mocked separately")
    preloads, constructors = [], []
    monkeypatch.setattr(guard, "_preload_tokenizer", lambda *args: preloads.append(args))
    state = {"active": False}
    class Detector:
        def __init__(self, **kwargs):
            constructors.append(kwargs)
        def redact(self, text):
            assert state["active"] is False
            state["active"] = True
            try:
                return result(text)
            finally:
                state["active"] = False
    monkeypatch.setitem(sys.modules, "opf", SimpleNamespace(OPF=Detector))
    with ThreadPoolExecutor(max_workers=6) as pool:
        outputs = list(pool.map(guard.sanitize_for_external, ["The person needs help."] * 12))
    assert outputs == ["The person needs help."] * 12
    assert len(preloads) == 1
    assert constructors == [{"model": str(checkpoint.resolve()), "device": "cpu", "output_text_only": False}]


def test_tokenizer_is_constructed_from_verified_local_bytes_without_remote_loader(tmp_path, monkeypatch):
    checkpoint = local_assets(tmp_path, monkeypatch)
    vocabulary = checkpoint / "o200k_base.tiktoken"
    data = b"YQ== 0\nYg== 1\n"
    vocabulary.write_bytes(data)
    monkeypatch.setattr(guard, "TOKENIZER_HASH", guard.sha256(data).hexdigest())
    registry = SimpleNamespace(_lock=RLock(), ENCODINGS={})
    constructed = []
    def encoding(**kwargs):
        constructed.append(kwargs)
        return "locally-constructed-encoding"
    monkeypatch.setitem(sys.modules, "tiktoken", SimpleNamespace(Encoding=encoding, registry=registry))
    guard._preload_tokenizer(checkpoint, vocabulary)
    assert registry.ENCODINGS == {"o200k_base": "locally-constructed-encoding"}
    assert constructed[0]["mergeable_ranks"] == {b"a": 0, b"b": 1}


def install_private_detector(monkeypatch):
    def detect(text):
        spans = [span(text, word, label) for word, label in (
            ("Alice Example", "private_person"), ("alice@example.com", "private_email")) if word in text]
        return result(text, sorted(spans, key=lambda item: item["start"]))
    install_detector(monkeypatch, detect)


def fake_anthropic(monkeypatch):
    calls = []
    class Client:
        def __init__(self, **kwargs):
            calls.append(("client", kwargs))
            self.messages = self
        def create(self, **kwargs):
            calls.append(("request", kwargs))
            return SimpleNamespace(content=[])
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=Client))
    return calls


def test_legacy_extraction_egress_contains_only_local_filter_output(monkeypatch):
    calls = fake_anthropic(monkeypatch)
    install_private_detector(monkeypatch)
    question = llm._question("dressing")
    llm._anthropic_extract(question, "Alice Example needs dressing help; email alice@example.com.", "en")
    sent = calls[-1][1]["messages"][0]["content"]
    assert "Alice Example" not in sent and "alice@example.com" not in sent
    assert "[PRIVATE_PERSON]" in sent and "[PRIVATE_EMAIL]" in sent


def test_every_legacy_explanation_string_is_filtered_before_client_creation(monkeypatch):
    calls = fake_anthropic(monkeypatch)
    install_private_detector(monkeypatch)
    calc = engine.calculate([], lang="en")
    calc.lines = [CalcLine(card_id="fictional-card", activity_id="dressing", label="Help for Alice Example", hours=20, rule_id="draft-rule")]
    calc.assessor_notes = [AssessorNote(card_id="fictional-note", activity_id="moving_inside", label="Night support",
                                      text="Ask alice@example.com about unknown night care")]
    llm._anthropic_explain(calc, "en")
    sent = calls[-1][1]["messages"][0]["content"]
    assert "Alice Example" not in sent and "alice@example.com" not in sent
    parsed = json.loads(sent)
    assert parsed["lines"][0]["label"] == "Help for [PRIVATE_PERSON]"
    assert "[PRIVATE_EMAIL]" in parsed["assessor_notes"][0]["text"]


def test_final_legacy_payload_checks_identifiers_hidden_in_numeric_fields(monkeypatch):
    calls = fake_anthropic(monkeypatch)
    identifier = "1234010150.0"
    def detect(text):
        spans = [span(text, identifier, "account_number")] if identifier in text else []
        return result(text, spans)
    install_detector(monkeypatch, detect)
    calc = engine.calculate([], lang="en")
    calc.total_hours = 1234010150.0
    llm._anthropic_explain(calc, "en")
    sent = calls[-1][1]["messages"][0]["content"]
    assert identifier not in sent and "[ACCOUNT_NUMBER]" in sent


def test_guard_error_prevents_legacy_client_creation_and_returns_safe_http_status(monkeypatch):
    calls = fake_anthropic(monkeypatch)
    monkeypatch.setattr(settings, "privacy_filter_checkpoint", "")
    monkeypatch.setattr(settings, "mock_llm", False)
    monkeypatch.setattr(settings, "anthropic_api_key", "synthetic-test-key")
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        extraction = client.post("/api/extract", json={"question_id": "dressing", "answer": "Alice Example needs help.", "lang": "en"})
        explanation = client.post("/api/explain", json={"calculation": engine.calculate([], lang="en").model_dump(mode="json"), "lang": "en"})
    assert extraction.status_code == explanation.status_code == 503
    assert extraction.headers["x-privacy-status"] == "unavailable"
    assert "Alice" not in extraction.text and "synthetic-test-key" not in explanation.text
    assert calls == []
