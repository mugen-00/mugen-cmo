import os
from pathlib import Path

from .base import Tool


class ReadFileTool(Tool):
    name = "read_file"
    description = "Read the contents of a file. Returns the file content as text."

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to the file to read",
                },
                "max_lines": {
                    "type": "integer",
                    "description": "Maximum number of lines to read (default: all)",
                },
            },
            "required": ["path"],
        }

    def execute(self, path: str, max_lines: int | None = None) -> str:
        try:
            p = Path(path).expanduser().resolve()
            text = p.read_text()
            if max_lines:
                lines = text.splitlines()[:max_lines]
                text = "\n".join(lines)
                if len(lines) < len(text.splitlines()):
                    text += f"\n... ({len(text.splitlines())} total lines)"
            return text
        except Exception as e:
            return f"Error: {e}"


class WriteFileTool(Tool):
    name = "write_file"
    description = "Write content to a file. Creates parent directories if needed."

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to the file to write",
                },
                "content": {
                    "type": "string",
                    "description": "Content to write to the file",
                },
            },
            "required": ["path", "content"],
        }

    def execute(self, path: str, content: str) -> str:
        try:
            p = Path(path).expanduser().resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
            return f"Written {len(content)} bytes to {p}"
        except Exception as e:
            return f"Error: {e}"


class ListFilesTool(Tool):
    name = "list_files"
    description = "List files and directories at a given path."

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Directory path to list (default: current directory)",
                },
            },
            "required": [],
        }

    def execute(self, path: str = ".") -> str:
        try:
            p = Path(path).expanduser().resolve()
            if not p.is_dir():
                return f"Error: {p} is not a directory"
            entries = sorted(p.iterdir())
            lines = []
            for entry in entries:
                prefix = "d " if entry.is_dir() else "f "
                size = ""
                if entry.is_file():
                    size = f" ({entry.stat().st_size} bytes)"
                lines.append(f"{prefix}{entry.name}{size}")
            return "\n".join(lines) if lines else "(empty directory)"
        except Exception as e:
            return f"Error: {e}"
