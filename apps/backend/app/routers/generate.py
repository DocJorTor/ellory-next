import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.core.db import get_session, get_sessionmaker
from app.core.logger import logger
from app.core.settings import get_settings
from app.db import service
from app.db.models import Project, Run
from app.graph.schemas import (
    ArchitectureProposal,
    CodeReview,
    CriticReview,
    Decision,
    DesignBrief,
    ImplementationPlan,
    RefinedIdea,
)

router = APIRouter(tags=["generate"])


class GenerateRequest(BaseModel):
    idea: str = Field(min_length=10, max_length=5000)


class GenerateResponse(BaseModel):
    project_id: str
    thread_id: str
    refined_idea: RefinedIdea
    decisions: list[Decision]
    architecture_proposals: list[ArchitectureProposal]
    critic_reviews: list[CriticReview]
    implementation_plan: ImplementationPlan | None = None
    design_brief: DesignBrief | None = None
    bootstrap_log: list[dict] = []
    build_log: list[dict] = []
    fixer_passes: list[dict] = []
    code_reviews: list[CodeReview] = []


def _initial_state(thread_id: str, idea: str) -> dict:
    return {
        "thread_id": thread_id,
        "raw_idea": idea,
        "decisions": [],
        "architecture_proposals": [],
        "critic_reviews": [],
        "research_notes": [],
        "bootstrap_log": [],
        "build_log": [],
        "fixer_passes": [],
        "code_reviews": [],
        "errors": [],
    }


def _design_brief_summary(brief: dict | None) -> str:
    if not brief:
        return ""
    direction = brief.get("direction_summary", "")
    components = brief.get("required_shadcn_components") or []
    return f"{direction} (components: {', '.join(components[:8])})"


def _config(thread_id: str, request: Request) -> dict:
    return {"configurable": {"thread_id": thread_id}}


