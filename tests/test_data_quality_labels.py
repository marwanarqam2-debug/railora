"""Label and year coherence: unnamed rows, implausible years.

A station with a blank name is addressable by code and unreadable
in every list; a programme starting in the year 1200 is a stored
value no planner wrote. Both are warnings: the row still works,
and only its register can say what the label or year should be.
"""

from __future__ import annotations

from railora import data_quality
from railora_fixtures import ServiceTestCase
from test_data_quality_refs import findings_for


class BlankLabelTests(ServiceTestCase):
    def test_blank_station_name_is_a_warning(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stations SET name = '   ' WHERE code = 'CRD'")
        blank = data_quality.report(self.store)
        findings = findings_for(blank, "blank_label")
        self.assertEqual([f["issues"] for f in findings], [1])
        self.assertEqual(findings[0]["table"], "stations")
        self.assertEqual(findings[0]["column"], "name")
        self.assertFalse(blank["partial"])

    def test_seeded_labels_are_all_present(self) -> None:
        self.assertEqual(
            data_quality.blank_label_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )


class ImplausibleYearTests(ServiceTestCase):
    def seed_programme(self, starts_year: int) -> None:
        self.corrupt()
        self.store.execute(
            "INSERT INTO capital_programmes "
            "(code, name, starts_year, ends_year, status, created_by, created_at) "
            "VALUES ('CP1', 'Renewals', ?, ?, 'draft', 'sam', '2026-12-24T08:00:00+00:00')",
            (starts_year, starts_year + 5),
        )

    def test_medieval_programme_start_is_a_warning(self) -> None:
        self.seed_programme(1200)
        findings = findings_for(data_quality.report(self.store), "implausible_year")
        self.assertEqual(
            {(finding["table"], finding["column"]) for finding in findings},
            {
                ("capital_programmes", "starts_year"),
                ("capital_programmes", "ends_year"),
            },
        )

    def test_plausible_programme_years_pass(self) -> None:
        self.seed_programme(2027)
        self.assertEqual(
            data_quality.implausible_year_checks(
                self.store, data_quality._schema(self.store)
            ),
            [],
        )
        self.assertEqual(data_quality.YEAR_BOUNDS, (1800, 2200))


class BlankContactTests(ServiceTestCase):
    def test_blank_email_and_contact_warn(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_contacts (email TEXT, contact TEXT, complainant_contact TEXT)"
        )
        self.store.execute(
            "INSERT INTO scratch_contacts VALUES (' ', '', 'sam@example.test'), (NULL, NULL, NULL)"
        )
        contact_report = data_quality.report(self.store)
        found = [
            f
            for f in findings_for(contact_report, "blank_contact")
            if f["table"] == "scratch_contacts"
        ]
        self.assertEqual({f["column"] for f in found}, {"email", "contact"})
        self.assertFalse(contact_report["partial"])
