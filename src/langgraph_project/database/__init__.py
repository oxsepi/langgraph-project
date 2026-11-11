"""Database package exports with lazy engine initialization.

Importing ORM models should not require a configured database URL or open a
connection. Engine/session objects are loaded only when explicitly requested.
"""

from langgraph_project.database.base import Base

__all__ = ["Base", "SessionLocal", "engine", "session_scope"]


def __getattr__(name: str):
    if name in {"SessionLocal", "engine", "session_scope"}:
        from langgraph_project.database import connection

        return getattr(connection, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
