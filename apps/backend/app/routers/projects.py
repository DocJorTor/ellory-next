import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import get_session
from app.db.models import Project, Run

router = APIRouter(prefix="/projects", tags=["projects"])


def _project_summary(p: Project) -> dict:
    return {
        "id": str(p.id),
        "title": p.title or p.raw_idea[:80],
        "raw_idea": p.raw_idea,
        "status": p.status.value,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


@router.get("")
async def list_projects(session: AsyncSession = Depends(get_session)) -> list[dict]:
    result = await session.execute(
        select(Project).order_by(desc(Project.created_at)).limit(100)
    )
    return [_project_summary(p) for p in result.scalars()]


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        pid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid project_id")

    result = await session.execute(
        select(Project)
        .where(Project.id == pid)
        .options(
            selectinload(Project.decisions),
            selectinload(Project.architecture_proposals),
            selectinload(Project.critic_reviews),
            selectinload(Project.implementation_plans),
            selectinload(Project.code_reviews),
        )
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="project not found")

    run_result = await session.execute(
        select(Run)
        .where(Run.project_id == pid)
        .order_by(desc(Run.started_at))
        .limit(1)
    )
    last_run = run_result.scalar_one_or_none()

    decisions = [
        {
            "question": d.question,
            "options_considered": d.options_considered,
            "chosen": d.chosen,
            "rationale": d.rationale,
            "tradeoffs": d.tradeoffs,
        }
        for d in project.decisions
    ]

    proposals = [
        {
            "summary": p.summary,
            "components": p.components,
            "data_model": p.data_model,
            "routing_strategy": p.routing_strategy,
            "integration_points": p.integration_points,
            "open_questions": p.open_questions,
            "revision_notes": p.revision_notes,
        }
        for p in project.architecture_proposals
    ]

    critic_reviews = [
        {
            "score": r.score,
            "approved": r.approved,
            "strengths": r.strengths,
            "weaknesses": r.weaknesses,
            "decision_conflicts": r.decision_conflicts,
            "missing_decisions": r.missing_decisions,
            "required_revisions": r.required_revisions,
        }
        for r in project.critic_reviews
    ]

    plans = project.implementation_plans
    plan = (
        {"phases": plans[-1].phases, "notes": plans[-1].notes} if plans else None
    )

    code_reviews = [
        {
            "score": r.score,
            "approved": r.approved,
            "summary": r.summary,
            "security_concerns": r.security_concerns,
            "startup_blockers": r.startup_blockers,
            "antipatterns": r.antipatterns,
            "best_practice_violations": r.best_practice_violations,
            "required_fixes": r.required_fixes,
        }
        for r in project.code_reviews
    ]

    return {
        **_project_summary(project),
        "refined_idea": project.refined_idea,
        "decisions": decisions,
        "architecture_proposals": proposals,
        "critic_reviews": critic_reviews,
        "implementation_plan": plan,
        "code_reviews": code_reviews,
        "last_run_error": last_run.error if last_run else None,
        "last_run_started_at": last_run.started_at.isoformat() if last_run else None,
    }
