"""Sand stock: treatment material held at stations, drawn by runs.

A sanding train that finds an empty hopper treats nothing. Sand is
held in stores at stations with a stated capacity and a reorder
level, and every kilogram moves through an append-only ledger:
deliveries add, issues draw (optionally against the completed
treatment run that laid the sand, so material reconciles with work),
and adjustments correct a counted balance with a note saying why.
The balance can never go negative or above capacity: the ledger
refuses a movement the physical store cannot honour. Stock reports
judge cover from recent issues, so a store emptying faster than the
season plan assumed is named before the hopper is.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import timedelta

from railora import network, records, values
from railora import weather_treatment as treatment
from railora.errors import ConflictError, NotFoundError, ValidationError
from railora.store import Store, utc_now_iso

MOVEMENT_KINDS = ("delivery", "issue", "adjustment")


@dataclass(frozen=True)
class SandStore(records.Record):
    station_code: str
    capacity_kg: int
    reorder_kg: int
    created_by: str


@dataclass(frozen=True)
class SandMovement(records.Record):
    id: int
    reference: str
    station_code: str
    kind: str
    quantity_kg: int
    run_reference: str | None
    moved_on: str
    note: str
    created_by: str

    presentation_drop = ("id",)


_store_from_row = records.row_factory(SandStore)
_movement_from_row = records.row_factory(SandMovement)


def balance_kg(store: Store, station_code: str) -> int:
    """Current ledger balance for one station's sand store."""
    row = store.fetchone(
        "SELECT COALESCE(SUM(quantity_kg), 0) AS balance FROM sand_movements "
        "WHERE station_code = ?",
        (station_code,),
    )
    return int(row["balance"]) if row is not None else 0


def get_store(store: Store, station_code: str) -> SandStore:
    """One station's sand store, or a named refusal."""
    checked = network.require_station_code(store, station_code)
    row = store.fetchone(
        "SELECT station_code, capacity_kg, reorder_kg, created_by "
        "FROM sand_stores WHERE station_code = ?",
        (checked,),
    )
    if row is None:
        raise NotFoundError(f"station {checked} has no sand store", code="sand_store_missing")
    return _store_from_row(row)


def register_store(
    store: Store,
    actor: str,
    station_code: str,
    *,
    capacity_kg: int,
    reorder_kg: int,
) -> SandStore:
    """Register a sand store at a station with capacity and reorder level."""
    with store.mutation(actor) as who:
        checked = network.require_station_code(store, station_code)
        if not 100 <= capacity_kg <= 1_000_000:
            raise ValidationError(
                "sand store capacity must be between 100 and 1000000 kg",
                code="sand_capacity",
            )
        if not 0 <= reorder_kg < capacity_kg:
            raise ValidationError("reorder level must be below capacity", code="sand_reorder")
        existing = store.fetchone(
            "SELECT station_code FROM sand_stores WHERE station_code = ?", (checked,)
        )
        if existing is not None:
            raise ConflictError(
                f"station {checked} already has a sand store", code="sand_store_exists"
            )
        store.execute(
            "INSERT INTO sand_stores(station_code, capacity_kg, reorder_kg, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?)",
            (checked, capacity_kg, reorder_kg, who, utc_now_iso()),
        )
        return get_store(store, checked)


