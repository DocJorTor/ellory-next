import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.schemas import RefinedIdea
from app.graph.state import ElloryState

NODE = "ceo"
_PROMPT_PATH = Path(__file__).parent.parent / "prompts" / "ceo.md"


def _load_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


async def ceo_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id, raw_idea_preview=state["raw_idea"][:120])
    started = time.monotonic()

    try:
        model = get_chat_model().with_structured_output(RefinedIdea)
        result: RefinedIdea = await model.ainvoke(
            [
                SystemMessage(content=_load_prompt()),
                HumanMessage(content=state["raw_idea"]),
            ]
        )
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, title=result.title)
        return {"refined_idea": result.model_dump()}
    except Exception as exc:
        logger.exception(f"CEO node failed: {exc}")
        return {"errors": [f"ceo: {exc}"]}
