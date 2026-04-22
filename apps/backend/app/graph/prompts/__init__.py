from functools import lru_cache
from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent


@lru_cache(maxsize=None)
def _read(name: str) -> str:
    return (_PROMPTS_DIR / name).read_text(encoding="utf-8")


def load_prompt(name: str, include_stack_context: bool = True) -> str:
    """Load a node prompt, optionally appending the shared stack_context.

    Most nodes benefit from the ecosystem ground truth in stack_context.md.
    Pass include_stack_context=False for nodes that don't act on stack details
    (e.g. CEO, Researcher) to avoid wasting tokens on irrelevant context.
    """
    base = _read(name)
    if not include_stack_context:
        return base
    ctx = _read("stack_context.md")
    return f"{base}\n\n{ctx}"
