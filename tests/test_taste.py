"""Tests for the taste sim engine."""

from unittest.mock import MagicMock

import pytest

from cmo.config import Settings
from cmo.model.base import ModelResponse
from cmo.taste.engine import TasteEngine, draft_id


@pytest.fixture
def settings(tmp_path):
    corpus = tmp_path / "mugen-taste.md"
    corpus.write_text("# Taste\n\n## Learned examples (auto-appended by `mugen-cmo taste record`)\n")
    return Settings(
        anthropic_api_key="test-key",
        db_path=tmp_path / "test.db",
        data_dir=tmp_path,
        taste_corpus_path=corpus,
        taste_ledger_path=tmp_path / "taste_ledger.jsonl",
    )


@pytest.fixture
def mock_provider():
    return MagicMock()


@pytest.fixture
def engine(mock_provider, settings):
    return TasteEngine(mock_provider, settings)


@pytest.fixture
def draft(tmp_path):
    path = tmp_path / "draft.md"
    path.write_text("every founder is one system away from greatness")
    return path


def _prediction(verdict="KILL", confidence="high", reason="guru-generic, he kills these"):
    return ModelResponse(
        content=f"VERDICT: {verdict}\nCONFIDENCE: {confidence}\nREASON: {reason}",
        input_tokens=100,
        output_tokens=20,
    )


class TestPredict:
    def test_predict_file_logs_to_ledger(self, engine, mock_provider, draft):
        mock_provider.chat.return_value = _prediction()

        result = engine.predict(draft)
        assert "predicted KILL (high)" in result
        assert "guru-generic" in result

        entries = engine._read_ledger()
        assert len(entries) == 1
        assert entries[0]["predicted"]["verdict"] == "KILL"
        assert entries[0]["actual"] is None
        assert entries[0]["hit"] is None

    def test_predict_same_draft_twice_does_not_duplicate(
        self, engine, mock_provider, draft
    ):
        mock_provider.chat.return_value = _prediction()
        engine.predict(draft)
        result = engine.predict(draft)
        assert "already predicted" in result
        assert len(engine._read_ledger()) == 1
        assert mock_provider.chat.call_count == 1

    def test_unparseable_prediction_not_logged(self, engine, mock_provider, draft):
        mock_provider.chat.return_value = ModelResponse(
            content="I think this is fine.", input_tokens=10, output_tokens=5,
        )
        result = engine.predict(draft)
        assert "prediction failed" in result
        assert engine._read_ledger() == []

    def test_predict_directory(self, engine, mock_provider, tmp_path):
        (tmp_path / "drafts").mkdir()
        (tmp_path / "drafts" / "a.md").write_text("draft a body")
        (tmp_path / "drafts" / "b.md").write_text("draft b body")
        mock_provider.chat.return_value = _prediction(verdict="KEEP")

        result = engine.predict(tmp_path / "drafts")
        assert result.count("predicted KEEP") == 2
        assert len(engine._read_ledger()) == 2


class TestRecord:
    def test_record_scores_hit(self, engine, mock_provider, draft, settings):
        mock_provider.chat.return_value = _prediction(verdict="KILL")
        engine.predict(draft)

        result = engine.record(str(draft), "kill", reason="sucks")
        assert "HIT" in result

        entry = engine._read_ledger()[0]
        assert entry["hit"] is True
        assert entry["actual"]["reason"] == "sucks"
        corpus = settings.taste_corpus_path.read_text()
        assert "[KILL" in corpus
        assert "sucks" in corpus

    def test_record_scores_miss_by_id(self, engine, mock_provider, draft):
        mock_provider.chat.return_value = _prediction(verdict="KEEP")
        engine.predict(draft)
        did = draft_id(draft.read_text())

        result = engine.record(did, "kill")
        assert "MISS" in result
        assert engine._read_ledger()[0]["hit"] is False

    def test_record_label_without_prediction(self, engine, draft, settings):
        result = engine.record(str(draft), "keep", reason="ships as is")
        assert "no prediction to score" in result
        entry = engine._read_ledger()[0]
        assert entry["predicted"] is None
        assert entry["actual"]["verdict"] == "KEEP"
        assert "[KEEP" in settings.taste_corpus_path.read_text()

    def test_record_unknown_id_errors(self, engine):
        result = engine.record("abc123def456", "keep")
        assert "No pending prediction" in result
        assert engine._read_ledger() == []

    def test_record_twice_rejected(self, engine, mock_provider, draft):
        mock_provider.chat.return_value = _prediction(verdict="KILL")
        engine.predict(draft)
        engine.record(str(draft), "kill")
        result = engine.record(str(draft), "keep")
        assert "already has a recorded verdict" in result

    def test_record_bad_verdict(self, engine, draft):
        result = engine.record(str(draft), "meh")
        assert "must be one of" in result


class TestScore:
    def test_empty_ledger(self, engine):
        assert "ledger is empty" in engine.score()

    def test_hit_rate_and_pending(self, engine, mock_provider, tmp_path):
        a = tmp_path / "a.md"
        b = tmp_path / "b.md"
        c = tmp_path / "c.md"
        a.write_text("draft a body")
        b.write_text("draft b body")
        c.write_text("draft c body")

        mock_provider.chat.return_value = _prediction(verdict="KILL")
        engine.predict(a)
        engine.predict(b)
        engine.predict(c)
        engine.record(str(a), "kill")
        engine.record(str(b), "keep", reason="actually true")

        report = engine.score()
        assert "Hit rate: 1/2 (50%)" in report
        assert "Pending the founder's verdict: 1" in report
        assert "actually true" in report


class TestScorecardTasteLine:
    def test_taste_line_in_scorecard(self, engine, mock_provider, settings, draft):
        from cmo.interview.scorecard import Scorecard

        mock_provider.chat.return_value = _prediction(verdict="KILL")
        engine.predict(draft)
        engine.record(str(draft), "kill")

        card = Scorecard(settings).build()
        assert "Taste sim: 1/1 verdicts predicted right" in card

    def test_no_taste_line_without_ledger(self, settings):
        from cmo.interview.scorecard import Scorecard

        assert "Taste sim" not in Scorecard(settings).build()
