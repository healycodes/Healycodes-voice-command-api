"""Executes a routed instruction against the in-memory task store."""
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


def execute_instruction(instruction: InstructionPayload) -> Any:
    params = instruction.params
    route = (instruction.endpoint, instruction.method)

    if route == ("/tasks", "GET"):
        return [task.model_dump() for task in task_store.list_tasks()]
    if route == ("/tasks", "POST"):
        return task_store.create_task(_require_title(params), bool(_optional_bool(params.get("done")))).model_dump()

    task_id = params["task_id"]
    if route == ("/tasks/{task_id}", "PUT"):
        return task_store.replace_task(task_id, _require_title(params), bool(_optional_bool(params.get("done")))).model_dump()
    if route == ("/tasks/{task_id}", "PATCH"):
        title = params.get("title")
        done = _optional_bool(params.get("done"))
        if (title is None or not str(title).strip()) and done is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The command did not say what to change.",
            )
        return task_store.update_task(task_id, title if title and str(title).strip() else None, done).model_dump()
    if route == ("/tasks/{task_id}", "DELETE"):
        return task_store.delete_task(task_id)

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"Unsupported route: {instruction.method} {instruction.endpoint}.",
    )
