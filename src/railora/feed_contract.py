"""The passenger feed contract: what a feed payload may contain.

The feed is plain JSON other systems poll, so its shape is
stated once here -- per array, the allowed fields, which are
required, and the JSON type each must carry -- and validated
with the shared contract machinery the interchange import also
reads (:mod:`railora.contract_validation`). Cross-row rules a
field table cannot state live here too: duplicate departure
keys, a cancelled row still promising an expected time, a
notice whose validity ends before it starts, and a generated
minute outside the service day. Validation touches no database;
the exporter in :mod:`railora.feed_export` refuses to publish
a payload this module judges invalid.
"""

from __future__ import annotations

from typing import Any

from railora import contract_validation, values
from railora.errors import ValidationError

FEED_FORMAT = "railora-passenger-feed"
FEED_VERSION = 1
FEED_KINDS = ("departures", "alterations", "notices", "running", "full")
#: Minutes a published feed may age before it is stale, by kind.
STALE_AFTER_MIN = {
    "departures": 15,
    "alterations": 30,
    "notices": 60,
    "running": 15,
    "full": 15,
}

_FIELD_TYPES: dict[str, dict[str, str]] = {
    "departures": {
        "service": "text!",
        "date": "text!",
        "station": "text!",
        "origin": "text",
        "destination": "text",
        "platform": "int!",
        "planned_min": "int!",
        "expected_min": "int",
        "actual_min": "int",
        "delay_min": "int!",
        "status": "text!",
        "basis": "text!",
    },
    "alterations": {
        "reference": "text",
        "kind": "text!",
        "status": "text!",
        "service": "text!",
        "date": "text!",
        "at_station": "text",
        "via_station": "text",
        "delay_min": "int!",
        "disruption": "text",
        "notice_issued": "bool!",
    },
    "notices": {
        "reference": "text!",
        "headline": "text!",
        "body": "text!",
        "channel": "text!",
        "severity": "text!",
        "station": "text",
        "service": "text",
        "disruption": "text",
        "valid_on": "text!",
        "valid_from_min": "int!",
        "valid_to_min": "int!",
    },
    "running": {
        "reference": "text!",
        "service": "text!",
        "date": "text!",
        "station": "text!",
        "stop_seq": "int!",
        "event": "text!",
        "planned_min": "int!",
        "actual_min": "int!",
        "delay_min": "int!",
        "reason": "text!",
        "source": "text!",
    },
}
_SPECS = contract_validation.specs_from_field_types(_FIELD_TYPES)
_TOP_LEVEL = {"format", "version", "kind", "date", "generated_min", "station", *_SPECS}
_DEPARTURE_STATUSES = (
    "on_time",
    "delayed",
    "early",
    "cancelled",
    "departed",
    "arrived",
    "cancel",
    "short_turn",
    "divert",
    "retime",
)


def _cross_problems(payload: dict[str, Any]) -> list[values.Report]:
    """Rows judged against each other and the envelope."""
    found: list[values.Report] = []
    seen: set[tuple[str, str, str, int]] = set()
    for index, row in enumerate(payload.get("departures") or [], 1):
        if not isinstance(row, dict):
            continue

        def add(field: str, message: str, at: int = index) -> None:
            found.append(contract_validation.problem("departures", at, field, message))

        key = (
            str(row.get("service")),
            str(row.get("date")),
            str(row.get("station")),
            int(row.get("planned_min") or 0),
        )
        if key in seen:
            add("service", f"duplicate departure {key[0]} at {key[2]}")
        seen.add(key)
        if row.get("status") not in _DEPARTURE_STATUSES:
            add("status", f"unknown departure status {row.get('status')!r}")
        planned, expected = row.get("planned_min"), row.get("expected_min")
        if row.get("status") == "cancelled" and expected is not None:
            add("expected_min", "a cancelled departure promises no expected time")
        if (
            isinstance(planned, int)
            and isinstance(expected, int)
            and row.get("delay_min") != expected - planned
        ):
            add("delay_min", "delay must equal expected minus planned")
        for field in ("planned_min", "expected_min", "actual_min"):
            minute = row.get(field)
            if isinstance(minute, int) and not 0 <= minute <= 2879:
                add(field, "minute outside the service day")
    for index, row in enumerate(payload.get("notices") or [], 1):
        if not isinstance(row, dict):
            continue
        starts, ends = row.get("valid_from_min"), row.get("valid_to_min")
        if isinstance(starts, int) and isinstance(ends, int) and ends <= starts:
            found.append(
                contract_validation.problem(
                    "notices",
                    index,
                    "valid_to_min",
                    "validity must end after it starts",
                )
            )
    for index, row in enumerate(payload.get("running") or [], 1):
        if not isinstance(row, dict):
            continue
        planned, actual = row.get("planned_min"), row.get("actual_min")
        if isinstance(planned, int) and isinstance(actual, int):
            if row.get("delay_min") != actual - planned:
                found.append(
                    contract_validation.problem(
                        "running",
                        index,
                        "delay_min",
                        "delay must equal actual minus planned",
                    )
                )
            if actual - planned >= 5 and row.get("reason") in (None, "none"):
                found.append(
                    contract_validation.problem(
                        "running",
                        index,
                        "reason",
                        "a delay of 5+ minutes must carry a reason",
                    )
                )
    return found


def validate_feed(payload: Any) -> values.Report:
    """Validate a feed payload against the contract, publishing nothing."""
    if not isinstance(payload, dict):
        return contract_validation.verdict(
            [contract_validation.problem("", 0, "", "payload must be an object")], {}
        )
    found: list[values.Report] = []
    if payload.get("format") != FEED_FORMAT:
        found.append(
            contract_validation.problem(
                "", 0, "format", f"format must be {FEED_FORMAT!r}"
            )
        )
    if payload.get("version") != FEED_VERSION:
        found.append(
            contract_validation.problem(
                "", 0, "version", f"unsupported feed version {payload.get('version')!r}"
            )
        )
    if payload.get("kind") not in FEED_KINDS:
        found.append(
            contract_validation.problem(
                "", 0, "kind", f"unknown feed kind {payload.get('kind')!r}"
            )
        )
    generated = payload.get("generated_min")
    if not isinstance(generated, int) or isinstance(generated, bool):
        found.append(
            contract_validation.problem(
                "", 0, "generated_min", "generated_min must be an integer"
            )
        )
    elif not 0 <= generated <= 2879:
        found.append(
            contract_validation.problem(
                "", 0, "generated_min", "generated_min outside the service day"
            )
        )
    try:
        values.parse_date(str(payload.get("date")), field="date")
    except ValidationError:
        found.append(
            contract_validation.problem("", 0, "date", "date must be YYYY-MM-DD")
        )
    for field in sorted(set(payload) - _TOP_LEVEL):
        found.append(
            contract_validation.problem("", 0, field, "unknown top-level field")
        )
    array_found, counts = contract_validation.array_problems(_SPECS, payload)
    found.extend(array_found)
    found.extend(_cross_problems(payload))
    return contract_validation.verdict(found, counts)
