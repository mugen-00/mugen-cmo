"""Tests for the batch Telegram interview: state, reply matching, collection."""

from types import SimpleNamespace

from cmo.config import Settings
from cmo.interview.engine import InterviewEngine
from cmo.interview.telegram_session import TelegramInterview


class FakeApi:
    """Stands in for TelegramInterview._api."""

    def __init__(self, updates=None):
        self.updates = updates or []
        self.sent = []
        self._msg_id = 100

    def __call__(self, method, **params):
        if method == "sendMessage":
            self._msg_id += 1
            self.sent.append(params["text"])
            return {"message_id": self._msg_id}
        if method == "getUpdates":
            return self.updates
        raise AssertionError(f"unexpected method {method}")


def _session(tmp_path, updates=None):
    settings = Settings(
        db_path=tmp_path / "test.db",
        data_dir=tmp_path,
        telegram_bot_token="tok",
        telegram_chat_id=42,
    )
    engine = InterviewEngine(SimpleNamespace(chat=None), settings)
    tg = TelegramInterview(engine, settings)
    tg._api = FakeApi(updates)
    return tg


def _reply(update_id, reply_to, text, chat_id=42):
    return {
        "update_id": update_id,
        "message": {
            "chat": {"id": chat_id},
            "text": text,
            "reply_to_message": {"message_id": reply_to},
        },
    }


def _pend(tg, msg_id, topic="t"):
    state = tg._load_state()
    state["pending"][str(msg_id)] = {
        "question": "q?", "topic": topic, "intel_id": "", "why": "", "mode": "morning",
    }
    tg._save_state(state)


def test_collect_matches_swipe_reply(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 101, "my hot take")])
    _pend(tg, 101)
    assert tg._collect(42) == 1
    entries = tg.engine.kb.list_entries(category="founder_pov")
    assert len(entries) == 1 and entries[0].insight == "my hot take"
    assert tg._load_state()["pending"] == {}
    assert tg._load_state()["offset"] == 2


def test_collect_ignores_plain_messages_and_skip(tmp_path):
    tg = _session(tmp_path, updates=[
        {"update_id": 1, "message": {"chat": {"id": 42}, "text": "not a reply"}},
        _reply(2, 101, "skip"),
        _reply(3, 999, "reply to unknown message"),
    ])
    _pend(tg, 101)
    assert tg._collect(42) == 0
    assert tg.engine.kb.list_entries(category="founder_pov") == []
    # skip still closes the question
    assert "101" not in tg._load_state()["pending"]


def test_collect_ignores_other_chats(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 101, "stranger danger", chat_id=7)])
    _pend(tg, 101)
    assert tg._collect(42) == 0
    assert "101" in tg._load_state()["pending"]


def test_question_mark_explains_and_stays_open(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 101, "?")])
    intel_id = tg.engine.kb.add_entry(
        insight="Cowork sessions are mostly non-coding", category="market_intel",
        context="[2099-01-01] test",
    )
    state = tg._load_state()
    state["pending"]["101"] = {
        "question": "q?", "topic": "t", "intel_id": intel_id,
        "why": "lane fit", "mode": "morning",
    }
    tg._save_state(state)

    assert tg._collect(42) == 0
    assert "101" in tg._load_state()["pending"]  # still open
    explain = tg._api.sent[-1]
    assert "lane fit" in explain
    assert "mostly non-coding" in explain


def test_reply_to_explanation_answers_the_question(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 555, "my take after reading context")])
    _pend(tg, 101)
    state = tg._load_state()
    state["aliases"]["555"] = "101"  # 555 = the explanation message
    tg._save_state(state)

    assert tg._collect(42) == 1
    assert tg._load_state()["pending"] == {}


def test_plain_message_gets_nudge(tmp_path):
    tg = _session(tmp_path, updates=[
        {"update_id": 1, "message": {"chat": {"id": 42}, "text": "not a reply"}},
    ])
    _pend(tg, 101)
    assert tg._collect(42) == 0
    assert "Couldn't match" in tg._api.sent[-1]


def test_drill_reply_is_graded_not_saved_as_pov(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 101, "my hook rep")])
    tg.engine.provider = SimpleNamespace(
        chat=lambda messages, max_tokens=None: SimpleNamespace(
            content="SCORE: 6/10\nWORKED: x\nCUT: y"
        )
    )
    state = tg._load_state()
    state["pending"]["101"] = {"task": "hook drill", "type": "hook",
                               "mode": "morning", "is_drill": True}
    tg._save_state(state)

    assert tg._collect(42) == 1
    assert tg.engine.kb.list_entries(category="founder_pov") == []
    assert len(tg.engine.kb.list_entries(category="copy_practice")) == 1
    assert "SCORE: 6/10" in tg._api.sent[-1]


def test_state_survives_corruption(tmp_path):
    tg = _session(tmp_path)
    tg.state_path.write_text("{broken json", encoding="utf-8")
    assert tg._load_state() == {"offset": 0, "pending": {}, "aliases": {}, "skipped": []}


def test_confused_drill_reply_clarifies_and_stays_open(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 101, "I honestly don't get wtf you mean")])
    tg.engine.provider = SimpleNamespace(
        chat=lambda messages, max_tokens=None: SimpleNamespace(
            content="CLARIFY: quote means the line from your own morning answer; rewrite it as a hook."
        )
    )
    state = tg._load_state()
    state["pending"]["101"] = {"task": "hook drill", "type": "hook",
                               "mode": "morning", "is_drill": True}
    tg._save_state(state)

    assert tg._collect(42) == 0
    state = tg._load_state()
    assert "101" in state["pending"]                    # drill still open
    assert state["aliases"]                              # reply-to-clarify counts
    assert tg.engine.kb.list_entries(category="copy_practice") == []  # not logged as a rep
    sent = tg._api.sent[-1]
    assert "CLARIFY:" in sent and "Still open" in sent
    assert "SCORE" not in sent


def test_question_mark_on_drill_explains_task(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 101, "?")])
    state = tg._load_state()
    state["pending"]["101"] = {"task": "write one scroll-stopping hook",
                               "type": "hook", "mode": "morning", "is_drill": True}
    tg._save_state(state)

    assert tg._collect(42) == 0
    assert "101" in tg._load_state()["pending"]
    explain = tg._api.sent[-1]
    assert "write one scroll-stopping hook" in explain
    assert "no rationale recorded" not in explain


def test_skip_is_logged_for_the_scorecard(tmp_path):
    tg = _session(tmp_path, updates=[_reply(1, 101, "skip")])
    _pend(tg, 101, topic="pricing")
    tg._collect(42)
    skipped = tg._load_state()["skipped"]
    assert len(skipped) == 1
    assert skipped[0]["topic"] == "pricing"
