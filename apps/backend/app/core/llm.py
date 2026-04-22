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
