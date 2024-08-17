"""Shape families: padded identifiers, blank actors, blank kinds.

Each corruption is written raw, the way a hand edit or a damaged
restore would leave it, because no domain path produces it --
which is exactly why the family exists. The honest neighbours
(null actor, null classification, unpadded code) must stay
unflagged: absence is a stated fact, blankness is not.
"""

from __future__ import annotations

import unittest

from railora import data_quality
from railora_fixtures import ServiceTestCase


def findings_for(case: ServiceTestCase, check: str) -> list[dict[str, object]]:
    report = data_quality.report(case.store, check=check)
    findings = report["findings"]
    assert isinstance(findings, list)
    return findings


class PaddedIdentifierTests(ServiceTestCase):
    def test_padded_service_code_is_an_error(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET code = ' IC1 ' WHERE code = 'IC1'")
        found = findings_for(self, "padded_identifier")
        assert any(f["table"] == "services" and f["column"] == "code" for f in found)
        assert data_quality.report(self.store)["partial"] is True

    def test_blank_code_stays_with_the_blank_family(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stations SET code = '   ' WHERE code = 'CRD'")
        padded = findings_for(self, "padded_identifier")
        assert all(f["table"] != "stations" for f in padded)
        blank = findings_for(self, "blank_code")
        assert any(f["table"] == "stations" for f in blank)


class BlankActorTests(ServiceTestCase):
    def test_blank_creator_is_a_warning_not_partial(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE stations SET created_by = '  ' WHERE code = 'ALP'")
        found = findings_for(self, "blank_actor")
        assert any(
            f["table"] == "stations" and f["column"] == "created_by" for f in found
        )
        whole = data_quality.report(self.store)
        assert whole["errors"] == 0
        assert whole["partial"] is False

    def test_null_actor_is_an_honest_absence(self) -> None:
        # The seeded registers carry unset *_by columns (an
        # approval that has not happened); none may be flagged.
        assert findings_for(self, "blank_actor") == []


class BlankClassificationTests(ServiceTestCase):
    def test_blank_kind_is_counted_where_it_sits(self) -> None:
        self.corrupt()
        tables = [
            str(row["name"])
            for row in self.store.fetchall(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        ]
        kinded = [
            table
            for table in tables
            if "kind"
            in [
                str(c["name"])
                for c in self.store.fetchall(f'PRAGMA table_info("{table}")')
            ]
            and self.store.fetchone(f'SELECT COUNT(*) AS n FROM "{table}"')["n"] > 0  # noqa: S608
        ]
        assert kinded, "seeded network should hold a kinded register"
        target = kinded[0]
        self.store.execute(f"UPDATE \"{target}\" SET kind = ' '")  # noqa: S608
        found = findings_for(self, "blank_classification")
        assert any(f["table"] == target and f["column"] == "kind" for f in found)

    def test_seeded_classifications_are_coherent(self) -> None:
        assert findings_for(self, "blank_classification") == []
        assert findings_for(self, "padded_identifier") == []


class BlankEnumSpellingTests(ServiceTestCase):
    def test_blank_role_and_channel_are_warnings(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_roles (role TEXT, channel TEXT, mode TEXT)"
        )
        self.store.execute(
            "INSERT INTO scratch_roles VALUES (' ', '', 'auto'), (NULL, 'phone', NULL)"
        )
        found = [
            f
            for f in findings_for(self, "blank_enum_spelling")
            if f["table"] == "scratch_roles"
        ]
        self.assertEqual({f["column"] for f in found}, {"role", "channel"})

    def test_seeded_enum_spellings_are_coherent(self) -> None:
        self.assertEqual(findings_for(self, "blank_enum_spelling"), [])


class PaddedEnumSpellingTests(ServiceTestCase):
    def test_padded_travel_class_is_an_error(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_classes (travel_class TEXT, outcome TEXT)"
        )
        self.store.execute(
            "INSERT INTO scratch_classes VALUES (' first', 'upheld '), ('standard', NULL)"
        )
        found = [
            f
            for f in findings_for(self, "padded_enum_spelling")
            if f["table"] == "scratch_classes"
        ]
        self.assertEqual({f["column"] for f in found}, {"travel_class", "outcome"})
        self.assertTrue(data_quality.report(self.store)["partial"])

    def test_blank_enum_stays_with_the_blank_family(self) -> None:
        self.store.execute("CREATE TABLE scratch_blank_modes (mode TEXT)")
        self.store.execute("INSERT INTO scratch_blank_modes VALUES ('   ')")
        padded = [
            f
            for f in findings_for(self, "padded_enum_spelling")
            if f["table"] == "scratch_blank_modes"
        ]
        self.assertEqual(padded, [])


if __name__ == "__main__":
    unittest.main()


class PaddedClassificationTests(ServiceTestCase):
    """A padded severity groups in a vocabulary of one."""

    def test_padded_kind_and_severity_are_errors(self) -> None:
        self.store.execute(
            "CREATE TABLE scratch_triage (kind TEXT, severity TEXT, category TEXT)"
        )
        self.store.execute(
            "INSERT INTO scratch_triage VALUES (' urgent', 'high ', 'signal')"
        )
        self.store.execute("INSERT INTO scratch_triage VALUES ('routine', NULL, '  ')")
        found = [
            f
            for f in findings_for(self, "padded_classification")
            if f["table"] == "scratch_triage"
        ]
        self.assertEqual({f["column"] for f in found}, {"kind", "severity"})
        self.assertEqual({f["severity"] for f in found}, {"error"})
        self.assertTrue(
            data_quality.report(self.store, check="padded_classification")["partial"]
        )

    def test_blank_classification_stays_with_the_blank_family(self) -> None:
        self.store.execute("CREATE TABLE scratch_blank_kinds (kind TEXT, note TEXT)")
        self.store.execute("INSERT INTO scratch_blank_kinds VALUES ('   ', 'triaged')")
        padded = findings_for(self, "padded_classification")
        self.assertTrue(all(f["table"] != "scratch_blank_kinds" for f in padded))
        blank = findings_for(self, "blank_classification")
        self.assertTrue(any(f["table"] == "scratch_blank_kinds" for f in blank))

    def test_seeded_classifications_are_unpadded(self) -> None:
        self.assertEqual(findings_for(self, "padded_classification"), [])
