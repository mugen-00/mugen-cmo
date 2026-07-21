"""Tests for the weekly digest engine."""

from unittest.mock import MagicMock, patch

import pytest

from cmo.config import Settings
from cmo.digest.engine import DigestEngine
from cmo.knowledge.base import KnowledgeBase
from cmo.memory.store import MemoryStore
from cmo.model.base import ModelResponse


@pytest.fixture
def settings(tmp_path):
    return Settings(
        anthropic_api_key="test-key",
        db_path=tmp_path / "test.db",
        data_dir=tmp_path,
    )


@pytest.fixture
def mock_provider():
    return MagicMock()


@pytest.fixture
def memory(settings):
    return MemoryStore(settings.db_path)


@pytest.fixture
def engine(mock_provider, memory, settings):
    return DigestEngine(mock_provider, memory, settings)


class TestDigestEngine:
    def test_empty_kb_returns_message(self, engine):
        result = engine.run()
        assert "No knowledge base entries" in result
        assert "mugen-cmo ingest" in result

    def test_digest_with_entries(self, engine, mock_provider, settings):
        # Populate KB with recent entries
        kb = KnowledgeBase(settings)
        kb.add_entry(
            insight="AI agents are shifting from chat to autonomous workflows",
            category="market_intel",
            context="[2026-05-05] Multiple signals from X and YouTube",
            evidence="3 separate sources reporting this trend",
            confidence="high",
            applicable_when="Building agent products",
        )
        kb.add_entry(
            insight="Founder-led content outperforms brand content 3:1",
            category="strategic_patterns",
            context="[2026-05-04] Engagement data from multiple creators",
            evidence="Dan Martell, Greg Isenberg data",
            confidence="medium",
            applicable_when="Planning content strategy",
        )

        mock_provider.chat.return_value = ModelResponse(
            content="TOP SIGNALS:\n1. Agent shift matters\n\nRECOMMENDED ACTIONS:\n1. [HIGH] Double down on agent content",
            input_tokens=500,
            output_tokens=200,
        )

        result = engine.run()
        assert "Weekly Digest" in result
        assert "Entries analyzed: 2" in result
        assert "TOP SIGNALS" in result

    def test_digest_weeks_back(self, engine):
        result = engine.run(weeks_back=2)
        assert "No knowledge base entries" in result
