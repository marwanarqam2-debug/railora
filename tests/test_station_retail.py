"""Station retail: units, tenants, leases, rent billing and deposits."""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from railora import (
    invoicing,
    invoicing_payments,
    lease_billing,
    lease_lifecycle,
    leases,
    network,
    retail,
    retail_reports,
)
from railora.cli import main
from railora.migrations import MIGRATIONS
from railora.store import Store
from railora_fixtures import RailoraTestCase, build_network


class RetailTestCase(RailoraTestCase):
    def setUp(self) -> None:
        super().setUp()
        build_network(self.store)
        retail.add_unit(
            self.store, "sam", "ALP", "U1", "cafe", "Platform Cafe", area_sqm=80
        )
        retail.add_unit(
            self.store, "sam", "ALP", "U2", "kiosk", "News Kiosk", area_sqm=20
        )
        retail.add_tenant(
            self.store, "sam", "ACME", "Acme Retail", contact="ops@acme.example"
        )

    def lease(self, **overrides: object) -> leases.RetailLease:
        terms: dict[str, object] = {
            "starts_on": "2027-01-01",
            "ends_on": "2029-12-31",
            "rent_cents_monthly": 120000,
            "escalation_percent": 10,
            "deposit_cents": 360000,
            "break_on": "2028-12-31",
            "notice_days": 90,
        }
        terms.update(overrides)
        return self.lease_at("ALP", "U1", "ACME", **terms)

    def lease_at(
        self, station: str, unit: str, tenant: str, **terms: object
    ) -> leases.RetailLease:
        return leases.create_lease(
            self.store,
            "sam",
            station,
            unit,
            tenant,
            **terms,  # type: ignore[arg-type]
        )

    def bill(
        self,
        lease: leases.RetailLease,
        period: str = "2027-01",
        issued_on: str = "2027-01-01",
    ) -> invoicing.FreightInvoice:
        return lease_billing.invoice_rent(
            self.store, "sam", lease.reference, period=period, issued_on=issued_on
        )

    def break_lease(self, lease: leases.RetailLease) -> leases.RetailLease:
        return lease_lifecycle.terminate_lease(
            self.store,
            "sam",
            lease.reference,
            on_date="2028-12-31",
            notice_on="2028-09-01",
            reason="break exercised",
        )

    def apply(
        self,
        lease: leases.RetailLease,
        invoice: invoicing.FreightInvoice,
        actor: str,
        amount: int,
    ) -> leases.RetailLease:
        return lease_billing.apply_deposit(
            self.store,
            actor,
            lease.reference,
            invoice.reference,
            amount_cents=amount,
            on_date="2027-02-01",
        )


class UnitAndTenantTests(RetailTestCase):
    def test_unit_lifecycle_and_filters(self) -> None:
        unit = retail.get_unit(self.store, "ALP", "U1")
        self.assertEqual(
            (unit.kind, unit.area_sqm, unit.status), ("cafe", 80, "available")
        )
        with self.assert_error("retail_unit_exists"):
            retail.add_unit(
                self.store, "sam", "ALP", "U1", "shop", "Again", area_sqm=10
            )
        with self.assert_error("retail_unit_not_found"):
            retail.get_unit(self.store, "ALP", "U9")
        closed = retail.transition_unit(self.store, "sam", "ALP", "U2", "maintenance")
        self.assertEqual(closed.status, "maintenance")
        self.assertEqual(
            [u.code for u in retail.list_units(self.store, status="available")], ["U1"]
        )
        self.assertEqual(
            len(retail.list_units(self.store, station_code="ALP", kind="kiosk")), 1
        )

    def test_tenant_registers_billing_customer_and_suspension(self) -> None:
        billing = retail.tenant_billing(self.store, "ACME")
        customer = billing["billing_customer"]
        self.assertEqual(
            customer["credit_limit_cents"], retail.DEFAULT_CREDIT_LIMIT_CENTS
        )  # type: ignore[index]
        with self.assert_error("retail_tenant_exists"):
            retail.add_tenant(self.store, "sam", "ACME", "Acme Again")
        retail.set_tenant_status(self.store, "sam", "ACME", "suspended")
        with self.assert_error("retail_tenant_status_unchanged"):
            retail.set_tenant_status(self.store, "sam", "ACME", "suspended")
        with self.assert_error("retail_tenant_suspended"):
            self.lease()
        retail.set_tenant_status(self.store, "sam", "ACME", "active")
        self.assertEqual([t.code for t in retail.list_tenants(self.store)], ["ACME"])

    def test_tenant_reuses_existing_freight_customer(self) -> None:
        invoicing.add_customer(
            self.store,
            "sam",
            "GLOBEX",
            "Globex Freight",
            credit_limit_cents=5000,
            terms_days=7,
        )
        retail.add_tenant(
            self.store, "sam", "GLOBEX", "Globex Retail", credit_limit_cents=999999
        )
        customer = invoicing.get_customer(self.store, "GLOBEX")
        self.assertEqual((customer.credit_limit_cents, customer.terms_days), (5000, 7))


