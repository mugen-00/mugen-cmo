"""Tests for the Drive inbox: long-form audio/video answer processing."""

import json
from types import SimpleNamespace

from cmo.config import Settings
from cmo.interview.drive_inbox import DriveInbox
from cmo.interview.engine import InterviewEngine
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
        raise AssertionError(f"unexpected method {method}")


def _settings(tmp_path, **kw):
    kw.setdefault("drive_min_age_seconds", 0)
    return Settings(
        db_path=tmp_path / "test.db",
        data_dir=tmp_path,
        drive_inbox_dir=tmp_path / "inbox",
        telegram_bot_token="tok",
        telegram_chat_id=42,
        **kw,
    )


def _session(tmp_path, provider=None, **kw):
    settings = _settings(tmp_path, **kw)
    engine = InterviewEngine(provider or SimpleNamespace(chat=None), settings)
    tg = TelegramInterview(engine, settings)
    tg._api = FakeApi()
    return tg


def _drop(settings, name, content=b"fake-video-bytes"):
    settings.drive_inbox_dir.mkdir(parents=True, exist_ok=True)
    p = settings.drive_inbox_dir / name
    p.write_bytes(content)
    return p


def _pend(tg, msg_id, question="q?", is_drill=False):
    state = tg._load_state()
    q = {"question": question, "topic": "t", "intel_id": "", "why": "",
         "mode": "morning", "asked": "2026-07-13"}
    if is_drill:
        q["is_drill"] = True
    state["pending"][str(msg_id)] = q
    tg._save_state(state)


# --- ready_files ---

def test_ready_files_filters(tmp_path):
    settings = _settings(tmp_path, drive_min_age_seconds=120)
    inbox = DriveInbox(SimpleNamespace(), settings)
    assert inbox.ready_files() == []  # no dir yet is fine, not an error

    settings.drive_inbox_dir.mkdir(parents=True)
    _drop(settings, "fresh.mp4")            # too new (min age 120s)
    _drop(settings, "notes.txt")            # wrong type
    _drop(settings, ".hidden.mp4")          # hidden
    _drop(settings, "empty.mp4", b"")       # zero bytes
    (settings.drive_inbox_dir / "archived").mkdir()  # directory, not a file
    assert inbox.ready_files() == []

    settings2 = _settings(tmp_path)  # min age 0
    inbox2 = DriveInbox(SimpleNamespace(), settings2)
    ready = inbox2.ready_files()
    assert [p.name for p in ready] == ["fresh.mp4"]


# --- match ---

def _provider(payload):
    return SimpleNamespace(chat=lambda messages, max_tokens: SimpleNamespace(
        content=json.dumps(payload)))


def test_match_parses_and_validates(tmp_path):
    payload = {
        "matches": [
            {"id": "101", "answer": "take one"},
            {"id": "999", "answer": "unknown question id"},  # dropped
            {"id": "102", "answer": "   "},                  # empty, dropped
        ],
        "leftover": " extra thought ",
    }
    settings = _settings(tmp_path)
    engine = InterviewEngine(_provider(payload), settings)
    inbox = DriveInbox(engine, settings)
    open_qs = {"101": {"question": "a?"}, "102": {"question": "b?"}}
    result = inbox.match("transcript", open_qs)
    assert result["matches"] == [{"id": "101", "answer": "take one"}]
    assert result["leftover"] == "extra thought"


def test_match_no_open_questions_is_all_leftover(tmp_path):
    settings = _settings(tmp_path)
    inbox = DriveInbox(SimpleNamespace(provider=None), settings)
    assert inbox.match("just a take", {}) == {"matches": [], "leftover": "just a take"}


def test_match_returns_none_on_provider_error(tmp_path):
    def boom(messages, max_tokens):
        raise RuntimeError("api down")

    settings = _settings(tmp_path)
    engine = InterviewEngine(SimpleNamespace(chat=boom), settings)
    inbox = DriveInbox(engine, settings)
    assert inbox.match("t", {"101": {"question": "a?"}}) is None


# --- archive ---

