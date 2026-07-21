"""Review Engine — judges drafts against the CMO rubric before they ship.

Loads prompts/cmo_rubric.md, runs each draft through the model with the
universal checks plus the platform checks for whichever writer produced it,
and logs every verdict to the KB under engagement_learnings.
"""

import re
from datetime import date
from pathlib import Path

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.model.base import ModelProvider


MAX_DRAFT_CHARS = 80_000

PLATFORM_SECTIONS = {
    "x": "X Writer",
    "linkedin": "LinkedIn Writer",
    "seo": "SEO Writer",
    "email": "Email Writer",
}

REVIEW_PROMPT = """\
You are mugen-cmo, the editor-in-chief and CMO of record, judging a draft before it ships.

## Rubric
{rubric}

## Canonical Facts (the only truth drafts may claim about the founder)
{facts}

## His Own Words (verbatim founder answers this draft was built from; an \
allowed truth source for CF checks)
{source}

## Recently Approved Drafts (for the recycled-thesis and skeleton checks)
{recent}

## Draft Under Review
Platform: {platform}
Filename: {filename}

<draft>
{draft}
</draft>

## Instructions
Judge the draft strictly against the rubric. Run every universal check, then \
the Canonical Facts checks against the facts and recently approved drafts \
above (claims found in His Own Words are his own experience and pass CF2), \
then the Strategy Fit check, then the "{platform_section}" platform checks \
only. Ignore the other platform sections. Cite evidence for every fail.

Output NOTHING except the verdict in the rubric's exact format:
- First line: VERDICT: APPROVE or VERDICT: REVISE or VERDICT: REJECT
- Then one line per failed check: FAIL [check name]: reason
No preamble, no commentary after the FAIL lines.
"""


class ReviewEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.kb = KnowledgeBase(settings)
        self.rubric = settings.rubric_path.read_text(encoding="utf-8")
        try:
            self.facts = settings.canonical_facts_path.read_text(encoding="utf-8")
        except OSError:
            self.facts = (
                "No canonical facts file found. Treat EVERY biographical claim "
                "and unsourced statistic as a CF2/CF3 fail."
            )

    def _chat(self, prompt: str) -> str:
        resp = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        return resp.content or ""

    def run(self, path: str | Path, platform: str = "x") -> str:
        p = Path(path).expanduser()
        if p.is_dir():
            files = sorted(p.glob("*.md"))
            if not files:
                return f"No markdown files found in {p}."
            return "\n\n".join(self.review_file(f, platform) for f in files)
        return self.review_file(p, platform)

    def review_file(
        self, file_path: Path, platform: str, exclude_marker: str = "",
        source: str = "",
    ) -> str:
        header = (
            f"[Review: {file_path.name} | platform: {platform}"
            f" | {date.today().isoformat()}]\n{'=' * 60}\n\n"
        )

        draft = file_path.read_text(encoding="utf-8")
        if not draft.strip():
            return header + "Draft is empty. Skipping."
        if len(draft) > MAX_DRAFT_CHARS:
            draft = draft[:MAX_DRAFT_CHARS] + "\n\n[TRUNCATED]"

        prompt = REVIEW_PROMPT.format(
            rubric=self.rubric,
            facts=self.facts,
            source=source or "None provided for this draft.",
            recent=self._recent_approved(platform, exclude_marker=exclude_marker),
            platform=platform,
            platform_section=PLATFORM_SECTIONS[platform],
            filename=file_path.name,
            draft=draft,
        )
        text = self._chat(prompt)

        verdict, fails = self._parse_verdict(text)
        if verdict is None:
            # Covers malformed output and the provider's refusal sentinel.
            return header + "Review failed: model returned no parseable verdict.\n\n" + text

        self._log_verdict(file_path.name, platform, verdict, fails)
        if verdict == "APPROVE":
            self._log_approved(file_path.name, platform, draft)
        lines = [f"VERDICT: {verdict}"] + [f"FAIL {name}: {reason}" for name, reason in fails]
        return header + "\n".join(lines)

    def _recent_approved(
        self, platform: str, count: int = 5, exclude_marker: str = ""
    ) -> str:
        """Bodies of the most recently approved drafts for this platform, so
        the recycled-thesis and re-skinned-skeleton checks have something to
        compare against. exclude_marker drops a draft's own predecessors so
        regenerating the same piece doesn't trip the re-skin check on itself."""
        entries = [
            e for e in self.kb.list_entries(category="reviewed_drafts", limit=25)
            if f"platform={platform}" in e.context
            and not (exclude_marker and exclude_marker in e.context)
        ][:count]
        if not entries:
            return "None yet. CF4 and CF5 pass automatically."
        return "\n\n".join(
            f"--- {e.context} ---\n{e.evidence}" for e in entries
        )

    def _log_approved(self, filename: str, platform: str, draft: str) -> None:
        """Keep approved draft bodies so future reviews can catch repeats."""
        self.kb.add_entry(
            insight=f"Approved {platform} draft '{filename}'",
            category="reviewed_drafts",
            context=f"[approved:{filename}] platform={platform}",
            evidence=draft[:3000],
            confidence="high",
            applicable_when="Recycled-thesis and skeleton checks in review",
        )

    def _parse_verdict(self, text: str) -> tuple[str | None, list[tuple[str, str]]]:
        m = re.search(r"^\s*VERDICT:\s*(APPROVE|REVISE|REJECT)\s*$", text, re.MULTILINE)
        fails = re.findall(r"^FAIL\s+(.+?):\s*(.+)$", text, re.MULTILINE)
        fails = [(name.strip("[]"), reason.strip()) for name, reason in fails]
        return (m.group(1) if m else None), fails

    def _log_verdict(
        self, filename: str, platform: str, verdict: str, fails: list[tuple[str, str]]
    ) -> None:
        check_names = [name for name, _ in fails]
        summary = (
            f"; failed checks: {', '.join(check_names)}"
            if check_names
            else "; all checks passed"
        )
        self.kb.add_entry(
            insight=f"Draft '{filename}' ({platform}) verdict {verdict}" + summary,
            category="engagement_learnings",
            context=f"[review:{filename}] platform={platform}",
            evidence="\n".join(f"FAIL {n}: {r}" for n, r in fails) or "All checks passed.",
            confidence="medium",
            applicable_when=f"Writing {platform} drafts",
        )
