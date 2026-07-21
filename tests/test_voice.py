"""Tests for the voice-sample block writers get as register reference."""

from types import SimpleNamespace

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.voice import MAX_CHARS, voice_block


def _kb(tmp_path):
    settings = Settings(
        db_path=tmp_path / "test.db", data_dir=tmp_path,
    )
    return KnowledgeBase(settings), settings


def _add(kb, text):
    kb.add_entry(
        insight=text, category="founder_pov",
        context="[2026-07-13] topic=t | mode=morning",
        evidence="", confidence="high", applicable_when="q?",
    )


def test_voice_block_filters_and_caps(tmp_path):
    kb, _ = _kb(tmp_path)
    _add(kb, "None")                              # too short, no register
    _add(kb, "My distribution")                   # too short
    _add(kb, "I mean, yes, if you need that type of funding but most don't")
    _add(kb, "word " * 200)                       # long video span, gets capped
    block = voice_block(kb)
    assert "if you need that type of funding" in block
    assert "My distribution" not in block
    assert "None" not in block.splitlines()[0]
    longest = max(block.splitlines(), key=len)
    assert len(longest) <= MAX_CHARS + 10          # quote marks + ellipsis
    assert "..." in block


def test_voice_block_empty_kb_has_fallback(tmp_path):
    kb, _ = _kb(tmp_path)
    assert "No captured samples yet" in voice_block(kb)


def test_voice_block_limit(tmp_path):
    kb, _ = _kb(tmp_path)
    for i in range(15):
        _add(kb, f"take number {i} with enough words to count as register")
    block = voice_block(kb, limit=10)
    assert len(block.splitlines()) == 10


def test_kill_draft_prompt_carries_voice(tmp_path, monkeypatch):
    import json
    from unittest.mock import MagicMock
    from cmo.model.base import ModelResponse
    from cmo.writer.engine import KillDraftEngine

    t100 = tmp_path / "t100"
    (t100 / "specs").mkdir(parents=True)
    (t100 / "specs" / "x-clone.md").write_text("- Product: X\nspec body")
    style = tmp_path / "style.md"
    style.write_text("style examples")
    settings = Settings(
        anthropic_api_key="k", db_path=tmp_path / "test.db", data_dir=tmp_path,
        t100_dir=t100, linkedin_drafts_dir=tmp_path / "drafts",
        linkedin_style_path=style,
    )
    provider = MagicMock()
    provider.chat.return_value = ModelResponse(
        content="ANGLE: a\nDRAFT:\nbody text here\nNUMBERS USED:\nnone",
        input_tokens=1, output_tokens=1,
    )
    engine = KillDraftEngine(provider, settings)
    _add(engine.kb, "you would think it's easy but actually makes it harder")
    engine.run("x-clone", review=False)
    prompt = provider.chat.call_args.kwargs["messages"][0]["content"]
    assert "How the founder actually talks" in prompt
    assert "you would think it's easy" in prompt


def test_pov_draft_prompt_carries_voice(tmp_path):
    from unittest.mock import MagicMock
    from cmo.model.base import ModelResponse
    from cmo.povdraft.engine import PovDraftEngine

    settings = Settings(
        anthropic_api_key="k", db_path=tmp_path / "test.db", data_dir=tmp_path,
        x_drafts_dir=tmp_path / "xdrafts",
    )
    provider = MagicMock()
    provider.chat.return_value = ModelResponse(
        content="PICKED: NONE nothing postable", input_tokens=1, output_tokens=1,
    )
    engine = PovDraftEngine(provider, settings)
    _add(engine.kb, "everyday I post content that doesn't feel ready honestly")
    engine.run(review=False)
    prompt = provider.chat.call_args.kwargs["messages"][0]["content"]
    assert "How the founder actually talks" in prompt
    assert "doesn't feel ready" in prompt
