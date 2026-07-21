import subprocess
import tempfile

from .base import Tool

MAX_OUTPUT = 10_000


class PythonExecTool(Tool):
    name = "python_exec"
    description = "Execute a Python code snippet and return its output."

    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python code to execute",
                }
            },
            "required": ["code"],
        }

    def execute(self, code: str) -> str:
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".py", delete=False
            ) as f:
                f.write(code)
                f.flush()
                result = subprocess.run(
                    ["python3", f.name],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            output = result.stdout
            if result.stderr:
                output += f"\nSTDERR:\n{result.stderr}"
            if not output.strip():
                output = f"(exited with code {result.returncode})"
            if len(output) > MAX_OUTPUT:
                output = output[:MAX_OUTPUT] + "\n... (truncated)"
            return output
        except subprocess.TimeoutExpired:
            return "Error: execution timed out after 30 seconds"
        except Exception as e:
            return f"Error: {e}"