class LeaseRuleTests(RetailTestCase):
    def test_overlap_refused_but_adjacent_term_allowed(self) -> None:
        first = self.lease()
        self.assertEqual(first.deposit_held_cents, 360000)
        with self.assert_error("lease_overlap"):
            self.lease(starts_on="2029-06-01", ends_on="2031-05-31", break_on=None)
        adjacent = self.lease(
            starts_on="2030-01-01", ends_on="2032-12-31", break_on=None, deposit_cents=0
        )
        self.assertEqual(adjacent.starts_on, "2030-01-01")
        self.assertEqual(len(leases.list_leases(self.store, station_code="ALP")), 2)

    def test_unit_must_be_available_and_station_open(self) -> None:
        retail.transition_unit(self.store, "sam", "ALP", "U2", "closed")
        with self.assert_error("retail_unit_not_available"):
            self.lease_at(
                "ALP",
                "U2",
                "ACME",
                starts_on="2027-01-01",
                ends_on="2028-12-31",
                rent_cents_monthly=50000,
            )
        network.add_station(
            self.store,
            "sam",
            "NEW",
            "New Town",
            platforms=2,
            zone=3,
            opened_on="2028-06-01",
        )
        retail.add_unit(
            self.store, "sam", "NEW", "U1", "shop", "Future Shop", area_sqm=40
        )
        with self.assert_error("station_not_open"):
            self.lease_at(
                "NEW",
                "U1",
                "ACME",
                starts_on="2027-01-01",
                ends_on="2029-12-31",
                rent_cents_monthly=50000,
            )

    def test_let_unit_cannot_be_withdrawn(self) -> None:
        self.lease()
        with self.assert_error("retail_unit_let"):
            retail.transition_unit(self.store, "sam", "ALP", "U1", "maintenance")
        gap = retail.transition_unit(
            self.store, "sam", "ALP", "U1", "maintenance", on_date="2030-02-01"
        )
        self.assertEqual(gap.status, "maintenance")

    def test_termination_needs_break_and_notice(self) -> None:
        cafe_lease = self.lease()
        with self.assert_error("lease_break_not_reached"):
            lease_lifecycle.terminate_lease(
                self.store,
                "sam",
                cafe_lease.reference,
                on_date="2028-06-30",
                notice_on="2028-01-01",
                reason="tenant leaving",
            )
        with self.assert_error("lease_notice_short"):
            lease_lifecycle.terminate_lease(
                self.store,
                "sam",
                cafe_lease.reference,
                on_date="2028-12-31",
                notice_on="2028-12-01",
                reason="tenant leaving",
            )
        ended = self.break_lease(cafe_lease)
        self.assertEqual(
            (ended.status, ended.effective_end), ("terminated", "2028-12-31")
        )
        successor = self.lease(
            starts_on="2029-01-01", ends_on="2030-12-31", break_on=None, deposit_cents=0
        )
        self.assertEqual(successor.tenant_code, "ACME")

    def test_expire_and_renew_with_escalated_rent(self) -> None:
        term_lease = self.lease()
        with self.assert_error("lease_not_expired"):
            lease_lifecycle.expire_lease(
                self.store, "sam", term_lease.reference, on_date="2029-06-01"
            )
        renewed = lease_lifecycle.renew_lease(
            self.store,
            "sam",
            term_lease.reference,
            ends_on="2032-12-31",
            deposit_cents=100000,
        )
        self.assertEqual(renewed.starts_on, "2030-01-01")
        # Three anniversaries of 10% escalation on 1200.00 by renewal.
        self.assertEqual(renewed.rent_cents_monthly, 159720)
        self.assertEqual(renewed.deposit_held_cents, 100000)
        expired = lease_lifecycle.expire_lease(
            self.store, "sam", term_lease.reference, on_date="2030-01-02"
        )
        self.assertEqual((expired.status, expired.ended_on), ("ended", "2029-12-31"))
        with self.assert_error("lease_not_active"):
            lease_lifecycle.renew_lease(
                self.store, "sam", term_lease.reference, ends_on="2035-12-31"
            )


