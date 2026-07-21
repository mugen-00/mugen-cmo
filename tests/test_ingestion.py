"""Tests for the daily ingestion engine."""

import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from cmo.config import Settings
from cmo.ingestion.engine import IngestionEngine
from cmo.model.base import ModelResponse


@pytest.fixture
def settings(tmp_path):
    return Settings(
        anthropic_api_key="test-key",
        db_path=tmp_path / "test.db",
        data_dir=tmp_path,
        intel_dir=tmp_path / "intel",
    )


@pytest.fixture
def mock_provider():
    return MagicMock()


@pytest.fixture
def engine(mock_provider, settings):
    return IngestionEngine(mock_provider, settings)


def _make_intel_file(intel_dir: Path, date_str: str, content: str):
    intel_dir.mkdir(parents=True, exist_ok=True)
    path = intel_dir / f"intel_{date_str}.md"
    path.write_text(content)
    return path


class TestIngestionEngine:
    def test_ingest_missing_file(self, engine):
        result = engine.ingest_date("2026-01-01")
        assert "No intel file found" in result

    def test_ingest_empty_file(self, engine, settings):
        _make_intel_file(settings.intel_dir, "2026-01-01", "")
        with patch.object(engine, '_parse_and_store') as mock:
            result = engine.ingest_date("2026-01-01")
        assert "empty" in result

    def test_ingest_parses_and_stores(self, engine, settings, mock_provider):
        _make_intel_file(settings.intel_dir, "2026-05-01", "## Test Intel\nSome insight here.")

        entries = [
            {
                "insight": "Test insight about market shift",
                "category": "market_intel",
                "context": "Relevant context",
                "evidence": "Source data",
                "confidence": "high",
                "applicable_when": "When entering new markets",
            }
        ]
        mock_provider.chat.return_value = ModelResponse(
            content=json.dumps(entries),
            input_tokens=100,
            output_tokens=50,
        )

        result = engine.ingest_date("2026-05-01")
        assert "Ingested 1 entries" in result

        # Verify stored in KB
        kb_entries = engine.kb.list_entries()
        assert len(kb_entries) == 1
        assert kb_entries[0].insight == "Test insight about market shift"
        assert "[2026-05-01]" in kb_entries[0].context

    def test_ingest_skips_duplicates(self, engine, settings, mock_provider):
        _make_intel_file(settings.intel_dir, "2026-05-01", "## Test Intel")

        entries = [{"insight": "First run", "category": "market_intel", "context": "ctx"}]
        mock_provider.chat.return_value = ModelResponse(
            content=json.dumps(entries),
            input_tokens=100,
            output_tokens=50,
        )

        engine.ingest_date("2026-05-01")
        result = engine.ingest_date("2026-05-01")
        assert "Already ingested" in result

    def test_ingest_range(self, engine, settings, mock_provider):
        from datetime import date as real_date

        today = real_date.today()
        # Create files for today and yesterday
        for i in range(2):
            d = (today - __import__("datetime").timedelta(days=i)).isoformat()
            _make_intel_file(settings.intel_dir, d, f"## Intel {d}")

        entries = [{"insight": "Ranged insight", "category": "market_intel"}]
        mock_provider.chat.return_value = ModelResponse(
            content=json.dumps(entries),
            input_tokens=100,
            output_tokens=50,
        )

        result = engine.ingest_range(days=2)
        assert today.isoformat() in result

    def test_extract_json_plain(self, engine):
        text = '[{"insight": "test"}]'
        result = engine._extract_json(text)
        assert len(result) == 1

    def test_extract_json_fenced(self, engine):
        text = '```json\n[{"insight": "test"}]\n```'
        result = engine._extract_json(text)
        assert len(result) == 1

    def test_extract_json_invalid(self, engine):
        result = engine._extract_json("not json at all")
        assert result == []
