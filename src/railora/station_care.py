"""Lost children and vulnerable passengers at stations.

A vulnerable-passenger case is a clock: reported, searching,
reunited, escalated or closed, with the minutes between report and
reunion derived rather than remembered. Reuniting requires naming
who the person was reunited with; escalating requires saying why;
a lost child who is not found quickly is exactly the case the
escalation path exists for, so the open-case list is ordered oldest
first and the report states the slowest reunion, not just the mean.
Cases may link the assistance booking and the lost-property item
that belong to the same incident, joining records instead of copying
them.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, values
from railora.errors import ConflictError, Transitions, require_transition
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, parse_date, require_choice, require_int_range

CASE_KINDS = ("lost_child", "vulnerable_adult", "separated_group")
CASE_STATUSES = ("reported", "searching", "reunited", "escalated", "closed")
AGE_BANDS = ("under_5", "5_11", "12_17", "adult", "older_adult")
_CASE_TRANSITIONS: Transitions = {
    "reported": ("searching", "reunited", "escalated", "closed"),
    "searching": ("reunited", "escalated", "closed"),
    "escalated": ("searching", "reunited", "closed"),
    "reunited": ("closed",),
    "closed": (),
}


@dataclass(frozen=True)
class VulnerableCase(records.Record):
    id: int
    reference: str
    station_code: str
    kind: str
    status: str
    reported_on: str
    reported_min: int
    description: str
    last_seen: str
    age_band: str
    assistance_reference: str | None
    lost_property_reference: str | None
    found_min: int | None
    reunited_with: str
    safeguarding_referral: bool
    escalation_reason: str
    created_by: str

    presentation_drop = ("id", "reported_min", "found_min")

    @property
    def open(self) -> bool:
        return self.status in ("reported", "searching", "escalated")

    @property
    def minutes_to_reunion(self) -> int | None:
        if self.found_min is None:
            return None
        return self.found_min - self.reported_min

    def presentation_extra(self) -> values.Report:
        return {
            "reported_at": values.format_clock(self.reported_min),
            "found_at": values.format_clock(self.found_min) if self.found_min else None,
            "minutes_to_reunion": self.minutes_to_reunion,
            "open": self.open,
        }


_CASE_SELECT = "SELECT * FROM vulnerable_cases "
_case_from_row = records.row_factory(VulnerableCase)
get_case = records.reference_getter(
    _CASE_SELECT + "WHERE reference = ?", _case_from_row, "vulnerable case"
)


def _linked_reference(
    store: Store, table_query: str, reference: str | None, what: str
) -> str | None:
    if not reference:
        return None
    wanted = values.normalise_reference(reference)
    if store.fetchone(table_query, (wanted,)) is None:
        raise ConflictError(f"{what} {wanted} does not exist", code="station_care_link")
    return wanted


def report_case(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    kind: str,
    reported_on: str,
    reported_min: int,
    description: str,
    last_seen: str = "",
    age_band: str = "",
    assistance_reference: str | None = None,
    lost_property_reference: str | None = None,
) -> VulnerableCase:
    """Open a lost-child / vulnerable-passenger case at a station."""
    chosen_kind = require_choice(kind, CASE_KINDS, field="kind")
    day = parse_date(reported_on, field="reported_on").isoformat()
    minute = require_int_range(reported_min, field="reported_at", minimum=0, maximum=1439)
    described = values.require_text(description, field="description", max_length=500)
    seen = values.optional_text(last_seen, field="last_seen", max_length=500)
    band = require_choice(age_band, AGE_BANDS, field="age_band") if age_band else ""
    if chosen_kind == "lost_child" and band in ("adult", "older_adult"):
        raise ConflictError(
            "a lost child case cannot carry an adult age band", code="case_age_band"
        )
    with store.mutation(actor) as who:
        station = network.require_station_code(store, station_code)
        assistance = _linked_reference(
            store,
            "SELECT id FROM assistance_bookings WHERE reference = ?",
            assistance_reference,
            "assistance booking",
        )
        lost = _linked_reference(
            store,
            "SELECT id FROM lost_property WHERE reference = ?",
            lost_property_reference,
            "lost property item",
        )
        reference = records.new_reference(store, "vulnerable_cases", "VC")
        store.execute(
            "INSERT INTO vulnerable_cases(reference, station_code, kind, "
            "reported_on, reported_min, description, last_seen, age_band, "
            "assistance_reference, lost_property_reference, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station,
                chosen_kind,
                day,
                minute,
                described,
                seen,
                band,
                assistance,
                lost,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(who, "vulnerable.report", "vulnerable_case", reference, chosen_kind)
    return get_case(store, reference)


def transition_case(
    store: Store,
    actor: str | None,
    reference: str,
    target: str,
    *,
    found_min: int | None = None,
    reunited_with: str = "",
    reason: str = "",
    safeguarding_referral: bool = False,
) -> VulnerableCase:
    """Search, reunite, escalate or close a case, with its evidence."""
    wanted = require_choice(target, CASE_STATUSES, field="status")
    minute = (
        require_int_range(found_min, field="found_at", minimum=0, maximum=2879)
        if found_min is not None
        else None
    )
    with_whom = values.optional_text(reunited_with, field="reunited_with")
    why = values.optional_text(reason, field="reason", max_length=500)
    with store.mutation(actor) as who:
        case = get_case(store, reference)
        require_transition(f"case {case.reference}", case.status, wanted, _CASE_TRANSITIONS)
        referral = int(bool(safeguarding_referral) or case.safeguarding_referral)
        if wanted == "reunited":
            if minute is None or not with_whom:
                raise ConflictError(
                    "reuniting needs the minute found and who they were reunited with",
                    code="case_reunion_evidence",
                )
            if minute < case.reported_min:
                raise ConflictError(
                    "a person cannot be found before they were reported",
                    code="case_found_before_report",
                )
            store.execute(
                "UPDATE vulnerable_cases SET status = 'reunited', found_min = ?, "
                "reunited_with = ?, safeguarding_referral = ? WHERE id = ?",
                (minute, with_whom, referral, case.id),
            )
        elif wanted == "escalated":
            if not why:
                raise ConflictError("escalating a case needs a reason", code="case_escalation")
            store.execute(
                "UPDATE vulnerable_cases SET status = 'escalated', "
                "escalation_reason = ?, safeguarding_referral = ? WHERE id = ?",
                (why, referral, case.id),
            )
        else:
            store.execute(
                "UPDATE vulnerable_cases SET status = ?, safeguarding_referral = ? WHERE id = ?",
                (wanted, referral, case.id),
            )
        store.audit(
            who,
            f"vulnerable.{wanted}",
            "vulnerable_case",
            case.reference,
            why or with_whom or case.kind,
        )
    return get_case(store, reference)


def list_cases(
    store: Store,
    *,
    station_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[VulnerableCase]:
    station = network.station_code_or_none(store, station_code)
    return records.filtered_list(
        store,
        _CASE_SELECT,
        ("station_code", "status", "kind"),
        (
            station,
            choice_or_none(status, CASE_STATUSES, field="status"),
            choice_or_none(kind, CASE_KINDS, field="kind"),
        ),
        "reported_on, reported_min, station_code",
        _case_from_row,
    )


def open_cases(store: Store, station_code: str | None = None) -> list[VulnerableCase]:
    """Unresolved cases oldest first: the longest wait leads the list."""
    return [case for case in list_cases(store, station_code=station_code) if case.open]


def care_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Reunion speed and escalations over a range."""
    first, last = values.year_range_text(from_date, to_date)
    cases = [case for case in list_cases(store) if first <= case.reported_on <= last]
    reunions = [case.minutes_to_reunion for case in cases if case.minutes_to_reunion is not None]
    return {
        **values.range_fields(first, last),
        "cases": len(cases),
        "reunited": len(reunions),
        "escalated": sum(1 for case in cases if case.status == "escalated"),
        "still_open": sum(1 for case in cases if case.open),
        "safeguarding_referrals": sum(1 for case in cases if case.safeguarding_referral),
        "mean_minutes_to_reunion": values.mean_or_none(sum(reunions), len(reunions)),
        "slowest_reunion_min": max(reunions) if reunions else None,
    }
