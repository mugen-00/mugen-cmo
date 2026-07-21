from pathlib import Path

from cmo.skills.registry import SkillRegistry


class SkillEngine:
    """Handles progressive skill loading (L0/L1/L2)."""

    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self.registry = SkillRegistry(skills_dir)

    def get_l0_index(self) -> str:
        """Level 0: Return skill names + descriptions for system prompt."""
        return self.registry.get_l0_index()

    def get_l1_content(self, skill_name: str) -> str:
        """Level 1: Return full skill markdown content."""
        meta = self.registry.get_skill(skill_name)
        if not meta:
            return f"Skill '{skill_name}' not found. Available: {', '.join(s.name for s in self.registry.list_skills())}"
        return meta.file_path.read_text()

    def get_l2_reference(self, skill_name: str, ref_path: str) -> str:
        """Level 2: Return content of a skill's reference file."""
        meta = self.registry.get_skill(skill_name)
        if not meta:
            return f"Skill '{skill_name}' not found."
        ref_file = meta.file_path.parent / ref_path
        if not ref_file.exists():
            return f"Reference file '{ref_path}' not found for skill '{skill_name}'."
        return ref_file.read_text()

    def increment_use_count(self, skill_name: str):
        """Bump the use_count in the skill's frontmatter."""
        meta = self.registry.get_skill(skill_name)
        if not meta:
            return
        text = meta.file_path.read_text()
        import re
        text = re.sub(
            r"use_count:\s*\d+",
            f"use_count: {meta.use_count + 1}",
            text,
        )
        meta.file_path.write_text(text)
        self.registry.reload()
