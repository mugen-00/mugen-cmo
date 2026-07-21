"""Weekly IV scorecard + streaks — the feedback loop on the feedback loop.

Every rep and answer lands in the KB and vanishes from sight; this rolls the
week back up: drill scores and trend, POV answers captured, topics he keeps
skipping, and the streak line the daily batch intros show so the chain is
visible. No LLM involved, it's pure KB/state arithmetic.
"""

import json
import re
from datetime import date, timedelta
from pathlib import Path

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase

_DATE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2})\]")
_SCORE_RE = re.compile(r"SCORE:\s*(\d+(?:\.\d+)?)\s*/\s*10")


def _entry_date(context: str) -> str | None:
    m = _DATE_RE.match(context or "")
    return m.group(1) if m else None


class Scorecard:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.kb = KnowledgeBase(settings)
        self.state_path: Path = settings.data_dir / "interview_state.json"

    # --- streaks (also used by the batch intro) ---

    def streaks(self) -> tuple[int, int, int]:
        """(day_n, answer_streak, drill_streak).

        day_n: calendar days since the first captured answer, inclusive.
        streaks: consecutive days with at least one entry, counting back
        from today, or from yesterday when today has none yet (a morning
        intro shouldn't zero the streak before he had a chance to answer).
        """
        pov_dates = self._dates("founder_pov")
        drill_dates = self._dates("copy_practice")
        day_n = 0
        if pov_dates:
            first = date.fromisoformat(min(pov_dates))
            day_n = (date.today() - first).days + 1
        return day_n, self._streak(pov_dates), self._streak(drill_dates)

    def intro_line(self) -> str:
        day_n, answers, drills = self.streaks()
        if not day_n:
            return ""
        return f"Day {day_n}, answer streak {answers}, drill streak {drills}."

    def _dates(self, category: str) -> set[str]:
        entries = self.kb.list_entries(category=category, limit=500)
        return {d for e in entries if (d := _entry_date(e.context))}

    @staticmethod
    def _streak(dates: set[str]) -> int:
        if not dates:
            return 0
        day = date.today()
        if day.isoformat() not in dates:
            day -= timedelta(days=1)
        streak = 0
        while day.isoformat() in dates:
            streak += 1
            day -= timedelta(days=1)
        return streak

    # --- the weekly rollup ---

    def build(self) -> str:
        today = date.today()
        this_week = {(today - timedelta(days=i)).isoformat() for i in range(7)}
        prev_week = {(today - timedelta(days=i)).isoformat() for i in range(7, 14)}

        pov = self.kb.list_entries(category="founder_pov", limit=500)
        pov_now = sum(1 for e in pov if _entry_date(e.context) in this_week)
        pov_prev = sum(1 for e in pov if _entry_date(e.context) in prev_week)

        drills = self.kb.list_entries(category="copy_practice", limit=500)
        scores_now = self._scores(drills, this_week)
        scores_prev = self._scores(drills, prev_week)

        day_n, answer_streak, drill_streak = self.streaks()

        lines = [f"IV scorecard, week to {today.isoformat()}", ""]
        lines.append(
            f"POV answers: {pov_now} ({self._delta(pov_now, pov_prev)} vs last week)"
        )
        if scores_now:
            avg = sum(scores_now) / len(scores_now)
            trend = ""
            if scores_prev:
                prev_avg = sum(scores_prev) / len(scores_prev)
                trend = f", was {prev_avg:.1f} last week"
            lines.append(
                f"Drill reps: {len(scores_now)}, avg score {avg:.1f}/10{trend}"
            )
        else:
            lines.append("Drill reps: none graded this week")
        lines.append(
            f"Day {day_n}. Answer streak {answer_streak}, drill streak {drill_streak}."
        )

        dodged = self._dodged(this_week)
        if dodged:
            lines.append("")
            lines.append("Skipped: " + ", ".join(dodged))

        open_count = self._open_count()
        if open_count:
            lines.append(f"Still open on Telegram: {open_count}")

        taste = self._taste_line(this_week)
        if taste:
            lines.append("")
            lines.append(taste)
        return "\n".join(lines)

    def _taste_line(self, window: set[str]) -> str:
        """Taste sim hit rate for the week, from the prediction ledger."""
        try:
            text = self.settings.taste_ledger_path.read_text(encoding="utf-8")
        except OSError:
            return ""
        scored = pending = hits = 0
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("date") not in window or not e.get("predicted"):
                continue
            if e.get("actual") is None:
                pending += 1
            elif e.get("hit") is not None:
                scored += 1
                hits += bool(e["hit"])
        if not scored and not pending:
            return ""
        parts = []
        if scored:
            parts.append(f"Taste sim: {hits}/{scored} verdicts predicted right")
        if pending:
            parts.append(f"{pending} awaiting his call")
        return "; ".join(parts)

    @staticmethod
    def _delta(now: int, prev: int) -> str:
        d = now - prev
        return f"+{d}" if d > 0 else str(d)

    @staticmethod
    def _scores(entries, window: set[str]) -> list[float]:
        scores = []
        for e in entries:
            if _entry_date(e.context) not in window:
                continue
            m = _SCORE_RE.search(e.evidence or "")
            if m:
                scores.append(float(m.group(1)))
        return scores

    def _dodged(self, window: set[str]) -> list[str]:
        """Topics he skipped this week, most-skipped first."""
        counts: dict[str, int] = {}
        for s in self._state().get("skipped", []):
            if s.get("date") in window and s.get("topic"):
                counts[s["topic"]] = counts.get(s["topic"], 0) + 1
        ranked = sorted(counts.items(), key=lambda kv: -kv[1])
        return [f"{t} (x{n})" if n > 1 else t for t, n in ranked]

    def _open_count(self) -> int:
        return len(self._state().get("pending", {}))

    def _state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
