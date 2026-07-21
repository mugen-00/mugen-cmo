import requests

from .base import Tool

MAX_OUTPUT = 10_000


class WebFetchTool(Tool):
    name = "web_fetch"
    description = "Fetch the content of a URL. Returns the response body as text."

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The URL to fetch",
                },
            },
            "required": ["url"],
        }

    def execute(self, url: str) -> str:
        try:
            resp = requests.get(url, timeout=15, headers={"User-Agent": "MugenCMO/0.1"})
            resp.raise_for_status()
            text = resp.text
            if len(text) > MAX_OUTPUT:
                text = text[:MAX_OUTPUT] + "\n... (truncated)"
            return text
        except Exception as e:
            return f"Error: {e}"
