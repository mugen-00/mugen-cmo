"""End-to-end integration test: intel file → ingest → KB → digest → output.

Uses a fake LLM so it costs zero API credits. Tests that the full
pipeline plumbing works — files get read, data gets stored, digest
pulls the right entries, output formats correctly.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cmo.config import Settings
from cmo.ingestion.engine import IngestionEngine
from cmo.digest.engine import DigestEngine
from cmo.knowledge.base import KnowledgeBase
from cmo.memory.store import MemoryStore
from cmo.model.base import ModelResponse


# -- Fake LLM responses (what a real LLM would return) -----------------------

FAKE_INGEST_RESPONSE = json.dumps([
    {
        "insight": "Short-form video is outperforming long-form for B2B SaaS by 2:1 in engagement",
        "category": "market_intel",
        "context": "Multiple SaaS founders reporting higher conversion from 60s clips than 10-min explainers",
        "evidence": "3 founders shared engagement data on X showing 2x CTR from short-form",
        "confidence": "high",
        "applicable_when": "Planning content strategy for B2B SaaS products",
    },
    {
        "insight": "Community-led growth is replacing paid acquisition for dev tools",
        "category": "strategic_patterns",
        "context": "Dev tool companies cutting ad spend and doubling down on Discord/community",
        "evidence": "Linear, Raycast, and Cursor all grew primarily through community, not ads",
        "confidence": "high",
        "applicable_when": "When choosing growth channels for developer-focused products",
    },
    {
        "insight": "Founder personal brand drives 3x more trust than company brand in early stage",
        "category": "engagement_learnings",
        "context": "Prospects respond to founder stories over polished brand messaging",
        "evidence": "A/B tests from 2 SaaS companies showed founder-authored content got 3x replies",
        "confidence": "medium",
        "applicable_when": "When deciding who should be the voice of marketing at pre-Series A",
    },
])

FAKE_DIGEST_RESPONSE = """\
WEEKLY STRATEGIC DIGEST: 2026-04-30 → 2026-05-07
==================================================

TOP SIGNALS:
  1. **Short-form video dominance in B2B** — Why it matters: Reallocate content budget from long-form to clips
  2. **Community-led growth replacing paid** — Why it matters: Dev tool playbook is shifting permanently
  3. **Founder brand > company brand** — Why it matters: Early-stage companies should invest in founder visibility

PATTERNS DETECTED:
  - Authenticity consistently beating polish across all channels
  - Developer audiences self-selecting into community over traditional marketing

COMPETITIVE MOVES:
  - Linear and Cursor growing without paid ads — Response: Study their community playbooks

CONTENT PLAYS:
  - Short-form B2B content — Format: 60s clips — Angle: "Why your 10-min explainer is losing to a 60s clip"

RECOMMENDED ACTIONS:
  1. [HIGH] Shift 50% of content budget to short-form video — Expected impact: 2x engagement
  2. [MED] Launch founder-led content series — Expected impact: 3x trust signals
  3. [LOW] Audit community channels — Expected impact: Find underserved dev communities

