"""Release checksum manifest: write, verify, and refusal cases."""

from __future__ import annotations

import hashlib
import importlib.util
import pathlib
import tempfile
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_manifest_tool() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(
        "release_manifest", ROOT / "tools" / "release_manifest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


manifest = load_manifest_tool()


class ReleaseManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dist = pathlib.Path(self.tmp.name)
        (self.dist / "railora-0.73.0.tar.gz").write_bytes(b"sdist-bytes")
        (self.dist / "railora-0.73.0-py3-none-any.whl").write_bytes(b"wheel-bytes")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_manifest_lists_sorted_digests(self) -> None:
        target = manifest.write_manifest(self.dist)
        lines = target.read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            lines,
            [
                f"{hashlib.sha256(b'wheel-bytes').hexdigest()}  railora-0.73.0-py3-none-any.whl",
                f"{hashlib.sha256(b'sdist-bytes').hexdigest()}  railora-0.73.0.tar.gz",
            ],
        )
        self.assertEqual(manifest.check_manifest(self.dist), [])

    def test_altered_artifact_is_named(self) -> None:
        manifest.write_manifest(self.dist)
        (self.dist / "railora-0.73.0.tar.gz").write_bytes(b"tampered")
        self.assertEqual(
            manifest.check_manifest(self.dist),
            ["railora-0.73.0.tar.gz digest does not match the manifest"],
        )

    def test_missing_and_unlisted_artifacts_are_named(self) -> None:
        manifest.write_manifest(self.dist)
        (self.dist / "railora-0.73.0.tar.gz").unlink()
        (self.dist / "extra.txt").write_bytes(b"extra")
        self.assertEqual(
            manifest.check_manifest(self.dist),
            [
                "railora-0.73.0.tar.gz is listed but missing",
                "extra.txt is present but not listed",
            ],
        )

    def test_empty_dist_refuses_and_missing_manifest_reports(self) -> None:
        empty = self.dist / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(ValueError, "no release artifacts"):
            manifest.write_manifest(empty)
        self.assertEqual(manifest.check_manifest(empty), ["SHA256SUMS is missing"])
        self.assertEqual(manifest.main([str(empty)]), 1)
        self.assertEqual(manifest.main(["--check", str(empty)]), 1)

    def test_main_writes_then_checks(self) -> None:
        self.assertEqual(manifest.main([str(self.dist)]), 0)
        self.assertEqual(manifest.main(["--check", str(self.dist)]), 0)

    def test_release_workflow_publishes_with_manifest(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("tools/release_manifest.py dist", workflow)
        self.assertIn("tools/release_manifest.py --check dist", workflow)
        self.assertIn("gh release", workflow)
        self.assertIn("contents: write", workflow)


if __name__ == "__main__":
    unittest.main()
