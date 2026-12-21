"""Executes a routed instruction against the in-memory store."""
from datetime import date
from typing import Any

from fastapi import HTTPException, status

from src.app.schemas.voice import InstructionPayload
from src.app.services import task_store


def _require_title(params: dict[str, Any]) -> str:
    title = params.get("title")
    if not isinstance(title, str) or not title.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The command did not include a task title.",
        )
    return title


def _optional_bool(value: Any) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1", "done"}
    return bool(value)


def _optional_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None


def _parse_date(value: Any) -> date | None:
    if value in (None, "", "null"):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"I couldn't understand the date '{value}'. Try 'tomorrow' or 'December 30'.",
        ) from exc


def _known_list(list_id: int | None) -> int | None:
    """Ignore list ids that don't exist (the model guessed), so the task still lands somewhere."""
    if list_id is None:
        return None
    return list_id if any(item.id == list_id for item in task_store.list_lists()) else None


def execute_instruction(
    instruction: InstructionPayload, active_list_id: int | None = None, today: date | None = None
) -> Any:
    params = instruction.params
    route = (instruction.endpoint, instruction.method)
    active = _known_list(active_list_id)

    # ---- lists
    if route == ("/lists", "GET"):
        return [item.model_dump(mode="json") for item in task_store.list_lists()]
    if route == ("/lists", "POST"):
        name = params.get("name")
        return task_store.create_list(name if isinstance(name, str) else None, today).model_dump(mode="json")
    if route == ("/lists/{list_id}", "PATCH"):
        name = params.get("name")
        if not isinstance(name, str) or not name.strip():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Say the new name for the list.")
        return task_store.rename_list(params["list_id"], name).model_dump(mode="json")
    if route == ("/lists/{list_id}", "DELETE"):
        return task_store.delete_list(params["list_id"])

    # ---- tasks
    if route == ("/tasks", "GET"):
        return [task.model_dump(mode="json") for task in task_store.list_tasks(active)]
    if route == ("/tasks", "POST"):
        list_id = _known_list(_optional_int(params.get("list_id"))) or active
        return task_store.create_task(
            _require_title(params), bool(_optional_bool(params.get("done"))), list_id, _parse_date(params.get("due_date"))
        ).model_dump(mode="json")

    task_id = params["task_id"]
    if route == ("/tasks/{task_id}", "PUT"):
        return task_store.replace_task(
            task_id,
            _require_title(params),
            bool(_optional_bool(params.get("done"))),
            _known_list(_optional_int(params.get("list_id"))),
            _parse_date(params.get("due_date")),
        ).model_dump(mode="json")
    if route == ("/tasks/{task_id}", "PATCH"):
        title = params.get("title")
        title = title if isinstance(title, str) and title.strip() else None
        done = _optional_bool(params.get("done"))
        list_id = _known_list(_optional_int(params.get("list_id")))
        extra = {"due_date": _parse_date(params["due_date"])} if "due_date" in params else {}
        if title is None and done is None and list_id is None and not extra:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The command did not say what to change.",
            )
        return task_store.update_task(task_id, title, done, list_id, **extra).model_dump(mode="json")
    if route == ("/tasks/{task_id}", "DELETE"):
        return task_store.delete_task(task_id)

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"Unsupported route: {instruction.method} {instruction.endpoint}.",
    )
