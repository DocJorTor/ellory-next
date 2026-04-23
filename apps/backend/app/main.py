from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.checkpointer import lifespan_checkpointer
from app.core.db import dispose_engine, get_engine
from app.core.logger import logger
from app.core.settings import get_settings
from app.graph.builder import build_graph
from app.routers import generate as generate_router
from app.routers import projects as projects_router
from app.routers import tools as tools_router
from app.tools.mcp import lifespan_mcp


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info(f"Starting Ellory backend (env={settings.ellory_env})")
    engine = get_engine()
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    logger.info("Database connection verified")

    async with lifespan_checkpointer() as saver, lifespan_mcp() as mcp:
        app.state.checkpointer = saver
        app.state.graph = build_graph(checkpointer=saver)
        app.state.mcp = mcp
        app.state.context7_tools = mcp.context7
        logger.info(
            f"Checkpointer ready; graph compiled; MCP context7 tools: {len(mcp.context7)}"
        )
        yield

    logger.info("Shutting down Ellory backend")
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Ellory",
        description="Autonomous AI engineering organization",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        try:
            async with get_engine().connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception as exc:
            logger.error(f"Readiness check failed: {exc}")
            raise HTTPException(status_code=503, detail="database unavailable") from exc
        return {"status": "ready"}

    app.include_router(generate_router.router)
    app.include_router(projects_router.router)
    app.include_router(tools_router.router)

    return app


app = create_app()
