from __future__ import annotations

import uuid
from typing import Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.database.models.agent_run import AgentRun


class ConversationMemoryService:
    """Manages conversational session context with sliding window and rolling summarization."""

    @staticmethod
    def get_session_history(
        session: Session,
        workspace_id: uuid.UUID,
        session_id: uuid.UUID | None,
        max_recent_turns: int = 5,
    ) -> tuple[list[BaseMessage], str | None]:
        """Fetch past conversation turns, returning the most recent turns and a rolling summary of older ones."""
        if not session_id:
            return [], None

        statement = (
            select(AgentRun)
            .where(
                AgentRun.workspace_id == workspace_id,
                AgentRun.session_id == session_id,
                AgentRun.status == "completed",
            )
            .order_by(AgentRun.started_at.asc(), AgentRun.id.asc())
        )
        runs: list[AgentRun] = list(session.scalars(statement).all())
        if not runs:
            return [], None

        if len(runs) <= max_recent_turns:
            older_runs: list[AgentRun] = []
            recent_runs = runs
        else:
            older_runs = runs[:-max_recent_turns]
            recent_runs = runs[-max_recent_turns:]

        # 1. Build summary for older turns if any exist
        older_summary: str | None = None
        if older_runs:
            summary_lines: list[str] = []
            for r in older_runs:
                prompt_snippet = (r.prompt[:120] + "...") if len(r.prompt) > 120 else r.prompt
                resp_snippet = (
                    (r.final_response[:140] + "...")
                    if r.final_response and len(r.final_response) > 140
                    else (r.final_response or "Completed")
                )
                summary_lines.append(f"- User asked: {prompt_snippet} -> Answer: {resp_snippet}")
            older_summary = "\n".join(summary_lines)

        # 2. Build full message pairs for the recent turns
        recent_messages: list[BaseMessage] = []
        for r in recent_runs:
            recent_messages.append(HumanMessage(content=r.prompt))
            if r.final_response:
                recent_messages.append(AIMessage(content=r.final_response))

        return recent_messages, older_summary
