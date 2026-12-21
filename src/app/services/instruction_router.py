"""Turns a plain-text command into routing JSON using a Groq LLM.

No keyword rules: the model decides the intent. This module only routes; it never
executes the action.
"""
import json

from fastapi import HTTPException, status
from pydantic import ValidationError

from src.app.core.config import get_settings
from src.app.schemas.voice import InstructionPayload
from src.app.services import task_store
from src.app.services.groq_client import get_groq_client, groq_error

ALLOWED_ROUTES = {
    ("/tasks", "GET"),
    ("/tasks", "POST"),
    ("/tasks/{task_id}", "PUT"),
    ("/tasks/{task_id}", "PATCH"),
    ("/tasks/{task_id}", "DELETE"),
}

SYSTEM_PROMPT = """You route voice commands for a to-do list API.
Reply with ONE JSON object and nothing else, in this exact shape:
{"endpoint": "...", "method": "...", "params": {...}}

Available routes:
- List tasks:            {"endpoint": "/tasks", "method": "GET", "params": {}}
- Create a task:         {"endpoint": "/tasks", "method": "POST", "params": {"title": "<short title>"}}
- Replace a task:        {"endpoint": "/tasks/{task_id}", "method": "PUT", "params": {"task_id": <id>, "title": "<title>", "done": <true|false>}}
- Partly update a task:  {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": <id>, "title": "<new title, optional>", "done": <true|false, optional>}}
- Delete a task:         {"endpoint": "/tasks/{task_id}", "method": "DELETE", "params": {"task_id": <id>}}

Rules:
- The command may be in any language. Keep task titles in the user's language, short, with a capital first letter.
- Marking a task as done, completed, finished or not done is a PATCH with "done".
- Renaming a task is a PATCH with "title".
- When the user refers to a task by name or by position, pick its id from the current task list.
- Use the literal endpoint "/tasks/{task_id}" and put the id in params.task_id as an integer.
- "First", "second", "last" refer to positions in the current task list, not to ids.
- Ignore filler words ("please", "can you", "um"). Never put words like "add" or "to my list" in the title.
- If the command is not about tasks, or no matching task exists, use the GET route.

Examples (current tasks: [{"id": 4, "title": "Buy groceries", "done": false}, {"id": 7, "title": "Call mom", "done": false}]):
- "can you add pay the rent to my list" -> {"endpoint": "/tasks", "method": "POST", "params": {"title": "Pay the rent"}}
- "I bought the groceries" -> {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 4, "done": true}}
- "mark the last one as done" -> {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 7, "done": true}}
- "uncheck groceries" -> {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 4, "done": false}}
- "change call mom to call dad" -> {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 7, "title": "Call dad"}}
- "remove the first task" -> {"endpoint": "/tasks/{task_id}", "method": "DELETE", "params": {"task_id": 4}}
- "what's on my list" -> {"endpoint": "/tasks", "method": "GET", "params": {}}
"""


def _current_tasks_context() -> str:
    current = [task.model_dump() for task in task_store.list_tasks()]
    return json.dumps(current, ensure_ascii=False)


def _validate(raw: str) -> InstructionPayload:
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The language model returned a response that is not valid JSON. Try again.",
        ) from exc

    try:
        payload = InstructionPayload(**data)
    except (ValidationError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The language model returned an incomplete instruction. Try again.",
        ) from exc

    payload.method = payload.method.upper()
    endpoint = payload.endpoint.strip()
    # Accept "/tasks/3" as well as "/tasks/{task_id}" and normalise it.
    if endpoint.startswith("/tasks/") and endpoint != "/tasks/{task_id}":
        maybe_id = endpoint.removeprefix("/tasks/")
        if maybe_id.isdigit():
            payload.params.setdefault("task_id", int(maybe_id))
            endpoint = "/tasks/{task_id}"
    payload.endpoint = endpoint

    if (payload.endpoint, payload.method) not in ALLOWED_ROUTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported route: {payload.method} {payload.endpoint}.",
        )
    if payload.endpoint == "/tasks/{task_id}":
        try:
            payload.params["task_id"] = int(payload.params.get("task_id"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="I couldn't tell which task you meant. Try naming it.",
            ) from exc
    return payload


def route_instruction(transcription: str) -> InstructionPayload:
    text = transcription.strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The transcription is empty.",
        )

    settings = get_settings()
    client = get_groq_client()
    try:
        completion = client.chat.completions.create(
            model=settings.groq_model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Current tasks: {_current_tasks_context()}\nCommand: {text}"},
            ],
        )
    except HTTPException:
        raise
    except Exception as exc:  # network errors, auth errors, rate limits from Groq
        raise groq_error(exc, "understand the command") from exc

    content = completion.choices[0].message.content if completion.choices else None
    return _validate(content)
