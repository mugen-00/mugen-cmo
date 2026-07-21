"""Metrics Engine — own-post analytics self-learning (SERA port 3).

Closes the loop the writers were missing: import the founder's X analytics CSV
exports into a post_metrics table, judge posts against HIS OWN baseline
(never big-account norms), distill what separates their top posts from their
bottom ones, and store those learnings in the KB where the writers pick
them up on every draft. Replies (the 250/day grind) are tracked but
excluded from content learnings; they are engagement, not posts.

Learnings from a re-run replace the previous run's learnings for the same
platform+handle, so the writers always see the current read, not a pileup.
"""

import csv
import json
import re
import statistics
import sqlite3
from datetime import date, datetime
from pathlib import Path

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.model.base import ModelProvider

# X "account analytics content" export columns we keep, CSV header -> column.
X_COLUMNS = {
    "Post id": "post_id",
    "Date": "posted_at",
    "Post text": "text",
    "Post Link": "permalink",
    "Impressions": "impressions",
    "Likes": "likes",
    "Engagements": "engagements",
    "Bookmarks": "bookmarks",
    "Shares": "shares",
    "New follows": "new_follows",
    "Replies": "replies",
    "Reposts": "reposts",
    "Profile visits": "profile_visits",
    "Detail Expands": "detail_expands",
    "URL Clicks": "url_clicks",
}

INT_FIELDS = [
    "impressions", "likes", "engagements", "bookmarks", "shares",
    "new_follows", "replies", "reposts", "profile_visits",
    "detail_expands", "url_clicks",
]

MIN_ORIGINALS_TO_LEARN = 8
LEARNINGS_SOURCE_MARK = "source=post_metrics"

LEARN_PROMPT = """\
You are mugen-cmo reading the founder's own X analytics. They are a solo \
founder building an audience; their baseline is THEIR OWN numbers below, \
never big-account norms. Around {median_impressions} impressions on an \
original post is normal for this account; judge every post relative to that.

## Their baseline (originals only, from {total} posts)
{baseline}

## Their top originals by impressions
{top}

## Their bottom originals by impressions
{bottom}

## Task
Find what separates the top posts from the bottom posts ON THIS ACCOUNT: \
hooks, topics, formats, specificity, length. Also read bookmarks and profile \
visits, not just impressions; a post that sends people to their profile is \
doing sales work. Only claim a pattern you can point at in at least two \
posts above. If the data is too thin or too uniform for a pattern, return \
fewer learnings rather than inventing one.

## Output
JSON array only, no prose. 3 to 5 elements, each:
{{"insight": "one plain sentence, the pattern, written as guidance a writer \
can act on", "evidence": "the specific posts and numbers that show it", \
"applicable_when": "one line on when this applies", \
"confidence": "high|medium|low"}}
No em dashes anywhere.
"""

METRICS_INSTRUCTION = (
    "These are measured results from the founder's own accounts. Let them steer your "
    "choice of angle, hook, and format. They never override the hard rules "
    "and never justify adding a claim or number to the draft."
)


def metrics_block(kb: KnowledgeBase, limit: int = 5) -> str:
    """Current analytics learnings for writer prompts, newest run first."""
    rows = kb.db.execute(
        "SELECT insight, evidence FROM knowledge "
        "WHERE category = 'engagement_learnings' AND context LIKE ? "
        "ORDER BY created_at DESC LIMIT ?",
        (f"%{LEARNINGS_SOURCE_MARK}%", limit),
    ).fetchall()
    if not rows:
        return "No analytics learnings yet. Draft on the rubric alone."
    return "\n".join(f"- {r['insight']} ({r['evidence']})" for r in rows)


