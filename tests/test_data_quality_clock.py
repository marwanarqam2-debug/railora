"""Bounds families judged on scratch registers.

Each suite writes the corrupt shape a damaged restore
would hold -- a value past the bound its column declares --
then checks the family that claims the column and the
neighbours it must leave alone.
"""

from __future__ import annotations

from railora import data_quality
from railora.data_quality_bounds import BOUNDS_FAMILIES
from railora_fixtures import RailoraTestCase
from test_data_quality_refs import findings_for


class BoundsCase(RailoraTestCase):
    """Scratch registers judged family by family."""

    def judge(self, ddl_text: str, rows_text: str, family: str):  # type: ignore[no-untyped-def]
        for statement in (ddl_text, rows_text):
            self.store.execute(statement)
        report = data_quality.report(self.store)
        return report, findings_for(report, family)

    def expect(
        self,
        ddl: str,
        rows: str,
        family: str,
        counts: dict[str, int],
        severity: str,
        *,
        partial: bool,
    ) -> None:
        """The family counts exactly these columns, at this severity."""
        report, found = self.judge(ddl, rows, family)
        self.assertEqual({str(f["column"]): int(f["issues"]) for f in found}, counts)  # type: ignore[arg-type]
        self.assertEqual({str(f["severity"]) for f in found}, {severity})
        self.assertEqual(report["partial"], partial)

    def clean(self, ddl: str, rows: str, family: str) -> None:
        """The family leaves this register entirely alone."""
        _report, found = self.judge(ddl, rows, family)
        self.assertEqual(found, [], family)


class BoundsFamilyWiringTests(RailoraTestCase):
    def test_bounds_families_reach_the_catalogue_in_order(self) -> None:
        names = [name for name, _severity, _runner in BOUNDS_FAMILIES]
        self.assertEqual(names[0], "clock_minute_out_of_range")
        self.assertEqual(len(names), len(set(names)))
        catalogue_names = data_quality.check_names()
        for name in names:
            self.assertIn(name, catalogue_names)


class ClockMinuteTests(BoundsCase):
    def test_minutes_past_the_day_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_clock (occurred_min INTEGER, reported_min INTEGER)",
            "INSERT INTO scratch_clock VALUES (1500, 600), (1439, 1440)",
            "clock_minute_out_of_range",
            {"occurred_min": 1, "reported_min": 1},
            "warning",
            partial=False,
        )

    def test_last_minute_and_null_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_late (occurred_min INTEGER, cleared_min INTEGER)",
            "INSERT INTO scratch_late VALUES (1439, NULL), (0, 1439)",
            "clock_minute_out_of_range",
        )

    def test_timetable_and_duration_minutes_stay_out(self) -> None:
        # An arrival at 25:10 and a weekly cap are stated
        # facts, not clock minutes past the day.
        self.clean(
            "CREATE TABLE scratch_spans (arrival_min INTEGER, weekly_cap_min INTEGER)",
            "INSERT INTO scratch_spans VALUES (1510, 3000)",
            "clock_minute_out_of_range",
        )

    def test_negative_clock_minute_stays_with_negative_minutes(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_early (occurred_min INTEGER)",
            "INSERT INTO scratch_early VALUES (-5)",
            "clock_minute_out_of_range",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "negative_minutes")), 1)


class SignalAspectsTests(BoundsCase):
    def test_aspects_outside_one_to_six_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_signals (aspects INTEGER)",
            "INSERT INTO scratch_signals VALUES (0), (7), (2)",
            "signal_aspects_out_of_range",
            {"aspects": 2},
            "warning",
            partial=False,
        )

    def test_declared_aspect_counts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_heads (aspects INTEGER)",
            "INSERT INTO scratch_heads VALUES (1), (6), (NULL)",
            "signal_aspects_out_of_range",
        )


class PaddedActorTests(BoundsCase):
    def test_padded_actors_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_actors (approved_by TEXT, authorised_by TEXT)",
            "INSERT INTO scratch_actors VALUES (' marwan', 'sara'), ('omar', 'lena ')",
            "padded_actor",
            {"approved_by": 1, "authorised_by": 1},
            "warning",
            partial=False,
        )

    def test_blank_actor_is_not_padded(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_blank_actor (approved_by TEXT)",
            "INSERT INTO scratch_blank_actor VALUES ('  '), (NULL), ('marwan')",
            "padded_actor",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "blank_actor")), 1)

    def test_own_actor_column_stays_out(self) -> None:
        # The audit log's own ``actor`` is the person family's
        # judgement; the *_by family must not count it twice.
        self.clean(
            "CREATE TABLE scratch_own_actor (actor TEXT, approved_by TEXT)",
            "INSERT INTO scratch_own_actor VALUES (' marwan', 'sara')",
            "padded_actor",
        )


class BlankAreaTests(BoundsCase):
    def test_blank_areas_warn(self) -> None:
        self.expect(
            "CREATE TABLE scratch_areas (area TEXT)",
            "INSERT INTO scratch_areas VALUES (''), ('platform'), (' ')",
            "blank_area",
            {"area": 2},
            "warning",
            partial=False,
        )

    def test_stated_areas_and_null_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_places (area TEXT)",
            "INSERT INTO scratch_places VALUES ('concourse'), ('gateline'), (NULL)",
            "blank_area",
        )


class PaddedAreaTests(BoundsCase):
    def test_padded_area_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_padded_areas (area TEXT)",
            "INSERT INTO scratch_padded_areas VALUES (' platform'), ('concourse')",
            "padded_area",
            {"area": 1},
            "error",
            partial=True,
        )

    def test_blank_area_is_not_padded(self) -> None:
        self.clean(
            "CREATE TABLE scratch_blank_areas (area TEXT)",
            "INSERT INTO scratch_blank_areas VALUES ('  '), (NULL)",
            "padded_area",
        )


class BlankVerdictTests(BoundsCase):
    def test_blank_verdict_warns(self) -> None:
        self.expect(
            "CREATE TABLE scratch_verdicts (verdict TEXT)",
            "INSERT INTO scratch_verdicts VALUES (''), ('fund'), ('defer')",
            "blank_verdict",
            {"verdict": 1},
            "warning",
            partial=False,
        )

    def test_stated_verdicts_are_honest(self) -> None:
        self.clean(
            "CREATE TABLE scratch_decisions (verdict TEXT)",
            "INSERT INTO scratch_decisions VALUES ('fund'), ('consider'), (NULL)",
            "blank_verdict",
        )


class PaddedVerdictTests(BoundsCase):
    def test_padded_verdict_is_an_error(self) -> None:
        self.expect(
            "CREATE TABLE scratch_padded_verdicts (verdict TEXT)",
            "INSERT INTO scratch_padded_verdicts VALUES (' fund'), ('defer '), ('consider')",
            "padded_verdict",
            {"verdict": 2},
            "error",
            partial=True,
        )

    def test_blank_verdict_is_not_padded(self) -> None:
        report, found = self.judge(
            "CREATE TABLE scratch_blank_verdicts (verdict TEXT)",
            "INSERT INTO scratch_blank_verdicts VALUES (' ')",
            "padded_verdict",
        )
        self.assertEqual(found, [])
        self.assertEqual(len(findings_for(report, "blank_verdict")), 1)
