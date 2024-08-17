"""Dangerous-goods segregation: rules as data, consists judged whole.

Wagonload consolidation originally carried four forbidden hazard
pairs as a constant in the load code. That was right for one load
and wrong for a railway: segregation is a rule book an operator
must be able to tighten, audit and quote, and a consist check must
read the same rules a load check reads or the two will drift. The
rules now live in a register seeded with those four pairs; a rule
either forbids a pair in one consist outright or demands a stated
number of barrier wagons between them.

Judging is positional. A consist is an ordered list of hazard
classes (with wagon codes where known); every pair is checked
against the active rules, and a separation rule is met only when
enough wagons stand between the pair. Placarding is judged beside
segregation: a wagon carrying a hazard class must be permitted for
it, which :mod:`railora.wagons` already states per profile.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from railora import freight_flows, records, values, wagons
from railora.errors import ConflictError, StateError
from railora.records import choice_filters, insert_register
from railora.store import Store

HAZARD_CLASSES = freight_flows.HAZARD_CLASSES
DANGEROUS_CLASSES = tuple(hazard for hazard in HAZARD_CLASSES if hazard != "none")
RULE_KINDS = ("forbidden", "separation")
RULE_STATUSES = ("active", "retired")


@dataclass(frozen=True)
class SegregationRule(records.ReferencedRecord):
    id: int
    reference: str
    hazard_a: str
    hazard_b: str
    rule: str
    separation_wagons: int
    note: str
    status: str
    created_by: str


_rule_from_row = records.row_factory(SegregationRule)
get_rule = records.reference_getter(
    "SELECT * FROM dg_segregation_rules WHERE reference = ?",
    _rule_from_row,
    "segregation rule",
)
list_rules = records.list_factory(
    "SELECT * FROM dg_segregation_rules ",
    _rule_from_row,
    "hazard_a, hazard_b",
    (
        *choice_filters(
            ("status", "status", RULE_STATUSES), ("rule", "rule", RULE_KINDS)
        ),
    ),
)


def _pair(first: str, second: str) -> tuple[str, str]:
    """A hazard pair in canonical order, both genuinely dangerous."""
    hazards = sorted(
        values.require_choice(hazard, DANGEROUS_CLASSES, field="hazard_class")
        for hazard in (first, second)
    )
    if hazards[0] == hazards[1]:
        raise ConflictError(
            "a segregation rule names two different hazard classes",
            code="segregation_same_class",
        )
    return hazards[0], hazards[1]


def add_rule(
    store: Store,
    actor: str | None,
    hazard_a: str,
    hazard_b: str,
    *,
    rule: str = "forbidden",
    separation_wagons: int = 0,
    note: str = "",
) -> SegregationRule:
    """Add or tighten a segregation rule for one hazard pair."""
    first, second = _pair(hazard_a, hazard_b)
    kind = values.require_choice(rule, RULE_KINDS, field="rule")
    separation = values.int_range(separation_wagons, "separation_wagons", 0, 50)
    if kind == "separation" and not separation:
        raise ConflictError(
            "a separation rule states its barrier wagons",
            code="separation_wagons_required",
        )
    if kind == "forbidden" and separation:
        raise ConflictError(
            "a forbidden pair takes no separation count",
            code="separation_not_forbidden",
        )
    remark = values.note_text(note)
    with store.mutation(actor) as who:
        live = store.fetchone(
            "SELECT reference FROM dg_segregation_rules WHERE hazard_a = ? "
            "AND hazard_b = ? AND status = 'active'",
            (first, second),
        )
        if live is not None:
            raise ConflictError(
                f"{live['reference']} already rules {first} against {second}; "
                "retire it before restating",
                code="segregation_rule_exists",
            )
        reference = records.new_reference(store, "dg_segregation_rules", "DGR")
        insert_register(
            store,
            who,
            "dg_segregation_rules",
            (
                "wagon.dg_rule_add",
                "dg_segregation_rule",
                reference,
                f"{first}/{second} {kind}",
            ),
            reference,
            hazard_a=first,
            hazard_b=second,
            rule=kind,
            separation_wagons=separation,
            note=remark,
        )
    return get_rule(store, reference)


def retire_rule(store: Store, actor: str | None, reference: str) -> SegregationRule:
    """Retire a rule; the pair is then judged by any successor rule."""
    with store.mutation(actor) as who:
        rule = get_rule(store, reference)
        if rule.status != "active":
            raise StateError(
                f"rule {rule.reference} is already retired", code="dg_rule_retired"
            )
        records.update_status(
            store,
            who,
            "dg_segregation_rules",
            rule.id,
            "retired",
            ("wagon.dg_rule_retire", "dg_segregation_rule", rule.reference, ""),
        )
    return get_rule(store, reference)


def active_rules(store: Store) -> dict[tuple[str, str], SegregationRule]:
    return {
        (rule.hazard_a, rule.hazard_b): rule
        for rule in list_rules(store, status="active")
    }


@dataclass(frozen=True)
class ConsistEntry:
    """One wagon in a judged consist: code where known, hazard always."""

    hazard_class: str
    wagon: str | None = None


def judge_consist(store: Store, entries: list[ConsistEntry]) -> values.Report:
    """Judge an ordered consist against every active segregation rule."""
    judged = [
        ConsistEntry(
            values.require_choice(
                entry.hazard_class, HAZARD_CLASSES, field="hazard_class"
            ),
            entry.wagon,
        )
        for entry in entries
    ]
    rules = active_rules(store)
    violations: list[values.Report] = []
    for (left_at, left), (right_at, right) in combinations(enumerate(judged), 2):
        if "none" in (left.hazard_class, right.hazard_class):
            continue
        if left.hazard_class == right.hazard_class:
            continue
        pair = tuple(sorted((left.hazard_class, right.hazard_class)))
        rule = rules.get((pair[0], pair[1]))
        if rule is None:
            continue
        between = right_at - left_at - 1
        if rule.rule == "forbidden" or between < rule.separation_wagons:
            violations.append(
                {
                    "rule": rule.reference,
                    "rule_kind": rule.rule,
                    "hazards": [left.hazard_class, right.hazard_class],
                    "wagons": [left.wagon, right.wagon],
                    "positions": [left_at + 1, right_at + 1],
                    "barrier_wagons": between,
                    "required_barrier_wagons": rule.separation_wagons,
                    "detail": (
                        f"{left.hazard_class} and {right.hazard_class} "
                        + (
                            "may never share a consist"
                            if rule.rule == "forbidden"
                            else f"need {rule.separation_wagons} barrier wagon(s), have {between}"
                        )
                    ),
                }
            )
    hazards_present = sorted({entry.hazard_class for entry in judged} - {"none"})
    return {
        "wagons": len(judged),
        "hazards_present": hazards_present,
        "entries": [
            {
                "position": at + 1,
                "wagon": entry.wagon,
                "hazard_class": entry.hazard_class,
            }
            for at, entry in enumerate(judged)
        ],
        "violations": violations,
        "compliant": not violations,
        "partial": bool(violations),
    }


def require_segregated(store: Store, hazards: list[str]) -> None:
    """Refuse a hazard set that breaks a forbidden pair, load-style.

    Consolidation judges membership, not order, so only forbidden
    pairs bite here; separation is a consist-order judgement.
    """
    verdict = judge_consist(store, [ConsistEntry(hazard) for hazard in hazards])
    forbidden = [
        row
        for row in values.report_rows(verdict["violations"])
        if row["rule_kind"] == "forbidden"
    ]
    if forbidden:
        first = forbidden[0]
        pair = values.text_rows(first["hazards"])
        raise ConflictError(
            f"{pair[0]} freight segregates from {pair[1]} freight in one load",
            code="hazard_segregation",
        )


def check_load(store: Store, load_reference: str) -> values.Report:
    """Segregation and placarding for one wagonload's member flows.

    Member flows are judged in consolidation order; where a wagon
    assignment names the wagon behind a flow, its profile permit is
    judged too, so an unpermitted wagon is named before departure.
    """
    # Loads judge segregation through here, so this reads the load row
    # directly rather than importing the load module back.
    wanted = values.normalise_reference(load_reference)
    load = records.require_found(
        store.fetchone(
            "SELECT id, reference, status FROM freight_loads WHERE reference = ?",
            (wanted,),
        ),
        f"freight load {wanted} does not exist",
        "load_not_found",
    )
    members = records.dict_rows(
        store,
        "SELECT f.id AS flow_id, f.reference AS reference, "
        "f.hazard_class AS hazard_class FROM freight_load_flows lf "
        "JOIN freight_flows f ON f.id = lf.flow_id WHERE lf.load_id = ? ORDER BY lf.rowid",
        (int(load["id"]),),
    )
    entries: list[ConsistEntry] = []
    placard_problems: list[values.Report] = []
    for member in members:
        assignment = store.fetchone(
            "SELECT u.code AS unit_code FROM wagon_assignments a "
            "JOIN stock_units u ON u.id = a.unit_id WHERE a.flow_id = ? "
            "AND a.status <> 'cancelled' ORDER BY a.id LIMIT 1",
            (member["flow_id"],),
        )
        wagon_code = str(assignment["unit_code"]) if assignment is not None else None
        entries.append(ConsistEntry(str(member["hazard_class"]), wagon_code))
        if wagon_code is not None:
            profile = wagons.profile_or_none(
                store, wagons.require_wagon(store, wagon_code).id
            )
            if profile is None:
                placard_problems.append(
                    {
                        "wagon": wagon_code,
                        "code": "wagon_profile_not_found",
                        "detail": f"wagon {wagon_code} has no fleet profile",
                    }
                )
            elif str(member["hazard_class"]) not in profile.hazards:
                placard_problems.append(
                    {
                        "wagon": wagon_code,
                        "code": "hazard_not_permitted",
                        "detail": f"wagon {wagon_code} is not permitted for "
                        f"{member['hazard_class']} freight",
                    }
                )
    verdict = judge_consist(store, entries)
    return {
        "load": str(load["reference"]),
        "load_status": str(load["status"]),
        "flows": [member["reference"] for member in members],
        **verdict,
        "placard_problems": placard_problems,
        "compliant": bool(verdict["compliant"]) and not placard_problems,
        "partial": bool(verdict["partial"]) or bool(placard_problems),
    }


def segregation_board(store: Store) -> values.Report:
    """Active rules and every open load judged against them."""
    loads = records.dict_rows(
        store,
        "SELECT reference FROM freight_loads WHERE status IN ('open', 'sealed') ORDER BY id",
        (),
    )
    judged = [check_load(store, str(row["reference"])) for row in loads]
    return {
        "rules": [rule.to_dict() for rule in list_rules(store, status="active")],
        "loads_judged": len(judged),
        "loads": judged,
        "non_compliant": sum(1 for row in judged if not row["compliant"]),
        "partial": any(bool(row["partial"]) for row in judged),
    }