class RentBillingTests(RetailTestCase):
    def test_rent_invoice_escalates_and_period_bills_once(self) -> None:
        expiring_lease = self.lease()
        first = lease_billing.invoice_rent(
            self.store,
            "sam",
            expiring_lease.reference,
            period="2027-01",
            issued_on="2027-01-01",
        )
        self.assertEqual(
            (first.status, first.total_cents, first.due_on),
            ("issued", 120000, "2027-01-15"),
        )
        detail = invoicing.invoice_detail(self.store, first.reference)
        self.assertEqual(detail["lines"][0]["lease"], expiring_lease.reference)  # type: ignore[index]
        self.assertEqual(detail["lines"][0]["rent_period"], "2027-01")  # type: ignore[index]
        with self.assert_error("rent_period_invoiced"):
            lease_billing.invoice_rent(
                self.store, "sam", expiring_lease.reference, period="2027-01"
            )
        second_year = lease_billing.invoice_rent(
            self.store,
            "sam",
            expiring_lease.reference,
            period="2028-01",
            issued_on="2028-01-01",
        )
        self.assertEqual(second_year.total_cents, 132000)
        with self.assert_error("rent_period_outside_term"):
            lease_billing.invoice_rent(
                self.store, "sam", expiring_lease.reference, period="2030-02"
            )

    def test_voided_rent_invoice_releases_period_and_credit_limit_gates(self) -> None:
        billed_lease = self.lease()
        invoice = lease_billing.invoice_rent(
            self.store,
            "sam",
            billed_lease.reference,
            period="2027-03",
            issued_on="2027-03-01",
        )
        invoicing_payments.void_invoice(
            self.store, "pat", invoice.reference, reason="wrong period"
        )
        rebilled = lease_billing.invoice_rent(
            self.store,
            "sam",
            billed_lease.reference,
            period="2027-03",
            issued_on="2027-03-02",
        )
        self.assertNotEqual(rebilled.reference, invoice.reference)
        retail.add_tenant(
            self.store,
            "sam",
            "TINY",
            "Tiny Trader",
            credit_limit_cents=1000,
            terms_days=14,
        )
        small = self.lease_at(
            "ALP",
            "U2",
            "TINY",
            starts_on="2027-01-01",
            ends_on="2027-12-31",
            rent_cents_monthly=50000,
        )
        with self.assert_error("credit_limit_exceeded"):
            lease_billing.invoice_rent(
                self.store,
                "sam",
                small.reference,
                period="2027-01",
                issued_on="2027-01-01",
            )

    def test_arrears_block_new_lease_and_show_in_report(self) -> None:
        voided_lease = self.lease()
        self.bill(voided_lease)
        report = retail_reports.arrears_report(self.store, "2027-03-01")
        self.assertEqual(report["total_overdue_cents"], 120000)
        self.assertEqual(report["overdue"][0]["days_overdue"], 45)  # type: ignore[index]
        self.assertTrue(report["overdue"][0]["deposit_covers"])  # type: ignore[index]
        with self.assert_error("tenant_in_arrears"):
            self.lease_at(
                "ALP",
                "U2",
                "ACME",
                starts_on="2027-03-01",
                ends_on="2028-02-29",
                rent_cents_monthly=30000,
            )

    def test_deposit_apply_and_return_accounting(self) -> None:
        arrears_lease = self.lease()
        invoice = self.bill(arrears_lease)
        with self.assert_error("segregation_of_duties"):
            self.apply(arrears_lease, invoice, "sam", 120000)
        with self.assert_error("deposit_insufficient"):
            self.apply(arrears_lease, invoice, "pat", 400000)
        applied = self.apply(arrears_lease, invoice, "pat", 120000)
        self.assertEqual(applied.deposit_held_cents, 240000)
        self.assertEqual(
            invoicing.get_invoice(self.store, invoice.reference).status, "paid"
        )
        with self.assert_error("lease_still_active"):
            lease_billing.return_deposit(
                self.store,
                "sam",
                arrears_lease.reference,
                amount_cents=240000,
                on_date="2027-02-02",
            )
        self.break_lease(arrears_lease)
        returned = lease_billing.return_deposit(
            self.store,
            "sam",
            arrears_lease.reference,
            amount_cents=240000,
            on_date="2029-01-15",
        )
        self.assertEqual(returned.deposit_held_cents, 0)
        detail = lease_billing.lease_detail(self.store, arrears_lease.reference)
        kinds = [event["kind"] for event in detail["deposit_events"]]  # type: ignore[attr-defined]
        self.assertEqual(kinds, ["received", "applied", "returned"])

    def test_deposit_return_blocked_by_open_rent(self) -> None:
        deposit_lease = self.lease()
        self.bill(deposit_lease)
        self.break_lease(deposit_lease)
        with self.assert_error("deposit_arrears_outstanding"):
            lease_billing.return_deposit(
                self.store,
                "sam",
                deposit_lease.reference,
                amount_cents=1000,
                on_date="2029-01-15",
            )


