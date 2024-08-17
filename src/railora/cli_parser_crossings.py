"""Crossing command declaration: register to lineside, as a table."""

from __future__ import annotations

from railora.cli_parser_helpers import (
    SubParsers,
    dated_horizon,
    int_options,
    leaf,
    leaf_table,
    on,
    optional_options,
    required_options,
    section_pair,
)
from railora.cli_parser_helpers import group as _group
from railora.cli_parser_helpers import named_leaves as _named
from railora.cli_parser_helpers import note as _note
from railora.cli_parser_helpers import range_args as _range
from railora.cli_parser_helpers import status as _status

_CROSSING_GROUP = "crossing"


def _kit_flags(parser: object) -> None:
    """The barriers/lights/bells switches add and upgrade share."""
    for flag in ("--barriers", "--lights", "--bells"):
        parser.add_argument(flag, action="store_true")  # type: ignore[attr-defined]


def _section_ends(parser: object) -> None:
    """Required section ends for lineside and trespass leaves."""
    required_options(parser, "--section-from", "--section-to")  # type: ignore[arg-type]


def add_crossing_commands(commands: SubParsers) -> None:
    """Declare the crossing group: register to lineside in one table."""
    crossing = _group(commands, _CROSSING_GROUP, "level crossings and lineside safety")
    add = leaf(crossing, "add", "register a level crossing", "code")
    required_options(add, "--name", "--installed", "--section-from", "--section-to")
    optional_options(add, "--kind", "--road-name", "--asset")
    _kit_flags(add)
    int_options(
        add,
        required=("--position-m",),
        optional=(
            "--road-speed-kmh",
            "--sight-distance-m",
            "--trains-per-day",
            "--road-vehicles-per-day",
            "--interval-days",
        ),
    )
    listing = leaf(crossing, "list", "crossing register, busiest exposure first")
    _status(listing)
    optional_options(listing, "--kind")
    section_pair(listing)
    on(listing)
    show = leaf(crossing, "show", "one crossing with events and proposals", "code")
    on(show)
    inspect = leaf(crossing, "inspect", "inspect a crossing", "code")
    on(inspect, required=True)
    required_options(inspect, "--inspector")
    optional_options(inspect, "--condition", "--severity", "--findings")
    degrade = leaf(crossing, "degrade", "put a crossing into degraded working", "code")
    required_options(degrade, "--reason")
    _named(crossing, ("restore",), "a degraded crossing", "code")
    close = leaf(crossing, "close", "close a crossing to the road", "code")
    required_options(close, "--reason")
    event = leaf(crossing, "event-record", "record a crossing event", "code")
    required_options(event, "--kind", "--severity", "--description", "--at")
    on(event, required=True)
    optional_options(event, "--degraded-working")
    int_options(event, optional=("--incident",))
    clear = leaf(crossing, "event-clear", "clear a crossing event", "reference")
    required_options(clear, "--at")
    on(clear, required=True)
    _note(clear)
    events = leaf(crossing, "events", "crossing events, open and severe first")
    _status(events)
    optional_options(events, "--crossing", "--kind", "--severity")
    assess = leaf(crossing, "assess", "assess crossing risk", "code")
    on(assess, required=True)
    required_options(assess, "--assessor")
    optional_options(assess, "--recommendation", "--next-review")
    int_options(
        assess,
        optional=(
            "--sight-distance-m",
            "--trains-per-day",
            "--train-speed-kmh",
            "--road-speed-kmh",
            "--road-vehicles-per-day",
        ),
    )
    assessments = leaf(crossing, "assessments", "risk assessments, highest first")
    optional_options(assessments, "--crossing", "--band")
    preview = leaf(crossing, "assess-preview", "preview a risk score what-if", "code")
    optional_options(preview, "--protection")
    int_options(
        preview,
        optional=("--sight-distance-m", "--trains-per-day", "--road-vehicles-per-day"),
    )
    propose = leaf(crossing, "propose", "propose closure or upgrade", "code")
    required_options(propose, "--kind", "--title", "--cost", "--annual-benefit")
    on(propose, required=True)
    decide = leaf(
        crossing, "proposal-decide", "decide a crossing proposal", "reference"
    )
    required_options(decide, "--decision")
    on(decide, required=True)
    _note(decide)
    complete = leaf(
        crossing, "proposal-complete", "complete an approved proposal", "reference"
    )
    _kit_flags(complete)
    proposals = leaf(crossing, "proposals", "proposals, shortest payback first")
    _status(proposals)
    optional_options(proposals, "--crossing", "--kind")
    lineside = leaf(
        crossing, "lineside-inspect", "inspect fencing, boundary or vegetation"
    )
    _section_ends(lineside)
    required_options(lineside, "--kind", "--condition", "--inspector")
    on(lineside, required=True)
    optional_options(lineside, "--side", "--defects", "--crossing", "--remedial-due")
    lineside.add_argument("--sighting-obstructed", action="store_true")
    int_options(
        lineside,
        required=("--from-m", "--to-m"),
        optional=("--vegetation-height-cm",),
    )
    remedial = leaf(
        crossing, "lineside-remedial-done", "complete remedial work", "reference"
    )
    on(remedial, required=True)
    _note(remedial)
    lineside_list = leaf(crossing, "lineside-list", "lineside inspections")
    optional_options(lineside_list, "--kind", "--remedial-status", "--crossing")
    section_pair(lineside_list)
    on(lineside_list)
    trespass = leaf(crossing, "trespass-report", "report trespass or its cousins")
    _section_ends(trespass)
    required_options(trespass, "--kind", "--description", "--at")
    on(trespass, required=True)
    optional_options(trespass, "--crossing")
    int_options(trespass, required=("--position-m",), optional=("--incident",))
    trespass_close = leaf(
        crossing, "trespass-close", "close a trespass report", "reference"
    )
    on(trespass_close, required=True)
    _note(trespass_close)
    trespass_list = leaf(crossing, "trespass-list", "trespass reports")
    _status(trespass_list)
    optional_options(trespass_list, "--kind", "--crossing")
    section_pair(trespass_list)
    hotspots = leaf(crossing, "trespass-hotspots", "where trespass clusters")
    _range(hotspots)
    int_options(hotspots, optional=("--bucket-m",))
    _range(leaf(crossing, "report", "crossing and lineside report over a range"))
    dated_horizon(
        leaf(crossing, "inspection-plan", "inspections and remedial work due")
    )
    register = leaf(crossing, "risk-register", "latest risk band per crossing")
    on(register, required=True)
    summary = leaf(crossing, "lineside-summary", "boundary condition by section")
    on(summary, required=True)
    export = leaf(crossing, "export-csv", "export one register as CSV", "kind")
    required_options(export, "--path")
    leaf(crossing, "snapshot", "whole crossing domain as JSON")


