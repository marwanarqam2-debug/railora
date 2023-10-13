"""Weather equipment: the kit on each unit that weather depends on.

Treatment runs and seasonal plans assume the fleet can answer: sanders
that actually lay sand, wipers and demisters for fog and snow, cab and
saloon heating and cooling for heat and cold, de-icing gear for the
first frost. Equipment checks record each powered unit's weather kit
by kind, with a result, a defect note where the kit fell short, and an
expiry after which the check no longer speaks for the unit. Fleet
readiness then names the units whose kit is missing, failed or stale
before the season finds out the hard way.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from railora import records, stock, values
from railora.errors import ValidationError
from railora.store import Store, utc_now_iso

EQUIPMENT_KINDS = ("sander", "wiper", "demister", "heating", "cooling", "de_icer")
EQUIPMENT_RESULTS = ("pass", "conditional", "fail")
POWERED_KINDS = ("locomotive", "dmu", "emu")
MAX_VALID_DAYS = 365


@dataclass(frozen=True)
class EquipmentCheck(records.Record):
    id: int
    reference: str
    unit_code: str
    kind: str
    result: str
    checked_on: str
    expires_on: str
    defect: str
    checked_by: str
    created_by: str

    presentation_drop = ("id",)

    def current_on(self, day: str) -> bool:
        """Whether this check still speaks for its unit on ``day``."""
        return self.checked_on <= day <= self.expires_on


_check_from_row = records.row_factory(EquipmentCheck)
get_check = records.reference_getter(
    "SELECT * FROM weather_equipment_checks WHERE reference = ?",
    _check_from_row,
    "equipment check",
    "equipment_check_missing",
)


def record_check(
    store: Store,
    actor: str,
    unit_code: str,
    *,
    kind: str,
    result: str,
    checked_on: str,
    valid_days: int = 90,
    defect: str = "",
) -> EquipmentCheck:
    """Record one weather-kit check on a powered unit.

    A conditional or failed check states its defect in words; a pass
    carries no defect. The check expires ``valid_days`` after it was
    made, at most a year, because kit that was sound last winter is
    not evidence about this one.
    """
    with store.mutation(actor) as who:
        unit = stock.get_unit(store, unit_code)
        if unit.kind not in POWERED_KINDS:
            raise ValidationError(
                f"unit {unit.code} is a {unit.kind}; weather kit is checked on powered units",
                code="equipment_unit_kind",
            )
        equipment_kind = values.require_choice(kind, EQUIPMENT_KINDS, field="kind")
        equipment_result = values.require_choice(result, EQUIPMENT_RESULTS, field="result")
        if equipment_result == "pass" and defect.strip():
            raise ValidationError(
                "a passed check carries no defect; record conditional or fail",
                code="equipment_defect",
            )
        if equipment_result != "pass" and not defect.strip():
            raise ValidationError(
                f"a {equipment_result} check states its defect", code="equipment_defect"
            )
        if not 1 <= valid_days <= MAX_VALID_DAYS:
            raise ValidationError(
                f"a check speaks for 1 to {MAX_VALID_DAYS} days", code="equipment_validity"
            )
        checked_day = values.parse_date(checked_on, field="checked_on")
        expires_day = checked_day + timedelta(days=valid_days)
        reference = records.new_reference(store, "weather_equipment_checks", "WE")
        audit_detail = f"{unit.code} {equipment_kind} {equipment_result}"
        store.execute(
            "INSERT INTO weather_equipment_checks(reference, unit_code, kind, "
            "result, defect, checked_on, expires_on, checked_by, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                unit.code,
                equipment_kind,
                equipment_result,
                defect.strip(),
                checked_day.isoformat(),
                expires_day.isoformat(),
                who,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "weather.equipment_check",
            "weather_equipment_check",
            reference,
            audit_detail,
        )
        return get_check(store, reference)


def list_checks(
    store: Store,
    *,
    unit_code: values.MaybeStr = None,
    kind: values.MaybeStr = None,
    result: values.MaybeStr = None,
) -> list[EquipmentCheck]:
    """Equipment checks newest first, optionally filtered."""
    unit = stock.get_unit(store, unit_code).code if unit_code else None
    check_filters = (
        unit,
        values.choice_or_none(kind, EQUIPMENT_KINDS, field="kind"),
        values.choice_or_none(result, EQUIPMENT_RESULTS, field="result"),
    )
    return records.filtered_list(
        store,
        "SELECT * FROM weather_equipment_checks ",
        ("unit_code", "kind", "result"),
        check_filters,
        "checked_on DESC, reference DESC",
        _check_from_row,
    )


def _latest_by_kind(checks: list[EquipmentCheck], day: str) -> dict[str, EquipmentCheck]:
    latest: dict[str, EquipmentCheck] = {}
    for check in checks:
        if check.checked_on > day:
            continue
        standing = latest.get(check.kind)
        if standing is None or check.checked_on > standing.checked_on:
            latest[check.kind] = check
    return latest


def unit_readiness(store: Store, unit_code: str, on_date: str) -> values.Report:
    """One unit's weather kit judged kind by kind on a day."""
    unit = stock.get_unit(store, unit_code)
    judged_day = values.judged_day(on_date)
    latest = _latest_by_kind(list_checks(store, unit_code=unit.code), judged_day)
    kit: list[values.Report] = []
    for equipment_kind in EQUIPMENT_KINDS:
        check = latest.get(equipment_kind)
        if check is None:
            kit.append({"kind": equipment_kind, "state": "unchecked"})
        elif not check.current_on(judged_day):
            kit.append(
                {
                    "kind": equipment_kind,
                    "state": "expired",
                    "reference": check.reference,
                    "checked_on": check.checked_on,
                    "expires_on": check.expires_on,
                }
            )
        else:
            kit.append(
                {
                    "kind": equipment_kind,
                    "state": check.result,
                    "reference": check.reference,
                    "checked_on": check.checked_on,
                    "expires_on": check.expires_on,
                    "defect": check.defect,
                }
            )
    failed = [entry["kind"] for entry in kit if entry["state"] == "fail"]
    stale = [entry["kind"] for entry in kit if entry["state"] in ("expired", "unchecked")]
    conditional = [entry["kind"] for entry in kit if entry["state"] == "conditional"]
    return {
        "unit": unit.code,
        "unit_kind": unit.kind,
        "on": judged_day,
        "kit": kit,
        "failed_kinds": failed,
        "stale_kinds": stale,
        "conditional_kinds": conditional,
        "ready": not failed and not stale,
        "partial": bool(failed or stale or conditional),
    }


