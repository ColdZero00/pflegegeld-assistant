"""The streamed upload arrives as a bytearray; the OpenAI request must still be sent."""
import httpx

from app import transcription
from app.config import settings


def test_openai_transcription_accepts_the_streamed_bytearray(monkeypatch):
    sent = {}

    def handler(request):
        sent["size"] = len(request.read())
        return httpx.Response(200, json={"text": "Sie kann sich nicht selbst anziehen."})

    real_client = httpx.Client
    monkeypatch.setattr(transcription.httpx if hasattr(transcription, "httpx") else httpx, "Client",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-test-key")
    text = transcription._transcribe_openai(bytearray(b"fake-webm-audio"), "de", "audio/webm")
    assert text == "Sie kann sich nicht selbst anziehen." and sent["size"] > 0
