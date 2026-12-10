"""The one place that talks to Claude: model and time-out from settings, SDK retries, and a
log line with the token usage of every call."""

import json
import logging
from functools import lru_cache

import anthropic
from pydantic import BaseModel

from app.core.config import get_settings

log = logging.getLogger(__name__)
MAX_RETRIES = 3  # the SDK backs off and retries 429s, 5xx and connection errors itself


class LLMError(RuntimeError):
    """The call failed or its answer can't be used. Messages are safe to show."""


def available() -> bool:
    key = get_settings().anthropic_api_key
    return bool(key and key.get_secret_value())


@lru_cache
def _client() -> anthropic.Anthropic:
    settings = get_settings()
    return anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(),
        timeout=settings.llm_timeout_seconds,
        max_retries=MAX_RETRIES,
    )


def ask[T: BaseModel](
    system: str,
    facts: dict,
    output: type[T],
    max_tokens: int = 8000,
    model: str | None = None,
    effort: str = "low",  # narration from given facts needs little thought
) -> T:
    """Send `facts` as JSON and get back an `output` instance (structured output, validated)."""
    if not available():
        raise LLMError("No ANTHROPIC_API_KEY is set")
    model = model or get_settings().llm_model
    try:
        response = _client().messages.parse(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": json.dumps(facts, default=str)}],
            output_format=output,
            output_config={"effort": effort},
        )
    except anthropic.AuthenticationError as error:
        raise LLMError("The Claude API key was rejected") from error
    except anthropic.RateLimitError as error:
        raise LLMError("Still rate limited by the Claude API after retries") from error
    except anthropic.APIStatusError as error:
        raise LLMError(f"The Claude API returned {error.status_code}") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("Could not reach the Claude API") from error

    usage = response.usage
    log.info(
        "llm %s: %s in, %s out, %s from cache (request %s)",
        model,
        usage.input_tokens,
        usage.output_tokens,
        usage.cache_read_input_tokens or 0,
        response._request_id,
    )
    if response.stop_reason == "refusal":
        raise LLMError("The model declined to answer")
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise LLMError("The model's answer was cut off or incomplete")
    return response.parsed_output
