"""Diagnostics checklist verdicts for coherence, storage, audit.

The bundle carried the data-quality, storage and audit sections
without judging them in its checklist, so a probe reading only
the verdicts could wave through a corrupted database. These
suites pin each new verdict's pass and fail meaning.
"""

from __future__ import annotations

import unittest

from railora import diagnostics
from railora_fixtures import DAY, ServiceTestCase


def verdict(bundle: dict[str, object], name: str) -> dict[str, object]:
    checks = bundle["checks"]
    assert isinstance(checks, list)
    return next(entry for entry in checks if entry["check"] == name)


class DiagnosticsCheckTests(ServiceTestCase):
    def test_clean_bundle_passes_every_verdict(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        for name in ("data_quality", "storage", "audit_trail"):
            entry = verdict(bundle, name)
            self.assertTrue(entry["ok"], entry)
            self.assertTrue(str(entry["detail"]), entry)
        self.assertIn("0 coherence errors", str(verdict(bundle, "data_quality")["detail"]))

    def test_coherence_error_fails_its_verdict_and_the_bundle(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE sections SET to_code = 'ZZZ' WHERE from_code = 'ALP'")
        bundle = diagnostics.report(self.store, on_date=DAY)
        self.assertFalse(verdict(bundle, "data_quality")["ok"])
        self.assertTrue(bundle["partial"])
        quality = bundle["data_quality"]
        self.assertIsInstance(quality, dict)
        self.assertGreater(int(quality["errors"]), 0)  # type: ignore[arg-type]

    def test_quality_warning_alone_still_passes(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stops SET departure_min = -5 WHERE seq = 1")
        bundle = diagnostics.report(self.store, on_date=DAY)
        self.assertTrue(verdict(bundle, "data_quality")["ok"])
        self.assertIn("1 warnings", str(verdict(bundle, "data_quality")["detail"]))

    def test_storage_verdict_states_size_and_freelist(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        detail = str(verdict(bundle, "storage")["detail"])
        self.assertIn("bytes", detail)
        self.assertIn("freelist", detail)
        self.assertIn("empty tables", detail)

    def test_audit_verdict_counts_without_naming_actors(self) -> None:
        bundle = diagnostics.report(self.store, on_date=DAY)
        detail = str(verdict(bundle, "audit_trail")["detail"])
        self.assertIn("mutations by", detail)
        self.assertNotIn("sam", detail)

    def test_checks_without_sections_keep_the_old_shape(self) -> None:
        # Callers judging only health/tables/export still get the
        # original five verdicts; sections are judged when given.
        bundle = diagnostics.report(self.store, on_date=DAY)
        health = bundle["health"]
        tables = bundle["tables"]
        export = bundle["export"]
        assert isinstance(health, dict) and isinstance(tables, dict)
        assert isinstance(export, dict)
        names = [entry["check"] for entry in diagnostics.checks(health, tables, export)]
        self.assertEqual(names, ["integrity", "schema", "tables", "export_identity", "warnings"])


if __name__ == "__main__":
    unittest.main()
