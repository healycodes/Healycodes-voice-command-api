"""In-memory task storage. No database and no files: state lives for the life of the process.

Tasks belong to lists. There is always at least one list ("My tasks").
"""
from datetime import date, datetime
from threading import RLock

from fastapi import HTTPException, status

from src.app.schemas.voice import Task, TaskList

# Module-level state required by the project.
tasks: list[dict] = []
lists: list[dict] = []
_next_id = 1
_next_list_id = 1
_lock = RLock()

DEFAULT_LIST_NAME = "My tasks"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _find(task_id: int) -> dict:
    for task in tasks:
        if task["id"] == task_id:
            return task
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Task {task_id} not found.")


def _find_list(list_id: int) -> dict:
    for item in lists:
        if item["id"] == list_id:
            return item
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"List {list_id} not found.")


def _clean_title(title: str) -> str:
    cleaned = " ".join(str(title).split())
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Task title cannot be empty.")
    return cleaned


def _list_out(item: dict) -> TaskList:
    own = [t for t in tasks if t["list_id"] == item["id"]]
    return TaskList(**item, task_count=len(own), open_count=sum(1 for t in own if not t["done"]))


def _ensure_default_list() -> None:
    global _next_list_id
    if not lists:
        lists.append({"id": _next_list_id, "name": DEFAULT_LIST_NAME, "created_at": _now()})
        _next_list_id += 1


def dated_list_name(today: date | None = None) -> str:
    day = today or date.today()
    return f"List · {day.strftime('%b')} {day.day}, {day.year}"


# ----------------------------------------------------------------- lists

def list_lists() -> list[TaskList]:
    with _lock:
        _ensure_default_list()
        return [_list_out(item) for item in lists]


def default_list_id() -> int:
    with _lock:
        _ensure_default_list()
        return lists[0]["id"]


def create_list(name: str | None = None, today: date | None = None) -> TaskList:
    global _next_list_id
    with _lock:
        _ensure_default_list()
        clean = " ".join((name or "").split()) or dated_list_name(today)
        base, n = clean, 2
        while any(item["name"].lower() == clean.lower() for item in lists):
            clean = f"{base} ({n})"
            n += 1
        item = {"id": _next_list_id, "name": clean, "created_at": _now()}
        _next_list_id += 1
        lists.append(item)
        return _list_out(item)


def rename_list(list_id: int, name: str) -> TaskList:
    with _lock:
        item = _find_list(list_id)
        clean = " ".join(name.split())
        if not clean:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="List name cannot be empty.")
        item["name"] = clean
        return _list_out(item)


def delete_list(list_id: int) -> dict[str, str]:
    with _lock:
        item = _find_list(list_id)
        if len(lists) == 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You need at least one list. Create another list before deleting this one.",
            )
        removed = [t for t in tasks if t["list_id"] == list_id]
        for task in removed:
            tasks.remove(task)
        lists.remove(item)
    return {"message": f"List '{item['name']}' deleted with {len(removed)} task(s)."}


# ----------------------------------------------------------------- tasks

def list_tasks(list_id: int | None = None) -> list[Task]:
    with _lock:
        _ensure_default_list()
        if list_id is not None:
            _find_list(list_id)
        return [Task(**t) for t in tasks if list_id is None or t["list_id"] == list_id]


def create_task(title: str, done: bool = False, list_id: int | None = None, due_date: date | None = None) -> Task:
    global _next_id
    with _lock:
        target = _find_list(list_id)["id"] if list_id is not None else default_list_id()
        task = {
            "id": _next_id,
            "title": _clean_title(title),
            "done": bool(done),
            "list_id": target,
            "due_date": due_date,
            "created_at": _now(),
        }
        _next_id += 1
        tasks.append(task)
        return Task(**task)


def replace_task(task_id: int, title: str, done: bool, list_id: int | None = None, due_date: date | None = None) -> Task:
    with _lock:
        task = _find(task_id)
        task["title"] = _clean_title(title)
        task["done"] = bool(done)
        if list_id is not None:
            task["list_id"] = _find_list(list_id)["id"]
        task["due_date"] = due_date
        return Task(**task)


_UNSET = object()


def update_task(task_id: int, title: str | None = None, done: bool | None = None,
                list_id: int | None = None, due_date: object = _UNSET) -> Task:
    """Partial update. Pass due_date=None to clear it; leave it out to keep it."""
    with _lock:
        task = _find(task_id)
        if title is not None:
            task["title"] = _clean_title(title)
        if done is not None:
            task["done"] = bool(done)
        if list_id is not None:
            task["list_id"] = _find_list(list_id)["id"]
        if due_date is not _UNSET:
            task["due_date"] = due_date
        return Task(**task)


def delete_task(task_id: int) -> dict[str, str]:
    with _lock:
        task = _find(task_id)
        tasks.remove(task)
    return {"message": f"Task {task_id} deleted."}


def reset() -> None:
    """Clear everything and restart IDs. Used by tests."""
    global _next_id, _next_list_id
    with _lock:
        tasks.clear()
        lists.clear()
        _next_id = 1
        _next_list_id = 1
