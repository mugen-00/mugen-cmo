import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cmo.agent.core import Agent, Session
from cmo.agent.tool_router import ToolRouter
from cmo.config import Settings
from cmo.model.base import ModelProvider, ModelResponse, ToolCall
from cmo.tools.base import Tool


class FakeProvider(ModelProvider):
    """Mock provider that returns canned responses."""

    def __init__(self, responses: list[ModelResponse]):
        self._responses = list(responses)
        self._call_count = 0

    def chat(self, messages, tools=None, system="", max_tokens=4096):
        resp = self._responses[self._call_count]
        self._call_count += 1
        return resp

    def name(self) -> str:
        return "fake"


class AddTool(Tool):
    @property
    def name(self) -> str:
        return "add"

    @property
    def description(self) -> str:
        return "Add two numbers"

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "a": {"type": "number"},
                "b": {"type": "number"},
            },
            "required": ["a", "b"],
        }

    def execute(self, *, a: float, b: float) -> str:
        return str(a + b)


@pytest.fixture
def settings():
    return Settings(
        anthropic_api_key="fake",
        max_tool_iterations=10,
    )


@pytest.fixture
def session():
    return Session(id="test-session", channel="cli", user_id="test")


class TestAgentTextResponse:
    def test_simple_text_reply(self, settings, session):
        provider = FakeProvider([
            ModelResponse(content="Hello!", stop_reason="end_turn"),
        ])
        agent = Agent(provider=provider, settings=settings)
        reply = agent.handle_message(session, "hi")
        assert reply == "Hello!"

    def test_messages_accumulated(self, settings, session):
        provider = FakeProvider([
            ModelResponse(content="first", stop_reason="end_turn"),
            ModelResponse(content="second", stop_reason="end_turn"),
        ])
        agent = Agent(provider=provider, settings=settings)
        agent.handle_message(session, "one")
        agent.handle_message(session, "two")
        # user + assistant for each turn
        assert len(session.messages) == 4


class TestAgentToolUse:
    def test_tool_call_and_followup(self, settings, session):
        provider = FakeProvider([
            # First response: tool call
            ModelResponse(
                content="Let me add those.",
                tool_calls=[ToolCall(id="tc1", name="add", input={"a": 2, "b": 3})],
                stop_reason="tool_use",
            ),
            # Second response: final text
            ModelResponse(content="The answer is 5.", stop_reason="end_turn"),
        ])
        router = ToolRouter()
        router.register(AddTool())
        agent = Agent(provider=provider, settings=settings, tool_router=router)
        reply = agent.handle_message(session, "what is 2+3?")
        assert reply == "The answer is 5."
        assert session.tool_call_count == 1

    def test_multiple_tool_calls(self, settings, session):
        provider = FakeProvider([
            ModelResponse(
                content=None,
                tool_calls=[
                    ToolCall(id="tc1", name="add", input={"a": 1, "b": 2}),
                    ToolCall(id="tc2", name="add", input={"a": 3, "b": 4}),
                ],
                stop_reason="tool_use",
            ),
            ModelResponse(content="3 and 7", stop_reason="end_turn"),
        ])
        router = ToolRouter()
        router.register(AddTool())
        agent = Agent(provider=provider, settings=settings, tool_router=router)
        reply = agent.handle_message(session, "add 1+2 and 3+4")
        assert reply == "3 and 7"
        assert session.tool_call_count == 2

    def test_iteration_limit(self, session):
        """Agent should bail after max_tool_iterations."""
        limited_settings = Settings(
            anthropic_api_key="fake",
            max_tool_iterations=2,
        )
        # Always return tool_use — should hit the limit
        provider = FakeProvider([
            ModelResponse(
                tool_calls=[ToolCall(id=f"tc{i}", name="add", input={"a": 0, "b": 0})],
                stop_reason="tool_use",
            )
            for i in range(5)
        ])
        router = ToolRouter()
        router.register(AddTool())
        agent = Agent(provider=provider, settings=limited_settings, tool_router=router)
        reply = agent.handle_message(session, "loop forever")
        assert "iteration limit" in reply.lower()


class TestAgentMemoryIntegration:
    def test_memory_saves_messages(self, settings, session, tmp_path):
        from cmo.memory.store import MemoryStore

        store = MemoryStore(tmp_path / "test.db")
        s = store.create_session("cli", "test")
        session.id = s.id

        provider = FakeProvider([
            ModelResponse(content="noted", stop_reason="end_turn"),
        ])
        agent = Agent(provider=provider, settings=settings, memory_store=store)
        agent.handle_message(session, "remember this")

        msgs = store.get_session_messages(s.id)
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[1]["role"] == "assistant"