def _record_movement(
    store: Store,
    who: str,
    sand_store: SandStore,
    *,
    kind: str,
    quantity_kg: int,
    moved_on: str,
    run_reference: str | None,
    note: str,
) -> SandMovement:
    balance = balance_kg(store, sand_store.station_code)
    new_balance = balance + quantity_kg
    if new_balance < 0:
        raise ConflictError(
            f"sand store at {sand_store.station_code} holds {balance} kg; "
            f"cannot draw {abs(quantity_kg)} kg",
            code="sand_insufficient",
        )
    if new_balance > sand_store.capacity_kg:
        raise ConflictError(
            f"sand store at {sand_store.station_code} capacity is "
            f"{sand_store.capacity_kg} kg; {new_balance} kg will not fit",
            code="sand_over_capacity",
        )
    reference = records.new_reference(store, "sand_movements", "SND")
    store.execute(
        "INSERT INTO sand_movements(reference, station_code, kind, quantity_kg, "
        "run_reference, moved_on, note, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            reference,
            sand_store.station_code,
            kind,
            quantity_kg,
            run_reference,
            moved_on,
            note,
            who,
            utc_now_iso(),
        ),
    )
    row = store.fetchone("SELECT * FROM sand_movements WHERE reference = ?", (reference,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("sand movement vanished", code="sand_movement_missing")
    return _movement_from_row(row)


def _checked_store_day(store: Store, station_code: str, moved_on: str) -> tuple[SandStore, str]:
    """The store a movement draws on and its checked movement date."""
    return get_store(store, station_code), values.parse_date(moved_on, field="moved_on").isoformat()


def _positive_quantity(quantity_kg: int, refusal: str) -> int:
    """A delivery or issue quantity, refused when not positive."""
    if quantity_kg <= 0:
        raise ValidationError(refusal, code="sand_quantity")
    return quantity_kg


def deliver(
    store: Store,
    actor: str,
    station_code: str,
    *,
    quantity_kg: int,
    moved_on: str,
    note: str = "",
) -> SandMovement:
    """Record a sand delivery into a station store."""
    with store.mutation(actor) as who:
        sand_store, day = _checked_store_day(store, station_code, moved_on)
        _positive_quantity(quantity_kg, "a delivery must add a positive quantity")
        return _record_movement(
            store,
            who,
            sand_store,
            kind="delivery",
            quantity_kg=quantity_kg,
            moved_on=day,
            run_reference=None,
            note=note,
        )


def issue(
    store: Store,
    actor: str,
    station_code: str,
    *,
    quantity_kg: int,
    moved_on: str,
    run_reference: values.MaybeStr = None,
    note: str = "",
) -> SandMovement:
    """Draw sand from a store, optionally against a completed run."""
    with store.mutation(actor) as who:
        sand_store, day = _checked_store_day(store, station_code, moved_on)
        _positive_quantity(quantity_kg, "an issue must draw a positive quantity")
        checked_run = None
        if run_reference is not None:
            run = treatment.get_run(store, run_reference)
            if run.status != "completed":
                raise ValidationError(
                    f"treatment run {run.reference} is {run.status}; "
                    "sand issues reconcile against completed runs",
                    code="sand_run_state",
                )
            if run.sand_kg != quantity_kg:
                raise ValidationError(
                    f"treatment run {run.reference} laid {run.sand_kg} kg; "
                    f"the issue states {quantity_kg} kg",
                    code="sand_run_quantity",
                )
            already = store.fetchone(
                "SELECT reference FROM sand_movements WHERE run_reference = ?",
                (run.reference,),
            )
            if already is not None:
                raise ConflictError(
                    f"treatment run {run.reference} already has a sand issue",
                    code="sand_run_issued",
                )
            checked_run = run.reference
        return _record_movement(
            store,
            who,
            sand_store,
            kind="issue",
            quantity_kg=-quantity_kg,
            moved_on=day,
            run_reference=checked_run,
            note=note,
        )


def adjust(
    store: Store,
    actor: str,
    station_code: str,
    *,
    quantity_kg: int,
    moved_on: str,
    note: str,
) -> SandMovement:
    """Correct a counted balance; the note says why, always."""
    with store.mutation(actor) as who:
        sand_store, day = _checked_store_day(store, station_code, moved_on)
        if quantity_kg == 0:
            raise ValidationError("an adjustment must change the balance", code="sand_quantity")
        if not note.strip():
            raise ValidationError(
                "an adjustment needs a note saying what the count found",
                code="sand_adjustment_note",
            )
        return _record_movement(
            store,
            who,
            sand_store,
            kind="adjustment",
            quantity_kg=quantity_kg,
            moved_on=day,
            run_reference=None,
            note=note,
        )


def list_stores(store: Store) -> list[values.Report]:
    """Every sand store with its balance and reorder state."""
    rows = store.fetchall(
        "SELECT station_code, capacity_kg, reorder_kg, created_by "
        "FROM sand_stores ORDER BY station_code"
    )
    answer: list[values.Report] = []
    for row in rows:
        sand_store = _store_from_row(row)
        balance = balance_kg(store, sand_store.station_code)
        answer.append(
            {
                **sand_store.to_dict(),
                "balance_kg": balance,
                "fill_percent": values.ratio_percent(balance, sand_store.capacity_kg),
                "below_reorder": balance <= sand_store.reorder_kg,
            }
        )
    return answer


def list_movements(
    store: Store, *, station_code: values.MaybeStr = None, kind: values.MaybeStr = None
) -> list[SandMovement]:
    """Ledger movements, newest date first."""
    if kind is not None and kind not in MOVEMENT_KINDS:
        raise ValidationError(
            f"sand movement kind must be one of {', '.join(MOVEMENT_KINDS)}",
            code="sand_kind",
        )
    rows = store.fetchall(
        "SELECT * FROM sand_movements "
        "WHERE (? IS NULL OR station_code = ?) AND (? IS NULL OR kind = ?) "
        "ORDER BY moved_on DESC, id DESC",
        (station_code, station_code, kind, kind),
    )
    return [_movement_from_row(row) for row in rows]


def stock_report(store: Store, on_date: str) -> values.Report:
    """Balances, reorder state and days of cover from recent issues."""
    report_day = values.parse_date(on_date, field="on")
    window_start = (report_day - timedelta(days=13)).isoformat()
    stores: list[values.Report] = []
    for entry in list_stores(store):
        station = str(entry["station_code"])
        issued_row = store.fetchone(
            "SELECT COALESCE(SUM(-quantity_kg), 0) AS issued FROM sand_movements "
            "WHERE station_code = ? AND kind = 'issue' "
            "AND moved_on BETWEEN ? AND ?",
            (station, window_start, report_day.isoformat()),
        )
        issued = int(issued_row["issued"]) if issued_row is not None else 0
        balance = records.as_int(entry["balance_kg"])
        daily_use = issued / 14 if issued else 0.0
        stores.append(
            {
                **entry,
                "issued_last_14_days_kg": issued,
                "days_cover": round(balance / daily_use, 1) if daily_use else None,
            }
        )
    low = [entry for entry in stores if entry["below_reorder"]]
    return {
        "on_date": report_day.isoformat(),
        "stores": stores,
        "stores_below_reorder": [entry["station_code"] for entry in low],
        "total_balance_kg": sum(records.as_int(entry["balance_kg"]) for entry in stores),
        "partial": bool(low),
    }


def export_csv(store: Store) -> str:
    """The sand ledger as CSV for the stores audit."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "reference",
            "station_code",
            "kind",
            "quantity_kg",
            "run_reference",
            "moved_on",
            "note",
            "created_by",
        ]
    )
    for movement in reversed(list_movements(store)):
        writer.writerow(
            [
                movement.reference,
                movement.station_code,
                movement.kind,
                movement.quantity_kg,
                movement.run_reference or "",
                movement.moved_on,
                movement.note,
                movement.created_by,
            ]
        )
    return buffer.getvalue()
