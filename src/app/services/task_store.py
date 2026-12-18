"""In-memory task storage. No database and no files: state lives for the life of the process."""
from threading import Lock

from fastapi import HTTPException, status

from src.app.schemas.voice import Task

# Module-level state required by the project: a list of tasks with id, title and done.
tasks: list[dict] = []
_next_id = 1
_lock = Lock()


def _find(task_id: int) -> dict:
    for task in tasks:
        if task["id"] == task_id:
            return task
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Task {task_id} not found.",
    )


def _clean_title(title: str) -> str:
    cleaned = title.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Task title cannot be empty.",
        )
    return cleaned


def list_tasks() -> list[Task]:
    return [Task(**task) for task in tasks]


def create_task(title: str, done: bool = False) -> Task:
    global _next_id
    with _lock:
        task = {"id": _next_id, "title": _clean_title(title), "done": bool(done)}
        _next_id += 1
        tasks.append(task)
    return Task(**task)


def replace_task(task_id: int, title: str, done: bool) -> Task:
    with _lock:
        task = _find(task_id)
        task["title"] = _clean_title(title)
        task["done"] = bool(done)
    return Task(**task)


def update_task(task_id: int, title: str | None = None, done: bool | None = None) -> Task:
    with _lock:
        task = _find(task_id)
        if title is not None:
            task["title"] = _clean_title(title)
        if done is not None:
            task["done"] = bool(done)
    return Task(**task)


def delete_task(task_id: int) -> dict[str, str]:
    with _lock:
        task = _find(task_id)
        tasks.remove(task)
    return {"message": f"Task {task_id} deleted."}


def reset() -> None:
    """Clear all tasks and restart IDs. Used by tests."""
    global _next_id
    with _lock:
        tasks.clear()
        _next_id = 1
