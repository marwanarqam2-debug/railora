"""Passenger-information accuracy checks at stations.

What the PA announced or the display showed, checked against what
was true at that minute. An inaccuracy must state the discrepancy
and carries a wrong-for clock until corrected; an uncorrected
inaccuracy stays visible as open debt in every report, because a
wrong departure board that nobody fixed is still lying to the next
trainload. Accuracy is reported as a rate over checks actually
made -- a station that never checks has no rate, not a perfect one.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import network, records, values
from railora.errors import ConflictError
from railora.store import Store, utc_now_iso
from railora.values import choice_or_none, parse_date, require_choice, require_int_range

INFO_CHANNELS = ("pa", "display", "help_point", "poster")


@dataclass(frozen=True)
class InformationCheck(records.Record):
    id: int
    reference: str
    station_code: str
    channel: str
    platform: int | None
    checked_on: str
    checked_min: int
    subject: str
    accurate: bool
    discrepancy: str
    corrected_min: int | None
    checker: str

    presentation_drop = ("id", "checked_min", "corrected_min")

    @property
    def wrong_for_min(self) -> int | None:
        if self.accurate or self.corrected_min is None:
            return None
        return self.corrected_min - self.checked_min

    @property
    def uncorrected(self) -> bool:
        return not self.accurate and self.corrected_min is None

    def presentation_extra(self) -> values.Report:
        return {
            "checked_at": values.format_clock(self.checked_min),
            "corrected_at": (
                values.format_clock(self.corrected_min) if self.corrected_min else None
            ),
            "wrong_for_min": self.wrong_for_min,
            "uncorrected": self.uncorrected,
        }


_INFO_SELECT = "SELECT * FROM information_checks "
_info_from_row = records.row_factory(InformationCheck)
get_information_check = records.reference_getter(
    _INFO_SELECT + "WHERE reference = ?", _info_from_row, "information check"
)


def record_information_check(
    store: Store,
    actor: str | None,
    station_code: str,
    *,
    channel: str,
    checked_on: str,
    checked_min: int,
    subject: str,
    accurate: bool,
    platform: int | None = None,
    discrepancy: str = "",
    corrected_min: int | None = None,
) -> InformationCheck:
    """Check PA/display accuracy; an inaccuracy states what was wrong."""
    chosen_channel = require_choice(channel, INFO_CHANNELS, field="channel")
    day = parse_date(checked_on, field="checked_on").isoformat()
    minute = require_int_range(checked_min, field="checked_at", minimum=0, maximum=1439)
    about = values.require_text(subject, field="subject", max_length=500)
    wrong = values.optional_text(discrepancy, field="discrepancy", max_length=500)
    if not accurate and not wrong:
        raise ConflictError(
            "an inaccurate check must state the discrepancy", code="information_discrepancy"
        )
    if accurate and corrected_min is not None:
        raise ConflictError(
            "an accurate message needs no correction time", code="information_correction"
        )
    corrected = (
        require_int_range(corrected_min, field="corrected_at", minimum=0, maximum=2879)
        if corrected_min is not None
        else None
    )
    if corrected is not None and corrected < minute:
        raise ConflictError(
            "a message cannot be corrected before it was checked",
            code="information_correction_time",
        )
    with store.mutation(actor) as who:
        station = network.get_station(store, station_code)
        platform_no: int | None = None
        if platform is not None:
            platform_no = require_int_range(platform, field="platform", minimum=1, maximum=40)
            if platform_no > station.platforms:
                raise ConflictError(
                    f"{station.code} has {station.platforms} platforms, not {platform_no}",
                    code="information_platform",
                )
        reference = records.new_reference(store, "information_checks", "IC")
        store.execute(
            "INSERT INTO information_checks(reference, station_code, channel, "
            "platform, checked_on, checked_min, subject, accurate, discrepancy, "
            "corrected_min, checker, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference,
                station.code,
                chosen_channel,
                platform_no,
                day,
                minute,
                about,
                int(accurate),
                wrong,
                corrected,
                who,
                utc_now_iso(),
            ),
        )
        store.audit(
            who,
            "information.check",
            "information_check",
            reference,
            f"{chosen_channel} {'accurate' if accurate else 'inaccurate'}",
        )
    return get_information_check(store, reference)


def correct_information(
    store: Store, actor: str | None, reference: str, *, corrected_min: int
) -> InformationCheck:
    """Mark an inaccurate message corrected, closing its wrong-for clock."""
    minute = require_int_range(corrected_min, field="corrected_at", minimum=0, maximum=2879)
    with store.mutation(actor) as who:
        check = get_information_check(store, reference)
        if not check.uncorrected:
            raise ConflictError(
                "only an uncorrected inaccuracy can be corrected", code="information_state"
            )
        if minute < check.checked_min:
            raise ConflictError(
                "a message cannot be corrected before it was checked",
                code="information_correction_time",
            )
        store.execute(
            "UPDATE information_checks SET corrected_min = ? WHERE id = ?",
            (minute, check.id),
        )
        store.audit(
            who,
            "information.corrected",
            "information_check",
            check.reference,
            f"wrong for {minute - check.checked_min}min",
        )
    return get_information_check(store, reference)


def list_information_checks(
    store: Store,
    *,
    station_code: str | None = None,
    channel: str | None = None,
    checked_on: str | None = None,
) -> list[InformationCheck]:
    station = network.station_code_or_none(store, station_code)
    day = values.date_or_none(checked_on, field="checked_on")
    return records.filtered_list(
        store,
        _INFO_SELECT,
        ("station_code", "channel", "checked_on"),
        (station, choice_or_none(channel, INFO_CHANNELS, field="channel"), day),
        "checked_on DESC, checked_min DESC, station_code, channel",
        _info_from_row,
    )


def information_report(store: Store, from_date: str, to_date: str) -> values.Report:
    """Accuracy rate and uncorrected debt by station and channel."""
    first, last = values.year_range_text(from_date, to_date)
    checks = [item for item in list_information_checks(store) if first <= item.checked_on <= last]
    grouped: dict[tuple[str, str], list[InformationCheck]] = {}
    for item in checks:
        grouped.setdefault((item.station_code, item.channel), []).append(item)
    rows = [
        {
            "station": station,
            "channel": channel,
            "checks": len(group),
            "accuracy_percent": values.ratio_percent(
                sum(1 for item in group if item.accurate), len(group)
            ),
            "uncorrected": sum(1 for item in group if item.uncorrected),
            "mean_wrong_for_min": values.mean_or_none(
                sum(item.wrong_for_min or 0 for item in group),
                sum(1 for item in group if item.wrong_for_min is not None),
            ),
        }
        for (station, channel), group in sorted(grouped.items())
    ]
    return {**values.range_fields(first, last), "channels": rows}
