"""Competitor Ingestion Engine — reverse-engineers competitor content into the KB.

Consumes raw competitor material (posts, ads, threads) from
data/competitors/*.{md,txt}, distills the transferable patterns via
LLM, and stores them under the `competitor_intel` category.

Mirror of IngestionEngine, but the prompt reverse-engineers the playbook
instead of summarizing market news, and dedup keys on filename rather than date.
"""

import json
import re
from pathlib import Path

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.model.base import ModelProvider


DEFAULT_COMPETITOR_DIR = Path(__file__).resolve().parents[2] / "data" / "competitors"

PARSE_PROMPT = """\
You are a fractional CMO reverse-engineering a competitor's content so a
founder whose positioning is "{positioning}" can steal the
structure (not the topic).

For each distinct, reusable pattern in this material, extract:
- insight: The transferable pattern in one sentence (the FORMULA, not a summary). E.g. "repurpose one build into a 4-post altitude ladder" or "open by killing the obvious corporate fix to install yourself as the insider".
- category: Always "competitor_intel".
- context: Who the competitor is and what they did here (2-3 sentences). Name the hook, the enemy they set up, the proof mechanism, and the CTA where visible.
- evidence: The exact line or move from the material that supports this (quote it).
- confidence: high, medium, or low (how proven / repeatable is this pattern).
- applicable_when: When should the founder use this pattern, translated into THEIR lane (see the knowledge base), not the competitor's niche.

FILTER RULES:
- Extract STRUCTURE and TACTICS, not the competitor's specific topic.
- Skip generic advice that isn't a distinctive move.
- Prefer fewer, sharper patterns over many shallow ones (aim 3-8 per file).

Return a JSON array of objects. Nothing else — no markdown, no explanation.

## Competitor Material
{content}
"""


class CompetitorIngestionEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.kb = KnowledgeBase(settings)
        self.settings = settings
        self.competitor_dir = getattr(
            settings, "competitor_dir", DEFAULT_COMPETITOR_DIR
        )

    def _source_tag(self, file_path: Path) -> str:
        """Stable label for a file: its path relative to the competitor folder,
        without suffix (e.g. 'founders/notmissing/2026-06-18-no-show'). Keeps
        people separate and avoids filename collisions across subfolders."""
        try:
            rel = file_path.resolve().relative_to(self.competitor_dir.resolve())
            return rel.with_suffix("").as_posix()
        except ValueError:
            return file_path.stem

    def ingest_file(self, file_path: Path) -> str:
        """Ingest a single competitor file."""
        if not file_path.exists():
            return f"No competitor file found at {file_path}"

        content = file_path.read_text()
        if not content.strip():
            return f"Competitor file {file_path.name} is empty."

        source = self._source_tag(file_path)
        # Dedup: skip if we already ingested this source path
        existing = self.kb.list_entries(category="competitor_intel", limit=1000)
        source_tag = f"[competitor:{source}]"
        already = sum(1 for e in existing if source_tag in e.context)
        if already > 0:
            return f"Already ingested {already} entries from {source}. Skipping."

        return self._parse_and_store(content, source)

    def ingest_dir(self, directory: Path | None = None) -> str:
        """Ingest every un-ingested .md/.txt file under the competitor folder,
        recursing into per-person subfolders."""
        directory = directory or self.competitor_dir
        if not directory.exists():
            return (
                f"No competitor folder at {directory}. "
                f"Create it and drop competitor posts in as .md or .txt files, "
                f"organized into per-person subfolders."
            )

        files = sorted(
            p for p in directory.rglob("*")
            if p.suffix in (".md", ".txt")
            and p.is_file()
            and p.stem.lower() != "readme"
        )
        if not files:
            return f"No .md/.txt files found under {directory}."

        results = [f"{self._source_tag(p)}: {self.ingest_file(p)}" for p in files]
        return "\n".join(results)

    def _parse_and_store(self, content: str, source: str) -> str:
        if len(content) > 80000:
            content = content[:80000] + "\n\n[TRUNCATED]"

        from cmo.interview.engine import founder_positioning

        prompt = PARSE_PROMPT.format(
            content=content, positioning=founder_positioning(self.settings),
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )

        raw = response.content or ""
        entries = self._extract_json(raw)
        if not entries:
            return f"LLM returned no parseable entries for {source}."

        stored = 0
        for entry in entries:
            if not isinstance(entry, dict) or "insight" not in entry:
                continue

            context = entry.get("context", "")
            # Tag with source filename for dedup
            context = f"[competitor:{source}] {context}"

            self.kb.add_entry(
                insight=entry["insight"],
                category="competitor_intel",
                context=context,
                evidence=entry.get("evidence", ""),
                confidence=entry.get("confidence", "medium"),
                applicable_when=entry.get("applicable_when", ""),
            )
            stored += 1

        return (
            f"Ingested {stored} patterns from {source} "
            f"({response.input_tokens}in/{response.output_tokens}out tokens)"
        )

    def _extract_json(self, text: str) -> list[dict]:
        """Pull JSON array from LLM response, handling markdown fences."""
        text = text.strip()
        if text.startswith("["):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass

        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1).strip())
            except json.JSONDecodeError:
                pass

        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass

        return []
