"""Workspace resolution: env var > source checkout > cwd workspace > ~/.mugen-cmo."""

from pathlib import Path

import pytest

from cmo import workspace


def _make_seed(tmp_path: Path, monkeypatch) -> Path:
    seed = tmp_path / "seed"
    (seed / "knowledge").mkdir(parents=True)
    (seed / "knowledge" / "canonical-facts.md").write_text("# demo\n")
    (seed / "prompts").mkdir()
    (seed / "prompts" / "cmo_rubric.md").write_text("rubric\n")
    monkeypatch.setattr(workspace, "SEED_DIR", seed)
    return seed


def test_env_var_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("MUGEN_CMO_HOME", str(tmp_path / "custom"))
    assert workspace.resolve_project_root() == (tmp_path / "custom").resolve()


def test_source_checkout_is_used_when_running_from_repo(monkeypatch):
    monkeypatch.delenv("MUGEN_CMO_HOME", raising=False)
    repo = Path(workspace.__file__).resolve().parent.parent
    # This test suite runs from the checkout, which is itself a workspace.
    assert workspace.source_checkout() == repo
    assert workspace.resolve_project_root() == repo


def test_cwd_workspace_beats_default_home(tmp_path, monkeypatch):
    monkeypatch.delenv("MUGEN_CMO_HOME", raising=False)
    monkeypatch.setattr(workspace, "source_checkout", lambda: None)
    ws = tmp_path / "ws"
    (ws / "knowledge").mkdir(parents=True)
    (ws / "knowledge" / "canonical-facts.md").write_text("mine\n")
    monkeypatch.chdir(ws)
    assert workspace.resolve_project_root() == ws


def test_falls_back_to_default_home(tmp_path, monkeypatch):
    monkeypatch.delenv("MUGEN_CMO_HOME", raising=False)
    monkeypatch.setattr(workspace, "source_checkout", lambda: None)
    monkeypatch.chdir(tmp_path)  # empty dir, not a workspace
    assert workspace.resolve_project_root() == workspace.DEFAULT_HOME


def test_ensure_workspace_seeds_and_never_overwrites(tmp_path, monkeypatch):
    _make_seed(tmp_path, monkeypatch)
    root = tmp_path / "home"
    written = workspace.ensure_workspace(root)
    assert (root / "knowledge" / "canonical-facts.md").read_text() == "# demo\n"
    assert (root / "prompts" / "cmo_rubric.md").exists()
    assert len(written) == 2
    for rel in workspace.RUNTIME_DIRS:
        assert (root / rel).is_dir()

    # User edits their brain; a second run leaves it alone and writes nothing.
    (root / "knowledge" / "canonical-facts.md").write_text("mine\n")
    assert workspace.ensure_workspace(root) == []
    assert (root / "knowledge" / "canonical-facts.md").read_text() == "mine\n"


def test_ensure_workspace_without_bundled_seed_only_makes_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "SEED_DIR", tmp_path / "missing")
    root = tmp_path / "home"
    assert workspace.ensure_workspace(root) == []
    assert (root / "drafts" / "x").is_dir()
    assert not (root / "knowledge").exists()


@pytest.mark.parametrize("has_marker", [True, False])
def test_is_workspace(tmp_path, has_marker):
    if has_marker:
        (tmp_path / "knowledge").mkdir()
        (tmp_path / "knowledge" / "canonical-facts.md").write_text("x")
    assert workspace.is_workspace(tmp_path) is has_marker
