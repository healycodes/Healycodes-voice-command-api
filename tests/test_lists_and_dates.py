from datetime import date

from src.app.services import task_store


def test_default_list_exists_and_tasks_go_there(client):
    lists = client.get("/lists").json()
    assert [item["name"] for item in lists] == ["My tasks"]
    task = client.post("/tasks", json={"title": "Buy milk"}).json()
    assert task["list_id"] == lists[0]["id"] and task["due_date"] is None and task["created_at"]


def test_new_list_without_name_uses_todays_date(client):
    body = client.post("/lists", json={}).json()
    today = date.today()
    assert body["name"] == f"List · {today.strftime('%b')} {today.day}, {today.year}"
    assert client.post("/lists", json={}).json()["name"].endswith("(2)")  # no duplicate names


def test_tasks_filter_by_list_and_counts(client):
    work = client.post("/lists", json={"name": "Work"}).json()
    client.post("/tasks", json={"title": "Home thing"})
    client.post("/tasks", json={"title": "Send report", "list_id": work["id"]})
    client.post("/tasks", json={"title": "Book room", "list_id": work["id"], "done": True})
    titles = [t["title"] for t in client.get("/tasks", params={"list_id": work["id"]}).json()]
    assert titles == ["Send report", "Book room"]
    work_out = next(item for item in client.get("/lists").json() if item["id"] == work["id"])
    assert (work_out["task_count"], work_out["open_count"]) == (2, 1)
    assert client.get("/tasks", params={"list_id": 99}).status_code == 404


def test_due_date_set_change_and_clear(client):
    task = client.post("/tasks", json={"title": "Dentist", "due_date": "2026-12-22"}).json()
    assert task["due_date"] == "2026-12-22"
    assert client.patch(f"/tasks/{task['id']}", json={"done": True}).json()["due_date"] == "2026-12-22"  # kept
    assert client.patch(f"/tasks/{task['id']}", json={"due_date": None}).json()["due_date"] is None  # cleared
    assert client.post("/tasks", json={"title": "x", "due_date": "tomorrow"}).status_code == 422


def test_rename_and_delete_list(client):
    work = client.post("/lists", json={"name": "Work"}).json()
    client.post("/tasks", json={"title": "Report", "list_id": work["id"]})
    assert client.patch(f"/lists/{work['id']}", json={"name": "Office"}).json()["name"] == "Office"
    assert client.delete(f"/lists/{work['id']}").status_code == 200
    assert client.get("/tasks").json() == []
    only = client.get("/lists").json()[0]["id"]
    assert client.delete(f"/lists/{only}").status_code == 409  # never delete the last list


def test_voice_adds_to_active_list_with_date(client, fake_groq):
    groceries = client.post("/lists", json={"name": "Groceries"}).json()
    fake_groq.next_instruction = {"endpoint": "/tasks", "method": "POST", "params": {"title": "Call dentist", "due_date": "2026-12-22"}}
    body = client.post("/transcribe", json={"transcription": "add call dentist tomorrow", "list_id": groceries["id"], "today": "2026-12-21"}).json()
    assert body["result"]["list_id"] == groceries["id"] and body["result"]["due_date"] == "2026-12-22"
    sent = fake_groq.last_chat_messages[-1]["content"]
    assert "TODAY: Monday 2026-12-21" in sent and f"ACTIVE LIST: {groceries['id']}" in sent and "Groceries" in sent


def test_voice_creates_a_named_list(client, fake_groq):
    fake_groq.next_instruction = {"endpoint": "/lists", "method": "POST", "params": {"name": "Work"}}
    body = client.post("/transcribe", json={"transcription": "create a new list called work"}).json()
    assert body["result"]["name"] == "Work"
    assert [item.name for item in task_store.list_lists()] == ["My tasks", "Work"]


def test_voice_deletes_list_by_numeric_endpoint(client, fake_groq):
    work = client.post("/lists", json={"name": "Work"}).json()
    fake_groq.next_instruction = {"endpoint": f"/lists/{work['id']}", "method": "DELETE", "params": {}}
    body = client.post("/instruction", json={"transcription": "delete the work list"}).json()
    assert body == {"endpoint": "/lists/{list_id}", "method": "DELETE", "params": {"list_id": work["id"]}}


def test_model_guessing_unknown_list_falls_back_to_active(client, fake_groq):
    fake_groq.next_instruction = {"endpoint": "/tasks", "method": "POST", "params": {"title": "Milk", "list_id": 42}}
    body = client.post("/transcribe", json={"transcription": "add milk to shopping"}).json()
    assert body["result"]["list_id"] == 1
