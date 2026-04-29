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
    setup_docs: NotRequired[dict[str, Any]]
    # Progressive upgrade fields
    current_feature: NotRequired[dict[str, Any]]  # feature being built; None when not upgrading
    upgrade_history: Annotated[list[dict[str, Any]], add]  # completed/skipped upgrades
    mvp_complete: NotRequired[bool]  # set True after docs_writer; gates fixer routing
    # TDD: log of test files written (before implementation) and test run results.
    test_log: Annotated[list[dict[str, Any]], add]
    build_phase_index: NotRequired[int]
    fixer_pass_index: NotRequired[int]
    # Replace semantics (no `add` reducer): each node owns the full errors list.
    # This lets the resume endpoint clear errors before retrying without fighting
    # an append-only reducer.
    errors: list[str]
    # GitHub integration (all optional — set only when GITHUB_TOKEN is configured)
    github_repo: NotRequired[str]          # "owner/repo-name"
    github_repo_url: NotRequired[str]      # "https://github.com/owner/repo"
    github_project_url: NotRequired[str]   # GitHub Projects v2 URL
    github_issue_map: NotRequired[dict]    # {"phase:Phase 1": 1, "feature:Auth": 5, "review:0:0": 9}
    git_commits: Annotated[list[dict], add]  # [{sha, message, url, node, ts}]
