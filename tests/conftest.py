import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.app.core.config import get_settings
from src.app.services import groq_client, task_store


class FakeGroq:
    """Stands in for the Groq SDK so tests never call the network."""

    def __init__(self):
        self.next_instruction: dict | str = {"endpoint": "/tasks", "method": "GET", "params": {}}
        self.next_transcription = "add buy groceries to my list"
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._chat))
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._transcribe))
        self.last_chat_messages = None

    def _chat(self, **kwargs):
        self.last_chat_messages = kwargs["messages"]
        content = self.next_instruction if isinstance(self.next_instruction, str) else json.dumps(self.next_instruction)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    def _transcribe(self, **kwargs):
        return SimpleNamespace(text=self.next_transcription)


@pytest.fixture()
def fake_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    get_settings.cache_clear()
    fake = FakeGroq()
    monkeypatch.setattr("src.app.services.instruction_router.get_groq_client", lambda: fake)
    monkeypatch.setattr("src.app.services.transcription.get_groq_client", lambda: fake)
    return fake


@pytest.fixture()
def client(fake_groq):
    task_store.reset()
    from src.main import app

    with TestClient(app) as test_client:
        yield test_client
    task_store.reset()
