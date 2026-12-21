import httpx
import groq
from fastapi.testclient import TestClient


def test_health_endpoint(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_frontend_is_served_from_the_same_address(tmp_path, monkeypatch, fake_groq):
    from src.app import main as main_module

    (tmp_path / "index.html").write_text("<h1>Voice Tasks</h1>")
    monkeypatch.setattr(main_module, "FRONTEND_DIST", tmp_path)
    app = main_module.create_app()
    with TestClient(app) as c:
        assert "Voice Tasks" in c.get("/").text
        assert c.get("/tasks").status_code == 200  # API routes still win over the page


def test_silence_hallucination_is_reported_clearly(client, fake_groq):
    fake_groq.next_transcription = "Thank you for watching!"
    response = client.post("/transcribe", files={"file": ("r.webm", b"audio", "audio/webm")})
    assert response.status_code == 422
    assert "didn't catch that" in response.json()["detail"]


def test_whisper_gets_vocabulary_hint_in_english(client, fake_groq, monkeypatch):
    seen = {}

    def capture(**kwargs):
        seen.update(kwargs)
        return type("R", (), {"text": "add milk"})()

    fake_groq.audio.transcriptions.create = capture
    client.post("/transcribe", files={"file": ("r.webm", b"audio", "audio/webm")}, data={"language": "en"})
    assert "To-do list" in seen["prompt"] and seen["language"] == "en"


def test_bad_api_key_gives_actionable_message(client, fake_groq):
    request = httpx.Request("POST", "https://api.groq.com")
    response = httpx.Response(401, request=request)

    def reject(**kwargs):
        raise groq.AuthenticationError("bad key", response=response, body=None)

    fake_groq.chat.completions.create = reject
    result = client.post("/instruction", json={"transcription": "add milk"})
    assert result.status_code == 401
    assert "API key" in result.json()["detail"]


def test_no_internet_gives_actionable_message(client, fake_groq):
    def offline(**kwargs):
        raise groq.APIConnectionError(request=httpx.Request("POST", "https://api.groq.com"))

    fake_groq.audio.transcriptions.create = offline
    result = client.post("/transcribe", files={"file": ("r.webm", b"audio", "audio/webm")})
    assert result.status_code == 503
    assert "internet" in result.json()["detail"]
