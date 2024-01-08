"""Roster periods, weekly templates, duty swaps and fatigue.

A roster period is the planning horizon a roster is built for: it
carries the duty-rule limits its dates are judged by (see
:mod:`railora.duty_rules`), moves draft -> published -> locked, and
once locked freezes every roster inside it. Weekly templates state the
pattern a member is meant to work -- seven characters, Monday first,
``D`` day duty, ``N`` night duty, ``O`` off, ``.`` unplanned -- and
adherence is derived from the actual roster, never stored. Duty swaps,
fatigue and escalation live in :mod:`railora.roster_swaps`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from railora import crew, crew_coverage, duty_rules, records, values
from railora.errors import ConflictError, StateError, ValidationError
from railora.store import Store, utc_now_iso

PERIOD_STATUSES = ("draft", "published", "locked")
PATTERN_MARKS = frozenset("DNO.")
_RULE_BOUNDS = {
    "max_duty_min": (60, 960),
    "min_rest_min": (0, 1440),
    "weekly_cap_min": (60, 5040),
    "max_consecutive_days": (1, 14),
    "max_night_duties": (0, 7),
}


@dataclass(frozen=True)
class RosterPeriod(records.Record):
    id: int
    code: str
    name: str
    starts_on: str
    ends_on: str
    status: str
    max_duty_min: int
    min_rest_min: int
    weekly_cap_min: int
    max_consecutive_days: int
    max_night_duties: int
    require_certificates: bool
    created_by: str
    published_by: str | None = None
    locked_by: str | None = None

    @property
    def days(self) -> int:
        span = date.fromisoformat(self.ends_on) - date.fromisoformat(self.starts_on)
        return span.days + 1

    def presentation_extra(self) -> values.Report:
        return {"days": self.days}


@dataclass(frozen=True)
class RosterTemplate(records.Record):
    id: int
    code: str
    name: str
    role: str
    pattern: str
    created_by: str

    def presentation_extra(self) -> values.Report:
        return {
            "day_duties": self.pattern.count("D"),
            "night_duties": self.pattern.count("N"),
            "off_days": self.pattern.count("O"),
        }


_period_from_row = records.row_factory(RosterPeriod)
_template_from_row = records.row_factory(RosterTemplate)


def _period_code(code: str) -> str:
    return values.require_code(code, field="roster period code")


def get_period(store: Store, code: str) -> RosterPeriod:
    wanted = _period_code(code)
    row = store.fetchone("SELECT * FROM roster_periods WHERE code = ?", (wanted,))
    found = records.require_found(row, f"roster period {wanted} does not exist", "period_not_found")
    return _period_from_row(found)


def create_period(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    *,
    starts_on: str,
    ends_on: str,
    require_certificates: bool = False,
    **limits: int | None,
) -> RosterPeriod:
    """Open a draft roster period, optionally tightening the rule limits."""
    period_code = _period_code(code)
    period_name = values.require_text(name, field="period name", max_length=120)
    start, end = values.parse_date_range(starts_on, ends_on, max_days=366)
    unknown = sorted(set(limits) - set(_RULE_BOUNDS))
    if unknown:
        raise ValidationError(f"unknown roster limit {unknown[0]}", code="unknown_roster_limit")
    defaults = duty_rules.DEFAULT_RULES
    chosen = {
        "max_duty_min": defaults.max_duty_min,
        "min_rest_min": defaults.min_rest_min,
        "weekly_cap_min": defaults.weekly_cap_min,
        "max_consecutive_days": defaults.max_consecutive_days,
        "max_night_duties": defaults.max_night_duties_per_week,
    }
    for limit_name, (low, high) in _RULE_BOUNDS.items():
        supplied = limits.get(limit_name)
        if supplied is not None:
            chosen[limit_name] = values.require_int_range(
                supplied, field=limit_name, minimum=low, maximum=high
            )
    with store.mutation(actor) as who:
        if store.fetchone("SELECT id FROM roster_periods WHERE code = ?", (period_code,)):
            raise ConflictError(f"roster period {period_code} already exists", code="period_exists")
        store.insert_audited(
            who,
            "INSERT INTO roster_periods(code, name, starts_on, ends_on, max_duty_min, "
            "min_rest_min, weekly_cap_min, max_consecutive_days, max_night_duties, "
            "require_certificates, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                period_code,
                period_name,
                start.isoformat(),
                end.isoformat(),
                chosen["max_duty_min"],
                chosen["min_rest_min"],
                chosen["weekly_cap_min"],
                chosen["max_consecutive_days"],
                chosen["max_night_duties"],
                int(require_certificates),
            ),
            ("roster.period_create", "roster_period", period_code, period_name),
        )
    return get_period(store, period_code)


def list_periods(store: Store, *, status: str | None = None) -> list[RosterPeriod]:
    wanted = values.choice_or_none(status, PERIOD_STATUSES, field="status")
    return store.query(
        "SELECT * FROM roster_periods WHERE (? IS NULL OR status = ?) ORDER BY starts_on, code",
        (wanted, wanted),
        _period_from_row,
    )


def _advance_period(
    store: Store, actor: str | None, code: str, *, from_status: str, to_status: str, column: str
) -> RosterPeriod:
    with store.mutation(actor) as who:
        period = get_period(store, code)
        if period.status != from_status:
            raise StateError(
                f"roster period {period.code} is {period.status}; only a "
                f"{from_status} period can become {to_status}",
                code="period_bad_transition",
            )
        if column == "published_by":
            store.execute(
                "UPDATE roster_periods SET status = ?, published_by = ? WHERE id = ?",
                (to_status, who, period.id),
            )
        else:
            store.execute(
                "UPDATE roster_periods SET status = ?, locked_by = ? WHERE id = ?",
                (to_status, who, period.id),
            )
        store.audit(who, f"roster.period_{to_status}", "roster_period", period.code, to_status)
    return get_period(store, code)


def publish_period(store: Store, actor: str | None, code: str) -> RosterPeriod:
    """Publish a draft period: its limits and templates are now the plan."""
    return _advance_period(
        store, actor, code, from_status="draft", to_status="published", column="published_by"
    )


def lock_period(store: Store, actor: str | None, code: str) -> RosterPeriod:
    """Lock a published period, freezing every roster inside its dates."""
    return _advance_period(
        store, actor, code, from_status="published", to_status="locked", column="locked_by"
    )


def _template_member_rows(store: Store, period_id: int) -> list[sqlite3.Row]:
    return store.fetchall(
        "SELECT c.code AS crew, t.code AS template, t.pattern AS pattern "
        "FROM roster_template_members m "
        "JOIN roster_templates t ON t.id = m.template_id "
        "JOIN crew_members c ON c.id = m.crew_id WHERE m.period_id = ? ORDER BY c.code",
        (period_id,),
    )


def period_detail(store: Store, code: str) -> values.Report:
    period = get_period(store, code)
    gaps = crew_coverage.coverage_gaps(store, period.starts_on, period.ends_on)
    member_rows = _template_member_rows(store, period.id)
    return {
        **period.to_dict(),
        "template_members": [dict(row) for row in member_rows],
        "services": gaps["services"],
        "uncovered_services": gaps["uncovered_services"],
        "uncovered_roles": gaps["gaps"],
        "partial": bool(gaps["gaps"]),
    }


def get_template(store: Store, code: str) -> RosterTemplate:
    wanted = values.require_code(code, field="template code")
    row = store.fetchone("SELECT * FROM roster_templates WHERE code = ?", (wanted,))
    found = records.require_found(
        row, f"roster template {wanted} does not exist", "template_not_found"
    )
    return _template_from_row(found)


def create_template(
    store: Store, actor: str | None, code: str, name: str, *, role: str, pattern: str
) -> RosterTemplate:
    """Define a weekly pattern: 7 marks Monday-first from D, N, O and dot."""
    template_code = values.require_code(code, field="template code")
    template_name = values.require_text(name, field="template name", max_length=120)
    template_role = values.require_choice(role, crew.CREW_ROLES, field="role")
    marks = pattern.strip().upper()
    if len(marks) != 7 or not set(marks) <= PATTERN_MARKS:
        raise ValidationError(
            "pattern must be 7 marks from D (day), N (night), O (off), . (unplanned)",
            code="bad_roster_pattern",
        )
    if "D" not in marks and "N" not in marks:
        raise ValidationError("pattern plans no duties at all", code="bad_roster_pattern")
    with store.mutation(actor) as who:
        if store.fetchone("SELECT id FROM roster_templates WHERE code = ?", (template_code,)):
            raise ConflictError(
                f"roster template {template_code} already exists", code="template_exists"
            )
        store.insert_audited(
            who,
            "INSERT INTO roster_templates(code, name, role, pattern, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                template_code,
                template_name,
                template_role,
                marks,
            ),
            ("roster.template_create", "roster_template", template_code, marks),
        )
    return get_template(store, template_code)


def list_templates(store: Store, *, role: str | None = None) -> list[RosterTemplate]:
    wanted = values.choice_or_none(role, crew.CREW_ROLES, field="role")
    return store.query(
        "SELECT * FROM roster_templates WHERE (? IS NULL OR role = ?) ORDER BY code",
        (wanted, wanted),
        _template_from_row,
    )


def assign_template(
    store: Store, actor: str | None, period_code: str, template_code: str, crew_code: str
) -> values.Report:
    """Put a member on a weekly template for one roster period."""
    with store.mutation(actor) as who:
        period = get_period(store, period_code)
        if period.status == "locked":
            raise StateError(f"roster period {period.code} is locked", code="roster_locked")
        template = get_template(store, template_code)
        assign_member = crew.get_member(store, crew_code)
        if assign_member.role != template.role:
            raise ValidationError(
                f"{assign_member.code} is a {assign_member.role}; template {template.code} "
                f"is for {template.role}s",
                code="template_role_mismatch",
            )
        try:
            store.execute(
                "INSERT INTO roster_template_members"
                "(period_id, template_id, crew_id, assigned_by, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (period.id, template.id, assign_member.id, who, utc_now_iso()),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"{assign_member.code} already has a template in {period.code}",
                code="template_already_assigned",
            ) from exc
        store.audit(
            who,
            "roster.template_assign",
            "roster_period",
            period.code,
            f"{assign_member.code} on {template.code}",
        )
    return {
        "period": period.code,
        "template": template.code,
        "pattern": template.pattern,
        "crew": assign_member.code,
        "role": assign_member.role,
    }


def template_adherence(store: Store, period_code: str) -> values.Report:
    """Planned pattern against the actual roster, member by member."""
    period = get_period(store, period_code)
    member_rows = _template_member_rows(store, period.id)
    start = date.fromisoformat(period.starts_on)
    member_entries: list[values.Report] = []
    total_mismatches = 0
    for row in member_rows:
        member = crew.get_member(store, str(row["crew"]))
        actual: dict[date, str] = {}
        for service, window in crew.duties_for(store, member):
            duty_day = date.fromisoformat(service.service_date)
            mark = "N" if duty_rules.is_night_window(window) else "D"
            if actual.get(duty_day) != "N":
                actual[duty_day] = mark
        matched = planned = 0
        mismatches: list[values.Report] = []
        for offset in range(period.days):
            day = start + timedelta(days=offset)
            expected = str(row["pattern"])[day.weekday()]
            if expected == ".":
                continue
            planned += 1
            worked = actual.get(day, "O")
            if worked == expected:
                matched += 1
            else:
                mismatches.append({"date": day.isoformat(), "expected": expected, "actual": worked})
        total_mismatches += len(mismatches)
        member_entries.append(
            {
                "crew": member.code,
                "template": row["template"],
                "pattern": row["pattern"],
                "planned_days": planned,
                "matched_days": matched,
                "mismatches": mismatches,
            }
        )
    return {
        "period": period.code,
        "status": period.status,
        "members": member_entries,
        "mismatch_count": total_mismatches,
        "partial": bool(total_mismatches),
    }
