from cmo.agent.tool_router import ToolRouter
from cmo.tools.base import Tool


class EchoTool(Tool):
    @property
    def name(self) -> str:
        return "echo"

    @property
    def description(self) -> str:
        return "Echoes input back"

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        }

    def execute(self, *, text: str) -> str:
        return text


class BrokenTool(Tool):
    @property
    def name(self) -> str:
        return "broken"

    @property
    def description(self) -> str:
        return "Always raises"

    def parameters(self) -> dict:
        return {"type": "object", "properties": {}}

    def execute(self, **kwargs) -> str:
        raise RuntimeError("boom")


class TestToolRouter:
    def test_register_and_list_schemas(self):
        router = ToolRouter()
        router.register(EchoTool())
        schemas = router.get_tool_schemas()
        assert len(schemas) == 1
        assert schemas[0]["name"] == "echo"
        assert schemas[0]["input_schema"]["required"] == ["text"]

    def test_execute_known_tool(self):
        router = ToolRouter()
        router.register(EchoTool())
        result = router.execute("echo", {"text": "hello"})
        assert result == "hello"

    def test_execute_unknown_tool(self):
        router = ToolRouter()
        result = router.execute("nope", {})
        assert "unknown tool" in result

    def test_execute_catches_exceptions(self):
        router = ToolRouter()
        router.register(BrokenTool())
        result = router.execute("broken", {})
        assert "Error executing broken" in result
        assert "boom" in result

    def test_empty_router(self):
        router = ToolRouter()
        assert router.get_tool_schemas() == []

    def test_multiple_tools(self):
        router = ToolRouter()
        router.register(EchoTool())
        router.register(BrokenTool())
        assert len(router.get_tool_schemas()) == 2
        assert {s["name"] for s in router.get_tool_schemas()} == {"echo", "broken"}