class RetailReportTests(RetailTestCase):
    def test_occupancy_and_rent_roll(self) -> None:
        open_rent_lease = self.lease()
        occupancy = retail_reports.occupancy_report(self.store, "2027-06-01")
        self.assertEqual(
            (occupancy["occupied"], occupancy["occupancy_percent"]), (1, 80.0)
        )
        self.assertEqual(occupancy["vacant_units"][0]["code"], "U2")  # type: ignore[index]
        roll = retail_reports.rent_roll(
            self.store, "2029-11-01", expiring_within_days=90
        )
        self.assertEqual(roll["monthly_rent_cents"], 145200)
        self.assertEqual(roll["annualised_cents"], 145200 * 12)
        self.assertEqual(roll["expiring"][0]["lease"], open_rent_lease.reference)  # type: ignore[index]
        empty = retail_reports.rent_roll(self.store, "2026-06-01")
        self.assertEqual((empty["live_leases"], empty["monthly_rent_cents"]), (0, 0))


class RetailCliAndMigrationTests(unittest.TestCase):
    def test_cli_retail_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "network.db")

            def run(*argv: str, expect: int = 0) -> dict[str, object]:
                out, err = io.StringIO(), io.StringIO()
                code = main(["--db", db, "--json", *argv], out=out, err=err)
                self.assertEqual(code, expect, err.getvalue())
                return json.loads(out.getvalue())  # type: ignore[no-any-return]

            run("--actor", "sam", "station", "add", "ALP", "Alpine", "--platforms", "4")
            run(
                "--actor",
                "sam",
                "station",
                "retail-unit-add",
                "ALP",
                "U1",
                "cafe",
                "Platform Cafe",
                "--area-sqm",
                "80",
            )
            run("--actor", "sam", "station", "retail-tenant-add", "ACME", "Acme Retail")
            created = run(
                "--actor",
                "sam",
                "station",
                "retail-lease-create",
                "ALP",
                "U1",
                "ACME",
                "--from",
                "2027-01-01",
                "--to",
                "2029-12-31",
                "--rent",
                "1200.00",
                "--deposit",
                "3600.00",
            )
            reference = str(created["reference"])
            invoice = run(
                "--actor",
                "sam",
                "station",
                "retail-rent-invoice",
                reference,
                "--period",
                "2027-01",
                "--on",
                "2027-01-01",
            )
            self.assertEqual(invoice["total_cents"], 120000)
            roll = run("station", "retail-rent-roll", "--on", "2027-06-01")
            self.assertEqual(roll["monthly_rent_cents"], 120000)
            arrears = run("station", "retail-arrears", "--on", "2027-03-01", expect=1)
            self.assertEqual(arrears["total_overdue_cents"], 120000)

    def test_schema_40_upgrades_a_version_39_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.db"
            conn = sqlite3.connect(path)
            for version, statements in MIGRATIONS[:39]:
                for statement in statements:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {version}")
            conn.commit()
            conn.close()
            store = Store(path)
            try:
                self.assertGreaterEqual(store.schema_version, 41)
                tables = {
                    str(row["name"])
                    for row in store.fetchall(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                self.assertTrue(
                    {
                        "retail_units",
                        "station_accessibility_profiles",
                        "accessibility_audits",
                        "accessibility_outages",
                    }
                    <= tables
                )
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
