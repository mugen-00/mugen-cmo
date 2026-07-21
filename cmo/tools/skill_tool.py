from cmo.skills.engine import SkillEngine
from cmo.tools.base import Tool


class LoadSkillTool(Tool):
    name = "load_skill"
    description = "Load the full content of a learned skill by name. Use this when a task matches a skill from the Available Skills list in your system prompt."

    def __init__(self, engine: SkillEngine):
        self.engine = engine

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "skill_name": {
                    "type": "string",
                    "description": "Name of the skill to load",
                },
            },
            "required": ["skill_name"],
        }

    def execute(self, skill_name: str) -> str:
        content = self.engine.get_l1_content(skill_name)
        self.engine.increment_use_count(skill_name)
        return content
