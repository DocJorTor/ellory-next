import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.core.db import get_session, get_sessionmaker
from app.core.logger import logger
from app.db import service
from app.db.models import Project, Run
from app.graph.schemas import RefinedIdea

router = APIRouter(tags=["generate"])


class GenerateRequest(BaseModel):
    idea: str = Field(min_length=10, max_length=5000)


class GenerateResponse(BaseModel):
    project_id: str
    thread_id: str
    refined_idea: RefinedIdea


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
    config = {"configurable": {"thread_id": thread_id}}
    try:
        final_state = await graph.ainvoke(
            {"thread_id": thread_id, "raw_idea": body.idea, "errors": []},
            config=config,
        )
    except Exception as exc:
        logger.exception(f"Graph invocation failed: {exc}")
        await service.mark_run_failed(session, run, str(exc))
        await service.mark_project_failed(session, project)
        await session.commit()
        raise HTTPException(status_code=500, detail="graph execution failed") from exc

    errors = final_state.get("errors") or []
    if errors:
        err_str = "; ".join(errors)
        await service.mark_run_failed(session, run, err_str)
        await service.mark_project_failed(session, project)
        await session.commit()
        raise HTTPException(status_code=500, detail=err_str)

    refined_dict = final_state["refined_idea"]
    refined = RefinedIdea(**refined_dict)
    await service.update_project_with_refined_idea(
        session, project, title=refined.title, refined_idea=refined_dict
    )
    await service.mark_run_completed(session, run)
    await session.commit()

    return GenerateResponse(
        project_id=str(project.id),
        thread_id=thread_id,
        refined_idea=refined,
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
    config = {"configurable": {"thread_id": thread_id}}
    sessionmaker = get_sessionmaker()

    yield {
        "event": "project",
        "data": json.dumps({"project_id": project_id, "thread_id": thread_id}),
    }

    refined_dict: dict | None = None
    errors: list[str] = []

    try:
        async for chunk in graph.astream(
            {"thread_id": thread_id, "raw_idea": idea, "errors": []},
            config=config,
            stream_mode="updates",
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
                    if updates.get("errors"):
                        errors.extend(updates["errors"])
    except Exception as exc:
        logger.exception(f"Stream graph failed: {exc}")
        errors.append(str(exc))

    async with sessionmaker() as session:
        run = await session.get(Run, run_id)
        project = await session.get(Project, project_id)
        if errors or refined_dict is None:
            err_str = "; ".join(errors) or "no refined_idea produced"
            if run is not None:
                await service.mark_run_failed(session, run, err_str)
            if project is not None:
                await service.mark_project_failed(session, project)
            await session.commit()
            yield {"event": "error", "data": json.dumps({"error": err_str})}
            return
        refined = RefinedIdea(**refined_dict)
        if project is not None:
            await service.update_project_with_refined_idea(
                session, project, title=refined.title, refined_idea=refined_dict
            )
        if run is not None:
            await service.mark_run_completed(session, run)
        await session.commit()

    yield {
        "event": "done",
        "data": json.dumps({"project_id": project_id, "refined_idea": refined_dict}),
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
