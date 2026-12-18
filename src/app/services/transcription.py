from fastapi import HTTPException, status

from src.app.core.config import get_settings
from src.app.services.groq_client import get_groq_client

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # Groq's upload limit


def transcribe_audio(audio: bytes, filename: str, language: str | None = None) -> str:
    if not audio:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The audio file is empty. Record again and speak for a few seconds.",
        )
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The audio file is too large.",
        )

    settings = get_settings()
    client = get_groq_client()
    options = {"model": settings.groq_transcription_model, "file": (filename, audio)}
    if language:
        options["language"] = language
    try:
        result = client.audio.transcriptions.create(**options)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not transcribe the audio. Try again.",
        ) from exc

    text = (getattr(result, "text", "") or "").strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No speech was detected in the recording. Speak closer to the microphone.",
        )
    return text
