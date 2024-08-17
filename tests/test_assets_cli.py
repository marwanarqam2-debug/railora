"""Asset dispatch through the CLI: register to restriction.

Infrastructure assets had domain coverage but no suite driving
their own dispatch table, where money strings become cents and
section pairs travel together. These tests register a rail asset
through the CLI, inspect it, raise and complete work on it,
restrict its section, then renew and retire it.
"""

from __future__ import annotations

from railora_fixtures import DAY, ServiceTestCase


class AssetsCliTests(ServiceTestCase):
    def register_rail(self, code: str = "RAIL9") -> dict[str, object]:
        return self.cli_ok(
            "asset",
            "add",
            code,
            "--kind",
            "rail",
            "--name",
            f"Running rail {code}",
            "--installed",
            "2008-06-15",
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
            "--condition",
            "fair",
            "--life-years",
            "40",
            "--interval-days",
            "180",
            "--renewal-cost",
            "125000.50",
        )

    def inspect_poor(self, findings: str) -> dict[str, object]:
        return self.cli_ok(
            "asset",
            "inspect",
            "RAIL9",
            "--on",
            DAY,
            "--inspector",
            "ivy",
            "--condition",
            "poor",
            "--severity",
            "major",
            "--findings",
            findings,
        )

    def setUp(self) -> None:
        super().setUp()
        self.registered = self.register_rail()

    def test_register_list_show_and_plans(self) -> None:
        added = self.registered
        assert added["code"] == "RAIL9" and added["kind"] == "rail"
        assert added["renewal_cost_cents"] == 12500050
        listed = self.cli_list("asset", "list", "--kind", "rail", "--condition", "fair")
        assert [row["code"] for row in listed] == ["RAIL9"]
        shown = self.cli_ok("asset", "show", "RAIL9", "--on", DAY)
        assert "RAIL9" in str(shown)
        inspection_plan = self.cli_ok(
            "asset", "inspection-plan", "--on", DAY, "--horizon-days", "365"
        )
        assert "RAIL9" in str(inspection_plan)
        renewal_plan = self.cli_ok(
            "asset", "renewal-plan", "--on", DAY, "--horizon-days", "3650"
        )
        assert isinstance(renewal_plan, dict) and renewal_plan

    def test_inspect_and_inspection_history(self) -> None:
        recorded = self.inspect_poor("head wear beyond tolerance near Brookfield")
        assert "RAIL9" in str(recorded)
        history = self.cli_list("asset", "inspections", "--asset", "RAIL9")
        assert len(history) == 1 and history[0]["inspector"] == "ivy"
        shown = self.cli_ok("asset", "show", "RAIL9", "--on", DAY)
        assert "head wear" in str(shown)

    def test_work_order_raise_list_complete_and_cancel(self) -> None:
        raised = self.cli_ok(
            "asset",
            "work-add",
            "RAIL9",
            "--title",
            "Replace worn rail length",
            "--severity",
            "major",
            "--due",
            "2027-01-20",
            "--estimate",
            "42000.75",
        )
        assert (
            raised["asset_code"] == "RAIL9"
            and raised["estimated_cost_cents"] == 4200075
        )
        reference = str(raised["reference"])
        listed = self.cli_list(
            "asset", "work-list", "--asset", "RAIL9", "--status", "open"
        )
        assert [row["reference"] for row in listed] == [reference]
        completed = self.cli_ok(
            "asset",
            "work-complete",
            reference,
            "--on",
            "2027-01-18",
            "--note",
            "rail length swapped under possession",
            "--condition",
            "good",
        )
        assert completed["status"] == "completed"
        second = self.cli_ok(
            "asset",
            "work-add",
            "RAIL9",
            "--title",
            "Grind rail head profile",
            "--severity",
            "minor",
            "--due",
            "2027-03-01",
            "--estimate",
            "3000",
        )
        cancelled = self.cli_ok(
            "asset",
            "work-cancel",
            str(second["reference"]),
            "--note",
            "deferred to spring",
        )
        assert cancelled["status"] == "cancelled"

    def test_restriction_speed_limit_and_lift(self) -> None:
        self.inspect_poor("gauge widening measured at the Brookfield end")
        imposed = self.cli_ok(
            "asset",
            "restrict",
            "RAIL9",
            "--limit-kmh",
            "40",
            "--on",
            DAY,
            "--expires",
            "2027-01-31",
            "--reason",
            "worn rail head near Brookfield",
        )
        assert imposed["limit_kmh"] == 40 and imposed["status"] == "active"
        active = self.cli_list(
            "asset",
            "restrictions",
            "--status",
            "active",
            "--on",
            DAY,
            "--section-from",
            "ALP",
            "--section-to",
            "BRK",
        )
        assert [row["reference"] for row in active] == [imposed["reference"]]
        speed = self.cli_ok("asset", "speed", "ALP", "BRK", "--on", DAY)
        assert "40" in str(speed)
        _status, lifted = self.run_cli(
            "asset",
            "restriction-lift",
            str(imposed["reference"]),
            "--on",
            "2027-01-10",
            "--note",
            "rail replaced and gauged",
            actor="jo",
        )
        assert lifted["status"] == "lifted"

    def test_renew_and_retire(self) -> None:
        # RAIL9 from setUp is renewed and retired below
        renewed = self.cli_ok(
            "asset",
            "renew",
            "RAIL9",
            "--on",
            DAY,
            "--condition",
            "good",
            "--renewal-cost",
            "98000",
        )
        assert renewed["condition_grade"] == "good"
        retired = self.cli_ok("asset", "retire", "RAIL9")
        assert retired["status"] == "retired"
        active = self.cli_list("asset", "list", "--status", "active")
        assert "RAIL9" not in {row["code"] for row in active}
