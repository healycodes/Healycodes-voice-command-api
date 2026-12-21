from fastapi import HTTPException, status

from src.app.core.config import get_settings
from src.app.services.groq_client import get_groq_client, groq_error

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # Groq's upload limit

# Gives Whisper the vocabulary of this app so short commands are heard correctly.
VOCABULARY_HINT = "To-do list commands: add a task, show my tasks, mark task 1 as done, rename task 2, delete task 3."

# Phrases Whisper invents when a clip is silent or only noise.
SILENCE_HALLUCINATIONS = {
    "thank you", "thank you.", "thanks for watching", "thanks for watching!", "thank you for watching",
    "you", "bye", "bye.", "gracias", "gracias.", "subtítulos realizados por la comunidad de amara.org",
    ".", "...", "",
}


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
    if language in (None, "en"):
        options["prompt"] = VOCABULARY_HINT
    try:
        result = client.audio.transcriptions.create(**options)
    except HTTPException:
        raise
    except Exception as exc:
        raise groq_error(exc, "transcribe the audio") from exc

    text = (getattr(result, "text", "") or "").strip()
    if text.lower().strip(" !") in SILENCE_HALLUCINATIONS or text.strip(" .!") == "":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="I didn't catch that. Speak a little louder and closer to the microphone.",
        )
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No speech was detected in the recording. Speak closer to the microphone.",
        )
    return text
