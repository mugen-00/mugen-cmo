"""Tests for voice-memo answers: media matching, transcription, failure paths."""

from types import SimpleNamespace

from cmo.config import Settings
from cmo.interview.engine import InterviewEngine
from cmo.interview import telegram_session
from cmo.interview.telegram_session import TelegramInterview


class FakeApi:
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
        if method == "getFile":
            return {"file_path": "voice/file_7.oga"}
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


def _voice_reply(update_id, reply_to, chat_id=42):
    return {
        "update_id": update_id,
        "message": {
            "chat": {"id": chat_id},
            "voice": {"file_id": "vf1"},
            "reply_to_message": {"message_id": reply_to},
        },
    }


def _pend(tg, msg_id):
    state = tg._load_state()
    state["pending"][str(msg_id)] = {
        "question": "q?", "topic": "t", "intel_id": "", "why": "", "mode": "morning",
    }
    tg._save_state(state)


def test_voice_reply_transcribed_and_saved(tmp_path):
    tg = _session(tmp_path, updates=[_voice_reply(1, 101)])
    _pend(tg, 101)
    tg._transcribe_media = lambda media: "my spoken take"
    assert tg._collect(42) == 1
    entries = tg.engine.kb.list_entries(category="founder_pov")
    assert len(entries) == 1 and entries[0].insight == "my spoken take"
    assert any(s.startswith('Heard: "<i>my spoken take</i>"') for s in tg._api.sent)
    assert tg._load_state()["pending"] == {}


def test_failed_transcription_keeps_question_open(tmp_path):
    tg = _session(tmp_path, updates=[_voice_reply(1, 101)])
    _pend(tg, 101)
    tg._transcribe_media = lambda media: ""
    assert tg._collect(42) == 0
    assert "101" in tg._load_state()["pending"]
    assert any("Couldn't transcribe" in s for s in tg._api.sent)
    # offset still advances so the broken memo isn't reprocessed forever
    assert tg._load_state()["offset"] == 2


def test_voice_without_swipe_reply_gets_nudge(tmp_path):
    update = _voice_reply(1, None)
    del update["message"]["reply_to_message"]
    tg = _session(tmp_path, updates=[update])
    _pend(tg, 101)
    assert tg._collect(42) == 0
    assert "101" in tg._load_state()["pending"]
    assert any("Couldn't match" in s for s in tg._api.sent)


def test_transcribe_media_downloads_and_transcribes(tmp_path, monkeypatch):
    tg = _session(tmp_path)
    monkeypatch.setattr(
        telegram_session.requests, "get",
        lambda url, timeout: SimpleNamespace(
            content=b"fake-ogg-bytes", raise_for_status=lambda: None,
        ),
    )
    seen = {}

    def fake_transcribe(path, model_size):
        seen["suffix"] = path.rsplit(".", 1)[-1]
        return "transcript text"

    monkeypatch.setattr("cmo.interview.transcribe.transcribe", fake_transcribe)
    assert tg._transcribe_media({"file_id": "vf1"}) == "transcript text"
    assert seen["suffix"] == "oga"


def test_transcribe_media_returns_empty_on_error(tmp_path, monkeypatch):
    tg = _session(tmp_path)

    def boom(url, timeout):
        raise RuntimeError("network down")

    monkeypatch.setattr(telegram_session.requests, "get", boom)
    assert tg._transcribe_media({"file_id": "vf1"}) == ""
