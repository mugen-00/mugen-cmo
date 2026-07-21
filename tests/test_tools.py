import pytest

from cmo.tools.shell import ShellTool
from cmo.tools.file_ops import ReadFileTool, WriteFileTool, ListFilesTool
from cmo.tools.python_exec import PythonExecTool


class TestShellTool:
    def test_basic_command(self):
        tool = ShellTool()
        result = tool.execute(command="echo hello")
        assert "hello" in result

    def test_stderr_included(self):
        tool = ShellTool()
        result = tool.execute(command="echo err >&2")
        assert "err" in result

    def test_nonexistent_command(self):
        tool = ShellTool()
        result = tool.execute(command="nonexistent_command_xyz 2>&1")
        # Should return something (error or exit code), not crash
        assert result

    def test_schema(self):
        tool = ShellTool()
        schema = tool.parameters()
        assert "command" in schema["properties"]


class TestReadFileTool:
    def test_read_file(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("line1\nline2\nline3")
        tool = ReadFileTool()
        result = tool.execute(path=str(f))
        assert "line1" in result
        assert "line3" in result

    def test_read_with_max_lines(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("a\nb\nc\nd\ne")
        tool = ReadFileTool()
        result = tool.execute(path=str(f), max_lines=2)
        assert "a" in result
        assert "b" in result
        assert "e" not in result

    def test_read_nonexistent(self):
        tool = ReadFileTool()
        result = tool.execute(path="/nonexistent/file.txt")
        assert "Error" in result


class TestWriteFileTool:
    def test_write_file(self, tmp_path):
        f = tmp_path / "out.txt"
        tool = WriteFileTool()
        result = tool.execute(path=str(f), content="hello world")
        assert "Written" in result
        assert f.read_text() == "hello world"

    def test_creates_parent_dirs(self, tmp_path):
        f = tmp_path / "sub" / "dir" / "file.txt"
        tool = WriteFileTool()
        tool.execute(path=str(f), content="nested")
        assert f.read_text() == "nested"


class TestListFilesTool:
    def test_list_dir(self, tmp_path):
        (tmp_path / "a.txt").write_text("a")
        (tmp_path / "b.txt").write_text("b")
        (tmp_path / "subdir").mkdir()
        tool = ListFilesTool()
        result = tool.execute(path=str(tmp_path))
        assert "a.txt" in result
        assert "b.txt" in result
        assert "d subdir" in result

    def test_list_empty(self, tmp_path):
        tool = ListFilesTool()
        result = tool.execute(path=str(tmp_path))
        assert "empty" in result.lower()

    def test_list_not_a_dir(self, tmp_path):
        f = tmp_path / "file.txt"
        f.write_text("x")
        tool = ListFilesTool()
        result = tool.execute(path=str(f))
        assert "not a directory" in result


class TestPythonExecTool:
    def test_basic_exec(self):
        tool = PythonExecTool()
        result = tool.execute(code="print(2 + 2)")
        assert "4" in result

    def test_syntax_error(self):
        tool = PythonExecTool()
        result = tool.execute(code="def }")
        assert "SyntaxError" in result or "Error" in result

    def test_multiline(self):
        tool = PythonExecTool()
        result = tool.execute(code="for i in range(3):\n    print(i)")
        assert "0" in result
        assert "2" in result
