"""Punctuality scope and exact-tenths arithmetic.

A measure judges a slice of the network -- the whole network, a
route, a station or a service kind -- and stating that slice as
one value keeps regimes, plans, packs and measures addressing
the same slice in the same words. The tenths helpers beside it
are the exact arithmetic every percent in the performance
registers is stated in. Split from :mod:`railora.punctuality`,
which keeps the measures themselves and re-exports these names.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import values
from railora.errors import ValidationError
from railora.store import Store

SCOPE_KINDS = ("network", "route", "station", "service_kind")
SERVICE_KINDS = ("passenger", "freight", "empty")
#: Delay thresholds every measure table states, minutes late.
THRESHOLDS_MIN = (0, 1, 3, 5, 10, 15, 30, 60)
DEFAULT_PPM_THRESHOLD_MIN = 5
#: Statuses that were promised to passengers or freight customers.
_COUNTED_STATUSES = ("published", "completed", "cancelled")


@dataclass(frozen=True)
class Scope:
    """The slice of the network a measure or regime judges.

    ``network`` carries no code; ``route`` carries
    ``ORIGIN-DESTINATION`` station codes; ``station`` one station
    code; ``service_kind`` one of the service kinds. Stating the
    scope as a value keeps regimes, plans, packs and measures
    addressing the same slice in the same words.
    """

    kind: str = "network"
    code: str | None = None

    @property
    def label(self) -> str:
        return self.kind if self.code is None else f"{self.kind}:{self.code}"

    def entry(self) -> values.Report:
        return {"scope_kind": self.kind, "scope_code": self.code, "scope": self.label}


def checked_scope(store: Store, kind: str, code: str | None) -> Scope:
    """Validate a scope against the registers it names."""
    wanted = values.require_choice(kind, SCOPE_KINDS, field="scope_kind")
    if wanted == "network":
        if code:
            raise ValidationError(
                "a network scope carries no code", code="performance_scope_code"
            )
        return Scope(wanted, None)
    if not code:
        raise ValidationError(
            f"a {wanted} scope needs a code", code="performance_scope_code"
        )
    if wanted == "service_kind":
        return Scope(
            wanted, values.require_choice(code, SERVICE_KINDS, field="scope_code")
        )
    if wanted == "station":
        station = values.require_code(code, field="scope_code")
        _require_station(store, station)
        return Scope(wanted, station)
    parts = code.strip().upper().split("-")
    if len(parts) != 2 or parts[0] == parts[1]:
        raise ValidationError(
            f"a route scope is ORIGIN-DESTINATION, got {code!r}",
            code="performance_route_scope",
        )
    origin, destination = (
        values.require_code(part, field="scope_code") for part in parts
    )
    _require_station(store, origin)
    _require_station(store, destination)
    return Scope(wanted, f"{origin}-{destination}")


def _require_station(store: Store, code: str) -> None:
    if store.fetchone("SELECT code FROM stations WHERE code = ?", (code,)) is None:
        raise ValidationError(
            f"station {code} does not exist", code="performance_no_station"
        )


def scope_of(kind: str, code: str | None) -> Scope:
    """A scope read back from a register row, already validated."""
    return Scope(kind, code)


class ScopedRecord:
    """Scope access for register rows carrying scope_kind/scope_code.

    Regimes, plans and packs each store the scope pair; reading it
    back as a Scope value is stated once here so the three
    registers cannot drift in how they name their slice.
    """

    scope_kind: str
    scope_code: str | None

    @property
    def scope(self) -> Scope:
        return scope_of(self.scope_kind, self.scope_code)


def percent_tenths(part: int, whole: int) -> int | None:
    """A share in tenths of a percent, rounded half up, or None."""
    if whole <= 0:
        return None
    return (part * 1000 * 2 + whole) // (2 * whole)


def tenths_percent(tenths: int | None) -> float | None:
    """Tenths of a percent as the decimal a report presents."""
    return None if tenths is None else tenths / 10


def mean_tenths(total: int, count: int) -> int | None:
    """A mean in tenths of its unit, rounded half away from zero."""
    if count <= 0:
        return None
    scaled = total * 10
    quotient, remainder = divmod(abs(scaled), count)
    if remainder * 2 >= count:
        quotient += 1
    return quotient if scaled >= 0 else -quotient


def percentile(delays: list[int], percent: int) -> int | None:
    """Nearest-rank percentile of a delay list, or None when empty."""
    if not delays:
        return None
    ordered = sorted(delays)
    rank = max(1, (percent * len(ordered) + 99) // 100)
    return ordered[min(rank, len(ordered)) - 1]
