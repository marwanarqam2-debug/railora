"""Tracked-tree hygiene: no internal notes, secrets or build artifacts."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    "JOURNAL.md",
    ".env",
    ".coverage",
}
FORBIDDEN_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".log", ".pyc", ".pem", ".key")
FORBIDDEN_PARTS = {
    "__pycache__",
    ".venv",
    "htmlcov",
    "dist",
    "build",
    "node_modules",
    ".ruff_cache",
    ".mypy_cache",
    ".pytest_cache",
}


def tracked_files() -> list[str]:
    result = subprocess.run(
        [shutil.which("git") or "git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:  # exported tree without .git: walk instead
        return [
            str(path.relative_to(ROOT))
            for path in ROOT.rglob("*")
            if path.is_file() and ".git" not in path.parts
        ]
    return [line for line in result.stdout.splitlines() if line]


def is_forbidden(name: str) -> bool:
    """Whether a tracked path is an internal note, secret or artifact.

    An ``*.egg-info`` directory is caught by any path part, not just
    the file name: its contents (``PKG-INFO`` and friends) are the
    artifacts that actually get committed by accident.
    """
    path = Path(name)
    return (
        path.name in FORBIDDEN_NAMES
        or name.endswith(FORBIDDEN_SUFFIXES)
        or bool(FORBIDDEN_PARTS.intersection(path.parts))
        or any(part.endswith(".egg-info") for part in path.parts)
    )


class HygieneTests(unittest.TestCase):
    def test_no_internal_or_private_files_are_tracked(self) -> None:
        offenders = [name for name in tracked_files() if is_forbidden(name)]
        self.assertEqual(offenders, [])

    def test_artifact_directories_are_forbidden_by_part(self) -> None:
        for name in (
            "src/railora.egg-info/PKG-INFO",
            "railora.egg-info/SOURCES.txt",
            ".ruff_cache/0.1/cache",
            ".mypy_cache/3.12/module.json",
            ".pytest_cache/v/cache/lastfailed",
        ):
            self.assertTrue(is_forbidden(name), name)
        self.assertFalse(is_forbidden("src/railora/signalling.py"))

    def test_gitignore_covers_the_required_patterns(self) -> None:
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for pattern in (
            ".env",
            "*.log",
            "__pycache__/",
            ".pytest_cache/",
            ".ruff_cache/",
            ".mypy_cache/",
            ".coverage",
            "htmlcov/",
            "dist/",
            "build/",
            "*.egg-info/",
            ".venv/",
            "node_modules/",
            ".DS_Store",
        ):
            self.assertIn(pattern, ignore)


if __name__ == "__main__":
    unittest.main()
