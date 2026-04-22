import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ArchitectureProposal,
    CodeReview,
    CriticReview,
    Decision,
    ImplementationPlan,
    Project,
    ProjectStatus,
    Run,
    RunStatus,
)


async def create_project(session: AsyncSession, *, raw_idea: str) -> Project:
    project = Project(raw_idea=raw_idea, status=ProjectStatus.created)
    session.add(project)
    await session.flush()
    return project


async def create_run(session: AsyncSession, *, project_id: uuid.UUID, thread_id: str) -> Run:
    run = Run(project_id=project_id, thread_id=thread_id, status=RunStatus.running)
    session.add(run)
    await session.flush()
    return run


async def mark_run_completed(session: AsyncSession, run: Run) -> None:
    run.status = RunStatus.completed
    run.finished_at = datetime.now(tz=timezone.utc)


async def mark_run_failed(session: AsyncSession, run: Run, error: str) -> None:
    run.status = RunStatus.failed
    run.finished_at = datetime.now(tz=timezone.utc)
    run.error = error


async def update_project_with_refined_idea(
    session: AsyncSession, project: Project, *, title: str, refined_idea: dict
) -> None:
    project.title = title
    project.refined_idea = refined_idea
    project.status = ProjectStatus.completed


async def mark_project_failed(session: AsyncSession, project: Project) -> None:
    project.status = ProjectStatus.failed


async def persist_decisions(
    session: AsyncSession, *, project_id: uuid.UUID, decisions: list[dict]
) -> list[Decision]:
    rows: list[Decision] = []
    for seq, d in enumerate(decisions, start=1):
        row = Decision(
            project_id=project_id,
            seq=seq,
            question=d["question"],
            options_considered=d["options_considered"],
            chosen=d["chosen"],
            rationale=d["rationale"],
            tradeoffs=d["tradeoffs"],
        )
        session.add(row)
        rows.append(row)
    return rows


async def persist_architecture_proposals(
    session: AsyncSession, *, project_id: uuid.UUID, proposals: list[dict]
) -> list[ArchitectureProposal]:
    rows: list[ArchitectureProposal] = []
    for revision, p in enumerate(proposals, start=1):
        row = ArchitectureProposal(
            project_id=project_id,
            revision=revision,
            summary=p["summary"],
            components=p["components"],
            data_model=p["data_model"],
            routing_strategy=p["routing_strategy"],
            integration_points=p.get("integration_points", []),
            open_questions=p.get("open_questions", []),
            revision_notes=p.get("revision_notes", ""),
        )
        session.add(row)
        rows.append(row)
    return rows


async def persist_implementation_plan(
    session: AsyncSession, *, project_id: uuid.UUID, plan: dict
) -> ImplementationPlan:
    row = ImplementationPlan(
        project_id=project_id,
        phases=plan["phases"],
        notes=plan.get("notes", ""),
    )
    session.add(row)
    return row


async def persist_code_reviews(
    session: AsyncSession, *, project_id: uuid.UUID, reviews: list[dict]
) -> list[CodeReview]:
    rows: list[CodeReview] = []
    for seq, r in enumerate(reviews, start=1):
        row = CodeReview(
            project_id=project_id,
            seq=seq,
            score=r["score"],
            approved=r["approved"],
            summary=r["summary"],
            security_concerns=r.get("security_concerns", []),
            startup_blockers=r.get("startup_blockers", []),
            antipatterns=r.get("antipatterns", []),
            best_practice_violations=r.get("best_practice_violations", []),
            required_fixes=r.get("required_fixes", []),
        )
        session.add(row)
        rows.append(row)
    return rows


async def persist_critic_reviews(
    session: AsyncSession, *, project_id: uuid.UUID, reviews: list[dict]
) -> list[CriticReview]:
    rows: list[CriticReview] = []
    for revision, r in enumerate(reviews, start=1):
        row = CriticReview(
            project_id=project_id,
            proposal_revision=revision,
            score=r["score"],
            approved=r["approved"],
            strengths=r.get("strengths", []),
            weaknesses=r.get("weaknesses", []),
            decision_conflicts=r.get("decision_conflicts", []),
            missing_decisions=r.get("missing_decisions", []),
            required_revisions=r.get("required_revisions", []),
        )
        session.add(row)
        rows.append(row)
    return rows
