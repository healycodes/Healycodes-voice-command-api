from src.app.services import task_store


def test_instruction_only_routes_and_does_not_execute(client, fake_groq):
    fake_groq.next_instruction = {"endpoint": "/tasks", "method": "post", "params": {"title": "Buy groceries"}}
    response = client.post("/instruction", json={"transcription": "add buy groceries"})
    assert response.json() == {"endpoint": "/tasks", "method": "POST", "params": {"title": "Buy groceries"}}
    assert task_store.list_tasks() == []  # nothing was created


def test_instruction_normalises_numeric_endpoint(client, fake_groq):
    fake_groq.next_instruction = {"endpoint": "/tasks/3", "method": "DELETE", "params": {}}
    body = client.post("/instruction", json={"transcription": "delete task three"}).json()
    assert body == {"endpoint": "/tasks/{task_id}", "method": "DELETE", "params": {"task_id": 3}}


def test_router_sends_current_tasks_to_the_model(client, fake_groq):
    client.post("/tasks", json={"title": "Buy groceries"})
    client.post("/instruction", json={"transcription": "mark groceries as done"})
    assert "Buy groceries" in fake_groq.last_chat_messages[-1]["content"]


def test_transcribe_audio_runs_full_flow(client, fake_groq):
    fake_groq.next_instruction = {"endpoint": "/tasks", "method": "POST", "params": {"title": "Buy groceries"}}
    response = client.post(
        "/transcribe",
        files={"file": ("recording.webm", b"fake-audio", "audio/webm")},
        data={"language": "en"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["transcription"] == "add buy groceries to my list"
    assert body["instruction"] == {"endpoint": "/tasks", "method": "POST", "params": {"title": "Buy groceries"}}
    assert {k: body["result"][k] for k in ("id", "title", "done")} == {"id": 1, "title": "Buy groceries", "done": False}


def test_transcribe_manual_text_marks_task_done(client, fake_groq):
    client.post("/tasks", json={"title": "Buy groceries"})
    fake_groq.next_instruction = {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 1, "done": True}}
    body = client.post("/transcribe", json={"transcription": "I bought the groceries"}).json()
    assert {k: body["result"][k] for k in ("id", "title", "done")} == {"id": 1, "title": "Buy groceries", "done": True}


def test_transcribe_rejects_empty_audio(client):
    response = client.post("/transcribe", files={"file": ("r.webm", b"", "audio/webm")})
    assert response.status_code == 400


def test_invalid_model_output_gives_clear_error(client, fake_groq):
    fake_groq.next_instruction = "not json"
    response = client.post("/instruction", json={"transcription": "hello"})
    assert response.status_code == 502


def test_unsupported_route_is_rejected(client, fake_groq):
    fake_groq.next_instruction = {"endpoint": "/users", "method": "GET", "params": {}}
    assert client.post("/instruction", json={"transcription": "show users"}).status_code == 422
