import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, ProjectStatus, Run, RunStatus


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
