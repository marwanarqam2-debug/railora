"""Duplicate natural keys inside one contract array.

Each row can be well-formed alone while two rows claim the same
station code or notice reference. The array judge now states the
repeat at the later row, so a payload is refused whole instead
of conflicting halfway through an import.
"""

from __future__ import annotations

from railora.contract_validation import (
    array_problems,
    duplicate_key_problems,
    specs_from_field_types,
)

SPECS = specs_from_field_types(
    {
        "stations": {"code": "text!", "name": "text!"},
        "notices": {"reference": "text!", "headline": "text!"},
        "stops": {"station_code": "text!", "seq": "int!"},
    }
)


def test_repeated_station_code_names_the_first_row() -> None:
    rows = [
        {"code": "ALP", "name": "Alpine"},
        {"code": "BRK", "name": "Brook"},
        {"code": "ALP", "name": "Again"},
    ]
    problems = duplicate_key_problems("stations", rows)
    assert len(problems) == 1
    assert problems[0]["row"] == 3
    assert problems[0]["field"] == "code"
    assert "first stated at row 1" in str(problems[0]["problem"])


def test_repeated_reference_and_distinct_keys() -> None:
    notices = [
        {"reference": "N-1"},
        {"reference": "N-2"},
        {"reference": "N-1"},
        {"reference": "N-1"},
    ]
    assert [p["row"] for p in duplicate_key_problems("notices", notices)] == [3, 4]
    assert duplicate_key_problems("stations", [{"code": "ALP"}, {"code": "BRK"}]) == []


def test_blank_and_wrong_typed_keys_are_not_counted_twice() -> None:
    rows = [
        {"code": ""},
        {"code": ""},
        {"code": None},
        {"code": 7},
        {"code": 7},
        "junk",
    ]
    assert duplicate_key_problems("stations", rows) == []


def test_array_judge_carries_duplicate_problems() -> None:
    payload = {
        "stations": [
            {"code": "ALP", "name": "Alpine"},
            {"code": "ALP", "name": "Alpine Two"},
        ],
        "notices": [{"reference": "N-9", "headline": "Works"}],
        "stops": [{"station_code": "ALP", "seq": 1}, {"station_code": "ALP", "seq": 2}],
    }
    problems, counts = array_problems(SPECS, payload)
    assert counts == {"stations": 2, "notices": 1, "stops": 2}
    duplicates = [p for p in problems if "duplicate" in str(p["problem"])]
    assert [(p["array"], p["row"]) for p in duplicates] == [("stations", 2)]
