"""Tests for the metrics engine: CSV import, baseline, learn pass, writer block."""

import json
from types import SimpleNamespace

from cmo.config import Settings
from cmo.metrics.engine import MetricsEngine, metrics_block

HEADER = (
    "Post id,Date,Post text,Post Link,Impressions,Likes,Engagements,"
    "Bookmarks,Shares,New follows,Replies,Reposts,Profile visits,"
    "Detail Expands,URL Clicks,Hashtag Clicks,Permalink Clicks"
)


def _row(post_id, text, impressions, bookmarks=0, pv=0):
    link = f"https://x.com/demo_founder/status/{post_id}"
    return (
        f'{post_id},"Fri, Apr 10, 2026","{text}",{link},'
        f"{impressions},1,2,{bookmarks},0,0,0,0,{pv},0,0,0,0"
    )


def _settings(tmp_path):
    return Settings(db_path=tmp_path / "test.db", data_dir=tmp_path)


def _write_csv(tmp_path, name, rows):
    p = tmp_path / name
    p.write_text("\n".join([HEADER] + rows), encoding="utf-8")
    return p


def _engine(tmp_path, provider=None):
    return MetricsEngine(provider, _settings(tmp_path))


def test_import_parses_rows(tmp_path):
    csv_path = _write_csv(tmp_path, "a.csv", [
        _row(1, "original post about agents", 3000, bookmarks=5),
        _row(2, "@someone a reply", 40),
    ])
    engine = _engine(tmp_path)
    out = engine.import_path(csv_path)
    assert "2 posts imported" in out

    rows = {r["post_id"]: r for r in engine.db.execute(
        "SELECT * FROM post_metrics").fetchall()}
    assert rows["1"]["is_reply"] == 0
    assert rows["2"]["is_reply"] == 1
    assert rows["1"]["posted_at"] == "2026-04-10"
    assert rows["1"]["handle"] == "demo_founder"
    assert rows["1"]["impressions"] == 3000


def test_reimport_replaces_with_fresh_numbers(tmp_path):
    engine = _engine(tmp_path)
    engine.import_path(_write_csv(tmp_path, "a.csv", [_row(1, "post", 100)]))
    engine.import_path(_write_csv(tmp_path, "b.csv", [_row(1, "post", 900)]))
    row = engine.db.execute("SELECT * FROM post_metrics").fetchone()
    assert row["impressions"] == 900
    assert row["source_file"] == "b.csv"


def test_import_skips_foreign_csv(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("foo,bar\n1,2", encoding="utf-8")
    assert "skipped" in _engine(tmp_path).import_path(p)


def test_report_uses_originals_only(tmp_path):
    engine = _engine(tmp_path)
    engine.import_path(_write_csv(tmp_path, "a.csv", [
        _row(1, "original", 3000, bookmarks=5),
        _row(2, "@x reply", 999999),
    ]))
    report = engine.report()
    assert "3000 impressions" in report  # reply's impressions never dominate
    assert "1 originals" in report and "1 replies" in report


def test_learn_needs_enough_originals(tmp_path):
    engine = _engine(tmp_path)
    engine.import_path(_write_csv(tmp_path, "a.csv", [_row(1, "post", 100)]))
    assert "need" in engine.learn()


def test_learn_saves_and_replaces_learnings(tmp_path):
    learning = [{
        "insight": "Specific numbers in the hook beat vague claims",
        "evidence": "top posts 1-3 all open with a number",
        "applicable_when": "X originals",
        "confidence": "medium",
    }]
    provider = SimpleNamespace(chat=lambda **kw: SimpleNamespace(
        content=json.dumps(learning)))
    engine = _engine(tmp_path, provider)
    engine.import_path(_write_csv(tmp_path, "a.csv", [
        _row(i, f"post number {i}", i * 100) for i in range(1, 11)
    ]))

    assert "1 learnings saved" in engine.learn()
    assert "Specific numbers" in metrics_block(engine.kb)

    # Second run replaces, never stacks.
    assert "1 learnings saved" in engine.learn()
    rows = engine.kb.db.execute(
        "SELECT COUNT(*) AS n FROM knowledge "
        "WHERE category = 'engagement_learnings'").fetchone()
    assert rows["n"] == 1


def test_metrics_block_empty_fallback(tmp_path):
    engine = _engine(tmp_path)
    assert "No analytics learnings yet" in metrics_block(engine.kb)