CONFIDENCE: High — Multiple corroborating signals from independent sources."""


# -- Fixtures ----------------------------------------------------------------

@pytest.fixture
def workspace(tmp_path):
    """Set up a temp workspace with intel file and config."""
    intel_dir = tmp_path / "intel"
    intel_dir.mkdir()

    # Write a realistic intel file
    intel_file = intel_dir / "intel_2026-05-01.md"
    intel_file.write_text(
        "# Daily Intel — 2026-05-01\n\n"
        "## X / Twitter\n\n"
        "**@saasfounder** Short-form video is crushing it for B2B. Our 60s clips "
        "get 2x the CTR of our 10-min explainers. Three other founders confirmed same.\n\n"
        "**@devtoolsguy** Linear, Raycast, Cursor — none of them grew through paid ads. "
        "All community-led. The dev tool playbook has permanently shifted.\n\n"
        "## YouTube\n\n"
        "**Greg Isenberg** Founder personal brand drives 3x more trust than company brand "
        "at early stage. Two SaaS companies A/B tested it — founder-authored content got 3x replies.\n\n"
        "## Noise (skip)\n\n"
        "Generic motivational post about hustle culture. Ignore.\n"
    )

    settings = Settings(
        anthropic_api_key="fake-key",
        db_path=tmp_path / "test.db",
        data_dir=tmp_path,
        intel_dir=intel_dir,
    )

    return tmp_path, intel_dir, settings


@pytest.fixture
def fake_provider():
    """LLM provider that returns canned responses without API calls."""
    provider = MagicMock()
    return provider


# -- Tests -------------------------------------------------------------------

class TestEndToEndPipeline:
    """Full pipeline: intel file → ingest → KB → digest → formatted output."""

    def test_full_pipeline(self, workspace, fake_provider):
        tmp_path, intel_dir, settings = workspace

        # -- Step 1: Ingest --------------------------------------------------
        # Fake LLM returns structured insights from the intel file
        fake_provider.chat.return_value = ModelResponse(
            content=FAKE_INGEST_RESPONSE,
            input_tokens=2000,
            output_tokens=800,
        )

        ingest_engine = IngestionEngine(fake_provider, settings)
        ingest_result = ingest_engine.ingest_date("2026-05-01")

        # Verify ingest worked
        assert "Ingested 3 entries" in ingest_result
        assert "2026-05-01" in ingest_result

        # -- Step 2: Verify KB -----------------------------------------------
        kb = KnowledgeBase(settings)
        entries = kb.list_entries()

        assert len(entries) == 3

        # Check categories are correct
        categories = {e.category for e in entries}
        assert categories == {"market_intel", "strategic_patterns", "engagement_learnings"}

        # Check date tag was added to context
        for entry in entries:
            assert "[2026-05-01]" in entry.context

        # Check specific insights landed
        insights = {e.insight for e in entries}
        assert any("short-form" in i.lower() for i in insights)
        assert any("community" in i.lower() for i in insights)
        assert any("founder" in i.lower() for i in insights)

        # Check confidence levels
        high_confidence = [e for e in entries if e.confidence == "high"]
        assert len(high_confidence) == 2

        # -- Step 3: Digest --------------------------------------------------
        # Swap fake LLM response to digest output
        fake_provider.chat.return_value = ModelResponse(
            content=FAKE_DIGEST_RESPONSE,
            input_tokens=1500,
            output_tokens=700,
        )

        memory = MemoryStore(settings.db_path)
        digest_engine = DigestEngine(fake_provider, memory, settings)
        digest_result = digest_engine.run()

        # Verify digest output structure
        assert "Weekly Digest" in digest_result
        assert "Entries analyzed: 3" in digest_result
        assert "TOP SIGNALS" in digest_result
        assert "PATTERNS DETECTED" in digest_result
        assert "RECOMMENDED ACTIONS" in digest_result
        assert "CONFIDENCE" in digest_result

        # -- Step 4: Verify LLM was called correctly -------------------------
        # Ingest call should include the raw intel content
        ingest_call = fake_provider.chat.call_args_list[0]
        ingest_prompt = ingest_call[1]["messages"][0]["content"]
        assert "saasfounder" in ingest_prompt
        assert "Greg Isenberg" in ingest_prompt

        # Digest call should include KB entries
        digest_call = fake_provider.chat.call_args_list[1]
        digest_prompt = digest_call[1]["messages"][0]["content"]
        assert "short-form" in digest_prompt.lower()
        assert "community" in digest_prompt.lower()

    def test_ingest_dedup_blocks_double_run(self, workspace, fake_provider):
        """Running ingest twice on the same date should skip the second time."""
        _, _, settings = workspace

        fake_provider.chat.return_value = ModelResponse(
            content=FAKE_INGEST_RESPONSE,
            input_tokens=2000,
            output_tokens=800,
        )

        engine = IngestionEngine(fake_provider, settings)

        first = engine.ingest_date("2026-05-01")
        assert "Ingested 3 entries" in first

        second = engine.ingest_date("2026-05-01")
        assert "Already ingested" in second

        # LLM should only have been called once
        assert fake_provider.chat.call_count == 1

    def test_digest_empty_kb_gives_guidance(self, workspace, fake_provider):
        """Digest on empty KB should tell user to ingest first."""
        _, _, settings = workspace

        memory = MemoryStore(settings.db_path)
        engine = DigestEngine(fake_provider, memory, settings)
        result = engine.run()

        assert "No knowledge base entries" in result
        assert "mugen-cmo ingest" in result
        # LLM should never be called if KB is empty
        fake_provider.chat.assert_not_called()

    def test_kb_search_finds_ingested_entries(self, workspace, fake_provider):
        """Entries ingested should be searchable via FTS."""
        _, _, settings = workspace

        fake_provider.chat.return_value = ModelResponse(
            content=FAKE_INGEST_RESPONSE,
            input_tokens=2000,
            output_tokens=800,
        )

        engine = IngestionEngine(fake_provider, settings)
        engine.ingest_date("2026-05-01")

        kb = KnowledgeBase(settings)

        # FTS search should find entries
        results = kb.search("video")
        assert len(results) >= 1
        assert any("short-form" in r.insight.lower() for r in results)

        results = kb.search("community")
        assert len(results) >= 1

    def test_kb_audit_reflects_ingested_data(self, workspace, fake_provider):
        """KB audit should show correct counts after ingestion."""
        _, _, settings = workspace

        fake_provider.chat.return_value = ModelResponse(
            content=FAKE_INGEST_RESPONSE,
            input_tokens=2000,
            output_tokens=800,
        )

        engine = IngestionEngine(fake_provider, settings)
        engine.ingest_date("2026-05-01")

        kb = KnowledgeBase(settings)
        audit = kb.audit()

        assert "Total entries: 3" in audit
        assert "market_intel: 1" in audit
        assert "strategic_patterns: 1" in audit
        assert "engagement_learnings: 1" in audit
