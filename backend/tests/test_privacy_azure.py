"""Azure PII filter: placeholders like the local filter, fail closed on anything odd. Fictional text only."""
import httpx
import pytest

from app import privacy_azure, privacy_guard
from app.config import settings
from app.privacy_guard import PrivacyBlocked, sanitize_for_external


@pytest.fixture
def azure(monkeypatch):
    monkeypatch.setattr(settings, "privacy_filter", "azure")
    monkeypatch.setattr(settings, "azure_language_endpoint", "https://example-language.cognitiveservices.azure.com/")
    monkeypatch.setattr(settings, "azure_language_key", "synthetic-test-key")
    replies = {}

    def install(handler):
        real = httpx.Client
        monkeypatch.setattr(privacy_azure.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler)))
    replies["install"] = install
    return replies


def _answer(entities_for):
    def handler(request):
        body = __import__("json").loads(request.content)
        assert request.headers["Ocp-Apim-Subscription-Key"] == "synthetic-test-key"
        assert body["parameters"]["stringIndexType"] == "UnicodeCodePoint"
        docs = [{"id": d["id"], "entities": entities_for(d["text"]), "warnings": []} for d in body["analysisInput"]["documents"]]
        return httpx.Response(200, json={"kind": "PiiEntityRecognitionResults", "results": {"documents": docs, "errors": []}})
    return handler


def entity(text, word, category, score=0.95):
    start = text.index(word)
    return {"text": word, "category": category, "offset": start, "length": len(word), "confidenceScore": score}


def test_names_and_addresses_become_placeholders_but_care_facts_stay(azure):
    text = "Meine Tochter Erika Musterfrau aus der Musterstraße 5 hilft jeden Morgen beim Anziehen."
    azure["install"](_answer(lambda t: [entity(t, "Erika Musterfrau", "Person"), entity(t, "Musterstraße 5", "Address"),
                                        entity(t, "jeden Morgen", "DateTime")]))
    assert privacy_guard.filter_configured()
    safe = sanitize_for_external(text)
    assert safe == "Meine Tochter [PRIVATE_PERSON] aus der [PRIVATE_ADDRESS] hilft jeden Morgen beim Anziehen."


def test_account_like_categories_and_umlauts_are_masked(azure):
    text = "Frau Müller, IBAN AT61 1904 3002 3457 3201, braucht Hilfe."
    azure["install"](_answer(lambda t: [entity(t, "Müller", "Person"), entity(t, "AT61 1904 3002 3457 3201",
                                                                           "InternationalBankingAccountNumber")]))
    assert sanitize_for_external(text) == "Frau [PRIVATE_PERSON], IBAN [ACCOUNT_NUMBER], braucht Hilfe."


@pytest.mark.parametrize("handler", [
    lambda request: httpx.Response(401, json={"error": {"message": "bad key"}}),
    lambda request: httpx.Response(200, json={"results": {"documents": [], "errors": [{"id": "0"}]}}),
    lambda request: httpx.Response(200, json={"results": {"documents": [{"id": "0", "entities": [
        {"text": "Somebody", "category": "Person", "offset": 0, "length": 8, "confidenceScore": 0.9}]}], "errors": []}}),
])
def test_any_failure_or_mismatch_blocks_the_text(azure, handler):
    azure["install"](handler)
    with pytest.raises(PrivacyBlocked):
        sanitize_for_external("Sie braucht Hilfe beim Waschen.")


def test_not_configured_blocks_and_reports_unconfigured(azure, monkeypatch):
    monkeypatch.setattr(settings, "azure_language_key", "")
    assert not privacy_guard.filter_configured()
    with pytest.raises(PrivacyBlocked):
        sanitize_for_external("Sie braucht Hilfe beim Waschen.")


def test_long_text_is_split_into_azure_sized_documents(azure):
    seen = []
    def entities(t):
        seen.append(len(t))
        return [entity(t, "Erika", "Person")] if "Erika" in t else []
    azure["install"](_answer(entities))
    text = ("Sie braucht Hilfe. " * 400) + "Erika hilft."
    safe = sanitize_for_external(text)
    assert max(seen) <= 5000 and len(seen) >= 2 and safe.endswith("[PRIVATE_PERSON] hilft.")
