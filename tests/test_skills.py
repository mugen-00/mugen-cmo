import pytest
import yaml

from cmo.model.base import ModelProvider, ModelResponse
from cmo.skills.engine import SkillEngine
from cmo.skills.generator import SkillGenerator
from cmo.skills.registry import SkillRegistry

SKILL_MD = """\
---
name: deploy-app
description: Deploy the app to production
created: "2026-04-20"
refined: "2026-04-20"
use_count: 3
tags: [deploy, ops]
---

## Procedure
1. Run the deploy script
"""

SKILL_MD_2 = """\
---
name: run-tests
description: Run the full test suite
created: "2026-04-20"
refined: "2026-04-20"
use_count: 0
tags: [testing]
---

## Procedure
1. pytest tests/
"""


@pytest.fixture
def skills_dir(tmp_path):
    d = tmp_path / "skills"
    d.mkdir()
    (d / "deploy-app.md").write_text(SKILL_MD)
    (d / "run-tests.md").write_text(SKILL_MD_2)
    return d


# --- Registry ---

class TestSkillRegistry:
    def test_loads_skills(self, skills_dir):
        reg = SkillRegistry(skills_dir)
        assert len(reg.list_skills()) == 2

    def test_get_skill_by_name(self, skills_dir):
        reg = SkillRegistry(skills_dir)
        s = reg.get_skill("deploy-app")
        assert s is not None
        assert s.description == "Deploy the app to production"
        assert s.use_count == 3
        assert s.tags == ["deploy", "ops"]

    def test_get_unknown_skill(self, skills_dir):
        reg = SkillRegistry(skills_dir)
        assert reg.get_skill("nope") is None

    def test_skips_underscore_files(self, skills_dir):
        (skills_dir / "_index.yaml").write_text("ignored")
        reg = SkillRegistry(skills_dir)
        names = {s.name for s in reg.list_skills()}
        assert "_index" not in names

    def test_skips_bad_frontmatter(self, skills_dir):
        (skills_dir / "bad.md").write_text("no frontmatter here")
        reg = SkillRegistry(skills_dir)
        assert reg.get_skill("bad") is None

    def test_writes_index_yaml(self, skills_dir):
        SkillRegistry(skills_dir)
        index_path = skills_dir / "_index.yaml"
        assert index_path.exists()
        data = yaml.safe_load(index_path.read_text())
        names = [s["name"] for s in data["skills"]]
        assert "deploy-app" in names
        assert "run-tests" in names

    def test_l0_index_format(self, skills_dir):
        reg = SkillRegistry(skills_dir)
        index = reg.get_l0_index()
        assert "**deploy-app**" in index
        assert "**run-tests**" in index

    def test_l0_empty(self, tmp_path):
        empty = tmp_path / "empty_skills"
        empty.mkdir()
        reg = SkillRegistry(empty)
        assert "No skills" in reg.get_l0_index()

    def test_reload(self, skills_dir):
        reg = SkillRegistry(skills_dir)
        assert len(reg.list_skills()) == 2
        (skills_dir / "new-skill.md").write_text(SKILL_MD.replace("deploy-app", "new-skill"))
        reg.reload()
        assert len(reg.list_skills()) == 3


# --- Engine ---

class TestSkillEngine:
    def test_l0_index(self, skills_dir):
        engine = SkillEngine(skills_dir)
        index = engine.get_l0_index()
        assert "deploy-app" in index

    def test_l1_content(self, skills_dir):
        engine = SkillEngine(skills_dir)
        content = engine.get_l1_content("deploy-app")
        assert "## Procedure" in content

    def test_l1_unknown(self, skills_dir):
        engine = SkillEngine(skills_dir)
        result = engine.get_l1_content("nonexistent")
        assert "not found" in result.lower()

    def test_l2_reference(self, skills_dir):
        # Create a reference file next to the skill
        (skills_dir / "extra.txt").write_text("reference data")
        engine = SkillEngine(skills_dir)
        content = engine.get_l2_reference("deploy-app", "extra.txt")
        assert content == "reference data"

    def test_l2_missing_ref(self, skills_dir):
        engine = SkillEngine(skills_dir)
        result = engine.get_l2_reference("deploy-app", "nope.txt")
        assert "not found" in result.lower()

    def test_increment_use_count(self, skills_dir):
        engine = SkillEngine(skills_dir)
        engine.increment_use_count("deploy-app")
        # Re-read to verify
        updated = engine.registry.get_skill("deploy-app")
        assert updated.use_count == 4


# --- Generator ---

class FakeGeneratorProvider(ModelProvider):
    """Mock provider that returns canned responses. Supports a sequence of responses."""

    def __init__(self, response_text: str | list[str]):
        if isinstance(response_text, list):
            self._responses = list(response_text)
        else:
            self._responses = [response_text]
        self._call_count = 0

    def chat(self, messages, tools=None, system="", max_tokens=4096):
        idx = min(self._call_count, len(self._responses) - 1)
        text = self._responses[idx]
        self._call_count += 1
        return ModelResponse(content=text, stop_reason="end_turn")

    def name(self) -> str:
        return "fake"


