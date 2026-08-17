"""Where the brain lives.

mugen-cmo reads its brain (knowledge/, prompts/, skills/) and writes its data
(data/, drafts/) under one project root. That root is, in order:

1. $MUGEN_CMO_HOME if set.
2. The git checkout itself, when running from source (pyproject.toml and
   knowledge/canonical-facts.md sit next to the cmo/ package).
3. The current directory, if it is already an initialized workspace.
4. ~/.mugen-cmo, created and seeded with the demo founder on first run.

Installed copies (pip/uvx) ship the demo brain inside the package as
cmo/_seed/; ensure_workspace() copies it into the root without ever
overwriting a file that already exists, so your edits are safe.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
SEED_DIR = PACKAGE_DIR / "_seed"
DEFAULT_HOME = Path.home() / ".mugen-cmo"

# The one file whose presence means "this directory is a workspace".
MARKER = Path("knowledge") / "canonical-facts.md"

# Empty directories the tool writes into; created on seed so first commands
# do not trip over a missing parent.
RUNTIME_DIRS = (
    "data/intel",
    "data/competitors",
    "data/inbox",
    "data/analytics",
    "data/kills/specs",
    "data/kills/logs",
    "data/video/queue",
    "drafts/x",
    "drafts/linkedin",
)


def is_workspace(path: Path) -> bool:
    return (path / MARKER).is_file()


def source_checkout() -> Path | None:
    """The repo root when running from a git checkout, else None."""
    root = PACKAGE_DIR.parent
    if (root / "pyproject.toml").is_file() and is_workspace(root):
        return root
    return None


def resolve_project_root() -> Path:
    env = os.environ.get("MUGEN_CMO_HOME")
    if env:
        return Path(env).expanduser().resolve()
    checkout = source_checkout()
    if checkout is not None:
        return checkout
    cwd = Path.cwd()
    if is_workspace(cwd):
        return cwd
    return DEFAULT_HOME


def ensure_workspace(root: Path) -> list[Path]:
    """Seed `root` with the demo brain if it is not a workspace yet.

    Returns the list of files written (empty when nothing was needed).
    Never overwrites: a file that already exists under `root` is left alone.
    """
    written: list[Path] = []
    if not SEED_DIR.is_dir():
        # Running from source without a bundled seed: the checkout is the seed.
        for rel in RUNTIME_DIRS:
            (root / rel).mkdir(parents=True, exist_ok=True)
        return written
    for src in sorted(SEED_DIR.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(SEED_DIR)
        dst = root / rel
        if dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        written.append(dst)
    for rel in RUNTIME_DIRS:
        (root / rel).mkdir(parents=True, exist_ok=True)
    return written
