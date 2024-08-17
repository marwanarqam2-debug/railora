"""Unit components: derived mileage, life limits, replacement."""

from __future__ import annotations

import unittest
from typing import Any

from railora import component_reports, components
from railora_fixtures import DAY, ServiceTestCase


class UnitComponentTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_dmu()
        self.assign_unit()

    def install(self, serial: str = "ENG-1", **kwargs: Any) -> dict[str, object]:
        options: dict[str, Any] = {"installed_on": "2026-12-20", "life_km": 100}
        options.update(kwargs)
        return components.install_component(
            self.store, "sam", "DMU1", "engine", serial, **options
        )

    def view(self, installed: dict[str, object]) -> dict[str, object]:
        component = components.get_component(self.store, int(installed["id"]))  # type: ignore[arg-type]
        return components.component_view(self.store, component, on_date=DAY)

    def test_install_requires_life_limit_and_unique_serial(self) -> None:
        with self.assert_error("validation_error"):
            components.install_component(
                self.store, "sam", "DMU1", "engine", "ENG-0", installed_on="2026-12-20"
            )
        installed = self.install()
        self.assertEqual(installed["health"], "ok")
        with self.assert_error("component_serial_installed"):
            self.install()

    def test_worked_km_derived_from_formation_services(self) -> None:
        # IC1 ALP-BRK-CRD: sections 18.4km + 12km in the fixture network.
        installed = self.install(life_km=1000)
        view = components.component_view(
            self.store,
            components.get_component(self.store, int(installed["id"])),
            on_date=DAY,  # type: ignore[arg-type]
        )
        self.assertEqual(view["worked_km"], 30)
        self.assertEqual(view["remaining_km"], 970)
        self.assertEqual(view["age_days"], 4)

    def test_overdue_and_due_soon_health(self) -> None:
        overdue = self.install(serial="ENG-OLD", life_km=20)
        self.assertEqual(
            components.component_view(
                self.store,
                components.get_component(self.store, int(overdue["id"])),
                on_date=DAY,  # type: ignore[arg-type]
            )["health"],
            "overdue",
        )
        due = component_reports.components_due(self.store, DAY)
        self.assertEqual(due["overdue"], 1)
        self.assertTrue(due["partial"])

    def test_calendar_life_inspection_extension_and_horizon(self) -> None:
        installed = self.install(serial="BAT-1", life_km=None, life_days=30)
        component_id = int(installed["id"])  # type: ignore[arg-type]
        inspected = components.inspect_component(
            self.store, "pat", component_id, inspected_on=DAY, extend_days=60
        )
        self.assertEqual(inspected["life_days"], 90)
        horizon = component_reports.expiry_horizon(self.store, DAY, within_days=120)
        self.assertEqual(horizon["expiring"], 1)
        self.assertEqual(horizon["entries"][0]["expires_on"], "2027-03-20")  # type: ignore[index]

    def test_remove_freezes_and_replace_installs_successor(self) -> None:
        installed = self.install()
        component_id = int(installed["id"])  # type: ignore[arg-type]
        successor = components.replace_component(
            self.store, "pat", component_id, "ENG-2", on_date=DAY
        )
        self.assertEqual(successor["serial"], "ENG-2")
        self.assertEqual(successor["life_km"], 100)
        removed = components.get_component(self.store, component_id)
        self.assertEqual(removed.status, "removed")
        with self.assert_error("component_removed"):
            components.remove_component(
                self.store, "pat", component_id, removed_on="2026-12-25"
            )
        listed = components.list_components(self.store, unit_code="DMU1", on_date=DAY)
        self.assertEqual(len(listed), 2)

    def test_report_groups_by_kind_and_health(self) -> None:
        self.install()
        self.install(serial="BRK-1", life_km=20)
        report = component_reports.component_report(self.store, DAY)
        self.assertEqual(report["installed"], 2)
        self.assertEqual(report["overdue"], 1)
        self.assertTrue(report["partial"])
        summary = component_reports.unit_component_summary(
            self.store, "DMU1", on_date=DAY
        )
        self.assertEqual(summary["installed"], 2)
        self.assertEqual(summary["worst_health"], "overdue")


if __name__ == "__main__":
    unittest.main()
