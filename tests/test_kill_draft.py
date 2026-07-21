"""Tests for the kill-draft LinkedIn writer."""

import json
from unittest.mock import MagicMock

import pytest

from cmo.config import Settings
from cmo.model.base import ModelResponse
from cmo.writer.engine import KillDraftEngine


WRITER_OUTPUT = """\
ANGLE: receipts over slogans
DRAFT:
A scheduler died this weekend and the numbers tell the story.

The build cost $3.33 and took one session.
NUMBERS USED:
- $3.33 :: logged build run cost_usd
"""


@pytest.fixture
def settings(tmp_path):
    t100 = tmp_path / "t100"
    (t100 / "specs").mkdir(parents=True)
    (t100 / "logs").mkdir()
    (t100 / "specs" / "scheduler-social-clone.md").write_text(
        "# Kill spec\n\n- Product: Buffer / Hypefury\n- What it charges: "
        "$6/channel/mo (verify before post)\n\nA social post scheduler.\n"
    )
    (t100 / "logs" / "runs.jsonl").write_text(
        json.dumps({"kill": "scheduler-social-clone", "stage": "build",
                    "ok": True, "cost_usd": 3.3265, "duration_s": 432.9,
                    "turns": 31, "ts": "2026-07-04T16:14:15"}) + "\n"
        + json.dumps({"kill": "other-clone", "stage": "build", "ok": True,
                      "cost_usd": 9.99, "ts": "2026-07-04T16:14:15"}) + "\n"
        + "not json\n"
    )
    style = tmp_path / "style.md"
    style.write_text("News-peg openers, exec register.")
    return Settings(
        anthropic_api_key="test-key",
        db_path=tmp_path / "test.db",
        data_dir=tmp_path,
        t100_dir=t100,
        linkedin_drafts_dir=tmp_path / "drafts",
        linkedin_style_path=style,
    )


@pytest.fixture
def mock_provider():
    return MagicMock()


def _resp(content):
    return ModelResponse(content=content, input_tokens=100, output_tokens=50)


def test_unknown_kill_lists_specs(mock_provider, settings):
    engine = KillDraftEngine(mock_provider, settings)
    out = engine.run("nope-clone")
    assert "No spec at" in out
    assert "scheduler-social-clone" in out
    mock_provider.chat.assert_not_called()


def test_draft_without_review_writes_file(mock_provider, settings):
    mock_provider.chat.return_value = _resp(WRITER_OUTPUT)
    engine = KillDraftEngine(mock_provider, settings)
    out = engine.run("scheduler-social-clone", review=False)
    assert "Kill draft written" in out

    files = list((settings.linkedin_drafts_dir).glob("kill-*-scheduler-social-clone.md"))
    assert len(files) == 1
    body = files[0].read_text()
    assert "A scheduler died this weekend" in body
    assert "$3.33 :: logged build run cost_usd" in body
    assert "receipts over slogans" in body

    # writer prompt got the real logged numbers and the spec, not invented ones
    prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
    assert "cost_usd=3.33" in prompt
    assert "duration_s=432.9" in prompt
    assert "Buffer / Hypefury" in prompt
    assert "9.99" not in prompt  # other kill's runs filtered out
    assert "Canonical Facts" in prompt or "canonical facts" in prompt


def test_second_run_same_day_skips(mock_provider, settings):
    mock_provider.chat.return_value = _resp(WRITER_OUTPUT)
    engine = KillDraftEngine(mock_provider, settings)
    engine.run("scheduler-social-clone", review=False)
    out = engine.run("scheduler-social-clone", review=False)
    assert "Already drafted today" in out
    assert mock_provider.chat.call_count == 1


def test_writer_can_pass(mock_provider, settings):
    mock_provider.chat.return_value = _resp(
        "ANGLE: inputs too thin, the spec has no verified target numbers"
    )
    engine = KillDraftEngine(mock_provider, settings)
    out = engine.run("scheduler-social-clone", review=False)
    assert "Writer passed" in out
    assert list(settings.linkedin_drafts_dir.glob("*.md")) == [] \
        if settings.linkedin_drafts_dir.exists() else True


def test_revise_loop_on_non_approve(mock_provider, settings):
    revised = WRITER_OUTPUT.replace("died this weekend", "died on Saturday")
    mock_provider.chat.side_effect = [
        _resp(WRITER_OUTPUT),                                # writer draft
        _resp("VERDICT: REVISE\nFAIL Hook: first line is setup."),  # review 1
        _resp(revised),                                      # revision
        _resp("VERDICT: APPROVE"),                           # review 2
    ]
    engine = KillDraftEngine(mock_provider, settings)
    out = engine.run("scheduler-social-clone", review=True)
    assert "Kill draft written" in out
    assert "VERDICT: APPROVE" in out

    body = next(settings.linkedin_drafts_dir.glob("kill-*.md")).read_text()
    assert "died on Saturday" in body            # revised draft won
    assert "Editor verdict 1" in body and "Editor verdict 2" in body
    assert "FAIL Hook" in body
    assert mock_provider.chat.call_count == 4


def test_missing_build_run_gets_warning(mock_provider, settings, tmp_path):
    # a kill with only verify/demo lines (crash-recovered build, cost unknown)
    (settings.t100_dir / "specs" / "ghost-clone.md").write_text(
        "# Kill spec\n\n- Product: Ghost\n"
    )
    (settings.t100_dir / "logs" / "runs.jsonl").write_text(
        json.dumps({"kill": "ghost-clone", "stage": "verify", "ok": True,
                    "duration_s": 46.6, "ts": "2026-07-12T08:56:13"}) + "\n"
        + json.dumps({"kill": "ghost-clone", "stage": "demo", "ok": True,
                      "cost_usd": 0, "duration_s": 55.3,
                      "ts": "2026-07-12T08:57:19"}) + "\n"
    )
    mock_provider.chat.return_value = _resp(WRITER_OUTPUT)
    engine = KillDraftEngine(mock_provider, settings)
    engine.run("ghost-clone", review=False)
    prompt = mock_provider.chat.call_args.kwargs["messages"][0]["content"]
    assert "WARNING: no build run was logged" in prompt
    assert "Never claim a cost" in prompt


def test_approve_first_pass_single_verdict(mock_provider, settings):
    mock_provider.chat.side_effect = [
        _resp(WRITER_OUTPUT),
        _resp("VERDICT: APPROVE"),
    ]
    engine = KillDraftEngine(mock_provider, settings)
    out = engine.run("scheduler-social-clone", review=True)
    assert "VERDICT: APPROVE" in out
    body = next(settings.linkedin_drafts_dir.glob("kill-*.md")).read_text()
    assert "Editor verdict 1" in body and "Editor verdict 2" not in body
    assert mock_provider.chat.call_count == 2
