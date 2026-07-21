import pytest

from cmo.agent.context import ContextBuilder
from cmo.skills.engine import SkillEngine

SKILL_MD = """\
---
name: test-skill
description: A test skill
created: "2026-04-20"
refined: "2026-04-20"
use_count: 0
---

## Procedure
1. Test
"""


@pytest.fixture
def skill_engine(tmp_path):
    d = tmp_path / "skills"
    d.mkdir()
    (d / "test-skill.md").write_text(SKILL_MD)
    return SkillEngine(d)


class TestContextBuilder:
    def test_default_prompt(self):
        builder = ContextBuilder()
        prompt = builder.build_system_prompt()
        assert "mugen-cmo" in prompt
        assert "No skills learned yet." in prompt
        assert "No relevant past context." in prompt

    def test_with_memory_context(self):
        builder = ContextBuilder()
        prompt = builder.build_system_prompt(memory_context="User likes Python")
        assert "User likes Python" in prompt

    def test_with_explicit_skills_index(self):
        builder = ContextBuilder()
        prompt = builder.build_system_prompt(skills_index="- **deploy**: ship it")
        assert "**deploy**" in prompt

    def test_with_skill_engine(self, skill_engine):
        builder = ContextBuilder(skill_engine=skill_engine)
        prompt = builder.build_system_prompt()
        assert "test-skill" in prompt

    def test_skill_engine_overridden_by_explicit(self, skill_engine):
        builder = ContextBuilder(skill_engine=skill_engine)
        prompt = builder.build_system_prompt(skills_index="custom index")
        assert "custom index" in prompt
        assert "test-skill" not in prompt
