"""The one place that talks to an LLM: Claude when ANTHROPIC_API_KEY is set, else Gemini when
GEMINI_API_KEY is set. Model and time-out from settings, SDK retries, and a log line with the
token usage of every call."""

import json
import logging
from functools import lru_cache

import anthropic
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

log = logging.getLogger(__name__)
MAX_RETRIES = 3  # the SDK backs off and retries 429s, 5xx and connection errors itself


class LLMError(RuntimeError):
    """The call failed or its answer can't be used. Messages are safe to show."""


class QuotaError(LLMError):
    """No more answers today: stop asking."""


def _has(key) -> bool:
    return bool(key and key.get_secret_value())


def provider() -> str | None:
    settings = get_settings()
    if _has(settings.anthropic_api_key):
        return "claude"
    if _has(settings.gemini_api_key):
        return "gemini"
    return None


def model_name(model: str | None = None) -> str:
    """The model that answers a call made with `model` (Gemini always uses GEMINI_MODEL)."""
    settings = get_settings()
    return settings.gemini_model if provider() == "gemini" else model or settings.llm_model


def available() -> bool:
    return provider() is not None


@lru_cache
def _client() -> anthropic.Anthropic:
    settings = get_settings()
    return anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(),
        timeout=settings.llm_timeout_seconds,
        max_retries=MAX_RETRIES,
    )


@lru_cache
def _gemini() -> genai.Client:
    settings = get_settings()
    return genai.Client(
        api_key=settings.gemini_api_key.get_secret_value(),
        http_options=genai_types.HttpOptions(
            timeout=int(settings.llm_timeout_seconds * 1000),  # milliseconds
            retry_options=genai_types.HttpRetryOptions(attempts=MAX_RETRIES + 1),
        ),
    )


def ask[T: BaseModel](
    system: str,
    facts: dict,
    output: type[T],
    max_tokens: int = 8000,
    model: str | None = None,
    effort: str = "low",  # narration from given facts needs little thought
) -> T:
    """Send `facts` as JSON and get back an `output` instance (structured output, validated).
    `model` applies to Claude only; Gemini always uses GEMINI_MODEL."""
    if provider() is None:
        raise LLMError("No ANTHROPIC_API_KEY or GEMINI_API_KEY is set")
    model = model_name(model)
    if provider() == "gemini":
        return _ask_gemini(system, facts, output, max_tokens, model, effort)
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
        if error.status_code in (500, 503, 504, 529):
            raise LLMError("Claude is overloaded right now, try again in a minute") from error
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


def _ask_gemini[T: BaseModel](
    system: str, facts: dict, output: type[T], max_tokens: int, model: str, effort: str
) -> T:
    try:
        response = _gemini().models.generate_content(
            model=model,
            contents=json.dumps(facts, default=str),
            config=genai_types.GenerateContentConfig(
                system_instruction=system,
                max_output_tokens=max_tokens,
                response_mime_type="application/json",
                # response_schema rejects additionalProperties, which our strict models send
                response_json_schema=output.model_json_schema(),
                thinking_config=genai_types.ThinkingConfig(thinking_level=effort.upper()),
            ),
        )
    except genai_errors.APIError as error:
        if error.code in (401, 403) or (error.code == 400 and "API key" in str(error)):
            raise LLMError("The Gemini API key was rejected") from error
        if error.code == 429 and "PerDay" in str(error):  # 20 requests on the free tier
            raise QuotaError(
                "The Gemini API's daily quota is used up, try again tomorrow"
            ) from error
        if error.code == 429:
            raise LLMError("Still rate limited by the Gemini API after retries") from error
        if error.code in (500, 503, 504):
            raise LLMError("Gemini is overloaded right now, try again in a minute") from error
        raise LLMError(f"The Gemini API returned {error.code}") from error
    except OSError as error:  # httpx connection and time-out errors
        raise LLMError("Could not reach the Gemini API") from error

    usage = response.usage_metadata
    log.info(
        "llm %s: %s in, %s out, %s from cache",
        model,
        usage.prompt_token_count if usage else None,
        usage.candidates_token_count if usage else None,
        (usage.cached_content_token_count or 0) if usage else 0,
    )
    finish = response.candidates[0].finish_reason if response.candidates else None
    if finish is None or finish.name in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
        raise LLMError("The model declined to answer")
    if finish.name == "MAX_TOKENS" or not response.text:
        raise LLMError("The model's answer was cut off or incomplete")
    try:
        return output.model_validate_json(response.text)
    except ValidationError as error:
        raise LLMError("The model's answer did not match the expected format") from error
