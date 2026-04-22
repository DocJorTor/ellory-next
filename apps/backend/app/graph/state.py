from operator import add
from typing import Annotated, Any, NotRequired, TypedDict


class ElloryState(TypedDict):
    thread_id: str
    raw_idea: str
    refined_idea: NotRequired[dict[str, Any]]
    decisions: Annotated[list[dict[str, Any]], add]
    architecture_proposals: Annotated[list[dict[str, Any]], add]
    critic_reviews: Annotated[list[dict[str, Any]], add]
    research_notes: Annotated[list[dict[str, Any]], add]
    implementation_plan: NotRequired[dict[str, Any]]
    design_brief: NotRequired[dict[str, Any]]
    bootstrap_log: Annotated[list[dict[str, Any]], add]
    build_log: Annotated[list[dict[str, Any]], add]
    fixer_passes: Annotated[list[dict[str, Any]], add]
    code_reviews: Annotated[list[dict[str, Any]], add]
    errors: Annotated[list[str], add]