def add_crossing_analytics_commands(commands: SubParsers) -> None:
    """Analytics and audit leaves, declared beside the register group."""
    crossing = _group(commands, "crossing-analytics", "crossing trends and audit")
    leaf_table(
        crossing,
        (
            ("monthly-trend", "events and trespass month by month"),
            ("misuse-profile", "misuse by crossing and hour"),
            ("kit-reliability", "kit failures and restoration per crossing"),
        ),
        _range,
    )
    pipeline = leaf(crossing, "proposal-pipeline", "proposal queue valued")
    on(pipeline, required=True)
    leaf(crossing, "band-movement", "first against latest risk band")
    ageing = leaf(crossing, "remedial-ageing", "open remedial work by age")
    on(ageing, required=True)
    audit = leaf(crossing, "audit", "cross-register disagreements")
    on(audit, required=True)


def add_crossing_context_commands(commands: SubParsers) -> None:
    """Weather and possession context leaves for the crossing domain."""
    context = _group(commands, "crossing-context", "crossings in weather and work")
    watch = leaf(context, "weather-watch", "crossings blinded by weather")
    on(watch, required=True)
    history = leaf(context, "weather-history", "sighting weather per crossing", "code")
    _range(history)
    impact = leaf(context, "possession-impact", "crossings under possession")
    on(impact, required=True)
    possession_history = leaf(
        context, "possession-history", "possessions per crossing", "code"
    )
    _range(possession_history)


def add_crossing_reference_commands(commands: SubParsers) -> None:
    """Standards and handbook leaves for the crossing domain."""
    reference = _group(commands, "crossing-reference", "crossing standards")
    protection = leaf(
        reference, "protection-standard", "recommended protection for an exposure"
    )
    int_options(protection, required=("--traffic-moment", "--line-speed-kmh"))
    optional_options(protection, "--fitted")
    fencing = leaf(reference, "fencing-standard", "fencing by land use")
    required_options(fencing, "--land-use")
    clearance = leaf(
        reference, "vegetation-clearance", "sighting triangle to keep clear"
    )
    int_options(clearance, required=("--line-speed-kmh",))
    surface = leaf(reference, "surface-standard", "crossing surface by panel kind")
    required_options(surface, "--surface")
    signage = leaf(reference, "signage-standard", "signs and markings by protection")
    required_options(signage, "--protection")
    pedestrian = leaf(reference, "pedestrian-standard", "people crossing on foot")
    required_options(pedestrian, "--route-kind")
    leaf(reference, "standards", "every crossing standard in one answer")
    handbook = leaf(reference, "handbook", "operator handbook by topic")
    optional_options(handbook, "--topic", "--search")
    glossary_leaf = leaf(reference, "glossary", "crossing terms defined")
    optional_options(glossary_leaf, "--term", "--search")
    checklist_leaf = leaf(reference, "checklist", "inspection checklist by kind")
    optional_options(checklist_leaf, "--kind")
    training_leaf = leaf(reference, "training", "crossing competence by role")
    optional_options(training_leaf, "--role", "--exercise")


def add_crossing_signal_finance_commands(commands: SubParsers) -> None:
    """Signalling-context and finance leaves for the crossing domain."""
    group_parser = _group(commands, "crossing-signals", "crossings and signals")
    watch = leaf(group_parser, "route-watch", "routes set over crossings")
    on(watch, required=True)
    leaf(group_parser, "protecting-signals", "signals before a crossing", "code")
    cover = leaf(
        group_parser, "degraded-cover", "degraded working over crossing sections"
    )
    on(cover, required=True)
    finance = _group(commands, "crossing-finance", "proposal finance")
    ranking = leaf(finance, "portfolio", "live proposals by value per cent")
    int_options(ranking, optional=("--discount-percent", "--horizon-years"))
    detail = leaf(finance, "proposal", "one proposal discounted", "reference")
    int_options(detail, optional=("--discount-percent", "--horizon-years"))
    closure = leaf(finance, "closure-cost", "road cost of closing", "code")
    int_options(
        closure,
        required=("--diversion-minutes",),
        optional=("--value-of-time-cents", "--years"),
    )
