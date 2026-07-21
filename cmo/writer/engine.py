"""Kill-Draft Writer — turns a T100 kill into a LinkedIn draft (Stage 4, one lane).

The first writer in the stack, deliberately scoped: LinkedIn only, seeded
only by kill artifacts (spec + logged build runs), because kills are real
receipts with real numbers. The writer drafts in the news-peg exec voice,
the editor-in-chief judges it against the rubric and canonical facts, one
revision pass on a non-approve, and everything lands as a markdown file in
drafts/linkedin with full number provenance. It never posts.
"""

import json
import re
from datetime import date
from pathlib import Path

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.model.base import ModelProvider
from cmo.review.engine import ReviewEngine
from cmo.metrics.engine import METRICS_INSTRUCTION, metrics_block
from cmo.voice import VOICE_INSTRUCTION, voice_block

DRAFT_PROMPT = """\
You are the LinkedIn writer on the founder's content team. Who the founder \
is and what they are building comes ONLY from the canonical facts below. \
You draft, the editor-in-chief judges, the founder approves. You are the \
only one who writes.

## The kill you are writing about
Spec (what was targeted and what got built):
{spec}

Logged build runs (real, from the machine that did the work):
{runs}

## Canonical facts (the only truth you may claim about the founder)
{facts}

## Their own captured opinions that may be relevant (verbatim, optional material)
{pov}

## How the founder actually talks (recent answers, verbatim)
{voice}

{voice_instruction}

## What performs on their own accounts (from their post analytics)
{metrics}

{metrics_instruction}

## Structure: match these LinkedIn examples, never copy text
{style}

## Hard rules
- LinkedIn register: news-peg or receipt opener, exec-to-exec, narrative, \
generous line breaks, medium-to-long. Closes on a reframe that puts the \
decision on the reader. No em dashes, no emojis, no hashtags, no bullets \
of hype.
- Every number in the draft must come from the inputs above, nowhere else. \
A number about the target product carries its source in the text \
("their pricing page", "their SEC filing"). Numbers the spec marks as \
needing verification do NOT go in the draft body; keep them out or write \
around them.
- The founder's own build numbers (cost, duration) come only from logged \
runs with stage=build. Verify and demo runs are checks, not production \
costs; never present those numbers as what the build cost. If the runs \
carry a WARNING line, obey it.
- Never imply clients, revenue, or results the founder does not have. The \
canonical facts file is the boundary.
- Their opinions above may be woven in verbatim or paraphrased without \
changing the position. Never invent a take they didn't state.
- If the kill's verified inputs are too thin to write honestly, say so \
instead of forcing a draft.

## Output format, nothing else
ANGLE: <one line on the frame you chose>
DRAFT:
<the post text>
NUMBERS USED:
- <number> :: <exact source input> per line, or "none"
"""

REVISE_PROMPT = """\
Your draft came back from the editor-in-chief. Fix every failed check \
without losing the angle or breaking any of your hard rules. Do not \
introduce new numbers or claims. Watch for em dashes sneaking into \
rewritten sentences; they are an automatic fail.

## How the founder actually talks (recent answers, verbatim)
{voice}

{voice_instruction}

## Your draft
{draft}

## Your original number provenance (keep these sources, verbatim)
{numbers}

## Editor verdict
{verdict}

## Output format, nothing else
ANGLE: <unchanged or adjusted one-liner>
DRAFT:
<the revised post text>
NUMBERS USED:
- <number> :: <exact source input> per line, carried over from the \
provenance above for every number you kept, or "none"
"""


class KillDraftEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.kb = KnowledgeBase(settings)

    # --- public entry ---

    def run(self, kill: str, review: bool = True) -> str:
        spec_path = self.settings.t100_dir / "specs" / f"{kill}.md"
        if not spec_path.exists():
            return f"No spec at {spec_path}.\nKnown kills:\n{self._known_kills()}"

        out_path = self._out_path(kill)
        if out_path.exists():
            return f"Already drafted today -> {out_path}"

        spec = spec_path.read_text(encoding="utf-8")
        runs = self._runs_block(kill)
        angle, draft, numbers = self._draft(spec, runs, kill)
        if not draft:
            return f"Writer passed: {angle or 'inputs too thin to write honestly.'}"

        verdicts = []
        if review:
            verdict = self._review(draft, kill)
            verdicts.append(verdict)
            if "VERDICT: APPROVE" not in verdict:
                angle2, draft2, numbers2 = self._revise(draft, numbers, verdict)
                if draft2:
                    angle, draft, numbers = angle2 or angle, draft2, numbers2
                    verdicts.append(self._review(draft, kill))

        body = self._format_output(kill, angle, draft, numbers, verdicts)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(body, encoding="utf-8")
        summary = f"Kill draft written -> {out_path}"
        if verdicts:
            summary += "\n\n" + verdicts[-1]
        return summary

    # --- input assembly ---

    def _runs_block(self, kill: str) -> str:
        """Real cost/duration/turns lines for this kill from t100's run log."""
        log = self.settings.t100_dir / "logs" / "runs.jsonl"
        if not log.exists():
            return "No run log found."
        lines = []
        for raw in log.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if r.get("kill") != kill:
                continue
            parts = [f"stage={r.get('stage')}", f"ok={r.get('ok')}"]
            if r.get("cost_usd") is not None:
                parts.append(f"cost_usd={round(r['cost_usd'], 2)}")
            if r.get("duration_s") is not None:
                parts.append(f"duration_s={r['duration_s']}")
            if r.get("turns") is not None:
                parts.append(f"turns={r['turns']}")
            parts.append(f"ts={r.get('ts', '')}")
            lines.append("- " + " ".join(parts))
        if lines and not any("stage=build" in ln for ln in lines):
            lines.append(
                "- WARNING: no build run was logged for this kill (likely a "
                "crash-recovered build). Its build cost and build time are "
                "UNKNOWN. Never claim a cost or build duration for it; "
                "verify/demo numbers are not production costs."
            )
        return "\n".join(lines) or "No logged runs for this kill."

    def _pov_block(self, spec: str, kill: str) -> str:
        """His captured opinions that touch this kill's topic, best-effort."""
        target = ""
        m = re.search(r"^- Product:\s*(.+)$", spec, re.MULTILINE)
        if m:
            target = m.group(1)
        query = f"{kill.replace('-', ' ')} {target}"
        try:
            entries = [
                e for e in self.kb.search(query, limit=8)
                if e.category == "founder_pov"
            ][:3]
        except Exception:
            entries = []
        if not entries:
            return "None on file for this topic."
        return "\n".join(
            f"- Q: {e.applicable_when or '(unprompted)'}\n  His words: {e.insight}"
            for e in entries
        )

    # --- model calls ---

    def _draft(self, spec: str, runs: str, kill: str) -> tuple[str, str, str]:
        facts = self._facts()
        prompt = DRAFT_PROMPT.format(
            spec=spec,
            runs=runs,
            facts=facts,
            pov=self._pov_block(spec, kill),
            voice=voice_block(self.kb),
            voice_instruction=VOICE_INSTRUCTION,
            metrics=metrics_block(self.kb),
            metrics_instruction=METRICS_INSTRUCTION,
            style=self.settings.linkedin_style_path.read_text(encoding="utf-8"),
        )
        resp = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )
        return self._parse(resp.content or "")

    def _revise(self, draft: str, numbers: str, verdict: str) -> tuple[str, str, str]:
        resp = self.provider.chat(
            messages=[{"role": "user", "content": REVISE_PROMPT.format(
                voice=voice_block(self.kb),
                voice_instruction=VOICE_INSTRUCTION,
                draft=draft, numbers=numbers or "none stated", verdict=verdict,
            )}],
            max_tokens=self.settings.max_tokens,
        )
        return self._parse(resp.content or "")

    def _facts(self) -> str:
        try:
            return self.settings.canonical_facts_path.read_text(encoding="utf-8")
        except OSError:
            return "No canonical facts file. Claim nothing about the founder beyond the spec."

    def _review(self, draft: str, kill: str) -> str:
        # Named per kill so the repetition checks can exclude this kill's own
        # earlier drafts (regeneration must not trip the re-skin check on
        # itself) while still comparing against other kills' posts.
        tmp = self.settings.data_dir / f"killdraft-{kill}.md"
        tmp.write_text(draft, encoding="utf-8")
        try:
            return ReviewEngine(self.provider, self.settings).review_file(
                tmp, platform="linkedin",
                exclude_marker=f"[approved:killdraft-{kill}.md]",
            )
        finally:
            tmp.unlink(missing_ok=True)

    # --- parsing / output ---

    @staticmethod
    def _parse(text: str) -> tuple[str, str, str]:
        angle_m = re.search(r"^ANGLE:\s*(.+)$", text, re.MULTILINE)
        draft_m = re.search(
            r"^DRAFT:\s*\n(.+?)(?=^NUMBERS USED:|\Z)", text, re.MULTILINE | re.DOTALL
        )
        numbers_m = re.search(r"^NUMBERS USED:\s*\n(.+)", text, re.MULTILINE | re.DOTALL)
        angle = angle_m.group(1).strip() if angle_m else ""
        draft = draft_m.group(1).strip() if draft_m else ""
        numbers = numbers_m.group(1).strip() if numbers_m else ""
        return angle, draft, numbers

    def _format_output(
        self, kill: str, angle: str, draft: str, numbers: str, verdicts: list[str]
    ) -> str:
        lines = [f"# Kill draft (LinkedIn) - {kill} - {date.today().isoformat()}", ""]
        if angle:
            lines += [f"**Angle:** {angle}", ""]
        lines += ["## Draft", "", draft, ""]
        lines += [
            "## Numbers used (verify anything unsourced before posting)",
            "",
            numbers or "none stated",
            "",
        ]
        for i, v in enumerate(verdicts, 1):
            lines += [f"## Editor verdict {i}", "", "```", v, "```", ""]
        return "\n".join(lines)

    def _known_kills(self) -> str:
        specs = self.settings.t100_dir / "specs"
        if not specs.is_dir():
            return "(no specs directory found)"
        names = sorted(
            p.stem for p in specs.glob("*.md") if not p.name.startswith("_")
        )
        return "\n".join(f"- {n}" for n in names) or "(none)"

    def _out_path(self, kill: str) -> Path:
        drafts = self.settings.linkedin_drafts_dir.expanduser()
        return drafts / f"kill-{date.today().isoformat()}-{kill}.md"
