def test_create_and_list_tasks_with_incremental_ids(client):
    first = client.post("/tasks", json={"title": "Buy groceries"}).json()
    second = client.post("/tasks", json={"title": "Call mom"}).json()
    assert (first["id"], second["id"]) == (1, 2)
    assert client.get("/tasks").json() == [first, second]


def test_put_replaces_and_patch_updates(client):
    client.post("/tasks", json={"title": "Draft"})
    body = client.put("/tasks/1", json={"title": "Final", "done": True}).json()
    assert {k: body[k] for k in ("id", "title", "done")} == {"id": 1, "title": "Final", "done": True}
    assert client.patch("/tasks/1", json={"done": False}).json()["done"] is False


def test_delete_removes_task_and_ids_are_not_reused(client):
    client.post("/tasks", json={"title": "A"})
    assert client.delete("/tasks/1").status_code == 200
    assert client.get("/tasks").json() == []
    assert client.post("/tasks", json={"title": "B"}).json()["id"] == 2


def test_missing_task_returns_404(client):
    assert client.patch("/tasks/99", json={"done": True}).status_code == 404
    assert client.delete("/tasks/99").status_code == 404


def test_blank_title_is_rejected(client):
    assert client.post("/tasks", json={"title": "   "}).status_code == 422
