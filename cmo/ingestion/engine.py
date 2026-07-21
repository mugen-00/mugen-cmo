"""Daily Ingestion Engine — reads intel feed and populates the CMO knowledge base.

Consumes intel reports from data/intel/intel_{date}.md,
extracts strategic insights via LLM, and stores them in the KB.
"""

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from cmo.config import Settings
from cmo.knowledge.base import KnowledgeBase
from cmo.model.base import ModelProvider


DEFAULT_INTEL_DIR = Path(__file__).resolve().parents[2] / "data" / "intel"

PARSE_PROMPT = """\
You are a fractional CMO analyst. Parse this raw intel report into structured strategic insights.

For each item worth keeping, extract:
- insight: One-sentence strategic takeaway (not a summary — what does this MEAN for a founder-led business?)
- category: One of: market_intel, strategic_patterns, engagement_learnings, framework
- context: Why this matters right now (2-3 sentences max)
- evidence: The source data that supports this (quote or reference)
- confidence: high, medium, or low
- applicable_when: When should a CMO act on this? (specific situation trigger)

FILTER RULES:
- Skip spam, self-promotion, generic motivational posts
- Skip items with no actionable signal
- Keep items that reveal market shifts, competitive moves, tactical patterns, or strategic opportunities
- Aim for 5-15 high-quality entries per report

Return a JSON array of objects. Nothing else — no markdown, no explanation.

## Raw Intel Report
{content}
"""


class IngestionEngine:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.kb = KnowledgeBase(settings)
        self.settings = settings
        self.intel_dir = getattr(settings, "intel_dir", DEFAULT_INTEL_DIR)

    def ingest_date(self, target_date: str | None = None) -> str:
        """Ingest intel for a specific date. Defaults to today."""
        if target_date is None:
            target_date = date.today().isoformat()

        file_path = self.intel_dir / f"intel_{target_date}.md"
        if not file_path.exists():
            return f"No intel file found for {target_date} at {file_path}"

        content = file_path.read_text()
        if not content.strip():
            return f"Intel file for {target_date} is empty."

        # Check if we already ingested this date
        existing = self.kb.list_entries(limit=1000)
        date_tag = f"[{target_date}]"
        already_ingested = sum(1 for e in existing if date_tag in e.context)
        if already_ingested > 0:
            return f"Already ingested {already_ingested} entries for {target_date}. Skipping."

        return self._parse_and_store(content, target_date)

    def ingest_range(self, days: int = 7) -> str:
        """Ingest intel for the last N days."""
        results = []
        for i in range(days):
            d = (date.today() - timedelta(days=i)).isoformat()
            result = self.ingest_date(d)
            results.append(f"{d}: {result}")
        return "\n".join(results)

    def _parse_and_store(self, content: str, source_date: str) -> str:
        """Send intel to LLM for parsing, then store entries in KB."""
        # Truncate if massive (keep under ~100k chars for context)
        if len(content) > 80000:
            content = content[:80000] + "\n\n[TRUNCATED]"

        prompt = PARSE_PROMPT.format(content=content)

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.settings.max_tokens,
        )

        raw = response.content or ""

        # Extract JSON from response
        entries = self._extract_json(raw)
        if not entries:
            return f"LLM returned no parseable entries for {source_date}."

        stored = 0
        for entry in entries:
            if not isinstance(entry, dict) or "insight" not in entry:
                continue

            context = entry.get("context", "")
            # Tag with source date for dedup
            context = f"[{source_date}] {context}"

            self.kb.add_entry(
                insight=entry["insight"],
                category=entry.get("category", "market_intel"),
                context=context,
                evidence=entry.get("evidence", ""),
                confidence=entry.get("confidence", "medium"),
                applicable_when=entry.get("applicable_when", ""),
            )
            stored += 1

        return f"Ingested {stored} entries from {source_date} ({response.input_tokens}in/{response.output_tokens}out tokens)"

    def _extract_json(self, text: str) -> list[dict]:
        """Pull JSON array from LLM response, handling markdown fences."""
        # Try direct parse first
        text = text.strip()
        if text.startswith("["):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass

        # Try extracting from markdown code fence
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1).strip())
            except json.JSONDecodeError:
                pass

        # Try finding array in the text
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass

        return []
