from cmo.memory.store import MemoryStore
from cmo.tools.base import Tool


class MemorySearchTool(Tool):
    name = "memory_search"
    description = "Search past conversation sessions for relevant context. Use this when the user references something from a previous conversation."

    def __init__(self, store: MemoryStore):
        self.store = store

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query to find relevant past conversations",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results to return (default: 5)",
                },
            },
            "required": ["query"],
        }

    def execute(self, query: str, limit: int = 5) -> str:
        hits = self.store.recall(query, limit=limit)
        if not hits:
            return "No relevant past conversations found."
        lines = []
        for h in hits:
            summary = f" (session: {h.session_summary})" if h.session_summary else ""
            lines.append(f"[{h.session_date}] {h.role}: {h.content[:200]}{summary}")
        return "\n\n".join(lines)
