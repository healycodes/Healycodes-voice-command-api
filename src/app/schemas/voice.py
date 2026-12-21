from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1)
    done: bool = False
    list_id: int | None = Field(default=None, description="List to add to. Defaults to the first list.")
    due_date: date | None = Field(default=None, description="Optional due date, YYYY-MM-DD.")


class TaskReplace(BaseModel):
    title: str = Field(..., min_length=1)
    done: bool
    list_id: int | None = None
    due_date: date | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1)
    done: bool | None = None
    list_id: int | None = None
    due_date: date | None = Field(default=None, description="Send null to remove the due date.")


class Task(BaseModel):
    id: int
    title: str
    done: bool
    list_id: int
    due_date: date | None = None
    created_at: str


class TaskListCreate(BaseModel):
    name: str | None = Field(default=None, description="Leave empty to name the list with today's date.")


class TaskListUpdate(BaseModel):
    name: str = Field(..., min_length=1)


class TaskList(BaseModel):
    id: int
    name: str
    created_at: str
    task_count: int
    open_count: int


class InstructionRequest(BaseModel):
    transcription: str = Field(..., min_length=1)
    list_id: int | None = None
    today: date | None = None


class InstructionPayload(BaseModel):
    endpoint: str = Field(..., min_length=1)
    method: str = Field(..., min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)


class TranscribeFlowResponse(BaseModel):
    transcription: str = Field(..., min_length=1)
    instruction: InstructionPayload
    result: Any
