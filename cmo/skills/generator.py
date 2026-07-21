import re
from datetime import date
from pathlib import Path

from cmo.model.base import ModelProvider
from cmo.skills.registry import SkillRegistry

GENERATION_PROMPT = """\
Based on the following completed conversation session, generate a reusable skill document.

The session involved {tool_count} tool calls and was successful.

## Session Transcript
{transcript}

## Instructions
Generate a skill document in this exact markdown format:

---
name: <short-kebab-case-name>
description: <one-line description of what this skill does>
created: {today}
refined: {today}
use_count: 1
tags: [<relevant>, <tags>]
---

## Procedure
<numbered steps capturing the reusable procedure>

## Pitfalls
<bullet points of common issues or things to watch out for>

## Verification
<how to verify the task was completed successfully>

Focus on making the procedure reusable and general, not specific to this exact session.
Only include the markdown document, nothing else.
"""

MERGE_PROMPT = """\
You are refining an existing skill document with new learnings from a recent session.

## Existing Skill
{existing_skill}

## New Session Transcript ({tool_count} tool calls)
{transcript}

## Instructions
Merge the new learnings into the existing skill. You should:
- Keep steps that are still correct
- Update steps that have changed
- Add new steps or pitfalls discovered in this session
- Remove steps that are now obsolete
- Update the description if the scope has changed
- Set refined: {today}
- Preserve the original created date and increment use_count by 1
- Keep the same name

Output ONLY the complete updated markdown skill document (with frontmatter), nothing else.
"""


class SkillGenerator:
    """Auto-generates skill docs from completed sessions."""

    def __init__(self, skills_dir: Path, provider: ModelProvider, registry: SkillRegistry):
        self.skills_dir = skills_dir
        self.provider = provider
        self.registry = registry

    def should_generate(self, tool_count: int) -> bool:
        """Check if a session warrants skill generation."""
        return tool_count >= 5

    def generate(self, transcript: str, tool_count: int) -> Path | None:
        """Generate a skill doc from a session transcript. Returns the path if created."""
        prompt = GENERATION_PROMPT.format(
            tool_count=tool_count,
            transcript=transcript[:8000],  # Truncate to avoid huge prompts
            today=date.today().isoformat(),
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=2000,
        )

        if not response.content:
            return None

        skill_text = response.content.strip()

        # Extract the skill name from frontmatter
        match = re.search(r"name:\s*(.+)", skill_text)
        if not match:
            return None

        skill_name = match.group(1).strip()
        filename = re.sub(r"[^a-z0-9-]", "", skill_name) + ".md"
        skill_path = self.skills_dir / filename

        # Check if a similar skill already exists
        existing = self.registry.get_skill(skill_name)
        if existing:
            merged = self._merge_skill(existing.file_path, transcript, tool_count)
            if merged:
                existing.file_path.write_text(merged)
                self.registry.reload()
                return existing.file_path
            return None

        skill_path.write_text(skill_text)
        self.registry.reload()
        return skill_path

    def _merge_skill(self, existing_path: Path, transcript: str, tool_count: int) -> str | None:
        """Merge new session learnings into an existing skill."""
        existing_text = existing_path.read_text()
        prompt = MERGE_PROMPT.format(
            existing_skill=existing_text,
            transcript=transcript[:8000],
            tool_count=tool_count,
            today=date.today().isoformat(),
        )

        response = self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=2000,
        )

        if not response.content:
            return None

        merged = response.content.strip()

        # Validate it still has frontmatter with the same name
        name_match = re.search(r"name:\s*(.+)", merged)
        if not name_match:
            return None

        return merged
