"""Tests for the weekly scorecard: streaks, rollup text, skip logging."""

import json
from datetime import date, timedelta

from cmo.config import Settings
from cmo.interview.scorecard import Scorecard
from cmo.knowledge.base import KnowledgeBase


def _settings(tmp_path):
    return Settings(db_path=tmp_path / "test.db", data_dir=tmp_path)


def _day(offset: int) -> str:
    return (date.today() - timedelta(days=offset)).isoformat()


def _seed(kb, category, day_offset, evidence="", topic="t"):
    kb.add_entry(
        insight="x", category=category,
        context=f"[{_day(day_offset)}] topic={topic} | mode=morning",
        evidence=evidence,
    )


def test_streaks_count_consecutive_days(tmp_path):
    sc = Scorecard(_settings(tmp_path))
    for off in (0, 1, 2, 4):  # gap at day 3
        _seed(sc.kb, "founder_pov", off)
    _seed(sc.kb, "copy_practice", 1, evidence="SCORE: 6/10")
    day_n, answer_streak, drill_streak = sc.streaks()
    assert day_n == 5
    assert answer_streak == 3
    assert drill_streak == 1  # none today, so counted from yesterday


def test_streaks_empty_kb(tmp_path):
    sc = Scorecard(_settings(tmp_path))
    assert sc.streaks() == (0, 0, 0)
    assert sc.intro_line() == ""


def test_build_rolls_up_week(tmp_path):
    settings = _settings(tmp_path)
    sc = Scorecard(settings)
    for off in (0, 1):
        _seed(sc.kb, "founder_pov", off)
    _seed(sc.kb, "founder_pov", 8)  # last week
    _seed(sc.kb, "copy_practice", 1, evidence="SCORE: 7/10\nWORKED: x")
    _seed(sc.kb, "copy_practice", 9, evidence="SCORE: 5/10")  # last week
    (settings.data_dir / "interview_state.json").write_text(json.dumps({
        "offset": 0, "pending": {"1": {}},
        "skipped": [
            {"date": _day(2), "topic": "pricing"},
            {"date": _day(3), "topic": "pricing"},
            {"date": _day(20), "topic": "old stuff"},
        ],
    }), encoding="utf-8")

    card = sc.build()
    assert "POV answers: 2" in card
    assert "avg score 7.0/10" in card
    assert "was 5.0 last week" in card
    assert "pricing (x2)" in card
    assert "old stuff" not in card
    assert "Still open on Telegram: 1" in card


def test_build_handles_missing_state_and_scores(tmp_path):
    sc = Scorecard(_settings(tmp_path))
    card = sc.build()
    assert "none graded this week" in card