def test_archive_moves_and_dedupes_names(tmp_path):
    settings = _settings(tmp_path)
    inbox = DriveInbox(SimpleNamespace(), settings)
    p1 = _drop(settings, "clip.mp4")
    d1 = inbox.archive(p1)
    p2 = _drop(settings, "clip.mp4")
    d2 = inbox.archive(p2)
    assert d1.exists() and d2.exists() and d1 != d2
    assert "archived" in str(d1)
    p3 = _drop(settings, "bad.mp4")
    d3 = inbox.archive(p3, failed=True)
    assert d3.parent.name == "failed"
    assert list(settings.drive_inbox_dir.glob("*.mp4")) == []


# --- _collect_drive end to end ---

def test_collect_drive_matches_and_archives(tmp_path, monkeypatch):
    payload = {
        "matches": [{"id": "101", "answer": "spoken take on a"}],
        "leftover": "standalone rant",
    }
    tg = _session(tmp_path, provider=_provider(payload))
    _pend(tg, 101, "a?")
    _pend(tg, 202, "drill", is_drill=True)
    _drop(tg.settings, "walk.mp4")
    monkeypatch.setattr(DriveInbox, "transcribe", lambda self, p: "spoken take on a standalone rant")

    files, saved = tg._collect_drive(42)
    assert (files, saved) == (1, 2)
    entries = tg.engine.kb.list_entries(category="founder_pov")
    insights = {e.insight for e in entries}
    assert insights == {"spoken take on a", "standalone rant"}
    state = tg._load_state()
    assert "101" not in state["pending"]      # matched question closed
    assert "202" in state["pending"]          # drill untouched
    assert any('Heard in "walk.mp4"' in s for s in tg._api.sent)
    assert any("Standalone take saved" in s for s in tg._api.sent)
    # One receipt per match: the question must not be sent twice
    assert sum("a?" in s for s in tg._api.sent) == 1
    assert not (tg.settings.drive_inbox_dir / "walk.mp4").exists()


def test_collect_drive_failed_transcription_goes_to_failed(tmp_path, monkeypatch):
    tg = _session(tmp_path)
    _drop(tg.settings, "corrupt.mp4")
    monkeypatch.setattr(DriveInbox, "transcribe", lambda self, p: None)
    files, saved = tg._collect_drive(42)
    assert (files, saved) == (1, 0)
    assert (tg.settings.drive_inbox_dir / "failed" / "corrupt.mp4").exists()
    assert any("decode" in s for s in tg._api.sent)


def test_collect_drive_match_failure_leaves_file_for_retry(tmp_path, monkeypatch):
    def boom(messages, max_tokens):
        raise RuntimeError("api down")

    tg = _session(tmp_path, provider=SimpleNamespace(chat=boom))
    _pend(tg, 101, "a?")
    _drop(tg.settings, "later.mp4")
    monkeypatch.setattr(DriveInbox, "transcribe", lambda self, p: "some words")
    files, saved = tg._collect_drive(42)
    assert (files, saved) == (0, 0)
    assert (tg.settings.drive_inbox_dir / "later.mp4").exists()  # untouched
    assert "101" in tg._load_state()["pending"]


def test_collect_drive_no_questions_saves_standalone(tmp_path, monkeypatch):
    tg = _session(tmp_path)
    _drop(tg.settings, "rant.mov")
    monkeypatch.setattr(DriveInbox, "transcribe", lambda self, p: "unprompted opinion")
    files, saved = tg._collect_drive(42)
    assert (files, saved) == (1, 1)
    entries = tg.engine.kb.list_entries(category="founder_pov")
    assert len(entries) == 1 and entries[0].insight == "unprompted opinion"
    assert "video drop" in entries[0].context


def test_run_collect_reports_drive_counts(tmp_path, monkeypatch):
    tg = _session(tmp_path)
    _drop(tg.settings, "rant.mov")
    monkeypatch.setattr(DriveInbox, "transcribe", lambda self, p: "unprompted opinion")
    out = tg.run_collect()
    assert "1 answers saved" in out and "1 inbox file(s)" in out
