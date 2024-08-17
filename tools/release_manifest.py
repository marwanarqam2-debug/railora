#!/usr/bin/env python3
"""Checksum manifest for release artifacts.

The release workflow builds the sdist and wheel, then runs this
over ``dist/`` to write ``SHA256SUMS`` beside them before both
are attached to the GitHub Release. A downloader verifies with
``sha256sum --check SHA256SUMS``; the manifest lists bare file
names only, so it stays valid wherever the artifacts land.
``--check`` re-verifies a manifest against the files beside it
and refuses a missing, extra or altered artifact by name.
"""

from __future__ import annotations

import argparse
import hashlib
import pathlib
import sys

MANIFEST_NAME = "SHA256SUMS"


def digest(path: pathlib.Path) -> str:
    """SHA-256 of one artifact, read in chunks."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def artifacts(directory: pathlib.Path) -> list[pathlib.Path]:
    """Release artifacts in ``directory``, manifest excluded, sorted."""
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and path.name != MANIFEST_NAME
    )


def manifest_text(directory: pathlib.Path) -> str:
    """The manifest body: one ``<digest>  <name>`` line per artifact."""
    return "".join(f"{digest(path)}  {path.name}\n" for path in artifacts(directory))


def write_manifest(directory: pathlib.Path) -> pathlib.Path:
    """Write ``SHA256SUMS`` into ``directory``; refuse an empty dist."""
    if not artifacts(directory):
        raise ValueError(f"no release artifacts in {directory}")
    target = directory / MANIFEST_NAME
    target.write_text(manifest_text(directory), encoding="utf-8")
    return target


def check_manifest(directory: pathlib.Path) -> list[str]:
    """Problems between the manifest and the files beside it."""
    manifest = directory / MANIFEST_NAME
    if not manifest.is_file():
        return [f"{MANIFEST_NAME} is missing"]
    listed: dict[str, str] = {}
    problems: list[str] = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        parts = line.split("  ", 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            problems.append(f"malformed manifest line: {line!r}")
            continue
        listed[parts[1]] = parts[0]
    present = {path.name: path for path in artifacts(directory)}
    for name in sorted(set(listed) - set(present)):
        problems.append(f"{name} is listed but missing")
    for name in sorted(set(present) - set(listed)):
        problems.append(f"{name} is present but not listed")
    for name in sorted(set(listed) & set(present)):
        if digest(present[name]) != listed[name]:
            problems.append(f"{name} digest does not match the manifest")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=pathlib.Path, help="artifact directory, e.g. dist"
    )
    parser.add_argument(
        "--check", action="store_true", help="verify instead of writing"
    )
    args = parser.parse_args(argv)
    if args.check:
        problems = check_manifest(args.directory)
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0
    try:
        target = write_manifest(args.directory)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(target.read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
