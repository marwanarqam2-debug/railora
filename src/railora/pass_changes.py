"""Post-sale season-pass changes: freezing and extending validity.

Split from :mod:`railora.passes` at the post-sale seam: pricing, sale,
validation and refunds stay there, while the two ways validity moves
after sale live here. A freeze shifts the end date by exactly the
frozen length so no paid travel day is lost, and an extension adds
7/30/90 days at the same published multiple of the single fare as a
new pass for that period.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import passes, records
from railora.errors import ConflictError
from railora.store import Store, utc_now_iso
from railora.values import format_money, parse_date, require_int_range, require_text


def _shift_validity(store: Store, season_pass: passes.SeasonPass, days: int) -> None:
    """Move the end date out by ``days``; freeze and extend share this."""
    shifted = date.fromisoformat(season_pass.valid_to) + timedelta(days=days)
    store.execute(
        "UPDATE season_passes SET valid_to = ? WHERE id = ?",
        (shifted.isoformat(), season_pass.id),
    )


def freeze_pass(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    from_date: str,
    days: int,
    reason: str,
) -> passes.SeasonPass:
    """Freeze a pass for ``days`` from a date inside its validity.

    The end date shifts by exactly the frozen length. Freezes may not
    overlap each other, and total frozen days may not exceed the travel
    days originally bought plus extensions -- a pass cannot be frozen
    for longer than it was ever valid to travel.
    """
    start = parse_date(from_date, field="from_date")
    length = require_int_range(days, field="days", minimum=1, maximum=90)
    text = require_text(reason, field="reason", max_length=200)
    end = start + timedelta(days=length - 1)
    with store.mutation(actor) as who:
        season_pass = passes.active_pass(store, reference, "freeze")
        if (
            start.isoformat() < season_pass.valid_from
            or end.isoformat() > season_pass.valid_to
        ):
            raise ConflictError(
                f"freeze {start} to {end} is outside validity "
                f"{season_pass.valid_from} to {season_pass.valid_to}",
                code="freeze_outside_validity",
            )
        overlap = store.scalar_int(
            "SELECT COUNT(*) AS n FROM pass_freezes WHERE pass_id = ? "
            "AND from_date <= ? AND to_date >= ?",
            (season_pass.id, end.isoformat(), start.isoformat()),
            "n",
        )
        if overlap:
            raise ConflictError(
                f"season pass {season_pass.reference} is already frozen then",
                code="freeze_overlap",
            )
        if season_pass.frozen_days + length > season_pass.travel_days:
            raise ConflictError(
                f"freezing {length} more days exceeds the "
                f"{season_pass.travel_days} travel days bought",
                code="freeze_too_long",
            )
        store.execute(
            "INSERT INTO pass_freezes(pass_id, from_date, to_date, days, reason, "
            "created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                season_pass.id,
                start.isoformat(),
                end.isoformat(),
                length,
                text,
                who,
                utc_now_iso(),
            ),
        )
        _shift_validity(store, season_pass, length)
        passes.audit_pass(
            store, who, "freeze", season_pass.reference, f"{start} +{length}d"
        )
    return passes.get_pass(store, reference)


def list_freezes(store: Store, reference: str) -> list[passes.PassFreeze]:
    season_pass = passes.get_pass(store, reference)
    return store.query(
        "SELECT z.*, p.reference AS pass_reference FROM pass_freezes z "
        "JOIN season_passes p ON p.id = z.pass_id WHERE z.pass_id = ? "
        "ORDER BY z.from_date, z.id",
        (season_pass.id,),
        records.row_factory(passes.PassFreeze),
    )


def extend_pass(
    store: Store,
    actor: str | None,
    reference: str,
    *,
    duration_days: int,
    today: date | None = None,
) -> passes.SeasonPass:
    """Extend validity by 7/30/90 days at the published season multiple."""
    passes.require_duration(duration_days)
    moment = today if today is not None else date.today()
    with store.mutation(actor) as who:
        season_pass = passes.active_pass(store, reference, "extend")
        passes.require_not_expired(season_pass, moment)
        price, _fare_id, _origin, _destination = passes.pass_price(
            store,
            season_pass.fare_code,
            season_pass.origin_code,
            season_pass.destination_code,
            season_pass.travel_class,
            duration_days,
        )
        _shift_validity(store, season_pass, duration_days)
        store.execute(
            "UPDATE season_passes SET extension_cents = extension_cents + ?, "
            "extended_days = extended_days + ? WHERE id = ?",
            (price, duration_days, season_pass.id),
        )
        passes.audit_pass(
            store,
            who,
            "extend",
            season_pass.reference,
            f"+{duration_days}d {format_money(price)}",
        )
    return passes.get_pass(store, reference)
