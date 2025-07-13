"""Contract tokens and labels: references, lifecycle words, names.

Codes were already judged as single tokens; references and
status/kind words address and state a row the same way, while a
name or title may hold spaces but may not be blank. Seat, gauge
and hour measures join the magnitude suffixes, and a stamp must
carry its time, not merely its day.
"""

from __future__ import annotations

from railora.contract_validation import field_constraints, semantic_problem

REFUSED_TOKENS = (
    ("reference", "TKT 1042"),
    ("reference", "  "),
    ("status", "in progress"),
    ("kind", ""),
    ("name", "   "),
    ("title", ""),
    ("quota_seats", -2),
    ("gauge_mm", -1435),
    ("min_hours", -1),
    ("paid_at", "2026-12-24"),
)


def test_spaced_tokens_and_blank_labels_are_refused() -> None:
    for field, value in REFUSED_TOKENS:
        problem = semantic_problem(field, value)
        assert problem is not None, (field, value)


def test_legitimate_tokens_labels_and_measures_pass() -> None:
    assert semantic_problem("reference", "TKT-1042") is None
    assert semantic_problem("status", "in_progress") is None
    assert semantic_problem("name", "Alpine Central") is None
    assert semantic_problem("title", "Winter timetable") is None
    assert semantic_problem("gauge_mm", 1435) is None
    assert semantic_problem("paid_at", "2026-12-24T09:30:00+00:00") is None


def test_schema_states_the_same_token_and_label_shapes() -> None:
    assert field_constraints("reference") == {"pattern": r"^\S+$"}
    assert field_constraints("status") == {"pattern": r"^\S+$"}
    assert field_constraints("name") == {"pattern": r"\S"}
    assert field_constraints("quota_seats") == {"minimum": 0}
    assert field_constraints("gauge_mm") == {"minimum": 0}