@router.post("/generate", response_model=GenerateResponse)
async def generate(
    body: GenerateRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> GenerateResponse:
    project = await service.create_project(session, raw_idea=body.idea)
    thread_id = str(project.id)
    run = await service.create_run(session, project_id=project.id, thread_id=thread_id)
    await session.commit()

    graph = request.app.state.graph
    config = _config(thread_id, request)
    settings = get_settings()
    try:
        final_state = await asyncio.wait_for(
            graph.ainvoke(_initial_state(thread_id, body.idea), config=config),
            timeout=settings.generate_timeout_s,
        )
    except asyncio.TimeoutError:
        logger.error(f"Graph invocation timed out after {settings.generate_timeout_s}s")
        await service.mark_run_failed(session, run, "timeout")
        await service.mark_project_failed(session, project)
        await session.commit()
        raise HTTPException(status_code=504, detail="Pipeline timed out — try again") from None
    except Exception as exc:
        logger.exception(f"Graph invocation failed: {exc}")
        await service.mark_run_failed(session, run, str(exc))
        await service.mark_project_failed(session, project)
        await session.commit()
        raise HTTPException(status_code=500, detail="Pipeline failed — check server logs") from exc

    errors = final_state.get("errors") or []
    if errors:
        err_str = "; ".join(errors)
        logger.error(f"Graph finished with errors: {err_str}")
        await service.mark_run_failed(session, run, err_str)
        await service.mark_project_failed(session, project)
        await session.commit()
        raise HTTPException(status_code=500, detail="Pipeline failed — check server logs")

    refined_dict = final_state["refined_idea"]
    refined = RefinedIdea(**refined_dict)
    decision_dicts = final_state.get("decisions") or []
    proposal_dicts = final_state.get("architecture_proposals") or []
    review_dicts = final_state.get("critic_reviews") or []
    plan_dict = final_state.get("implementation_plan")
    bootstrap_log = final_state.get("bootstrap_log") or []
    build_log = final_state.get("build_log") or []
    fixer_passes = final_state.get("fixer_passes") or []
    code_review_dicts = final_state.get("code_reviews") or []
    design_brief_dict = final_state.get("design_brief")

    await service.update_project_with_refined_idea(
        session, project, title=refined.title, refined_idea=refined_dict
    )
    await service.persist_decisions(session, project_id=project.id, decisions=decision_dicts)
    await service.persist_architecture_proposals(
        session, project_id=project.id, proposals=proposal_dicts
    )
    await service.persist_critic_reviews(
        session, project_id=project.id, reviews=review_dicts
    )
    if plan_dict:
        await service.persist_implementation_plan(
            session, project_id=project.id, plan=plan_dict
        )
    if code_review_dicts:
        await service.persist_code_reviews(
            session, project_id=project.id, reviews=code_review_dicts
        )
    await service.mark_run_completed(session, run)
    await session.commit()

    return GenerateResponse(
        project_id=str(project.id),
        thread_id=thread_id,
        refined_idea=refined,
        decisions=[Decision(**d) for d in decision_dicts],
        architecture_proposals=[ArchitectureProposal(**p) for p in proposal_dicts],
        critic_reviews=[CriticReview(**r) for r in review_dicts],
        implementation_plan=ImplementationPlan(**plan_dict) if plan_dict else None,
        design_brief=DesignBrief(**design_brief_dict) if design_brief_dict else None,
        bootstrap_log=bootstrap_log,
        build_log=build_log,
        fixer_passes=fixer_passes,
        code_reviews=[CodeReview(**r) for r in code_review_dicts],
    )


def _json_safe(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


async def _stream_graph(
    request: Request, idea: str, project_id: str, thread_id: str, run_id: str
) -> AsyncIterator[dict]:
    graph = request.app.state.graph
    config = _config(thread_id, request)
    sessionmaker = get_sessionmaker()

    yield {
        "event": "project",
        "data": json.dumps({"project_id": project_id, "thread_id": thread_id}),
    }

    refined_dict: dict | None = None
    decision_dicts: list[dict] = []
    proposal_dicts: list[dict] = []
    review_dicts: list[dict] = []
    research_dicts: list[dict] = []
    bootstrap_log: list[dict] = []
    build_log: list[dict] = []
    fixer_passes: list[dict] = []
    code_review_dicts: list[dict] = []
    plan_dict: dict | None = None
    design_brief_dict: dict | None = None
    errors: list[str] = []

    try:
        async for chunk in graph.astream(
            _initial_state(thread_id, idea), config=config, stream_mode="updates"
        ):
            for node, updates in chunk.items():
                safe = _json_safe(updates)
                yield {
                    "event": "node_update",
                    "data": json.dumps({"node": node, "updates": safe}),
                }
                if isinstance(updates, dict):
                    if isinstance(updates.get("refined_idea"), dict):
                        refined_dict = updates["refined_idea"]
                    new_decisions = updates.get("decisions")
                    if isinstance(new_decisions, list):
                        decision_dicts.extend(
                            [d for d in new_decisions if isinstance(d, dict)]
                        )
                    new_proposals = updates.get("architecture_proposals")
                    if isinstance(new_proposals, list):
                        proposal_dicts.extend(
                            [p for p in new_proposals if isinstance(p, dict)]
                        )
                    new_reviews = updates.get("critic_reviews")
                    if isinstance(new_reviews, list):
                        review_dicts.extend(
                            [r for r in new_reviews if isinstance(r, dict)]
                        )
                    new_research = updates.get("research_notes")
                    if isinstance(new_research, list):
                        research_dicts.extend(
                            [r for r in new_research if isinstance(r, dict)]
                        )
                    if isinstance(updates.get("implementation_plan"), dict):
                        plan_dict = updates["implementation_plan"]
                    if isinstance(updates.get("design_brief"), dict):
                        design_brief_dict = updates["design_brief"]
                    new_bootstrap = updates.get("bootstrap_log")
                    if isinstance(new_bootstrap, list):
                        bootstrap_log.extend(
                            [b for b in new_bootstrap if isinstance(b, dict)]
                        )
                    new_build = updates.get("build_log")
                    if isinstance(new_build, list):
                        build_log.extend(
                            [b for b in new_build if isinstance(b, dict)]
                        )
                    new_fixer = updates.get("fixer_passes")
                    if isinstance(new_fixer, list):
                        fixer_passes.extend(
                            [f for f in new_fixer if isinstance(f, dict)]
                        )
                    new_reviews_code = updates.get("code_reviews")
                    if isinstance(new_reviews_code, list):
                        code_review_dicts.extend(
                            [r for r in new_reviews_code if isinstance(r, dict)]
                        )
                    if updates.get("errors"):
                        errors.extend(updates["errors"])
    except Exception as exc:
        logger.exception(f"Stream graph failed: {exc}")
        errors.append(str(exc))
    finally:
        # Always persist run state — even if the SSE client disconnected
        # mid-stream, we must not leave the run stuck as 'running'.
        # NOTE: no yield or return here; those happen after this block.
        async with sessionmaker() as session:
            run = await session.get(Run, run_id)
            project = await session.get(Project, project_id)
            if errors or refined_dict is None:
                err_str = "; ".join(errors) or "no refined_idea produced"
                if run is not None:
                    await service.mark_run_failed(session, run, err_str)
                if project is not None:
                    await service.mark_project_failed(session, project)
            else:
                refined = RefinedIdea(**refined_dict)
                if project is not None:
                    await service.update_project_with_refined_idea(
                        session, project, title=refined.title, refined_idea=refined_dict
                    )
                    await service.persist_decisions(
                        session, project_id=project.id, decisions=decision_dicts
                    )
                    await service.persist_architecture_proposals(
                        session, project_id=project.id, proposals=proposal_dicts
                    )
                    await service.persist_critic_reviews(
                        session, project_id=project.id, reviews=review_dicts
                    )
                    if plan_dict:
                        await service.persist_implementation_plan(
                            session, project_id=project.id, plan=plan_dict
                        )
                    if code_review_dicts:
                        await service.persist_code_reviews(
                            session, project_id=project.id, reviews=code_review_dicts
                        )
                if run is not None:
                    await service.mark_run_completed(session, run)
            await session.commit()

    if errors or refined_dict is None:
        yield {"event": "error", "data": json.dumps({"error": "Pipeline failed — check server logs"})}
        return

    yield {
        "event": "done",
        "data": json.dumps(
            {
                "project_id": project_id,
                "refined_idea": refined_dict,
                "decisions": decision_dicts,
                "architecture_proposals": proposal_dicts,
                "critic_reviews": review_dicts,
                "research_notes": research_dicts,
                "implementation_plan": plan_dict,
                "design_brief": design_brief_dict,
                "bootstrap_log": bootstrap_log,
                "build_log": build_log,
                "fixer_passes": fixer_passes,
                "code_reviews": code_review_dicts,
            }
        ),
    }


@router.post("/generate/stream")
async def generate_stream(
    body: GenerateRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    project = await service.create_project(session, raw_idea=body.idea)
    thread_id = str(project.id)
    run = await service.create_run(session, project_id=project.id, thread_id=thread_id)
    await session.commit()

    return EventSourceResponse(
        _stream_graph(request, body.idea, str(project.id), thread_id, str(run.id)),
        headers={"X-Accel-Buffering": "no"},
    )
