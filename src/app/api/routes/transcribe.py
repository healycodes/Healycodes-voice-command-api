from datetime import date

from fastapi import APIRouter, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from src.app.schemas.voice import TranscribeFlowResponse
from src.app.services.executor import execute_instruction
from src.app.services.instruction_router import route_instruction
from src.app.services.transcription import transcribe_audio
from src.app.utils.language import normalize_transcription_language

router = APIRouter(tags=["transcribe"])


@router.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


def _optional_int(value: object) -> int | None:
    try:
        return int(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


def _optional_date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


async def _read_transcription(request: Request) -> tuple[str, int | None, date | None]:
    """Accepts multipart audio (field 'file', optional 'language') or JSON {"transcription": "..."}.

    Both also accept the optional 'list_id' (the list on screen) and 'today' (the user's date).
    """
    content_type = request.headers.get("content-type", "")

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        if not isinstance(upload, UploadFile) and not hasattr(upload, "read"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Send the recording in a form field named 'file'.",
            )
        audio = await upload.read()
        language = normalize_transcription_language(form.get("language"))
        text = await run_in_threadpool(
            transcribe_audio, audio, upload.filename or "recording.webm", language
        )
        return text, _optional_int(form.get("list_id")), _optional_date(form.get("today"))

    if content_type.startswith("application/json"):
        try:
            body = await request.json()
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body.") from exc
        text = body.get("transcription") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Send a non-empty 'transcription' field.",
            )
        return text.strip(), _optional_int(body.get("list_id")), _optional_date(body.get("today"))

    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail="Send multipart/form-data with an audio 'file', or JSON with 'transcription'.",
    )


@router.post("/transcribe", response_model=TranscribeFlowResponse)
async def transcribe_and_run_flow(request: Request) -> TranscribeFlowResponse:
    # 1-2. Receive the audio (or manual text) and turn it into text.
    transcription, list_id, today = await _read_transcription(request)
    # 3. Reuse exactly the same routing logic as POST /instruction.
    instruction = await run_in_threadpool(route_instruction, transcription, list_id, today)
    # 4. Execute the routed action against the in-memory store.
    result = execute_instruction(instruction, list_id, today)
    # 5. Return everything so the frontend can show STT vs routing problems.
    return TranscribeFlowResponse(transcription=transcription, instruction=instruction, result=result)
