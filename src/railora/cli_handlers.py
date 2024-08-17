"""Shared CLI handler plumbing: the handler type and list presentation.

Dispatch tables are split by domain group; every handler is one
expression translating parsed arguments into one domain call, and list
handlers present every row through the one mapping here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from datetime import date
from typing import Protocol, TypedDict, TypeVar

from railora import values
from railora.store import Store
from railora.values import date_or_today, parse_clock, parse_money_cents

Handler = Callable[[argparse.Namespace, Store], object]


class Presentable(Protocol):
    """Any domain record that presents itself as a dict."""

    def to_dict(self) -> values.Report: ...


T = TypeVar("T", bound=Presentable)


def dicts(items: Sequence[T]) -> list[values.Report]:
    return [item.to_dict() for item in items]


class DatedRecord(Protocol):
    """A register record presenting itself as of a day."""

    def to_dict(self) -> values.Report: ...

    def dated_dict(self, day: date) -> values.Report: ...


def dated_list(items: Sequence[DatedRecord], on_date: str | None) -> object:
    """Present a register as of a day when one is stated.

    Structure and power registers both date their listings; the
    presentation shape lives here so neither dispatch table
    restates it.
    """
    if not on_date:
        return [item.to_dict() for item in items]
    judged_day = date_or_today(on_date, field="on")
    return [item.dated_dict(judged_day) for item in items]


def listed(fn: Callable[[argparse.Namespace, Store], list[T]]) -> Handler:
    """A list handler: run the domain listing, present every row."""
    return lambda a, s: dicts(fn(a, s))


def _bound(
    args: argparse.Namespace, pos: tuple[str, ...], kw: dict[str, str | None]
) -> tuple[list[object], dict[str, object]]:
    """Positional and keyword domain arguments from parsed attributes.

    A keyword mapped to None reads the attribute of the same name;
    a keyword mapped to a string reads that attribute, which is how
    --station feeds station_code without restating the translation
    in every dispatch table.
    """
    return [getattr(args, name) for name in pos], {
        name: getattr(args, attr or name) for name, attr in kw.items()
    }


def _invoke(
    fn: Callable[..., object],
    args: argparse.Namespace,
    store: Store,
    pos: tuple[str, ...],
    kw: dict[str, str | None],
) -> object:
    positional, keywords = _bound(args, pos, kw)
    return fn(store, *positional, **keywords)


def call(fn: Callable[..., object], *pos: str, **kw: str | None) -> Handler:
    """A handler calling one domain function with mapped attributes."""
    return lambda a, s: _invoke(fn, a, s, pos, kw)


def presented(fn: Callable[..., Presentable], *pos: str, **kw: str | None) -> Handler:
    """As call, presenting the returned record as a dict."""
    return lambda a, s: _invoke(fn, a, s, pos, kw).to_dict()  # type: ignore[attr-defined]


def transition_handler(
    fn: object, target: str, *, note: bool = False, evidence: bool = False
) -> Handler:
    """One lifecycle leaf: transition the named record, present it.

    Every register's leaves restated the same lambda -- actor,
    reference, target, optional note or evidence, present as
    dict -- differing only in the domain function. Stating the
    leaf once here keeps the wiring from drifting per register.
    """
    if note:
        return lambda args, store: fn(  # type: ignore[operator]
            store, args.actor, args.reference, target, note=args.note
        ).to_dict()
    if evidence:
        return lambda args, store: fn(  # type: ignore[operator]
            store, args.actor, args.reference, target, evidence=args.evidence or ""
        ).to_dict()
    return lambda args, store: fn(  # type: ignore[operator]
        store, args.actor, args.reference, target
    ).to_dict()


def ref_transitions(
    fn: object, pairs: tuple[tuple[str, str], ...], *, note: bool = False
) -> dict[str, Handler]:
    """Lifecycle leaves for one register, declared as name/status pairs."""
    return {name: transition_handler(fn, status, note=note) for name, status in pairs}


def code_transitions(
    fn: object, pairs: tuple[tuple[str, str], ...]
) -> dict[str, Handler]:
    """Lifecycle leaves for a code-keyed register, as name/status pairs."""

    def leaf(status: str) -> Handler:
        return lambda args, store: fn(  # type: ignore[operator]
            store, args.actor, args.code, status
        ).to_dict()

    return {name: leaf(status) for name, status in pairs}


def listed_kwargs(fn: Callable[..., list[T]], *pos: str, **kw: str | None) -> Handler:
    """As call, presenting every row of a domain listing."""
    return lambda a, s: dicts(_invoke(fn, a, s, pos, kw))  # type: ignore[arg-type]


def reference_handler(
    search: Callable[[str], object],
    entry: Callable[[str], object],
    whole: Callable[[], object],
    key_attr: str,
) -> Handler:
    """A handbook/glossary leaf: search, one entry, or the whole table.

    Every reference leaf takes the same --search/--topic style pair;
    stating the precedence once keeps domains from restating the
    nested conditional per handbook, glossary and standards leaf.
    """
    return lambda a, _s: (
        search(a.search)
        if a.search
        else entry(getattr(a, key_attr))
        if getattr(a, key_attr)
        else whole()
    )


class HandbookModule(Protocol):
    """A domain module serving one operator handbook."""

    def handbook_search(self, word: str) -> object: ...

    def handbook_entry(self, topic: str) -> object: ...

    def handbook(self) -> object: ...


class GlossaryModule(Protocol):
    """A domain module serving one glossary."""

    def glossary_search(self, word: str) -> object: ...

    def glossary_entry(self, term: str) -> object: ...

    def glossary(self) -> object: ...


def handbook_handler(module: HandbookModule) -> Handler:
    """The handbook leaf for a domain module serving one handbook."""
    return reference_handler(
        module.handbook_search, module.handbook_entry, module.handbook, "topic"
    )


def glossary_handler(module: GlossaryModule) -> Handler:
    """The glossary leaf for a domain module serving one glossary."""
    return reference_handler(
        module.glossary_search, module.glossary_entry, module.glossary, "term"
    )


class ReferenceModule(HandbookModule, GlossaryModule, Protocol):
    """A domain module serving handbook, glossary and standards."""

    def standard_search(self, word: str) -> object: ...

    def standard(self, name: str) -> object: ...

    def standards(self) -> object: ...


def reference_commands(module: ReferenceModule) -> dict[str, Handler]:
    """The handbook/glossary/standards leaf trio every reference group ends with."""
    return {
        "handbook": handbook_handler(module),
        "glossary": glossary_handler(module),
        "standards": reference_handler(
            module.standard_search, module.standard, module.standards, "standard"
        ),
    }


class AnalyticsModule(Protocol):
    """A reports module serving digest, trend, export and snapshot."""

    def digest(
        self, store: Store, from_date: str, to_date: str, *, on_date: str
    ) -> object: ...

    def trend(self, store: Store, from_date: str, to_date: str) -> object: ...

    def export_csv(self, store: Store, kind: str) -> object: ...

    def snapshot(self, store: Store) -> object: ...


def analytics_commands(
    analytics: AnalyticsModule, reference: ReferenceModule
) -> dict[str, Handler]:
    """The digest/trend/export/snapshot/reference tail analytics groups share."""
    return {
        "digest": call(analytics.digest, "from_date", "to_date", on_date=None),
        "trend": call(analytics.trend, "from_date", "to_date"),
        "export": call(analytics.export_csv, "kind"),
        "snapshot": lambda _args, store: analytics.snapshot(store),
        **reference_commands(reference),
    }


def parse_weekdays(text: str) -> tuple[int, ...]:
    """Weekday-set option value as a tuple, shared by repeat/series."""
    return tuple(int(day) for day in text.split(",") if day.strip())


class AmountCents(TypedDict):
    """The ``--amount`` option as integer cents, as a keyword bundle."""

    amount_cents: int


def amount_cents(args: argparse.Namespace) -> AmountCents:
    return {"amount_cents": parse_money_cents(args.amount, field="amount")}


def clock_or_none(text: str | None, *, field: str) -> int | None:
    """An optional HH:MM option as minutes, or None when absent."""
    return parse_clock(text, field=field) if text else None


def transitions(
    fn: Callable[[argparse.Namespace, Store, str], object],
    pairs: tuple[tuple[str, str], ...],
) -> dict[str, Handler]:
    """Handlers for one transition function under several command names.

    ``fn(args, store, target)`` runs the domain transition; each pair
    maps the leaf command name to the status it moves the record to,
    so investigate/resolve-style groups are declared once instead of
    as a closure-capturing dict comprehension per group.
    """
    return {
        name: (lambda target: lambda a, s: fn(a, s, target))(status)
        for name, status in pairs
    }


class SectionPair(TypedDict):
    """The --section-from/--section-to pair as domain keywords."""

    section_from: str | None
    section_to: str | None


def section_pair(args: argparse.Namespace) -> SectionPair:
    """Section-pair options as keywords, shared by asset/signal dispatch."""
    return {"section_from": args.section_from, "section_to": args.section_to}


def dated(args: argparse.Namespace) -> date:
    """The --on option as a date, today when absent."""
    return date_or_today(args.on_date, field="on")


class RegisterKwargs(TypedDict):
    """The register options asset/signal add commands share."""

    kind: str
    name: str
    installed_on: str
    station_code: str | None
    inspection_interval_days: int | None


def register_kwargs(args: argparse.Namespace) -> RegisterKwargs:
    """Kind/name/installed/station/interval options as domain keywords."""
    return {
        "kind": args.kind,
        "name": args.name,
        "installed_on": args.installed,
        "station_code": args.station,
        "inspection_interval_days": args.interval_days,
    }


class InspectionKwargs(TypedDict):
    """The inspection options asset/signal inspect commands share."""

    inspected_on: str
    inspector: str
    condition_grade: str
    severity: str
    findings: str


def inspection_kwargs(
    args: argparse.Namespace, *, condition_default: str = ""
) -> InspectionKwargs:
    """Inspection options as domain keywords, condition defaulted per group."""
    return {
        "inspected_on": args.on_date,
        "inspector": args.inspector,
        "condition_grade": args.condition or condition_default,
        "severity": args.severity or "none",
        "findings": args.findings or "",
    }


class CategoryKwargs(TypedDict):
    """The category/severity pair incident and complaint filing share."""

    category: str
    severity: str


def category_kwargs(args: argparse.Namespace) -> CategoryKwargs:
    """Category/severity options as domain keywords."""
    return {"category": args.category, "severity": args.severity}


class ResidualKwargs(TypedDict):
    """The controls/residual-risk options safety commands share."""

    controls: str
    residual_likelihood: int
    residual_severity: int


def residual_kwargs(args: argparse.Namespace) -> ResidualKwargs:
    """Controls and residual likelihood/severity as domain keywords."""
    return {
        "controls": args.controls,
        "residual_likelihood": args.residual_likelihood,
        "residual_severity": args.residual_severity,
    }


def horizon_plan(fn: Callable[..., values.Report], *, default_days: int) -> Handler:
    """A dated-plan handler: ``--on`` plus ``--horizon-days`` defaulted."""

    def handler(args: argparse.Namespace, store: Store) -> values.Report:
        return fn(
            store, on_date=args.on_date, horizon_days=args.horizon_days or default_days
        )

    return handler


def clock_window(args: argparse.Namespace) -> dict[str, int]:
    """--start/--end clock options as minutes, for windowed commands."""
    return {
        "start_min": parse_clock(args.start, field="start"),
        "end_min": parse_clock(args.end, field="end"),
    }


def range_report(fn: Callable[[Store, str, str], values.Report]) -> Handler:
    """A range-report handler: --from/--to straight into the domain call."""
    return lambda a, s: fn(s, a.from_date, a.to_date)


def dated_report(fn: Callable[[Store, str], values.Report]) -> Handler:
    """A dated-report handler: --on straight into the domain call."""
    return lambda a, s: fn(s, a.on_date)


def dated_board(fn: Callable[..., object]) -> Handler:
    """A dated board leaf: the required --on date feeds on_date."""
    return call(fn, on_date=None)


def listed_status(fn: Callable[..., list[T]]) -> Handler:
    """A register listing filtered by --status alone."""
    return listed_kwargs(fn, status=None)


def by_reference(fn: Callable[..., object]) -> Handler:
    """One record whole, named by its reference positional."""
    return call(fn, "reference")


def by_code(fn: Callable[..., object]) -> Handler:
    """One record whole, named by its code positional."""
    return call(fn, "code")
