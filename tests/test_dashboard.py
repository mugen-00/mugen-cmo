"""Tests for the dashboard engine: empty install, seeded db, safe rendering."""

import json
import sqlite3

from cmo.config import Settings
from cmo.dashboard.engine import DashboardEngine, _compact


def _settings(tmp_path):
    return Settings(
        db_path=tmp_path / "cmo.db",
        data_dir=tmp_path,
        project_root=tmp_path,
        taste_ledger_path=tmp_path / "taste_ledger.jsonl",
    )


def _seed_db(tmp_path):
    db = sqlite3.connect(tmp_path / "cmo.db")
    db.execute("CREATE TABLE knowledge (category TEXT, created_at TEXT)")
    db.execute(
        "CREATE TABLE post_metrics (posted_at TEXT, text TEXT, permalink TEXT, "
        "impressions INT, engagements INT, bookmarks INT, is_reply INT, handle TEXT)"
    )
    db.execute("INSERT INTO knowledge VALUES ('market_intel', '2026-07-20T10:00:00')")
    db.execute("INSERT INTO knowledge VALUES ('framework', '2026-07-21T10:00:00')")
    db.executemany(
        "INSERT INTO post_metrics VALUES (?,?,?,?,?,?,?,?)",
        [
            ("2026-07-20", "original about agents",
             "https://x.com/demo_founder/status/1", 3000, 150, 5, 0, "demo_founder"),
            ("2026-07-20", "a reply", "", 100, 5, 0, 1, "demo_founder"),
            ("2026-07-21", "second original <b>with markup</b>",
             "https://x.com/demo_founder/status/2", 900, 40, 1, 0, "demo_founder"),
        ],
    )
    db.commit()
    db.close()


def test_empty_install_renders(tmp_path):
    """No db, no ledger, no loop log: still writes a valid page."""
    out = DashboardEngine(_settings(tmp_path)).run(
        output=str(tmp_path / "dash.html"), open_browser=False)
    page = out.read_text(encoding="utf-8")
    assert "mugen-cmo" in page
    assert "No post metrics yet" in page
    assert "Posts tracked" in page  # loop tile falls back without a loop log


def test_db_without_tables_is_safe(tmp_path):
    sqlite3.connect(tmp_path / "cmo.db").close()  # empty db file, zero tables
    data = DashboardEngine(_settings(tmp_path)).collect()
    assert data["kb_total"] == 0
    assert data["x_daily"] == []


def test_seeded_db_renders_charts_and_posts(tmp_path):
    _seed_db(tmp_path)
    (tmp_path / "taste_ledger.jsonl").write_text(
        "\n".join([
            json.dumps({"actual": {"verdict": "KEEP"}, "hit": True}),
            json.dumps({"actual": {"verdict": "KILL"}, "hit": False}),
        ]),
        encoding="utf-8",
    )
    engine = DashboardEngine(_settings(tmp_path))
    data = engine.collect()
    assert data["handle"] == "demo_founder"
    assert data["posts_tracked"] == 3
    assert [r[2] for r in data["top_posts"]][0].endswith("/status/1")

    page = engine.render(data)
    assert "@demo_founder" in page
    assert "Top posts" in page
    assert "&lt;b&gt;with markup&lt;/b&gt;" in page  # post text is escaped
    assert "<b>with markup</b>" not in page
    assert "KEEP" in page and "KILL" in page
    assert "50%" in page  # 1/2 hit rate


def test_replies_excluded_from_top_posts(tmp_path):
    _seed_db(tmp_path)
    data = DashboardEngine(_settings(tmp_path)).collect()
    assert all("a reply" not in r[1] for r in data["top_posts"])


def test_compact_formatting():
    assert _compact(1284) == "1,284"
    assert _compact(12900) == "12.9K"
    assert _compact(4_200_000) == "4.2M"
