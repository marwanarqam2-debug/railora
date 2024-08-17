#!/usr/bin/env python3
"""Measure duplicated lines and repeated blocks in the Python sources.

Reports, over non-blank non-comment lines: exact duplicate-line percentage
(raw, and filtered to lines long enough to matter), and the number of
repeated 6-line blocks. ``--check`` fails when a ceiling is exceeded; the
ceilings are ratcheted down to the measured level as duplication falls.
"""

from __future__ import annotations

import argparse
import collections
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SEARCH_DIRS = ("src", "tests", "tools")
BLOCK = 6
# Ratcheted ceilings: lower them when the measured level falls, never raise
# them to make a red gate green.
MAX_FILTERED_DUPLICATE_PCT = 9.67
MAX_REPEATED_BLOCKS = 10


def source_lines() -> list[tuple[pathlib.Path, int, str]]:
    lines: list[tuple[pathlib.Path, int, str]] = []
    for name in SEARCH_DIRS:
        for path in sorted((ROOT / name).rglob("*.py")):
            for number, raw in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            ):
                stripped = raw.strip()
                if stripped and not stripped.startswith("#"):
                    lines.append((path, number, stripped))
    return lines


def measure() -> dict[str, float]:
    lines = source_lines()
    texts = [text for _, _, text in lines]
    counts = collections.Counter(texts)
    duplicate_lines = sum(count - 1 for count in counts.values() if count > 1)

    # Filtered measure: lines long enough to carry logic, excluding
    # language-mandated boilerplate and pure idiom lines (imports, __main__
    # guards, decorators, signatures, context-manager and raise openers)
    # whose repetition is syntax, not duplicated logic.
    def substantive(text: str) -> bool:
        if len(text) < 20:
            return False
        if text.startswith(("import ", "from ", "if __name__", "@", "def ", "class ")):
            return False
        if text.endswith(":") and text.startswith(("with ", "if ", "for ", "while ")):
            return False
        return not (text.startswith("raise ") and text.endswith("("))

    filtered = [text for text in texts if substantive(text)]
    filtered_counts = collections.Counter(filtered)
    filtered_duplicates = sum(
        count - 1 for count in filtered_counts.values() if count > 1
    )
    blocks: collections.Counter[tuple[str, ...]] = collections.Counter()
    by_file: dict[pathlib.Path, list[str]] = collections.defaultdict(list)
    for path, _, text in lines:
        by_file[path].append(text)
    for file_lines in by_file.values():
        for index in range(len(file_lines) - BLOCK + 1):
            blocks[tuple(file_lines[index : index + BLOCK])] += 1
    repeated_blocks = sum(count - 1 for count in blocks.values() if count > 1)
    total = max(len(texts), 1)
    filtered_total = max(len(filtered), 1)
    return {
        "lines": float(len(texts)),
        "duplicate_pct_raw": duplicate_lines / total * 100,
        "duplicate_pct_filtered": filtered_duplicates / filtered_total * 100,
        "repeated_6_line_blocks": float(repeated_blocks),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="fail if a ceiling is exceeded"
    )
    args = parser.parse_args(argv)
    result = measure()
    print(f"non-blank non-comment lines: {int(result['lines'])}")
    print(f"duplicate lines raw: {result['duplicate_pct_raw']:.2f}%")
    print(
        f"duplicate lines filtered (>=20 chars): {result['duplicate_pct_filtered']:.2f}%"
    )
    print(f"repeated 6-line blocks: {int(result['repeated_6_line_blocks'])}")
    if args.check:
        failures = []
        if result["duplicate_pct_filtered"] > MAX_FILTERED_DUPLICATE_PCT:
            failures.append(
                f"filtered duplication {result['duplicate_pct_filtered']:.2f}% exceeds "
                f"ceiling {MAX_FILTERED_DUPLICATE_PCT}%"
            )
        if result["repeated_6_line_blocks"] > MAX_REPEATED_BLOCKS:
            failures.append(
                f"repeated blocks {int(result['repeated_6_line_blocks'])} exceeds "
                f"ceiling {MAX_REPEATED_BLOCKS}"
            )
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        return 1 if failures else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
