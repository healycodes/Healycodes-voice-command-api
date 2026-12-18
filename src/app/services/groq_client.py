from functools import lru_cache

from fastapi import HTTPException, status
from groq import Groq

from src.app.core.config import get_settings


@lru_cache
def get_groq_client() -> Groq:
    settings = get_settings()
    if not settings.groq_api_key or settings.groq_api_key == "your_groq_api_key_here":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GROQ_API_KEY is not configured. Add it to the .env file.",
        )
    return Groq(api_key=settings.groq_api_key, timeout=settings.request_timeout_seconds)
