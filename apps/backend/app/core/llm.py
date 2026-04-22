from langchain_litellm import ChatLiteLLM

from app.core.settings import get_settings


def get_chat_model(
    model: str | None = None,
    temperature: float = 0.4,
    max_retries: int = 2,
    **kwargs,
) -> ChatLiteLLM:
    settings = get_settings()
    return ChatLiteLLM(
        model=model or settings.llm_model,
        temperature=temperature,
        max_retries=max_retries,
        **kwargs,
    )


def get_builder_chat_model(**kwargs) -> ChatLiteLLM:
    """LLM for the Agentic Builder.

    Prefers BUILDER_LLM_MODEL if set (e.g. a non-reasoning xAI model), falls
    back to LLM_MODEL. Keeps temperature low for more deterministic code output.
    """
    settings = get_settings()
    model = settings.builder_llm_model or settings.llm_model
    kwargs.setdefault("temperature", 0.2)
    return get_chat_model(model=model, **kwargs)
