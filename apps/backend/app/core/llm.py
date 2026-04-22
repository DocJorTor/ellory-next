from functools import lru_cache

import litellm
from langchain_litellm import ChatLiteLLM
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

from app.core.settings import get_settings

# Suppress LiteLLM's "Provider List: …" diagnostic print that fires whenever
# bind_tools() runs model-provider validation. Also enable process-level
# in-memory cache to avoid identical LLM calls (useful in dev iteration).
litellm.suppress_debug_info = True
litellm.set_verbose = False
litellm.cache = litellm.Cache(type="local")

# Exception types from litellm that are safe to retry (transient infrastructure
# errors). AuthenticationError, BadRequestError, NotFoundError, etc. are NOT
# retried — they need human intervention.
_TRANSIENT_EXCEPTION_TYPES = (
    litellm.ServiceUnavailableError,    # 503 overloaded
    litellm.RateLimitError,             # 429 rate limit
    litellm.APIConnectionError,         # network hiccup
    litellm.Timeout,                    # inference timeout
    litellm.InternalServerError,        # 500 from provider
)


def _is_transient(exc: BaseException) -> bool:
    return isinstance(exc, _TRANSIENT_EXCEPTION_TYPES)


# Retry decorator for transient LLM failures.
# 5 attempts; exponential backoff 2–120 s (gives a Gemini 503 plenty of time
# to recover). Apply around model.ainvoke() calls in node files.
retry_on_transient = retry(
    retry=retry_if_exception(_is_transient),
    wait=wait_random_exponential(min=2, max=120),
    stop=stop_after_attempt(5),
    reraise=True,
)


@lru_cache(maxsize=32)
def _make_chat_model(model: str, temperature: float, max_retries: int) -> ChatLiteLLM:
    return ChatLiteLLM(model=model, temperature=temperature, max_retries=max_retries)


def get_chat_model(
    model: str | None = None,
    temperature: float = 0.4,
    max_retries: int = 2,
    **kwargs,
) -> ChatLiteLLM:
    settings = get_settings()
    resolved_model = model or settings.llm_model
    # Extra kwargs (e.g. streaming flags) bypass the cache since they're uncommon.
    if kwargs:
        return ChatLiteLLM(
            model=resolved_model,
            temperature=temperature,
            max_retries=max_retries,
            **kwargs,
        )
    return _make_chat_model(resolved_model, temperature, max_retries)


def get_builder_chat_model(**kwargs) -> ChatLiteLLM:
    """LLM for the Agentic Builder.

    Prefers BUILDER_LLM_MODEL if set (e.g. a non-reasoning xAI model), falls
    back to LLM_MODEL. Keeps temperature low for more deterministic code output.
    """
    settings = get_settings()
    model = settings.builder_llm_model or settings.llm_model
    kwargs.setdefault("temperature", 0.2)
    return get_chat_model(model=model, **kwargs)
