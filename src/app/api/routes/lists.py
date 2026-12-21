from fastapi import APIRouter, status

from src.app.schemas.voice import TaskList, TaskListCreate, TaskListUpdate
from src.app.services import task_store

router = APIRouter(prefix="/lists", tags=["lists"])


@router.get("", response_model=list[TaskList])
def get_lists() -> list[TaskList]:
    return task_store.list_lists()


@router.post("", response_model=TaskList, status_code=status.HTTP_201_CREATED)
def create_list(payload: TaskListCreate | None = None) -> TaskList:
    return task_store.create_list(payload.name if payload else None)


@router.patch("/{list_id}", response_model=TaskList)
def rename_list(list_id: int, payload: TaskListUpdate) -> TaskList:
    return task_store.rename_list(list_id, payload.name)


@router.delete("/{list_id}")
def delete_list(list_id: int) -> dict[str, str]:
    return task_store.delete_list(list_id)
