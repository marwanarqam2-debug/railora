"""Published JSON Schemas state the validator's value semantics.

A schema that only states types lets an outside consumer accept
negative cents and spaced codes the importer then refuses. The
constraint fragment is derived from the same field-name rules
as the row validator, and every published schema carries it.
"""

from __future__ import annotations

import unittest

from railora import capacity_contract, capital_contract, interchange, revenue_contract
from railora.contract_validation import field_constraints, snapshot_json_schema


class FieldConstraintTests(unittest.TestCase):
    def test_magnitudes_state_a_zero_minimum(self) -> None:
        for field in (
            "price_cents",
            "starts_min",
            "share_bp",
            "score_percent",
            "weight_kg",
            "length_m",
            "advance_min_days",
            "safety_points",
        ):
            with self.subTest(field=field):
                self.assertEqual(field_constraints(field), {"minimum": 0})

    def test_signed_fields_state_no_minimum(self) -> None:
        self.assertEqual(field_constraints("delay_min"), {})
        self.assertEqual(field_constraints("adjustment_bp"), {})
        self.assertEqual(field_constraints("temp_at_least_tenths"), {})

    def test_years_dates_timestamps_and_codes_state_their_shape(self) -> None:
        self.assertEqual(field_constraints("starts_year"), {"minimum": 1800, "maximum": 2200})
        self.assertEqual(field_constraints("service_date")["format"], "date")
        self.assertEqual(field_constraints("opened_on")["format"], "date")
        self.assertEqual(field_constraints("created_at"), {"format": "date-time"})
        self.assertEqual(field_constraints("station_code"), {"pattern": r"^\S+$"})
        self.assertEqual(field_constraints("code"), {"pattern": r"^\S+$"})

    def test_snapshot_schema_carries_constraints_beside_types(self) -> None:
        schema = snapshot_json_schema(
            {"rows": {"code": "string", "amount_cents": "integer|null"}},
            title="Example",
        )
        properties = schema["properties"]
        assert isinstance(properties, dict)
        rows = properties["rows"]
        assert isinstance(rows, dict)
        fields = rows["items"]["properties"]  # type: ignore[index]
        self.assertEqual(fields["code"]["pattern"], r"^\S+$")  # type: ignore[index]
        self.assertEqual(fields["amount_cents"]["minimum"], 0)  # type: ignore[index]
        self.assertEqual(fields["amount_cents"]["type"], ["integer", "null"])  # type: ignore[index]


class PublishedSchemaTests(unittest.TestCase):
    def test_export_schema_bounds_money_and_dates(self) -> None:
        schema = interchange.import_schema()
        properties = schema["properties"]
        assert isinstance(properties, dict)
        stations = properties["stations"]["items"]["properties"]  # type: ignore[index]
        self.assertEqual(stations["code"]["pattern"], r"^\S+$")  # type: ignore[index]
        self.assertEqual(stations["opened_on"]["format"], "date")  # type: ignore[index]

    def test_domain_schemas_bound_their_shares_and_years(self) -> None:
        revenue = revenue_contract.contract_schema()["properties"]
        assert isinstance(revenue, dict)
        tiers = revenue["refund_policy_tiers"]["items"]["properties"]  # type: ignore[index]
        self.assertEqual(tiers["refund_bp"]["minimum"], 0)  # type: ignore[index]
        capital = capital_contract.contract_schema()["properties"]
        assert isinstance(capital, dict)
        programmes = capital["programmes"]["items"]["properties"]  # type: ignore[index]
        self.assertEqual(programmes["starts_year"]["minimum"], 1800)  # type: ignore[index]
        capacity = capacity_contract.contract_schema()["properties"]
        assert isinstance(capacity, dict)
        profiles = capacity["capacity_profiles"]["items"]["properties"]  # type: ignore[index]
        self.assertEqual(profiles["max_utilisation_bp"]["minimum"], 0)  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
