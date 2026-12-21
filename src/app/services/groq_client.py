from functools import lru_cache

from fastapi import HTTPException, status
import groq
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


def groq_error(exc: Exception, action: str) -> HTTPException:
    """Turn a Groq SDK error into a message the user can act on."""
    if isinstance(exc, (groq.AuthenticationError, groq.PermissionDeniedError)):
        return HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Groq rejected the API key. Create a new key at console.groq.com/keys, "
            "put it in .env as GROQ_API_KEY and restart the server.",
        )
    if isinstance(exc, groq.RateLimitError):
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Groq's free limit was reached for now. Wait a minute and try again.",
        )
    if isinstance(exc, (groq.APIConnectionError, groq.APITimeoutError)):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Can't reach Groq. Check the internet connection and try again.",
        )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Groq could not {action}. Try again.",
    )
