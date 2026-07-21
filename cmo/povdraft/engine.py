"""POV Draft Engine — turns the day's best interview answer into a post draft.

The diary-to-content step: picks the strongest founder_pov answer from the
last 24 hours, drafts one X post in the founder's voice built on that take,
runs it through the editor-in-chief, and writes everything to the X drafts
folder for manual posting. It never posts anything itself.
"""

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from cmo.config import Settings
from cmo.model.base import ModelProvider
from cmo.review.engine import ReviewEngine

DRAFT_PROMPT = """\
You are the writer turning the founder's own words into an X post. The \
answers below are things they actually said today in their daily interview; \
their take is the product, your job is only to shape it.

## Who the founder is (canonical facts, the only truth you may claim)
{facts}

## Style Guide
{style_guide}

## How the founder actually talks (recent answers, verbatim)
{voice}

{voice_instruction}

## What performs on their own accounts (from their post analytics)
{metrics}

{metrics_instruction}

## Hard rules
- Pick the ONE answer with the strongest postable take: a real opinion with \
reasoning, not a status update or a bare number.
- The post must keep their position exactly. Sharpen it, never soften or \
reverse it, and never add claims, numbers, or facts they didn't say or that \
aren't in the question context.
- First words must hook. No em dashes, no emojis, no hashtags.
- At least 280 characters, per the house rubric. Long-form post, not a tweet; \
develop the take, don't pad it.
- If no answer has a postable take today, say so instead of forcing one.

## Today's answers
{answers}

## Output format, nothing else
PICKED: <answer number, or NONE with one line why>
ANGLE: <one line on the frame you chose>
DRAFT:
<the post text>
"""


class PovDraftEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.style_guide = settings.style_guide_path.read_text(encoding="utf-8")
        from cmo.knowledge.base import KnowledgeBase
        self.kb = KnowledgeBase(settings)

    def run(self, review: bool = True, hours: int = 24) -> str:
        out_path = self._out_path()
        if out_path.exists():
            return f"Already drafted today -> {out_path}"

        answers = self._recent_answers(hours)
        if not answers:
            return f"No founder_pov answers in the last {hours}h, nothing to draft."

        picked, angle, draft = self._draft(answers)
        if not draft:
            return f"Writer passed: {picked or 'no postable take today.'}"

        source = answers[picked - 1] if picked and 0 < picked <= len(answers) else None
        body = self._format_output(source, angle, draft)

        verdict = ""
        if review:
            verdict = self._review_draft(draft, source)
            body += f"\n\n## Editor verdict\n\n```\n{verdict}\n```\n"

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(body, encoding="utf-8")
        summary = f"POV draft written -> {out_path}"
        if verdict:
            summary += "\n\n" + verdict
        return summary

    def _recent_answers(self, hours: int) -> list[dict]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        rows = self.kb.db.execute(
            "SELECT insight, context, applicable_when FROM knowledge "
            "WHERE category = 'founder_pov' AND created_at >= ? "
            "ORDER BY created_at",
            (cutoff,),
        ).fetchall()
        return [
            {
                "answer": r["insight"],
                "question": r["applicable_when"],
                "context": r["context"],
            }
            for r in rows
        ]

    def _draft(self, answers: list[dict]) -> tuple[int | None, str, str]:
        numbered = "\n\n".join(
            f"ANSWER {i + 1}\nQuestion: {a['question']}\nTheir answer: {a['answer']}"
            for i, a in enumerate(answers)
        )
        from cmo.metrics.engine import METRICS_INSTRUCTION, metrics_block
        from cmo.voice import VOICE_INSTRUCTION, voice_block

        try:
            facts = self.settings.canonical_facts_path.read_text(encoding="utf-8")
        except OSError:
            facts = "No canonical facts file. Claim nothing about the founder."
        resp = self.provider.chat(
            messages=[{"role": "user", "content": DRAFT_PROMPT.format(
                facts=facts,
                style_guide=self.style_guide, answers=numbered,
                voice=voice_block(self.kb),
                voice_instruction=VOICE_INSTRUCTION,
                metrics=metrics_block(self.kb),
                metrics_instruction=METRICS_INSTRUCTION,
            )}],
            max_tokens=self.settings.max_tokens,
        )
        return self._parse(resp.content or "")

    @staticmethod
    def _parse(text: str) -> tuple[int | None, str, str]:
        picked_m = re.search(r"^PICKED:\s*(.+)$", text, re.MULTILINE)
        angle_m = re.search(r"^ANGLE:\s*(.+)$", text, re.MULTILINE)
        draft_m = re.search(r"^DRAFT:\s*\n(.+)", text, re.MULTILINE | re.DOTALL)
        picked_raw = picked_m.group(1).strip() if picked_m else ""
        if not picked_raw or picked_raw.upper().startswith("NONE"):
            return None, picked_raw, ""
        num_m = re.match(r"(\d+)", picked_raw)
        picked = int(num_m.group(1)) if num_m else None
        angle = angle_m.group(1).strip() if angle_m else ""
        draft = draft_m.group(1).strip() if draft_m else ""
        return picked, angle, draft

    def _review_draft(self, draft: str, source: dict | None = None) -> str:
        tmp = self.settings.data_dir / "povdraft_review_tmp.md"
        tmp.write_text(draft, encoding="utf-8")
        source_block = ""
        if source:
            source_block = (
                f"Q: {source['question']}\n"
                f"His answer, verbatim: {source['answer']}"
            )
        try:
            engine = ReviewEngine(self.provider, self.settings)
            return engine.review_file(tmp, platform="x", source=source_block)
        finally:
            tmp.unlink(missing_ok=True)

    @staticmethod
    def _format_output(source: dict | None, angle: str, draft: str) -> str:
        today = date.today().isoformat()
        lines = [f"# POV draft - {today}", ""]
        if source:
            lines += [
                f"**Question:** {source['question']}",
                "",
                "**His answer (verbatim):**",
                "\n".join(f"> {ln}" for ln in source["answer"].splitlines() if ln.strip()),
                "",
            ]
        if angle:
            lines += [f"**Angle:** {angle}", ""]
        lines += ["## Draft", "", draft, ""]
        return "\n".join(lines)

    def _out_path(self) -> Path:
        drafts_dir = self.settings.x_drafts_dir.expanduser()
        return drafts_dir / f"pov-{date.today().isoformat()}.md"
