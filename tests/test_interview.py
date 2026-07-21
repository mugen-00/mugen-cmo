"""Tests for the interview engine: JSON extraction, prompts, answer capture."""

from types import SimpleNamespace

from cmo.config import Settings
from cmo.interview.engine import InterviewEngine


class FakeProvider:
    def __init__(self, reply: str):
        self.reply = reply
        self.last_prompt = ""

    def chat(self, messages, max_tokens=None):
        self.last_prompt = messages[0]["content"]
        return SimpleNamespace(content=self.reply)


def _engine(tmp_path, reply="[]"):
    settings = Settings(db_path=tmp_path / "test.db")
    return InterviewEngine(FakeProvider(reply), settings)


QUESTIONS_JSON = """[
  {"question": "Would you ship on a distilled Chinese model to cut costs?",
   "topic": "distilled models", "intel_id": "abc", "why": "pricing pressure in his lane"},
  {"question": "Does platform fragmentation help or hurt solo builders?",
   "topic": "platform fragmentation", "intel_id": "def", "why": "fresh and debatable"}
]"""


def test_generate_questions_parses_json(tmp_path):
    engine = _engine(tmp_path, reply=QUESTIONS_JSON)
    engine.kb.add_entry(insight="x", category="market_intel", context="[2099-01-01] test")
    qs = engine.generate_questions(mode="morning", count=2)
    assert len(qs) == 2
    assert qs[0]["topic"] == "distilled models"


def test_generate_questions_handles_fenced_json(tmp_path):
    engine = _engine(tmp_path, reply=f"```json\n{QUESTIONS_JSON}\n```")
    engine.kb.add_entry(insight="x", category="market_intel", context="[2099-01-01] test")
    assert len(engine.generate_questions(mode="morning", count=2)) == 2


def test_morning_returns_empty_without_intel(tmp_path):
    engine = _engine(tmp_path, reply=QUESTIONS_JSON)
    assert engine.generate_questions(mode="morning") == []


def test_save_answer_lands_in_founder_pov(tmp_path):
    engine = _engine(tmp_path)
    q = {"question": "Take on distilled models?", "topic": "distilled models",
         "intel_id": "abc", "why": "test", "mode": "morning"}
    engine.save_answer(q, "distillation is just margin compression with extra steps")
    entries = engine.kb.list_entries(category="founder_pov")
    assert len(entries) == 1
    assert entries[0].insight.startswith("distillation is just")
    assert "topic=distilled models" in entries[0].context
    assert entries[0].applicable_when == "Take on distilled models?"


def test_answered_topics_dedupe_and_exclusion(tmp_path):
    engine = _engine(tmp_path)
    for _ in range(2):
        engine.save_answer(
            {"question": "q", "topic": "distilled models", "intel_id": "", "why": ""},
            "an answer",
        )
    topics = engine._answered_topics()
    assert topics.count("distilled models") == 1

    # and the exclusion list reaches the morning prompt
    engine.kb.add_entry(insight="x", category="market_intel", context="[2099-01-01] test")
    engine.provider.reply = QUESTIONS_JSON
    engine.generate_questions(mode="morning")
    assert "distilled models" in engine.provider.last_prompt


def test_generate_drill_parses_json(tmp_path):
    engine = _engine(tmp_path, reply='{"task": "Write one hook for the pricing story.", "type": "hook"}')
    drill = engine.generate_drill("morning", [{"question": "q1"}])
    assert drill["task"].startswith("Write one hook")
    assert drill["mode"] == "morning"


def test_grade_drill_saves_to_copy_practice(tmp_path):
    engine = _engine(tmp_path, reply="SCORE: 7/10\nWORKED: specific number\nCUT: the word robust")
    drill = {"task": "hook drill", "type": "hook", "mode": "morning"}
    verdict = engine.grade_drill(drill, "my hook attempt")
    assert verdict.startswith("SCORE: 7/10")
    entries = engine.kb.list_entries(category="copy_practice")
    assert len(entries) == 1
    assert entries[0].insight == "my hook attempt"
    assert "SCORE" in entries[0].evidence


def test_evening_prompt_includes_morning_answers(tmp_path):
    engine = _engine(tmp_path, reply=QUESTIONS_JSON)
    engine.save_answer(
        {"question": "morning q", "topic": "agents", "intel_id": "", "why": "", "mode": "morning"},
        "agents are consumables, distribution compounds",
    )
    engine.generate_questions(mode="evening")
    assert "agents are consumables" in engine.provider.last_prompt


def test_save_answer_dates_by_asked_not_collected(tmp_path):
    engine = _engine(tmp_path)
    q = {"question": "q?", "topic": "t", "intel_id": "", "why": "",
         "mode": "evening", "asked": "1999-12-31"}
    engine.save_answer(q, "a late-night take")
    e = engine.kb.list_entries(category="founder_pov")[0]
    assert e.context.startswith("[1999-12-31]")
    assert "answered=" in e.context  # collected on a later day, so noted


def test_save_answer_same_day_has_no_answered_note(tmp_path):
    from datetime import date
    engine = _engine(tmp_path)
    q = {"question": "q?", "topic": "t", "mode": "morning",
         "asked": date.today().isoformat()}
    engine.save_answer(q, "same-day take")
    e = engine.kb.list_entries(category="founder_pov")[0]
    assert "answered=" not in e.context


def test_attach_feedback_persists_rater_verdict(tmp_path):
    engine = _engine(tmp_path)
    q = {"question": "q?", "topic": "t", "intel_id": "", "why": "",
         "mode": "morning"}
    entry_id = engine.save_answer(q, "my take")
    engine.attach_feedback(entry_id, "TAKE: right, solid reasoning.\nQUESTION: fair.")
    e = engine.kb.list_entries(category="founder_pov")[0]
    assert "RATER:" in e.evidence
    assert "TAKE: right" in e.evidence
    assert e.evidence.startswith("intel_id=")  # original evidence kept


def test_generate_drill_labels_material_and_lists_recent(tmp_path):
    engine = _engine(tmp_path, reply='{"task": "write a hook", "type": "hook"}')
    engine.kb.add_entry(
        insight="his old rep", category="copy_practice",
        context="[2026-07-14] type=hook | mode=morning",
        applicable_when="yesterday's boring-fact rescue drill",
    )
    drill = engine.generate_drill(
        "morning", [{"question": "q1"}], avoid=["still-open drill task"]
    )
    assert drill["task"] == "write a hook"
    prompt = engine.provider.last_prompt
    assert "Today's interview questions" in prompt          # material labeled
    assert "yesterday's boring-fact rescue drill" in prompt  # KB dedupe
    assert "still-open drill task" in prompt                 # pending dedupe
    assert "Never present his own words back to him as intel" in prompt


def test_generate_drill_evening_labels_his_own_answers(tmp_path):
    from datetime import date
    engine = _engine(tmp_path, reply='{"task": "cut it to 20 words", "type": "compression"}')
    engine.save_answer(
        {"question": "q?", "topic": "t", "mode": "morning",
         "asked": date.today().isoformat()},
        "my morning take",
    )
    engine.generate_drill("evening", [{"question": "q1"}])
    prompt = engine.provider.last_prompt
    assert "HIS OWN answers" in prompt
    assert "my morning take" in prompt
