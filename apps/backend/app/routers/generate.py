import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from langgraph.types import Command, Interrupt
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.core.db import get_session, get_sessionmaker
from app.core.logger import logger
from app.core.settings import get_settings
from app.db import service
from app.db.models import Project, ProjectStatus, Run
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


class CheckpointRequest(BaseModel):
    feature_name: str | None = Field(
        default=None,
        description="Name of the feature to build. Omit or pass null to stop upgrading.",
    )
    description: str | None = Field(
        default=None,
        description="Description for a user-proposed custom feature not in the roadmap.",
    )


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
        "upgrade_history": [],
        "mvp_complete": False,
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
    # LangGraph Interrupt objects aren't JSON-serializable — strip them out.
    # They arrive as {"__interrupt__": (Interrupt(value=...), ...)} when a node
    # calls interrupt(); the real checkpoint_pending event is emitted separately.
    if isinstance(value, Interrupt):
        return None
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


async def _get_interrupt_value(graph, config: dict) -> Any:
    """Return the interrupt value if the graph is paused at a checkpoint, else None."""
    try:
        snap = await graph.aget_state(config)
        if snap and snap.next:
            for task in snap.tasks:
                for interrupt_obj in (task.interrupts or []):
                    return interrupt_obj.value
    except Exception as exc:
        logger.warning(f"Failed to check graph interrupt state: {exc}")
    return None


