from __future__ import annotations

import uuid
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, HumanMessage

from langgraph_project.application.conversation_service import ConversationMemoryService
from langgraph_project.database.models.agent_run import AgentRun


def test_conversation_service_no_session_id():
    mock_session = MagicMock()
    messages, summary = ConversationMemoryService.get_session_history(
        session=mock_session,
        workspace_id=uuid.uuid4(),
        session_id=None,
    )
    assert messages == []
    assert summary is None


def test_conversation_service_with_runs_under_window():
    mock_session = MagicMock()
    ws_id = uuid.uuid4()
    s_id = uuid.uuid4()

    run1 = AgentRun(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        session_id=s_id,
        prompt="First prompt",
        final_response="First answer",
        status="completed",
    )
    run2 = AgentRun(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        session_id=s_id,
        prompt="Second prompt",
        final_response="Second answer",
        status="completed",
    )

    mock_session.scalars.return_value.all.return_value = [run1, run2]

    messages, summary = ConversationMemoryService.get_session_history(
        session=mock_session,
        workspace_id=ws_id,
        session_id=s_id,
        max_recent_turns=5,
    )

    assert len(messages) == 4
    assert isinstance(messages[0], HumanMessage)
    assert messages[0].content == "First prompt"
    assert isinstance(messages[1], AIMessage)
    assert messages[1].content == "First answer"
    assert isinstance(messages[2], HumanMessage)
    assert messages[2].content == "Second prompt"
    assert isinstance(messages[3], AIMessage)
    assert messages[3].content == "Second answer"
    assert summary is None


def test_conversation_service_with_older_runs_summarized():
    mock_session = MagicMock()
    ws_id = uuid.uuid4()
    s_id = uuid.uuid4()

    runs = [
        AgentRun(
            id=uuid.uuid4(),
            workspace_id=ws_id,
            session_id=s_id,
            prompt=f"Prompt {i}",
            final_response=f"Answer {i}",
            status="completed",
        )
        for i in range(1, 8)  # 7 runs
    ]

    mock_session.scalars.return_value.all.return_value = runs

    messages, summary = ConversationMemoryService.get_session_history(
        session=mock_session,
        workspace_id=ws_id,
        session_id=s_id,
        max_recent_turns=5,
    )

    # 5 recent runs -> 10 messages (Prompt 3 to 7)
    assert len(messages) == 10
    assert messages[0].content == "Prompt 3"
    assert messages[-1].content == "Answer 7"

    # 2 older runs (Prompt 1 and 2) must be in summary
    assert summary is not None
    assert "Prompt 1" in summary
    assert "Answer 1" in summary
    assert "Prompt 2" in summary
    assert "Answer 2" in summary
    assert "Prompt 3" not in summary
