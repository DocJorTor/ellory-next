from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.core.settings import get_settings


def _psycopg_dsn() -> str:
    return get_settings().async_database_url.replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


@asynccontextmanager
async def lifespan_checkpointer() -> AsyncIterator[AsyncPostgresSaver]:
    async with AsyncPostgresSaver.from_conn_string(_psycopg_dsn()) as saver:
        await saver.setup()
        yield saver
