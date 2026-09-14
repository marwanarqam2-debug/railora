"""Coherence summary: one family's corruption or every family's.

A clean seeded bundle states every family clean with no worst
family. Padding one service status concentrates the findings in
a single family; blanking an actor beside it spreads them over
two, and the summary must say so without row contents.
"""

from __future__ import annotations

from railora import diagnostics
from railora_fixtures import ServiceTestCase


class SummaryCase(ServiceTestCase):
    """One diagnostics bundle's coherence summary, stated once.

    Each suite below corrupts a register shape and reads the
    summary back; stating that read once here keeps each
    suite a declaration of shapes rather than a restated
    harness, the same reason the scratch-register case is
    shared across the coherence suites.
    """

    def summary(self) -> dict[str, object]:
        bundle = diagnostics.report(self.store)
        summary = bundle["coherence_summary"]
        assert isinstance(summary, dict) and summary
        return summary

    def scratch_summary(self, ddl: str, rows: str) -> dict[str, object]:
        """One scratch register judged, summary read back."""
        self.store.execute(ddl)
        self.store.execute(rows)
        return self.summary()

    def assert_fields(self, summary: dict[str, object], fields: dict[str, object]) -> None:
        """One summary's fields, stated as a table."""
        for field, expected in fields.items():
            self.assertEqual(summary[field], expected, field)

    def scratch_bundle_parts(self, ddl: str, rows: str):  # type: ignore[no-untyped-def]
        """One scratch register judged, summary and catalogue read."""
        self.store.execute(ddl)
        self.store.execute(rows)
        return self.bundle_parts()