async def _stream_graph(
    request: Request,
    stream_input: Any,
    config: dict,
    project_id: str,
    run_id: str,
) -> AsyncIterator[dict]:
    graph = request.app.state.graph
    thread_id = config["configurable"]["thread_id"]
    sessionmaker = get_sessionmaker()

    yield {
        "event": "project",
        "data": json.dumps({"project_id": project_id, "thread_id": thread_id}),
    }

    # Pre-seed refined_dict from the existing project record so that resume
    # runs (which skip the CEO node) don't fail the "no refined_idea produced" check.
    refined_dict: dict | None = None
    async with sessionmaker() as session:
        _existing = await session.get(Project, uuid.UUID(project_id))
        if _existing and isinstance(_existing.refined_idea, dict):
            refined_dict = _existing.refined_idea

    decision_dicts: list[dict] = []
    proposal_dicts: list[dict] = []
    review_dicts: list[dict] = []
    research_dicts: list[dict] = []
    bootstrap_log: list[dict] = []
    build_log: list[dict] = []
    fixer_passes: list[dict] = []
    code_review_dicts: list[dict] = []
    upgrade_history: list[dict] = []
    plan_dict: dict | None = None
    design_brief_dict: dict | None = None
    setup_docs_dict: dict | None = None
    errors: list[str] = []
    is_interrupted = False
    interrupt_value: Any = None

    try:
        async for chunk in graph.astream(
            stream_input, config=config, stream_mode="updates"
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
                    if isinstance(updates.get("setup_docs"), dict):
                        setup_docs_dict = updates["setup_docs"]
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
                    new_upgrade = updates.get("upgrade_history")
                    if isinstance(new_upgrade, list):
                        upgrade_history.extend(
                            [h for h in new_upgrade if isinstance(h, dict)]
                        )
                    if updates.get("errors"):
                        errors.extend(updates["errors"])
    except Exception as exc:
        logger.exception(f"Stream graph failed: {exc}")
        errors.append(str(exc))
    finally:
        # Check if the graph paused at a PM checkpoint (interrupt).
        iv = await _get_interrupt_value(graph, config)
        if iv is not None:
            is_interrupted = True
            interrupt_value = iv

        async with sessionmaker() as session:
            run = await session.get(Run, run_id)
            project = await session.get(Project, project_id)
            if errors or (refined_dict is None and not is_interrupted):
                err_str = "; ".join(errors) or "no refined_idea produced"
                if run is not None:
                    await service.mark_run_failed(session, run, err_str)
                if project is not None:
                    await service.mark_project_failed(session, project)
            else:
                if refined_dict is not None:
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
                if is_interrupted:
                    # Graph paused at a PM checkpoint — keep project as running.
                    if project is not None:
                        project.status = ProjectStatus.running
                if run is not None:
                    await service.mark_run_completed(session, run)
            await session.commit()

    if errors or (refined_dict is None and not is_interrupted):
        yield {"event": "error", "data": json.dumps({"error": "Pipeline failed — check server logs"})}
        return

    if is_interrupted and interrupt_value is not None:
        yield {
            "event": "checkpoint_pending",
            "data": json.dumps(interrupt_value),
        }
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
                "setup_docs": setup_docs_dict,
                "upgrade_history": upgrade_history,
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

    config = _config(thread_id, request)
    return EventSourceResponse(
        _stream_graph(request, _initial_state(thread_id, body.idea), config, str(project.id), str(run.id)),
        headers={"X-Accel-Buffering": "no"},
    )


async def _find_resume_config(graph, config: dict) -> dict:
    """Return a LangGraph config that points to a checkpoint ready to resume.

    Walks the checkpoint history to find the last checkpoint that still has
    pending nodes (i.e. wasn't at END).  Creates a new checkpoint branched
    from that point with `errors` cleared so conditional routing won't
    immediately jump back to END.

    If the thread was mid-run but hasn't reached END (e.g. server crash),
    the current checkpoint already has pending nodes — we just clear errors
    and resume from there.
    """
    current = await graph.aget_state(config)

    if current is None:
        # No checkpoint at all — caller should pass initial state instead.
        return config

    if current.next:
        # Thread is paused mid-run (server crash, interrupt, etc.).
        # Just clear errors and continue.
        new_config = await graph.aupdate_state(config, {"errors": []})
        return new_config

    # Thread reached END.  Rewind to the last checkpoint that had pending
    # nodes (the state just before the failing node ran).
    prior = None
    async for checkpoint in graph.aget_state_history(config):
        if checkpoint.next:
            prior = checkpoint
            break

    if prior is None:
        # Completed cleanly (no pending nodes anywhere in history) — nothing to resume.
        return config

    # Branch from the pre-failure checkpoint with errors cleared.
    new_config = await graph.aupdate_state(prior.config, {"errors": []})
    return new_config


@router.post("/projects/{project_id}/resume/stream")
async def resume_stream(
    project_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Resume a failed or interrupted generation run via SSE.

    The LangGraph checkpointer (Postgres) saves state after every node.  This
    endpoint finds the last good checkpoint, clears any error flags that would
    cause routing to jump straight to END, and re-streams from the failing node.
    The workspace files on disk are preserved, so the builder resumes on top of
    whatever was already written.
    """
    try:
        pid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid project_id")

    project = await session.get(Project, pid)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    if project.status == ProjectStatus.completed:
        raise HTTPException(status_code=400, detail="project already completed successfully — nothing to resume")

    thread_id = str(project.id)
    graph = request.app.state.graph
    base_config = _config(thread_id, request)

    try:
        resume_config = await _find_resume_config(graph, base_config)
    except Exception as exc:
        logger.exception(f"resume: failed to prepare checkpoint: {exc}")
        raise HTTPException(status_code=500, detail="could not prepare resume checkpoint") from exc

    # Mark project as running again and create a new run record.
    project.status = ProjectStatus.running
    run = await service.create_run(session, project_id=project.id, thread_id=thread_id)
    await session.commit()

    logger.info(f"resume: project {project_id} → resuming from checkpoint {resume_config}")

    return EventSourceResponse(
        # stream_input=None tells LangGraph to use the checkpoint state as-is.
        _stream_graph(request, None, resume_config, str(project.id), str(run.id)),
        headers={"X-Accel-Buffering": "no"},
    )


@router.get("/projects/{project_id}/checkpoint")
async def get_checkpoint(
    project_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Return the current interrupt value if the project is paused at a PM checkpoint."""
    try:
        pid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid project_id")

    project = await session.get(Project, pid)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    thread_id = str(project.id)
    graph = request.app.state.graph
    config = _config(thread_id, request)

    iv = await _get_interrupt_value(graph, config)
    if iv is None:
        raise HTTPException(status_code=404, detail="no active checkpoint — project is not paused")
    return iv


@router.post("/projects/{project_id}/checkpoint/stream")
async def checkpoint_stream(
    project_id: str,
    body: CheckpointRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Resume from a PM checkpoint with user's decision (approve / skip / stop)."""
    try:
        pid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid project_id")

    project = await session.get(Project, pid)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    thread_id = str(project.id)
    graph = request.app.state.graph
    config = _config(thread_id, request)

    # Verify the graph is actually paused.
    iv = await _get_interrupt_value(graph, config)
    if iv is None:
        raise HTTPException(status_code=409, detail="project is not paused at a checkpoint")

    project.status = ProjectStatus.running
    run = await service.create_run(session, project_id=project.id, thread_id=thread_id)
    await session.commit()

    resume_payload: dict = {"feature_name": body.feature_name}
    if body.description:
        resume_payload["description"] = body.description
    resume_cmd = Command(resume=resume_payload)

    logger.info(f"checkpoint: project {project_id} → feature={body.feature_name!r} custom={bool(body.description)}")

    return EventSourceResponse(
        _stream_graph(request, resume_cmd, config, str(project.id), str(run.id)),
        headers={"X-Accel-Buffering": "no"},
    )


@router.get("/projects/{project_id}/features")
async def get_features(
    project_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Return the upgrade roadmap and history from the LangGraph checkpoint state.

    Reads directly from the checkpointer — no separate DB column needed. Works
    for any project that has reached the planner stage.
    """
    try:
        pid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid project_id")

    project = await session.get(Project, pid)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    thread_id = str(project.id)
    graph = request.app.state.graph
    config = _config(thread_id, request)

    try:
        snap = await graph.aget_state(config)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"failed to read graph state: {exc}") from exc

    if snap is None or not snap.values:
        raise HTTPException(status_code=404, detail="no state found for this project")

    state = snap.values
    plan = state.get("implementation_plan") or {}
    upgrade_roadmap: list[dict] = plan.get("upgrade_roadmap") or []
    upgrade_history: list[dict] = state.get("upgrade_history") or []

    done_names = {h["feature_name"] for h in upgrade_history}
    eligible = [
        f for f in upgrade_roadmap
        if f["feature_name"] not in done_names
        and all(req in done_names for req in (f.get("requires") or []))
    ]
    ineligible = [
        f for f in upgrade_roadmap
        if f["feature_name"] not in done_names
        and f not in eligible
    ]

    return {
        "upgrade_roadmap": upgrade_roadmap,
        "upgrade_history": upgrade_history,
        "eligible": eligible,
        "ineligible": ineligible,
    }
