"""Turns a plain-text command into routing JSON using a Groq LLM.

No keyword rules: the model decides the intent. This module only routes; it never
executes the action.
"""
import json
from datetime import date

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
    ("/lists", "GET"),
    ("/lists", "POST"),
    ("/lists/{list_id}", "PATCH"),
    ("/lists/{list_id}", "DELETE"),
}

SYSTEM_PROMPT = """You route voice commands for a to-do app with several lists.
Reply with ONE JSON object and nothing else, in this exact shape:
{"endpoint": "...", "method": "...", "params": {...}}

Available routes:
- Show tasks:            {"endpoint": "/tasks", "method": "GET", "params": {}}
- Create a task:         {"endpoint": "/tasks", "method": "POST", "params": {"title": "<short title>", "list_id": <id, optional>, "due_date": "<YYYY-MM-DD, optional>"}}
- Replace a task:        {"endpoint": "/tasks/{task_id}", "method": "PUT", "params": {"task_id": <id>, "title": "<title>", "done": <true|false>}}
- Partly update a task:  {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": <id>, "title": "<optional>", "done": <optional>, "due_date": "<YYYY-MM-DD or null, optional>", "list_id": <optional, move to list>}}
- Delete a task:         {"endpoint": "/tasks/{task_id}", "method": "DELETE", "params": {"task_id": <id>}}
- Show lists:            {"endpoint": "/lists", "method": "GET", "params": {}}
- Create a list:         {"endpoint": "/lists", "method": "POST", "params": {"name": "<name, or omit to use today's date>"}}
- Rename a list:         {"endpoint": "/lists/{list_id}", "method": "PATCH", "params": {"list_id": <id>, "name": "<new name>"}}
- Delete a list:         {"endpoint": "/lists/{list_id}", "method": "DELETE", "params": {"list_id": <id>}}

Rules:
- The command may be in any language. Keep titles and names in the user's language, short, with a capital first letter.
- Marking a task as done, completed, finished or not done is a PATCH with "done". Renaming is a PATCH with "title".
- Dates: turn "today", "tomorrow", "on Friday", "next week", "December 30th" into an exact YYYY-MM-DD using TODAY below. "Next week" means next Monday. Never put the date words in the title. "Remove the date" is a PATCH with "due_date": null.
- Tasks are added to the ACTIVE LIST unless the user names another list ("add milk to groceries"); then use that list's id. If the named list does not exist, still create the task in the active list.
- When the user refers to a task or list by name or by position, pick its id from the data below. "First", "second", "last" are positions in the active list, not ids.
- Ignore filler words ("please", "can you", "um"). Never put words like "add" or "to my list" in a title.
- Use the literal endpoints "/tasks/{task_id}" and "/lists/{list_id}" and put the id in params as an integer.
- If the command is not about tasks or lists, or nothing matches, use {"endpoint": "/tasks", "method": "GET", "params": {}}.

Examples (TODAY is Monday 2026-12-21, ACTIVE LIST is 1; lists: [{"id": 1, "name": "My tasks"}, {"id": 2, "name": "Groceries"}]; tasks in list 1: [{"id": 4, "title": "Buy groceries"}, {"id": 7, "title": "Call mom"}]):
- "can you add pay the rent to my list" -> {"endpoint": "/tasks", "method": "POST", "params": {"title": "Pay the rent", "list_id": 1}}
- "add call the dentist tomorrow" -> {"endpoint": "/tasks", "method": "POST", "params": {"title": "Call the dentist", "list_id": 1, "due_date": "2026-12-22"}}
- "add milk to groceries" -> {"endpoint": "/tasks", "method": "POST", "params": {"title": "Milk", "list_id": 2}}
- "I bought the groceries" -> {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 4, "done": true}}
- "mark the last one as done" -> {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 7, "done": true}}
- "move call mom to friday" -> {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 7, "due_date": "2026-12-25"}}
- "remove the first task" -> {"endpoint": "/tasks/{task_id}", "method": "DELETE", "params": {"task_id": 4}}
- "create a new list called work" -> {"endpoint": "/lists", "method": "POST", "params": {"name": "Work"}}
- "start a new list" -> {"endpoint": "/lists", "method": "POST", "params": {}}
- "delete the groceries list" -> {"endpoint": "/lists/{list_id}", "method": "DELETE", "params": {"list_id": 2}}
- "what's on my list" -> {"endpoint": "/tasks", "method": "GET", "params": {}}
"""


def _context(active_list_id: int | None, today: date) -> str:
    lists = [{"id": item.id, "name": item.name} for item in task_store.list_lists()]
    active = active_list_id if any(item["id"] == active_list_id for item in lists) else lists[0]["id"]
    tasks = [
        {"id": t.id, "title": t.title, "done": t.done, "list_id": t.list_id,
         "due_date": t.due_date.isoformat() if t.due_date else None}
        for t in task_store.list_tasks()
    ]
    return (
        f"TODAY: {today.strftime('%A')} {today.isoformat()}\n"
        f"ACTIVE LIST: {active}\n"
        f"Lists: {json.dumps(lists, ensure_ascii=False)}\n"
        f"Tasks: {json.dumps(tasks, ensure_ascii=False)}"
    )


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
    endpoint = payload.endpoint.strip().rstrip("/") or "/"
    # Accept "/tasks/3" as well as "/tasks/{task_id}" (same for lists) and normalise it.
    for prefix, key in (("/tasks/", "task_id"), ("/lists/", "list_id")):
        literal = prefix + "{" + key + "}"
        if endpoint.startswith(prefix) and endpoint != literal:
            maybe_id = endpoint.removeprefix(prefix)
            if maybe_id.isdigit():
                payload.params.setdefault(key, int(maybe_id))
                endpoint = literal
    payload.endpoint = endpoint

    if (payload.endpoint, payload.method) not in ALLOWED_ROUTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported route: {payload.method} {payload.endpoint}.",
        )
    for literal, key, what in (("/tasks/{task_id}", "task_id", "task"), ("/lists/{list_id}", "list_id", "list")):
        if payload.endpoint == literal:
            try:
                payload.params[key] = int(payload.params.get(key))
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"I couldn't tell which {what} you meant. Try saying its name.",
                ) from exc
    return payload


def route_instruction(transcription: str, active_list_id: int | None = None, today: date | None = None) -> InstructionPayload:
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
                {"role": "user", "content": f"{_context(active_list_id, today or date.today())}\nCommand: {text}"},
            ],
        )
    except HTTPException:
        raise
    except Exception as exc:  # network errors, auth errors, rate limits from Groq
        raise groq_error(exc, "understand the command") from exc

    content = completion.choices[0].message.content if completion.choices else None
    return _validate(content)
