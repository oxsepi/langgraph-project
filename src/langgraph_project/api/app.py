from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from langgraph_project.api.routes import agent, auth, health, workspaces
from langgraph_project.application.monitor_service import monitor_service


@asynccontextmanager
async def _lifespan(_: FastAPI):
    monitor_service.start(tick_seconds=5.0)
    try:
        yield
    finally:
        monitor_service.stop()


def create_app() -> FastAPI:
    """Factory creating and configuring the FastAPI application."""
    app = FastAPI(
        title="Agentic AI Drilling & Telemetry Platform",
        description="Reusable Agentic AI backend powered by LangGraph, PostgreSQL, and deterministic safety guards.",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=_lifespan,
    )

    # Configure CORS for local development (React Vite dev server on 5173 / 3000)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routers
    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(auth.admin_router, prefix="/api")
    app.include_router(agent.router, prefix="/api")
    app.include_router(workspaces.router, prefix="/api")

    return app


app = create_app()
