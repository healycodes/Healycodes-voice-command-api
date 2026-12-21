from fastapi import APIRouter, Query, status

from src.app.schemas.voice import Task, TaskCreate, TaskReplace, TaskUpdate
from src.app.services import task_store

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[Task])
def get_tasks(list_id: int | None = Query(default=None, description="Only tasks of this list")) -> list[Task]:
    return task_store.list_tasks(list_id)


@router.post("", response_model=Task, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate) -> Task:
    return task_store.create_task(payload.title, payload.done, payload.list_id, payload.due_date)


@router.put("/{task_id}", response_model=Task)
def replace_task(task_id: int, payload: TaskReplace) -> Task:
    return task_store.replace_task(task_id, payload.title, payload.done, payload.list_id, payload.due_date)


@router.patch("/{task_id}", response_model=Task)
def update_task(task_id: int, payload: TaskUpdate) -> Task:
    extra = {"due_date": payload.due_date} if "due_date" in payload.model_fields_set else {}
    return task_store.update_task(task_id, payload.title, payload.done, payload.list_id, **extra)


@router.delete("/{task_id}")
def delete_task(task_id: int) -> dict[str, str]:
    return task_store.delete_task(task_id)
