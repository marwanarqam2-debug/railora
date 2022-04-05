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
FORBIDDEN_PARTS = {"__pycache__", ".venv", "htmlcov", "dist", "build", "node_modules"}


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


class HygieneTests(unittest.TestCase):
    def test_no_internal_or_private_files_are_tracked(self) -> None:
        offenders = []
        for name in tracked_files():
            path = Path(name)
            if (
                path.name in FORBIDDEN_NAMES
                or name.endswith(FORBIDDEN_SUFFIXES)
                or FORBIDDEN_PARTS.intersection(path.parts)
                or path.name.endswith(".egg-info")
            ):
                offenders.append(name)
        self.assertEqual(offenders, [])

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
