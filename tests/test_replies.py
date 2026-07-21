"""Tests for the reply engine: draft parsing, targets file, fetcher parsers."""

from cmo.config import Settings
from cmo.replies import fetcher
from cmo.replies.engine import RepliesEngine


def _engine(tmp_path, **overrides):
    settings = Settings(**overrides)
    engine = RepliesEngine.__new__(RepliesEngine)
    engine.settings = settings
    return engine


# --- _parse_drafts ---

def test_parse_drafts_basic():
    text = (
        "POST 1\nSTYLE: contrarian\nREPLY: distribution was the product all along. "
        "the build was never the hard part.\n\n"
        "POST 2\nSTYLE: casual\nREPLY: been there, shipped that.\n"
    )
    drafts = RepliesEngine._parse_drafts(text, 2)
    assert drafts[0]["style"] == "contrarian"
    assert drafts[0]["reply"].startswith("distribution was the product")
    assert drafts[1]["reply"] == "been there, shipped that."


def test_parse_drafts_skip():
    text = "POST 1\nSTYLE: SKIP pure announcement post\nREPLY: -\n"
    drafts = RepliesEngine._parse_drafts(text, 1)
    assert drafts[0]["reply"] == ""
    assert "SKIP" in drafts[0]["style"]


def test_parse_drafts_out_of_range_and_missing():
    text = "POST 7\nSTYLE: sharp\nREPLY: should be dropped\n"
    drafts = RepliesEngine._parse_drafts(text, 2)
    assert all(d["reply"] == "" for d in drafts)


# --- load_targets ---

def test_load_targets_strips_comments_and_at(tmp_path):
    targets = tmp_path / "reply_targets.txt"
    targets.write_text("# comment\n@levelsio\n\nnaval\n# another\n")
    engine = _engine(tmp_path, reply_targets_path=targets)
    assert engine.load_targets() == ["levelsio", "naval"]


def test_load_targets_missing_file(tmp_path):
    engine = _engine(tmp_path, reply_targets_path=tmp_path / "nope.txt")
    assert engine.load_targets() == []


# --- _format_section ---

def test_format_section_marks_skips():
    posts = [{"text": "big launch today", "date": ""}]
    drafts = [{"style": "SKIP pure announcement", "reply": ""}]
    section = RepliesEngine._format_section("someguy", posts, drafts)
    assert "@someguy" in section
    assert "> big launch today" in section
    assert "**Skipped:**" in section


# --- fetcher parsers (no network) ---

def test_regex_extract_nitter():
    html = (
        '<div class="tweet-content media-body">'
        "agents are eating the SaaS margins and nobody is repricing yet</div>"
    )
    tweets = fetcher._regex_extract_nitter(html)
    assert len(tweets) == 1
    assert "eating the SaaS margins" in tweets[0]["text"]


def test_regex_extract_syndication_full_text():
    html = '{"full_text": "the product was never the business, distribution was it"}'
    tweets = fetcher._regex_extract_syndication(html)
    assert len(tweets) == 1
    assert tweets[0]["text"].startswith("the product was never")


def test_parse_syndication_html_falls_back_to_regex():
    html = '{"text": "building is cheap now, attention is the expensive part"}'
    tweets = fetcher._parse_syndication_html(html, max_posts=5)
    assert len(tweets) == 1