def fleet_readiness(store: Store, on_date: str) -> values.Report:
    """Every powered unit's weather kit, the unready named first."""
    judged_day = values.judged_day(on_date)
    powered = [unit for unit in stock.list_units(store) if unit.kind in POWERED_KINDS]
    equipment_units = [unit_readiness(store, unit.code, judged_day) for unit in powered]
    unready = [entry for entry in equipment_units if not entry["ready"]]
    conditional_only = [
        entry for entry in equipment_units if entry["ready"] and entry["conditional_kinds"]
    ]
    return {
        "on": judged_day,
        "powered_units": len(powered),
        "ready_units": len(powered) - len(unready),
        "unready_units": [entry["unit"] for entry in unready],
        "conditional_units": [entry["unit"] for entry in conditional_only],
        "units": equipment_units,
        "partial": bool(unready or conditional_only),
    }


def equipment_expiry(store: Store, on_date: str, *, horizon_days: int = 30) -> values.Report:
    """Standing checks expiring inside the horizon, soonest first."""
    judged_day = values.parse_date(on_date, field="on")
    if not 1 <= horizon_days <= MAX_VALID_DAYS:
        raise ValidationError(
            f"the expiry horizon runs 1 to {MAX_VALID_DAYS} days", code="equipment_horizon"
        )
    horizon_end = (judged_day + timedelta(days=horizon_days)).isoformat()
    expiring: list[values.Report] = []
    for unit in stock.list_units(store):
        if unit.kind not in POWERED_KINDS:
            continue
        latest = _latest_by_kind(list_checks(store, unit_code=unit.code), judged_day.isoformat())
        for equipment_kind, check in sorted(latest.items()):
            if judged_day.isoformat() <= check.expires_on <= horizon_end:
                expiring.append(
                    {
                        "unit": unit.code,
                        "kind": equipment_kind,
                        "reference": check.reference,
                        "result": check.result,
                        "expires_on": check.expires_on,
                        "days_left": (
                            values.parse_date(check.expires_on, field="expires_on") - judged_day
                        ).days,
                    }
                )
    expiring.sort(key=lambda entry: (str(entry["expires_on"]), str(entry["unit"])))
    return {
        "on": judged_day.isoformat(),
        "horizon_days": horizon_days,
        "expiring": expiring,
        "expiring_total": len(expiring),
        "partial": bool(expiring),
    }
