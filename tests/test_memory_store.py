import tempfile
from pathlib import Path

import pytest

from cmo.memory.store import MemoryStore


@pytest.fixture
def store(tmp_path):
    return MemoryStore(tmp_path / "test.db")


class TestSessions:
    def test_create_session(self, store):
        s = store.create_session("cli", "user1")
        assert s.channel == "cli"
        assert s.user_id == "user1"
        assert s.id

    def test_end_session(self, store):
        s = store.create_session("cli", "user1")
        store.end_session(s.id, summary="test session", tool_count=3)
        recent = store.get_recent_sessions(1)
        assert len(recent) == 1
        assert recent[0].summary == "test session"
        assert recent[0].tool_count == 3

    def test_recent_sessions_ordering(self, store):
        s1 = store.create_session("cli", "user1")
        s2 = store.create_session("telegram", "user1")
        recent = store.get_recent_sessions(10)
        # Most recent first
        assert recent[0].id == s2.id
        assert recent[1].id == s1.id


class TestMessages:
    def test_save_and_retrieve(self, store):
        s = store.create_session("cli", "user1")
        store.save_message(s.id, "user", "hello")
        store.save_message(s.id, "assistant", "hi there")
        msgs = store.get_session_messages(s.id)
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[1]["content"] == "hi there"

    def test_save_with_tool_data(self, store):
        s = store.create_session("cli", "user1")
        store.save_message(
            s.id, "assistant", "running shell",
            tool_name="shell",
            tool_input={"command": "ls"},
            tool_output="file1.txt",
        )
        msgs = store.get_session_messages(s.id)
        assert msgs[0]["tool_name"] == "shell"


class TestRecall:
    def test_fts_search(self, store):
        s = store.create_session("cli", "user1")
        store.save_message(s.id, "user", "deploy the kubernetes cluster")
        store.save_message(s.id, "assistant", "done deploying")
        hits = store.recall("kubernetes")
        assert len(hits) >= 1
        assert "kubernetes" in hits[0].content

    def test_empty_recall(self, store):
        hits = store.recall("nonexistent")
        assert hits == []

    def test_recall_limit(self, store):
        s = store.create_session("cli", "user1")
        for i in range(10):
            store.save_message(s.id, "user", f"message about python topic {i}")
        hits = store.recall("python", limit=3)
        assert len(hits) <= 3


class TestProfile:
    def test_save_and_get_facts(self, store):
        store.save_profile_fact("user1", "prefers dark mode")
        store.save_profile_fact("user1", "uses vim")
        facts = store.get_profile_facts("user1")
        assert len(facts) == 2
        assert "prefers dark mode" in facts
        assert "uses vim" in facts

    def test_facts_scoped_to_user(self, store):
        store.save_profile_fact("user1", "fact A")
        store.save_profile_fact("user2", "fact B")
        assert store.get_profile_facts("user1") == ["fact A"]
        assert store.get_profile_facts("user2") == ["fact B"]