class CoherenceSummaryTests(SummaryCase):
    def test_clean_bundle_states_every_family_clean(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["families_with_findings"], 0)
        self.assertEqual(clean["clean_families"], clean["families"])
        self.assertIsNone(clean["worst_family"])
        self.assertEqual(clean["worst_family_issues"], 0)
        catalogue = diagnostics.report(self.store)["coherence_catalogue"]
        assert isinstance(catalogue, dict)
        self.assertEqual(clean["families"], catalogue["families"])

    def test_one_corruption_concentrates_in_one_family(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        concentrated = self.summary()
        self.assertEqual(concentrated["families_with_findings"], 1)
        self.assertEqual(concentrated["worst_family"], "padded_status")
        self.assertEqual(concentrated["worst_family_issues"], 1)

    def test_second_corruption_spreads_the_findings(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = 'published ' WHERE code = 'IC1'")
        self.store.execute("UPDATE stations SET created_by = ' ' WHERE code = 'ALP'")
        spread = self.summary()
        self.assertEqual(spread["families_with_findings"], 2)
        self.assertEqual(
            int(spread["clean_families"]),
            int(spread["families"]) - 2,  # type: ignore[arg-type]
        )


class CoherenceSeveritySplitTests(SummaryCase):
    """Warnings alone never masquerade as hard incoherence."""

    def test_clean_bundle_splits_zero_both_ways(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["error_families_with_findings"], 0)
        self.assertEqual(clean["warning_families_with_findings"], 0)
        self.assertIsNone(clean["worst_error_family"])
        self.assertEqual(clean["worst_error_family_issues"], 0)

    def test_warning_only_findings_name_no_error_family(self) -> None:
        warned = self.scratch_summary(
            "CREATE TABLE scratch_notes_diag (note TEXT, owner TEXT)",
            "INSERT INTO scratch_notes_diag VALUES (' ', ' ')",
        )
        self.assertEqual(warned["error_families_with_findings"], 0)
        self.assertEqual(warned["warning_families_with_findings"], 2)
        self.assertIsNone(warned["worst_error_family"])
        self.assertFalse(diagnostics.report(self.store)["partial"])

    def test_error_family_is_named_beside_the_warnings(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        self.store.execute("UPDATE stations SET created_by = ' ' WHERE code = 'ALP'")
        mixed = self.summary()
        self.assertEqual(mixed["error_families_with_findings"], 1)
        self.assertEqual(mixed["warning_families_with_findings"], 1)
        self.assertEqual(mixed["worst_error_family"], "padded_status")
        self.assertEqual(mixed["worst_error_family_issues"], 1)
        self.assertTrue(diagnostics.report(self.store)["partial"])


class WorstWarningFamilyTests(SummaryCase):
    def test_clean_bundle_names_no_worst_warning(self) -> None:
        clean = self.summary()
        self.assertIsNone(clean["worst_warning_family"])
        self.assertEqual(clean["worst_warning_family_issues"], 0)

    def test_worst_warning_is_the_largest_warning_family(self) -> None:
        warned = self.scratch_summary(
            "CREATE TABLE scratch_warn (note TEXT, owner TEXT)",
            "INSERT INTO scratch_warn VALUES (' ', 'x'), (' ', ' '), (' ', 'y'), ('ok', ' ')",
        )
        self.assertEqual(warned["worst_warning_family"], "blank_annotation")
        self.assertEqual(warned["worst_warning_family_issues"], 3)
        self.assertIsNone(warned["worst_error_family"])


class CleanFamilySplitTests(SummaryCase):
    """Clean families split by severity, beside the dirty split."""

    def bundle_parts(self) -> tuple[dict[str, object], dict[str, object]]:
        bundle = diagnostics.report(self.store)
        summary, catalogue = bundle["coherence_summary"], bundle["coherence_catalogue"]
        assert isinstance(summary, dict) and isinstance(catalogue, dict)
        return summary, catalogue

    def test_clean_bundle_splits_every_family_clean(self) -> None:
        clean, catalogue = self.bundle_parts()
        self.assertEqual(clean["clean_error_families"], catalogue["error_families"])
        self.assertEqual(clean["clean_warning_families"], catalogue["warning_families"])
        self.assertEqual(clean["families_with_findings"], 0)

    def test_dirty_error_family_leaves_the_clean_count(self) -> None:
        mixed, catalogue = self.scratch_bundle_parts(
            "CREATE TABLE scratch_flags_diag (step_free INTEGER)",
            "INSERT INTO scratch_flags_diag VALUES (2)",
        )
        self.assertEqual(
            int(mixed["clean_error_families"]),  # type: ignore[arg-type]
            int(catalogue["error_families"]) - 1,  # type: ignore[arg-type]
        )
        self.assertEqual(mixed["clean_warning_families"], catalogue["warning_families"])
        self.assertEqual(mixed["worst_error_family"], "invalid_boolean")

    def test_clean_and_dirty_splits_add_up(self) -> None:
        summary, _catalogue = self.scratch_bundle_parts(
            "CREATE TABLE scratch_mix_diag (note TEXT, valid INTEGER)",
            "INSERT INTO scratch_mix_diag VALUES (' ', 7)",
        )
        self.assertEqual(
            int(summary["clean_families"])  # type: ignore[arg-type]
            + int(summary["families_with_findings"]),  # type: ignore[arg-type]
            int(summary["families"]),  # type: ignore[arg-type]
        )
        self.assertEqual(
            int(summary["clean_families"]),  # type: ignore[arg-type]
            int(summary["clean_error_families"])  # type: ignore[arg-type]
            + int(summary["clean_warning_families"]),  # type: ignore[arg-type]
        )


class ErrorIssueShareTests(SummaryCase):
    """The severity split as a proportion a probe can threshold."""

    def test_clean_bundle_states_zero_share_not_a_division(self) -> None:
        clean = self.summary()
        self.assertEqual((clean["error_issues"], clean["warning_issues"]), (0, 0))
        self.assertEqual(clean["error_issue_share_percent"], 0.0)

    def test_mixed_bundle_shares_issues_by_severity(self) -> None:
        # One padded linked reference (error) beside three
        # blank notes (warnings): a quarter of the issues are
        # errors, however the dirty-family counts fall.
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_share (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_share VALUES (' TKT-1', ' '), ('TKT-2', ' '), ('TKT-3', ' ')",
        )
        self.assertEqual((mixed["error_issues"], mixed["warning_issues"]), (1, 3))
        self.assertEqual(mixed["error_issue_share_percent"], 25.0)

    def test_warning_only_bundle_is_no_error_share(self) -> None:
        warned = self.scratch_summary(
            "CREATE TABLE scratch_share_warn (owner TEXT)",
            "INSERT INTO scratch_share_warn VALUES (' '), (' ')",
        )
        self.assertEqual(warned["error_issue_share_percent"], 0.0)
        self.assertEqual(warned["warning_issues"], 2)


class WarningIssueShareTests(SummaryCase):
    """The warning share stated beside the error share."""

    def test_clean_bundle_states_zero_warning_share(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["warning_issue_share_percent"], 0.0)

    def test_mixed_bundle_shares_add_to_the_whole(self) -> None:
        # One padded linked reference (error) beside three
        # blank notes (warnings): three quarters of the issues
        # are confirmations outstanding, stated directly.
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_warn_share (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_warn_share VALUES (' TKT-1', ' '), ('TKT-2', ' '), ('TKT-3', ' ')",
        )
        self.assertEqual(mixed["warning_issue_share_percent"], 75.0)
        total_share = float(mixed["warning_issue_share_percent"]) + float(  # type: ignore[arg-type]
            mixed["error_issue_share_percent"]  # type: ignore[arg-type]
        )
        self.assertEqual(total_share, 100.0)

    def test_warning_only_bundle_is_all_warning_share(self) -> None:
        warned = self.scratch_summary(
            "CREATE TABLE scratch_warn_only (owner TEXT)",
            "INSERT INTO scratch_warn_only VALUES (' '), (' ')",
        )
        self.assertEqual(warned["warning_issue_share_percent"], 100.0)


class DirtyFamilyShareTests(SummaryCase):
    """The spread itself as a share of the whole catalogue."""

    def test_clean_bundle_states_zero_dirty_share(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["dirty_family_share_percent"], 0.0)
        self.assertEqual(clean["families_with_findings"], 0)

    def test_one_dirty_family_is_its_catalogue_share(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        spread = self.summary()
        families = int(spread["families"])  # type: ignore[arg-type]
        self.assertEqual(spread["families_with_findings"], 1)
        self.assertEqual(spread["dirty_family_share_percent"], round(100 / families, 1))

    def test_second_dirty_family_doubles_the_share(self) -> None:
        spread = self.scratch_summary(
            "CREATE TABLE scratch_spread (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_spread VALUES (' TKT-1', ' ')",
        )
        families = int(spread["families"])  # type: ignore[arg-type]
        self.assertEqual(spread["families_with_findings"], 2)
        self.assertEqual(spread["dirty_family_share_percent"], round(200 / families, 1))


class CleanFamilyShareTests(SummaryCase):
    """The clean side of the spread, stated not complemented."""

    def test_clean_bundle_states_the_whole_clean_share(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["clean_family_share_percent"], 100.0)
        self.assertEqual(clean["clean_families"], clean["families"])

    def test_one_dirty_family_lowers_the_clean_share(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        spread = self.summary()
        families = int(spread["families"])  # type: ignore[arg-type]
        self.assertEqual(
            spread["clean_family_share_percent"], round((families - 1) * 100 / families, 1)
        )

    def test_clean_and_dirty_shares_add_to_the_whole(self) -> None:
        spread = self.scratch_summary(
            "CREATE TABLE scratch_clean_share (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_clean_share VALUES (' TKT-1', ' ')",
        )
        total = float(spread["clean_family_share_percent"]) + float(  # type: ignore[arg-type]
            spread["dirty_family_share_percent"]  # type: ignore[arg-type]
        )
        self.assertAlmostEqual(total, 100.0, delta=0.2)


class WorstFamilyShareTests(SummaryCase):
    """The concentration itself, as a share of all issues."""

    def test_clean_bundle_states_zero_worst_share(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["worst_family_share_percent"], 0.0)
        self.assertIsNone(clean["worst_family"])

    def test_one_dirty_family_carries_the_whole_share(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        concentrated = self.summary()
        self.assertEqual(concentrated["worst_family"], "padded_status")
        self.assertEqual(concentrated["worst_family_share_percent"], 100.0)

    def test_spread_findings_lower_the_worst_share(self) -> None:
        spread = self.scratch_summary(
            "CREATE TABLE scratch_concentration (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_concentration VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
        )
        self.assertEqual(spread["worst_family"], "blank_annotation")
        self.assertEqual(spread["worst_family_issues"], 2)
        self.assertEqual(spread["worst_family_share_percent"], 66.7)


class WorstSeverityShareTests(SummaryCase):
    """Concentration within each severity's own queue."""

    def test_clean_bundle_states_zero_severity_shares(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["worst_error_family_share_percent"], 0.0)
        self.assertEqual(clean["worst_warning_family_share_percent"], 0.0)

    def test_worst_error_carries_its_whole_queue(self) -> None:
        # One padded linked reference (the only error) beside
        # two blank notes: the error queue is one family
        # whole, however the warnings dilute the total share.
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_queue (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_queue VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
        )
        self.assertEqual(mixed["worst_error_family"], "padded_linked_reference")
        self.assertEqual(mixed["worst_error_family_share_percent"], 100.0)
        self.assertEqual(mixed["worst_warning_family_share_percent"], 100.0)
        self.assertEqual(mixed["worst_family_share_percent"], 66.7)

    def test_spread_warnings_lower_only_the_warning_share(self) -> None:
        warned = self.scratch_summary(
            "CREATE TABLE scratch_queues (note TEXT, owner TEXT)",
            "INSERT INTO scratch_queues VALUES (' ', 'x'), (' ', 'y'), (' ', ' ')",
        )
        self.assertEqual(warned["worst_warning_family"], "blank_annotation")
        self.assertEqual(warned["worst_warning_family_share_percent"], 75.0)
        self.assertEqual(warned["worst_error_family_share_percent"], 0.0)


class SeverityFamilyShareTests(SummaryCase):
    """Dirty and clean splits as catalogue shares, per queue."""

    def test_clean_bundle_states_whole_clean_severity_shares(self) -> None:
        clean = self.summary()
        families = int(clean["families"])  # type: ignore[arg-type]
        self.assertEqual(clean["dirty_error_family_share_percent"], 0.0)
        self.assertEqual(clean["dirty_warning_family_share_percent"], 0.0)
        clean_errors = int(clean["clean_error_families"])  # type: ignore[arg-type]
        self.assertEqual(
            clean["clean_error_family_share_percent"],
            round(clean_errors * 100 / families, 1),
        )

    def test_one_dirty_error_family_is_its_catalogue_share(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        spread = self.summary()
        families = int(spread["families"])  # type: ignore[arg-type]
        self.assertEqual(spread["dirty_error_family_share_percent"], round(100 / families, 1))
        self.assertEqual(spread["dirty_warning_family_share_percent"], 0.0)

    def test_severity_shares_add_to_the_dirty_and_clean_shares(self) -> None:
        spread = self.scratch_summary(
            "CREATE TABLE scratch_severity_shares (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_severity_shares VALUES (' TKT-1', ' ')",
        )
        dirty = float(spread["dirty_error_family_share_percent"]) + float(  # type: ignore[arg-type]
            spread["dirty_warning_family_share_percent"]  # type: ignore[arg-type]
        )
        clean = float(spread["clean_error_family_share_percent"]) + float(  # type: ignore[arg-type]
            spread["clean_warning_family_share_percent"]  # type: ignore[arg-type]
        )
        self.assertAlmostEqual(dirty, float(spread["dirty_family_share_percent"]), delta=0.2)  # type: ignore[arg-type]
        self.assertAlmostEqual(clean, float(spread["clean_family_share_percent"]), delta=0.2)  # type: ignore[arg-type]


class SeverityCatalogueShareTests(SummaryCase):
    """Dirty and clean splits against each severity's catalogue."""

    def test_clean_bundle_states_whole_clean_catalogue_shares(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["dirty_error_catalogue_share_percent"], 0.0)
        self.assertEqual(clean["dirty_warning_catalogue_share_percent"], 0.0)
        self.assertEqual(clean["clean_error_catalogue_share_percent"], 100.0)
        self.assertEqual(clean["clean_warning_catalogue_share_percent"], 100.0)

    def test_one_dirty_error_is_its_error_catalogue_share(self) -> None:
        spread = self.scratch_summary(
            "CREATE TABLE scratch_catalogue_share (ticket_reference TEXT)",
            "INSERT INTO scratch_catalogue_share VALUES (' TKT-1')",
        )
        dirty = int(spread["error_families_with_findings"])  # type: ignore[arg-type]
        clean = int(spread["clean_error_families"])  # type: ignore[arg-type]
        self.assertEqual(
            spread["dirty_error_catalogue_share_percent"],
            round(dirty * 100 / (dirty + clean), 1),
        )
        self.assertEqual(spread["dirty_warning_catalogue_share_percent"], 0.0)
        self.assertEqual(spread["clean_warning_catalogue_share_percent"], 100.0)

    def test_catalogue_shares_add_to_the_whole_per_severity(self) -> None:
        spread = self.scratch_summary(
            "CREATE TABLE scratch_catalogue_shares (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_catalogue_shares VALUES (' TKT-1', ' ')",
        )
        for severity in ("error", "warning"):
            total = float(spread[f"dirty_{severity}_catalogue_share_percent"]) + float(  # type: ignore[arg-type]
                spread[f"clean_{severity}_catalogue_share_percent"]  # type: ignore[arg-type]
            )
            self.assertAlmostEqual(total, 100.0, delta=0.2, msg=severity)


class WorstSeverityTotalShareTests(SummaryCase):
    """Each queue's worst family against the whole total."""

    def test_clean_bundle_states_zero_total_shares(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["worst_error_family_total_share_percent"], 0.0)
        self.assertEqual(clean["worst_warning_family_total_share_percent"], 0.0)

    def test_mixed_bundle_splits_the_total_between_queues(self) -> None:
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_total_shares (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_total_shares VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
        )
        self.assertEqual(mixed["worst_error_family_total_share_percent"], 33.3)
        self.assertEqual(mixed["worst_warning_family_total_share_percent"], 66.7)
        self.assertEqual(mixed["worst_error_family_share_percent"], 100.0)
        self.assertEqual(mixed["worst_warning_family_share_percent"], 100.0)

    def test_warning_only_bundle_gives_the_warning_queue_the_total(self) -> None:
        warned = self.scratch_summary(
            "CREATE TABLE scratch_warning_total (note TEXT)",
            "INSERT INTO scratch_warning_total VALUES (' '), (' ')",
        )
        self.assertEqual(warned["worst_warning_family_total_share_percent"], 100.0)
        self.assertEqual(warned["worst_error_family_total_share_percent"], 0.0)


class TotalIssuesWorstSeverityTests(SummaryCase):
    """The issue total and worst severity beside the worst name."""

    def test_clean_bundle_states_zero_total_and_no_severity(self) -> None:
        clean = self.summary()
        self.assertEqual(clean["total_issues"], 0)
        self.assertIsNone(clean["worst_family_severity"])

    def test_mixed_bundle_totals_issues_and_names_error_severity(self) -> None:
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_totals (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_totals VALUES (' TKT-1', ' '), (' TKT-2', ' '), ('TKT-3', ' ')",
        )
        self.assertEqual(mixed["total_issues"], 5)
        self.assertEqual(
            int(mixed["total_issues"]),  # type: ignore[arg-type]
            int(mixed["error_issues"]) + int(mixed["warning_issues"]),  # type: ignore[arg-type]
        )
        self.assertEqual(mixed["worst_family"], "blank_annotation")
        self.assertEqual(mixed["worst_family_severity"], "warning")

    def test_error_dominant_bundle_names_error_severity(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = ' published' WHERE code = 'IC1'")
        concentrated = self.summary()
        self.assertEqual(concentrated["total_issues"], 1)
        self.assertEqual(concentrated["worst_family_severity"], "error")


class RunnerUpMarginTests(SummaryCase):
    """The runner-up family and the worst family's margin."""

    def test_clean_bundle_states_no_runner_up(self) -> None:
        self.assert_fields(
            self.summary(),
            {
                "second_worst_family": None,
                "second_worst_family_issues": 0,
                "worst_family_margin_issues": 0,
            },
        )

    def test_single_dirty_family_margin_is_its_whole_count(self) -> None:
        single = self.scratch_summary(
            "CREATE TABLE scratch_margin_single (note TEXT)",
            "INSERT INTO scratch_margin_single VALUES (' '), (' ')",
        )
        self.assert_fields(
            single,
            {
                "worst_family": "blank_annotation",
                "second_worst_family": None,
                "worst_family_margin_issues": 2,
            },
        )

    def test_tied_families_state_zero_margin(self) -> None:
        tied = self.scratch_summary(
            "CREATE TABLE scratch_margin_tied (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_margin_tied VALUES (' TKT-1', ' ')",
        )
        self.assert_fields(tied, {"second_worst_family_issues": 1, "worst_family_margin_issues": 0})
        self.assertNotEqual(tied["second_worst_family"], tied["worst_family"])

    def test_dominant_family_margin_over_runner_up(self) -> None:
        rout = self.scratch_summary(
            "CREATE TABLE scratch_margin_rout (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_margin_rout VALUES (' TKT-1', ' '), ('TKT-2', ' '), "
            "('TKT-3', ' ')",
        )
        self.assert_fields(
            rout,
            {
                "worst_family": "blank_annotation",
                "second_worst_family": "padded_linked_reference",
                "second_worst_family_issues": 1,
                "worst_family_margin_issues": 2,
            },
        )


class RunnerUpShareTests(SummaryCase):
    """Runner-up, margin and worst-two shares of the whole."""

    def test_clean_bundle_states_zero_concentration_shares(self) -> None:
        self.assert_fields(
            self.summary(),
            {
                "second_worst_family_share_percent": 0.0,
                "worst_family_margin_share_percent": 0.0,
                "worst_two_families_share_percent": 0.0,
            },
        )

    def test_single_dirty_family_carries_the_whole_share(self) -> None:
        single = self.scratch_summary(
            "CREATE TABLE scratch_share_single (note TEXT)",
            "INSERT INTO scratch_share_single VALUES (' '), (' ')",
        )
        self.assert_fields(
            single,
            {
                "second_worst_family_share_percent": 0.0,
                "worst_family_margin_share_percent": 100.0,
                "worst_two_families_share_percent": 100.0,
            },
        )

    def test_tied_families_split_the_share_with_no_margin(self) -> None:
        tied = self.scratch_summary(
            "CREATE TABLE scratch_share_tied (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_share_tied VALUES (' TKT-1', ' ')",
        )
        self.assert_fields(
            tied,
            {
                "second_worst_family_share_percent": 50.0,
                "worst_family_margin_share_percent": 0.0,
                "worst_two_families_share_percent": 100.0,
            },
        )

    def test_dominant_family_margin_share_over_runner_up(self) -> None:
        rout = self.scratch_summary(
            "CREATE TABLE scratch_share_rout (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_share_rout VALUES (' TKT-1', ' '), ('TKT-2', ' '), ('TKT-3', ' ')",
        )
        self.assert_fields(
            rout,
            {
                "second_worst_family_share_percent": 25.0,
                "worst_family_margin_share_percent": 50.0,
                "worst_two_families_share_percent": 100.0,
            },
        )
        total = float(rout["worst_family_share_percent"]) + float(  # type: ignore[arg-type]
            rout["second_worst_family_share_percent"]  # type: ignore[arg-type]
        )
        self.assertEqual(total, rout["worst_two_families_share_percent"])


class SeverityRunnerUpTests(SummaryCase):
    """Runner-up, margin and worst-two shares per queue."""

    def test_clean_bundle_states_no_runner_up_per_queue(self) -> None:
        self.assert_fields(
            self.summary(),
            {
                "second_worst_error_family": None,
                "second_worst_warning_family": None,
                "worst_error_margin_issues": 0,
                "worst_warning_margin_issues": 0,
                "worst_two_error_families_share_percent": 0.0,
                "worst_two_warning_families_share_percent": 0.0,
            },
        )

    def test_mixed_bundle_states_each_queue_margin(self) -> None:
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_queue_margins (ticket_reference TEXT, note TEXT, owner TEXT)",
            "INSERT INTO scratch_queue_margins VALUES (' TKT-1', ' ', ' '), "
            "('TKT-2', ' ', 'x'), ('TKT-3', ' ', 'y')",
        )
        self.assert_fields(
            mixed,
            {
                "second_worst_error_family": None,
                "worst_error_margin_issues": 1,
                "second_worst_error_family_share_percent": 0.0,
                "worst_error_margin_share_percent": 100.0,
                "worst_two_error_families_share_percent": 100.0,
                "second_worst_warning_family": "blank_owner",
                "second_worst_warning_family_issues": 1,
                "worst_warning_margin_issues": 2,
                "second_worst_warning_family_share_percent": 25.0,
                "worst_warning_margin_share_percent": 50.0,
                "worst_two_warning_families_share_percent": 100.0,
            },
        )

    def test_tied_warning_queue_states_zero_margin(self) -> None:
        tied = self.scratch_summary(
            "CREATE TABLE scratch_queue_tied (note TEXT, owner TEXT)",
            "INSERT INTO scratch_queue_tied VALUES (' ', ' ')",
        )
        self.assert_fields(
            tied,
            {
                "worst_warning_margin_issues": 0,
                "second_worst_warning_family_share_percent": 50.0,
                "worst_warning_margin_share_percent": 0.0,
                "second_worst_error_family": None,
            },
        )


class ThirdFamilyTests(SummaryCase):
    """The third family and the worst-three share, whole and per queue."""

    def test_clean_bundle_states_no_third_family(self) -> None:
        self.assert_fields(
            self.summary(),
            {
                "third_worst_family": None,
                "third_worst_family_issues": 0,
                "third_worst_family_share_percent": 0.0,
                "worst_three_families_share_percent": 0.0,
                "third_worst_error_family": None,
                "third_worst_warning_family": None,
                "worst_three_error_families_share_percent": 0.0,
                "worst_three_warning_families_share_percent": 0.0,
            },
        )

    def test_two_dirty_families_state_no_third(self) -> None:
        pair = self.scratch_summary(
            "CREATE TABLE scratch_third_pair (ticket_reference TEXT, note TEXT)",
            "INSERT INTO scratch_third_pair VALUES (' TKT-1', ' '), ('TKT-2', ' ')",
        )
        self.assert_fields(
            pair,
            {
                "third_worst_family": None,
                "third_worst_family_issues": 0,
                "worst_three_families_share_percent": 100.0,
            },
        )

    def test_podium_families_carry_the_whole_share(self) -> None:
        podium = self.scratch_summary(
            "CREATE TABLE scratch_third_podium (ticket_reference TEXT, note TEXT, "
            "owner TEXT, adjustment_bp INTEGER)",
            "INSERT INTO scratch_third_podium VALUES "
            "(' TKT-1', ' ', ' ', 0), ('TKT-2', ' ', 'x', 100), "
            "('TKT-3', ' ', 'y', 100), ('TKT-4', 'n', 'z', 100)",
        )
        self.assert_fields(
            podium,
            {
                "worst_family": "blank_annotation",
                "worst_family_issues": 3,
                "third_worst_family_issues": 1,
                "total_issues": 6,
                "third_worst_family_share_percent": 16.7,
                "worst_three_families_share_percent": 83.3,
            },
        )
        self.assertNotIn(
            podium["third_worst_family"],
            {podium["worst_family"], podium["second_worst_family"]},
        )

    def test_third_family_per_severity_queue(self) -> None:
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_third_queues (ticket_reference TEXT, note TEXT, "
            "owner TEXT, cause TEXT)",
            "INSERT INTO scratch_third_queues VALUES "
            "(' TKT-1', ' ', ' ', ' '), ('TKT-2', ' ', 'x', 'fault'), "
            "('TKT-3', ' ', 'y', 'fault')",
        )
        self.assert_fields(
            mixed,
            {
                "third_worst_error_family": None,
                "third_worst_error_family_issues": 0,
                "worst_three_error_families_share_percent": 100.0,
                "third_worst_warning_family": "blank_vocabulary_spelling",
                "third_worst_warning_family_issues": 1,
                "third_worst_warning_family_share_percent": 20.0,
                "worst_three_warning_families_share_percent": 100.0,
            },
        )


class FourthFamilyTests(SummaryCase):
    """The fourth family and the worst-four share, whole and per queue."""

    def test_clean_bundle_states_no_fourth_family(self) -> None:
        self.assert_fields(
            self.summary(),
            {
                "fourth_worst_family": None,
                "fourth_worst_family_issues": 0,
                "fourth_worst_family_share_percent": 0.0,
                "worst_four_families_share_percent": 0.0,
                "fourth_worst_error_family": None,
                "fourth_worst_warning_family": None,
                "worst_four_error_families_share_percent": 0.0,
                "worst_four_warning_families_share_percent": 0.0,
            },
        )

    def test_three_dirty_families_state_no_fourth(self) -> None:
        podium = self.scratch_summary(
            "CREATE TABLE scratch_fourth_podium (ticket_reference TEXT, note TEXT, owner TEXT)",
            "INSERT INTO scratch_fourth_podium VALUES (' TKT-1', ' ', ' '), "
            "('TKT-2', ' ', 'x'), ('TKT-3', ' ', 'y')",
        )
        self.assert_fields(
            podium,
            {
                "fourth_worst_family": None,
                "fourth_worst_family_issues": 0,
                "worst_four_families_share_percent": 100.0,
            },
        )

    def test_fourth_family_carries_its_share_past_the_podium(self) -> None:
        tail = self.scratch_summary(
            "CREATE TABLE scratch_fourth_tail (ticket_reference TEXT, note TEXT, "
            "owner TEXT, adjustment_bp INTEGER, cause TEXT)",
            "INSERT INTO scratch_fourth_tail VALUES "
            "(' TKT-1', ' ', ' ', 0, ' '), ('TKT-2', ' ', 'x', 100, 'fault'), "
            "('TKT-3', ' ', 'y', 100, 'fault'), ('TKT-4', 'n', 'z', 100, 'fault')",
        )
        self.assert_fields(
            tail,
            {
                "worst_family": "blank_annotation",
                "fourth_worst_family_issues": 1,
                "total_issues": 7,
                "fourth_worst_family_share_percent": 14.3,
                "worst_four_families_share_percent": 85.7,
                "worst_three_families_share_percent": 71.4,
            },
        )
        self.assertNotIn(
            tail["fourth_worst_family"],
            {tail["worst_family"], tail["second_worst_family"], tail["third_worst_family"]},
        )

    def test_fourth_family_per_severity_queue(self) -> None:
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_fourth_queues (ticket_reference TEXT, note TEXT, "
            "owner TEXT, cause TEXT, adjustment_bp INTEGER)",
            "INSERT INTO scratch_fourth_queues VALUES "
            "(' TKT-1', ' ', ' ', ' ', 0), ('TKT-2', ' ', 'x', 'fault', 100), "
            "('TKT-3', ' ', 'y', 'fault', 100)",
        )
        self.assert_fields(
            mixed,
            {
                "fourth_worst_error_family": None,
                "fourth_worst_error_family_issues": 0,
                "worst_four_error_families_share_percent": 100.0,
                "fourth_worst_warning_family_issues": 1,
                "fourth_worst_warning_family_share_percent": 16.7,
                "worst_four_warning_families_share_percent": 100.0,
            },
        )


class FifthFamilyTests(SummaryCase):
    """The fifth family and the worst-five share, whole and per queue."""

    def test_clean_bundle_states_no_fifth_family(self) -> None:
        self.assert_fields(
            self.summary(),
            {
                "fifth_worst_family": None,
                "fifth_worst_family_issues": 0,
                "fifth_worst_family_share_percent": 0.0,
                "worst_five_families_share_percent": 0.0,
                "fifth_worst_error_family": None,
                "fifth_worst_warning_family": None,
                "worst_five_error_families_share_percent": 0.0,
                "worst_five_warning_families_share_percent": 0.0,
            },
        )

    def test_four_dirty_families_state_no_fifth(self) -> None:
        podium = self.scratch_summary(
            "CREATE TABLE scratch_fifth_podium (ticket_reference TEXT, note TEXT, "
            "owner TEXT, cause TEXT)",
            "INSERT INTO scratch_fifth_podium VALUES (' TKT-1', ' ', ' ', ' '), "
            "('TKT-2', ' ', 'x', 'fault'), ('TKT-3', ' ', 'y', 'fault')",
        )
        self.assert_fields(
            podium,
            {
                "fifth_worst_family": None,
                "fifth_worst_family_issues": 0,
                "worst_five_families_share_percent": 100.0,
                "worst_four_families_share_percent": 100.0,
            },
        )

    def test_fifth_family_carries_its_share_past_the_podium(self) -> None:
        tail = self.scratch_summary(
            "CREATE TABLE scratch_fifth_tail (ticket_reference TEXT, note TEXT, "
            "owner TEXT, adjustment_bp INTEGER, cause TEXT)",
            "INSERT INTO scratch_fifth_tail VALUES "
            "(' TKT-1', ' ', ' ', 0, ' '), ('TKT-2', ' ', 'x', 100, 'fault'), "
            "('TKT-3', ' ', 'y', 100, 'fault'), ('TKT-4', 'n', 'z', 100, 'fault')",
        )
        self.assert_fields(
            tail,
            {
                "worst_family": "blank_annotation",
                "fifth_worst_family_issues": 1,
                "total_issues": 7,
                "fifth_worst_family_share_percent": 14.3,
                "worst_five_families_share_percent": 100.0,
                "worst_four_families_share_percent": 85.7,
            },
        )
        self.assertNotIn(
            tail["fifth_worst_family"],
            {
                tail["worst_family"],
                tail["second_worst_family"],
                tail["third_worst_family"],
                tail["fourth_worst_family"],
            },
        )

    def test_fifth_family_per_severity_queue(self) -> None:
        mixed = self.scratch_summary(
            "CREATE TABLE scratch_fifth_queues (ticket_reference TEXT, note TEXT, "
            "owner TEXT, cause TEXT, adjustment_bp INTEGER)",
            "INSERT INTO scratch_fifth_queues VALUES "
            "(' TKT-1', ' ', ' ', ' ', 0), ('TKT-2', ' ', 'x', 'fault', 100), "
            "('TKT-3', ' ', 'y', 'fault', 100)",
        )
        self.assert_fields(
            mixed,
            {
                "fifth_worst_error_family": None,
                "fifth_worst_error_family_issues": 0,
                "worst_five_error_families_share_percent": 100.0,
                "fifth_worst_warning_family": None,
                "fifth_worst_warning_family_issues": 0,
                "fourth_worst_warning_family_issues": 1,
                "worst_five_warning_families_share_percent": 100.0,
            },
        )
