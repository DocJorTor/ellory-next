from functools import lru_cache
from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent


@lru_cache(maxsize=None)
def _read(name: str) -> str:
    return (_PROMPTS_DIR / name).read_text(encoding="utf-8")


def load_prompt(name: str) -> str:
    """Load a node prompt with the shared stack_context appended.

    Every node gets the same ecosystem ground truth injected at the end of its
    system prompt so it overrides training-cutoff knowledge consistently.
    """
    base = _read(name)
    ctx = _read("stack_context.md")
    return f"{base}\n\n{ctx}"
