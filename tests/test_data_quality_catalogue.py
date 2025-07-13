"""The coherence catalogue: every family, stated in plain words.

Findings name families; the catalogue says what each one judges
and whether it can make the answer partial, so an operator or a
probe author needs no source open. A family added without a
description must fail here rather than ship unexplained.
"""

from __future__ import annotations

from railora import data_quality
from railora_fixtures import ServiceTestCase


class CatalogueTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.catalogue = data_quality.catalogue()

    def test_every_family_is_described_once(self) -> None:
        catalogue = self.catalogue
        entries = catalogue["checks"]
        assert isinstance(entries, list)
        assert [entry["check"] for entry in entries] == list(data_quality.check_names())
        assert catalogue["count"] == len(entries) == len(data_quality.FAMILIES) + 1
        assert set(data_quality.FAMILY_DESCRIPTIONS) == set(data_quality.check_names())
        for entry in entries:
            assert len(str(entry["description"])) > 30, entry["check"]
            assert entry["makes_partial"] is (entry["severity"] == "error")

    def test_severity_counts_add_up(self) -> None:
        catalogue = self.catalogue
        assert catalogue["errors"] + catalogue["warnings"] == catalogue["count"]  # type: ignore[operator]
        assert catalogue["partial"] is False
        by_name = {entry["check"]: entry for entry in catalogue["checks"]}  # type: ignore[union-attr]
        assert by_name["inverted_date_range"]["severity"] == "error"
        assert by_name["negative_measure"]["severity"] == "warning"
        assert by_name["foreign_key"]["makes_partial"] is True

    def test_catalogue_through_the_cli_scans_nothing(self) -> None:
        self.corrupt()
        self.store.execute("UPDATE services SET status = '' WHERE code = 'IC1'")
        status, payload = self.run_cli("data-quality", "--catalogue")
        assert status == 0
        assert payload["count"] == len(data_quality.check_names())
        assert "findings" not in payload
        status, narrowed = self.run_cli("data-quality", "--check", "blank_status")
        assert status == 1
        findings = narrowed["findings"]
        assert isinstance(findings, list) and findings
        assert {finding["check"] for finding in findings} == {"blank_status"}