class MetricsEngine:
    def __init__(self, provider: ModelProvider | None, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.kb = KnowledgeBase(settings)
        self.db = self.kb.db
        self._init_schema()

    def _init_schema(self):
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS post_metrics (
                post_id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                handle TEXT NOT NULL DEFAULT '',
                posted_at TEXT NOT NULL DEFAULT '',
                text TEXT NOT NULL DEFAULT '',
                permalink TEXT NOT NULL DEFAULT '',
                impressions INTEGER NOT NULL DEFAULT 0,
                likes INTEGER NOT NULL DEFAULT 0,
                engagements INTEGER NOT NULL DEFAULT 0,
                bookmarks INTEGER NOT NULL DEFAULT 0,
                shares INTEGER NOT NULL DEFAULT 0,
                new_follows INTEGER NOT NULL DEFAULT 0,
                replies INTEGER NOT NULL DEFAULT 0,
                reposts INTEGER NOT NULL DEFAULT 0,
                profile_visits INTEGER NOT NULL DEFAULT 0,
                detail_expands INTEGER NOT NULL DEFAULT 0,
                url_clicks INTEGER NOT NULL DEFAULT 0,
                is_reply INTEGER NOT NULL DEFAULT 0,
                source_file TEXT NOT NULL DEFAULT '',
                imported_at TEXT NOT NULL
            );
        """)
        self.db.commit()

    # --- import ---

    def import_path(self, path: str | Path | None = None) -> str:
        """Import a CSV file, or every CSV in a directory.

        Defaults to the analytics drop folder. Re-importing a post replaces
        its row, so the freshest export wins.
        """
        p = Path(path).expanduser() if path else self.settings.analytics_dir
        if p.is_dir():
            files = sorted(p.glob("*.csv"))
            if not files:
                return f"No CSV files in {p}."
            return "\n".join(self._import_csv(f) for f in files)
        if not p.exists():
            return f"No file at {p}."
        return self._import_csv(p)

    def _import_csv(self, path: Path) -> str:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            header = set(reader.fieldnames or [])
            if "Post id" not in header or "Impressions" not in header:
                return f"{path.name}: not an X content analytics export, skipped."
            rows = list(reader)

        imported = 0
        now = datetime.now().isoformat(timespec="seconds")
        for raw in rows:
            row = self._parse_x_row(raw)
            if row is None:
                continue
            row["source_file"] = path.name
            row["imported_at"] = now
            cols = ", ".join(row)
            marks = ", ".join("?" for _ in row)
            self.db.execute(
                f"INSERT OR REPLACE INTO post_metrics ({cols}) VALUES ({marks})",
                tuple(row.values()),
            )
            imported += 1
        self.db.commit()
        return f"{path.name}: {imported} posts imported."

    @staticmethod
    def _parse_x_row(raw: dict) -> dict | None:
        row = {col: (raw.get(src) or "").strip() for src, col in X_COLUMNS.items()}
        if not row["post_id"]:
            return None
        for field in INT_FIELDS:
            try:
                row[field] = int(row[field] or 0)
            except ValueError:
                row[field] = 0
        try:
            row["posted_at"] = (
                datetime.strptime(row["posted_at"], "%a, %b %d, %Y").date().isoformat()
            )
        except ValueError:
            pass  # keep the raw string rather than dropping the post
        m = re.search(r"(?:x|twitter)\.com/([^/]+)/status", row["permalink"])
        row["platform"] = "x"
        row["handle"] = m.group(1) if m else ""
        row["is_reply"] = 1 if row["text"].startswith("@") else 0
        return row

    # --- reading ---

    def _originals(self) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM post_metrics WHERE is_reply = 0 "
            "ORDER BY impressions DESC"
        ).fetchall()

    @staticmethod
    def _baseline(originals: list[sqlite3.Row]) -> dict:
        def med(field: str) -> int:
            return int(statistics.median(r[field] for r in originals))
        return {
            "posts": len(originals),
            "median_impressions": med("impressions"),
            "median_engagements": med("engagements"),
            "median_bookmarks": med("bookmarks"),
            "median_profile_visits": med("profile_visits"),
        }

    @staticmethod
    def _post_lines(rows: list[sqlite3.Row]) -> str:
        lines = []
        for r in rows:
            text = " ".join(r["text"].split())
            if len(text) > 200:
                text = text[:200].rsplit(" ", 1)[0] + "..."
            lines.append(
                f'- [{r["posted_at"]}] imp={r["impressions"]} '
                f'eng={r["engagements"]} bkm={r["bookmarks"]} '
                f'pv={r["profile_visits"]} :: "{text}" ({r["permalink"]})'
            )
        return "\n".join(lines)

    def report(self) -> str:
        rows = self.db.execute(
            "SELECT handle, is_reply, COUNT(*) AS n FROM post_metrics "
            "GROUP BY handle, is_reply ORDER BY handle"
        ).fetchall()
        if not rows:
            return "No posts imported yet. Run: mugen-cmo metrics import <csv>"
        counts = "\n".join(
            f"- @{r['handle'] or '?'}: {r['n']} {'replies' if r['is_reply'] else 'originals'}"
            for r in rows
        )
        originals = self._originals()
        out = [f"Imported posts:\n{counts}"]
        if originals:
            b = self._baseline(originals)
            out.append(
                f"\nBaseline (originals, medians): {b['median_impressions']} "
                f"impressions, {b['median_engagements']} engagements, "
                f"{b['median_bookmarks']} bookmarks, "
                f"{b['median_profile_visits']} profile visits."
            )
            out.append("\nTop originals:\n" + self._post_lines(originals[:5]))
        return "\n".join(out)

    # --- learning ---

    def learn(self, sample: int = 8) -> str:
        originals = self._originals()
        if len(originals) < MIN_ORIGINALS_TO_LEARN:
            return (
                f"Only {len(originals)} originals on file; need "
                f"{MIN_ORIGINALS_TO_LEARN}+ to learn anything honest."
            )
        b = self._baseline(originals)
        handles = sorted({r["handle"] for r in originals if r["handle"]})
        prompt = LEARN_PROMPT.format(
            median_impressions=b["median_impressions"],
            total=b["posts"],
            baseline=json.dumps(b),
            top=self._post_lines(originals[:sample]),
            bottom=self._post_lines(originals[-sample:]),
        )
        resp = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        learnings = self._extract_json(resp.content or "")
        if not learnings:
            return "Learning pass returned nothing parseable; KB untouched."

        # Replace last run's learnings so writers see one current read.
        self.db.execute(
            "DELETE FROM knowledge WHERE category = 'engagement_learnings' "
            "AND context LIKE ?",
            (f"%{LEARNINGS_SOURCE_MARK}%",),
        )
        today = date.today().isoformat()
        context = (
            f"[{today}] {LEARNINGS_SOURCE_MARK} | platform=x "
            f"| handles={','.join(handles)} | originals={b['posts']}"
        )
        saved = 0
        for item in learnings:
            insight = (item.get("insight") or "").strip()
            if not insight:
                continue
            self.kb.add_entry(
                insight=insight,
                category="engagement_learnings",
                context=context,
                evidence=(item.get("evidence") or "").strip(),
                confidence=(item.get("confidence") or "medium").strip(),
                applicable_when=(item.get("applicable_when") or "").strip(),
            )
            saved += 1
        return (
            f"{saved} learnings saved from {b['posts']} originals "
            f"(median {b['median_impressions']} impressions). "
            f"Writers pick them up on the next draft."
        )

    @staticmethod
    def _extract_json(text: str) -> list[dict]:
        m = re.search(r"\[.*\]", text, re.DOTALL)
        if not m:
            return []
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            return []
        return [d for d in data if isinstance(d, dict)]
