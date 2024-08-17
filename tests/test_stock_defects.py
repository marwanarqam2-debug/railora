"""Unit defects: severity gates assignment and readiness."""

from __future__ import annotations

from railora import defects, stock
from railora_fixtures import ServiceTestCase


class StockDefectTests(ServiceTestCase):
    def test_major_defect_blocks_assignment_until_resolved(self) -> None:
        self.add_dmu()
        defect = self.report_defect("major", "brake wear")
        with self.assert_error("unit_defect_open"):
            self.assign_unit()
        resolved = defects.resolve_defect(
            self.store, "pat", defect.id, resolution="pads replaced"
        )
        self.assertEqual(resolved.status, "resolved")
        self.assertEqual([unit.code for unit in self.assign_unit()], ["DMU1"])
        with self.assert_error("illegal_transition"):
            defects.resolve_defect(self.store, "pat", defect.id, resolution="again")

    def test_minor_defect_is_advisory_in_readiness(self) -> None:
        self.add_dmu()
        self.assign_unit()
        self.report_defect("minor", "cab light")
        advisory_report = self.ic1_readiness()
        self.assertEqual(len(advisory_report["open_defects"]), 1)  # type: ignore[arg-type]
        self.assertFalse(any("defect" in item for item in advisory_report["missing"]))  # type: ignore[union-attr]
        self.report_defect("critical", "axle crack")
        advisory_report = self.ic1_readiness()
        self.assertIn("open critical defect: DMU1", advisory_report["missing"])  # type: ignore[operator]

    def test_withdrawn_unit_and_bad_severity_refused(self) -> None:
        self.add_dmu()
        stock.set_unit_status(self.store, "sam", "DMU1", "withdrawn")
        with self.assert_error("unit_withdrawn"):
            self.report_defect("minor", "x")
        with self.assert_error("validation_error"):
            self.report_defect("huge", "x")

    def test_defect_report_counts_open_blocking(self) -> None:
        self.add_dmu()
        self.report_defect("critical", "axle")
        self.report_defect("minor", "light")
        report = defects.defect_report(self.store, "2020-01-01", "2030-01-01")
        self.assertEqual(report["defects"], 2)
        self.assertEqual(report["open_blocking"], 1)
        self.assertEqual(len(defects.list_defects(self.store, status="open")), 2)

    def test_stale_defects_age_and_blocking_order(self) -> None:
        self.add_dmu()
        self.report_defect("minor", "light")
        self.report_defect("major", "brakes")
        fresh = defects.stale_defects(self.store, "2020-01-01", min_age_days=7)
        self.assertEqual(fresh["stale_count"], 0)
        later = defects.stale_defects(self.store, "2030-01-01", min_age_days=7)
        self.assertEqual(later["stale_count"], 2)
        self.assertEqual(later["blocking_count"], 1)
        stale = later["stale"]
        self.assertEqual(stale[0]["severity"], "major")  # type: ignore[index]
        self.assertGreater(stale[0]["age_days"], 365)  # type: ignore[index]
