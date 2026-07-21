"""Tests for the draft review engine."""

from unittest.mock import MagicMock

import pytest

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.model.base import ModelResponse
from cmo.review.engine import ReviewEngine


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
def engine(mock_provider, settings):
    return ReviewEngine(mock_provider, settings)


@pytest.fixture
def draft(tmp_path):
    path = tmp_path / "draft.md"
    path.write_text("Most founders write like brands. That is the whole problem.")
    return path


def _learnings(settings):
    return KnowledgeBase(settings).list_entries(category="engagement_learnings")


class TestReviewEngine:
    def test_approve_single_file(self, engine, mock_provider, settings, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: APPROVE",
            input_tokens=100,
            output_tokens=10,
        )

        result = engine.run(draft)
        assert "[Review: draft.md" in result
        assert "platform: x" in result
        assert "VERDICT: APPROVE" in result

        entries = _learnings(settings)
        assert len(entries) == 1
        assert "APPROVE" in entries[0].insight
        assert "[review:draft.md]" in entries[0].context
        assert entries[0].evidence == "All checks passed."

    def test_revise_logs_failed_checks(self, engine, mock_provider, settings, draft):
        mock_provider.chat.return_value = ModelResponse(
            content=(
                "VERDICT: REVISE\n"
                'FAIL Blacklist: "seamless" in sentence 3.\n'
                "FAIL Hook: first sentence is setup."
            ),
            input_tokens=100,
            output_tokens=30,
        )

        result = engine.run(draft)
        assert "VERDICT: REVISE" in result
        assert 'FAIL Blacklist: "seamless" in sentence 3.' in result
        assert "FAIL Hook: first sentence is setup." in result

        entries = _learnings(settings)
        assert len(entries) == 1
        assert "Blacklist, Hook" in entries[0].insight
        assert 'FAIL Blacklist: "seamless" in sentence 3.' in entries[0].evidence
        assert "FAIL Hook: first sentence is setup." in entries[0].evidence

    def test_reject(self, engine, mock_provider, settings, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: REJECT\nFAIL Golden Rule: reads like AI throughout.",
            input_tokens=100,
            output_tokens=20,
        )

        result = engine.run(draft)
        assert "VERDICT: REJECT" in result

        entries = _learnings(settings)
        assert len(entries) == 1
        assert "REJECT" in entries[0].insight
        assert entries[0].confidence == "medium"
        assert entries[0].applicable_when == "Writing x drafts"

    def test_directory_reviews_all_md_sorted(self, engine, mock_provider, settings, tmp_path):
        drafts = tmp_path / "drafts"
        drafts.mkdir()
        (drafts / "b.md").write_text("Draft B content.")
        (drafts / "a.md").write_text("Draft A content.")
        (drafts / "notes.txt").write_text("Not a draft.")

        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: APPROVE",
            input_tokens=100,
            output_tokens=10,
        )

        result = engine.run(drafts)
        assert mock_provider.chat.call_count == 2
        assert "[Review: a.md" in result
        assert "[Review: b.md" in result
        assert result.index("[Review: a.md") < result.index("[Review: b.md")
        assert "notes.txt" not in result
        assert len(_learnings(settings)) == 2

    def test_empty_directory(self, engine, mock_provider, tmp_path):
        drafts = tmp_path / "drafts"
        drafts.mkdir()

        result = engine.run(drafts)
        assert "No markdown files found" in result
        mock_provider.chat.assert_not_called()

    def test_nonconforming_output_skips_kb(self, engine, mock_provider, settings, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="[The model declined to respond to this request.]",
            input_tokens=100,
            output_tokens=10,
        )

        result = engine.run(draft)
        assert "no parseable verdict" in result
        assert _learnings(settings) == []

    def test_platform_flag_reaches_prompt(self, engine, mock_provider, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: APPROVE",
            input_tokens=100,
            output_tokens=10,
        )

        engine.run(draft, platform="linkedin")
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert '"LinkedIn Writer" platform checks' in prompt
        assert "Platform: linkedin" in prompt
        assert "Golden Rule" in prompt  # rubric embedded

    def test_empty_draft_skipped(self, engine, mock_provider, settings, tmp_path):
        path = tmp_path / "empty.md"
        path.write_text("   \n")

        result = engine.run(path)
        assert "Draft is empty" in result
        mock_provider.chat.assert_not_called()
        assert _learnings(settings) == []


class TestCanonicalFacts:
    def _approve(self, mock_provider):
        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: APPROVE", input_tokens=100, output_tokens=10,
        )

    def test_facts_reach_prompt(self, engine, mock_provider, draft):
        self._approve(mock_provider)
        engine.run(draft)
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert "Canonical Facts" in prompt
        assert "photographers can just shoot" in prompt  # from the demo facts file

    def test_missing_facts_file_fails_closed(self, mock_provider, tmp_path, draft):
        settings = Settings(
            anthropic_api_key="test-key",
            db_path=tmp_path / "test.db",
            data_dir=tmp_path,
            canonical_facts_path=tmp_path / "missing.md",
        )
        engine = ReviewEngine(mock_provider, settings)
        self._approve(mock_provider)
        engine.run(draft)
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert "No canonical facts file found" in prompt

    def test_approved_draft_stored_for_repetition_checks(
        self, engine, mock_provider, settings, draft
    ):
        self._approve(mock_provider)
        engine.run(draft)
        stored = KnowledgeBase(settings).list_entries(category="reviewed_drafts")
        assert len(stored) == 1
        assert "Most founders write like brands" in stored[0].evidence
        assert "platform=x" in stored[0].context

    def test_rejected_draft_not_stored(self, engine, mock_provider, settings, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: REJECT\nFAIL Golden Rule: reads like AI.",
            input_tokens=100, output_tokens=10,
        )
        engine.run(draft)
        assert KnowledgeBase(settings).list_entries(category="reviewed_drafts") == []

    def test_recent_approved_injected_per_platform(
        self, engine, mock_provider, settings, draft, tmp_path
    ):
        self._approve(mock_provider)
        engine.run(draft)  # platform x, gets stored

        other = tmp_path / "second.md"
        other.write_text("A different draft entirely, same account though.")
        engine.run(other)  # second x review sees the first draft
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert "Most founders write like brands" in prompt

        engine.run(other, platform="linkedin")  # x drafts don't leak into linkedin
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert "None yet. CF4 and CF5 pass automatically." in prompt

    def test_exclude_marker_drops_own_predecessors(
        self, engine, mock_provider, settings, draft
    ):
        self._approve(mock_provider)
        engine.review_file(draft, platform="x")  # stored as [approved:draft.md]

        engine.review_file(draft, platform="x", exclude_marker="[approved:draft.md]")
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert "None yet. CF4 and CF5 pass automatically." in prompt


class TestSourceAndStrategyFit:
    def test_source_answers_reach_the_prompt(self, engine, mock_provider, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: APPROVE", input_tokens=1, output_tokens=1,
        )
        engine.review_file(draft, platform="x",
                           source="Q: q?\nHis answer, verbatim: I exposed an API key once.")
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert "I exposed an API key once." in prompt
        assert "His Own Words" in prompt
        assert "pass CF2" in prompt

    def test_no_source_says_so(self, engine, mock_provider, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="VERDICT: APPROVE", input_tokens=1, output_tokens=1,
        )
        engine.review_file(draft, platform="x")
        prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
        assert "None provided for this draft." in prompt

    def test_rubric_carries_strategy_fit_and_own_words_exception(self, engine):
        assert "SF1" in engine.rubric
        assert "His Own Words" in engine.rubric  # CF2 exception present
