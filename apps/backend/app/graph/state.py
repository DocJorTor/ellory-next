from operator import add
from typing import Annotated, Any, NotRequired, TypedDict


class ElloryState(TypedDict):
    thread_id: str
    raw_idea: str
    refined_idea: NotRequired[dict[str, Any]]
    errors: Annotated[list[str], add]
