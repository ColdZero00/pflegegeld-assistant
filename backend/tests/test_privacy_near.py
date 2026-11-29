"""NEAR AI privacy filter: placeholders like the local filter, fail closed on anything odd. Fictional text only."""
import json

import httpx
import pytest

from app import privacy_guard, privacy_near
from app.config import settings
from app.privacy_guard import PrivacyBlocked, sanitize_for_external


@pytest.fixture
def near(monkeypatch):
    monkeypatch.setattr(settings, "privacy_filter", "nearai")
    monkeypatch.setattr(settings, "nearai_api_key", "synthetic-test-key")

    def install(handler):
        real = httpx.Client
        monkeypatch.setattr(privacy_near.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler)))
    return install


def answering(spans_for):
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/privacy/classify" and body["model"] == "openai/privacy-filter"
        assert request.headers["Authorization"] == "Bearer synthetic-test-key"
        return httpx.Response(200, json={"id": "pt-1", "model": body["model"],
                                         "data": [{"index": 0, "spans": spans_for(body["input"])}]})
    return handler


def span(text, word, category):
    start = text.index(word)
    return {"category": category, "start": start, "end": start + len(word), "text": word, "score": 0.99}


def test_names_and_addresses_become_placeholders_care_facts_stay(near):
    text = "Meine Tochter Erika Musterfrau aus der Musterstraße 5 hilft jeden Morgen beim Anziehen."
    near(answering(lambda t: [span(t, " Erika Musterfrau", "private_person"), span(t, " Musterstraße 5", "private_address")]))
    assert privacy_guard.filter_configured()
    assert sanitize_for_external(text) == "Meine Tochter [PRIVATE_PERSON] aus der [PRIVATE_ADDRESS] hilft jeden Morgen beim Anziehen."


@pytest.mark.parametrize("handler", [
    lambda request: httpx.Response(401, json={"error": "bad key"}),
    lambda request: httpx.Response(200, json={"data": []}),
    lambda request: httpx.Response(200, json={"data": [{"index": 0, "spans": [
        {"category": "private_person", "start": 0, "end": 3, "text": "Bob", "score": 0.9}]}]}),
    lambda request: httpx.Response(200, json={"data": [{"index": 0, "spans": [
        {"category": "something_new", "start": 0, "end": 3, "text": "Sie", "score": 0.9}]}]}),
])
def test_any_failure_or_mismatch_blocks_the_text(near, handler):
    near(handler)
    with pytest.raises(PrivacyBlocked):
        sanitize_for_external("Sie braucht Hilfe beim Waschen.")


def test_without_a_key_nothing_is_sent(near, monkeypatch):
    monkeypatch.setattr(settings, "nearai_api_key", "")
    assert not privacy_guard.filter_configured()
    with pytest.raises(PrivacyBlocked):
        sanitize_for_external("Sie braucht Hilfe beim Waschen.")


def test_patterns_mode_needs_no_model_and_masks_fixed_patterns(monkeypatch):
    monkeypatch.setattr(settings, "privacy_filter", "patterns")
    assert privacy_guard.filter_configured()
    safe = sanitize_for_external("Schreiben Sie an erika@example.org, sie braucht Hilfe.")
    assert "erika@example.org" not in safe and "braucht Hilfe" in safe