class TestSkillGenerator:
    def test_should_generate_threshold(self):
        gen = SkillGenerator(None, None, None)
        assert gen.should_generate(5) is True
        assert gen.should_generate(10) is True
        assert gen.should_generate(4) is False
        assert gen.should_generate(0) is False

    def test_generate_creates_file(self, skills_dir):
        skill_output = """\
---
name: new-task
description: A newly generated skill
created: "2026-04-21"
refined: "2026-04-21"
use_count: 1
tags: [auto]
---

## Procedure
1. Do the thing
"""
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider(skill_output)
        gen = SkillGenerator(skills_dir, provider, reg)
        path = gen.generate("user: do something\nassistant: done", tool_count=7)
        assert path is not None
        assert path.exists()
        assert "new-task" in path.name

    def test_generate_handles_empty_response(self, skills_dir):
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider("")
        gen = SkillGenerator(skills_dir, provider, reg)
        path = gen.generate("transcript", tool_count=5)
        assert path is None

    def test_generate_handles_no_name(self, skills_dir):
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider("some text without frontmatter")
        gen = SkillGenerator(skills_dir, provider, reg)
        path = gen.generate("transcript", tool_count=5)
        assert path is None


class TestSkillMerging:
    def test_merge_updates_existing_skill(self, skills_dir):
        """When a duplicate skill name is generated, merge into the existing file."""
        # First call returns a skill with existing name "deploy-app" (triggers merge)
        # Second call (merge) returns the refined version
        generation_response = """\
---
name: deploy-app
description: Deploy the app
created: "2026-04-20"
refined: "2026-04-20"
use_count: 3
---

## Procedure
1. same thing
"""
        merged_response = """\
---
name: deploy-app
description: Deploy the app to production with rollback
created: "2026-04-20"
refined: "2026-04-21"
use_count: 4
tags: [deploy, ops]
---

## Procedure
1. Run the deploy script
2. Verify health check
3. Rollback if needed

## Pitfalls
- Check disk space first
"""
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider([generation_response, merged_response])
        gen = SkillGenerator(skills_dir, provider, reg)
        path = gen.generate("user: deploy with rollback\nassistant: done", tool_count=8)

        assert path is not None
        assert path.exists()
        content = path.read_text()
        assert "rollback" in content.lower()
        assert "refined: \"2026-04-21\"" in content

    def test_merge_returns_none_on_empty_response(self, skills_dir):
        """If the merge LLM call returns empty, skip gracefully."""
        generation_response = """\
---
name: deploy-app
description: duplicate
created: "2026-04-20"
refined: "2026-04-20"
use_count: 1
---

## Procedure
1. thing
"""
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider([generation_response, ""])
        gen = SkillGenerator(skills_dir, provider, reg)
        path = gen.generate("transcript", tool_count=5)
        assert path is None

    def test_merge_returns_none_on_bad_frontmatter(self, skills_dir):
        """If the merge response has no valid name, skip."""
        generation_response = """\
---
name: deploy-app
description: duplicate
created: "2026-04-20"
refined: "2026-04-20"
use_count: 1
---

## Procedure
1. thing
"""
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider([generation_response, "no frontmatter here"])
        gen = SkillGenerator(skills_dir, provider, reg)
        path = gen.generate("transcript", tool_count=5)
        assert path is None

    def test_merge_preserves_file_path(self, skills_dir):
        """Merged skill should overwrite the original file, not create a new one."""
        original_path = skills_dir / "deploy-app.md"
        original_content = original_path.read_text()

        generation_response = """\
---
name: deploy-app
description: same
created: "2026-04-20"
refined: "2026-04-20"
use_count: 1
---

## Procedure
1. thing
"""
        merged_response = """\
---
name: deploy-app
description: updated deploy
created: "2026-04-20"
refined: "2026-04-21"
use_count: 4
---

## Procedure
1. Updated step
"""
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider([generation_response, merged_response])
        gen = SkillGenerator(skills_dir, provider, reg)
        path = gen.generate("transcript", tool_count=6)

        assert path == original_path
        assert "Updated step" in path.read_text()

    def test_registry_reloaded_after_merge(self, skills_dir):
        """Registry should reflect the merged content after a merge."""
        generation_response = """\
---
name: deploy-app
description: old
created: "2026-04-20"
refined: "2026-04-20"
use_count: 3
---

## Procedure
1. old step
"""
        merged_response = """\
---
name: deploy-app
description: Deploy with new canary strategy
created: "2026-04-20"
refined: "2026-04-21"
use_count: 4
tags: [deploy, canary]
---

## Procedure
1. Canary deploy
"""
        reg = SkillRegistry(skills_dir)
        provider = FakeGeneratorProvider([generation_response, merged_response])
        gen = SkillGenerator(skills_dir, provider, reg)
        gen.generate("transcript", tool_count=7)

        updated = reg.get_skill("deploy-app")
        assert updated.description == "Deploy with new canary strategy"
        assert updated.use_count == 4
