import re
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass
class SkillMeta:
    name: str
    description: str
    file_path: Path
    created: str = ""
    refined: str = ""
    use_count: int = 0
    tags: list[str] | None = None


class SkillRegistry:
    """Scans the skills directory and maintains an index of all skills."""

    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self._skills: dict[str, SkillMeta] = {}
        self.reload()

    def reload(self):
        """Scan skills directory and rebuild the in-memory index."""
        self._skills.clear()
        for path in self.skills_dir.glob("*.md"):
            if path.name.startswith("_"):
                continue
            meta = self._parse_frontmatter(path)
            if meta:
                self._skills[meta.name] = meta
        self._write_index()

    def _parse_frontmatter(self, path: Path) -> SkillMeta | None:
        """Parse YAML frontmatter from a skill markdown file."""
        text = path.read_text()
        match = re.match(r"^---\n(.+?)\n---", text, re.DOTALL)
        if not match:
            return None
        try:
            data = yaml.safe_load(match.group(1))
            return SkillMeta(
                name=data.get("name", path.stem),
                description=data.get("description", ""),
                file_path=path,
                created=str(data.get("created", "")),
                refined=str(data.get("refined", "")),
                use_count=data.get("use_count", 0),
                tags=data.get("tags"),
            )
        except yaml.YAMLError:
            return None

    def _write_index(self):
        """Write the L0 index file (_index.yaml)."""
        index = {
            "skills": [
                {"name": s.name, "description": s.description}
                for s in sorted(self._skills.values(), key=lambda s: s.name)
            ]
        }
        index_path = self.skills_dir / "_index.yaml"
        index_path.write_text(yaml.dump(index, default_flow_style=False, sort_keys=False))

    def list_skills(self) -> list[SkillMeta]:
        return list(self._skills.values())

    def get_skill(self, name: str) -> SkillMeta | None:
        return self._skills.get(name)

    def get_l0_index(self) -> str:
        """Return compact skill list for system prompt injection."""
        if not self._skills:
            return "No skills learned yet."
        lines = ["Available skills:"]
        for s in sorted(self._skills.values(), key=lambda s: s.name):
            lines.append(f"- **{s.name}**: {s.description}")
        return "\n".join(lines)
