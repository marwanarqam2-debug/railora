"""Wagon command declaration: fleet register to service levels."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _profile_args(parser: argparse.ArgumentParser) -> None:
    helpers.option_flags(parser, "--type", required=True)
    helpers.int_flags(
        parser, "--tare-kg", "--volume-litres", "--interval-days", "--built-year"
    )
    helpers.option_flags(
        parser, "--brake", "--coupler", "--loading-gauge", "--owner", "--hazards"
    )


def _note(parser: argparse.ArgumentParser) -> None:
    helpers.option_flags(parser, "--note")


def _evidence(parser: argparse.ArgumentParser) -> None:
    helpers.option_flags(parser, "--evidence")


def add_wagon_commands(commands: helpers.SubParsers) -> None:
    """Declare the wagon group: fleet, fitness, cycles, terminals, SLA."""
    wagon = helpers.group(
        commands, "wagon", "wagon fleet and freight terminal operations"
    )

    register = helpers.leaf(
        wagon, "register", "give a wagon unit its fleet profile", "unit"
    )
    _profile_args(register)
    update = helpers.leaf(
        wagon, "profile-update", "restate a wagon profile whole", "unit"
    )
    _profile_args(update)
    helpers.leaf(wagon, "profile", "one wagon profile", "unit")
    listing = helpers.leaf(wagon, "list", "list wagon profiles")
    helpers.option_flags(listing, "--type", "--brake", "--owner")
    helpers.status(listing)
    helpers.leaf(wagon, "summary", "fleet size, capacity and unprofiled wagons")
    helpers.leaf(wagon, "unprofiled", "wagon units with no fleet profile")
    detail = helpers.leaf(wagon, "detail", "one wagon whole: fitness and legs", "unit")
    helpers.on(detail)
    compatibility = helpers.leaf(
        wagon, "compatibility", "may this wagon take this load in this train", "unit"
    )
    helpers.option_flags(
        compatibility, "--hazard", "--brake", "--coupler", "--loading-gauge"
    )
    helpers.int_flags(compatibility, "--weight-kg", "--gauge-mm")

    inspect = helpers.leaf(wagon, "inspect", "record a wagon inspection", "unit")
    helpers.option_flags(inspect, "--kind", "--inspector", "--result", required=True)
    helpers.on(inspect, required=True)
    helpers.option_flags(inspect, "--due", "--note")
    helpers.int_flags(inspect, "--brake-force-kn")
    inspections = helpers.leaf(wagon, "inspections", "list wagon inspections")
    helpers.option_flags(inspections, "--unit", "--kind", "--result")

    defect = helpers.leaf(wagon, "defect-report", "report a wagon defect", "unit")
    helpers.option_flags(
        defect, "--category", "--severity", "--description", required=True
    )
    helpers.on(defect, required=True)
    helpers.option_flags(defect, "--due", "--inspection")
    defects = helpers.leaf(wagon, "defects", "list wagon defects")
    helpers.option_flags(defects, "--unit", "--severity", "--category")
    helpers.status(defects)
    helpers.leaf_table(
        wagon,
        (
            ("defect-repair", "mark a defect repairing"),
            ("defect-rectify", "rectify a defect with evidence"),
            ("defect-defer", "defer a defect with a reason"),
        ),
        _evidence,
        "reference",
    )

    detain = helpers.leaf(wagon, "detain", "detain a wagon under an authority", "unit")
    helpers.option_flags(detain, "--reason", "--authority", required=True)
    helpers.on(detain, required=True)
    helpers.option_flags(detain, "--terminal", "--note")
    detentions = helpers.leaf(wagon, "detentions", "list wagon detentions")
    helpers.option_flags(detentions, "--unit", "--reason", "--terminal")
    helpers.status(detentions)
    release = helpers.leaf(
        wagon, "detention-release", "release a detained wagon", "reference"
    )
    helpers.on(release, required=True)
    fitness = helpers.leaf(wagon, "fitness", "every wagon's fitness on a day")
    helpers.on(fitness, required=True)

    assign = helpers.leaf(
        wagon,
        "assign",
        "plan a loaded or empty wagon leg",
        "unit",
        "origin",
        "destination",
    )
    helpers.option_flags(assign, "--load-state", "--depart", "--arrive", required=True)
    helpers.option_flags(assign, "--commodity", "--hazard", "--customer", "--flow")
    helpers.int_flags(assign, "--weight-kg")
    assignments = helpers.leaf(wagon, "assignments", "list wagon assignments")
    helpers.option_flags(
        assignments, "--unit", "--load-state", "--customer", "--origin", "--destination"
    )
    helpers.status(assignments)
    helpers.leaf(wagon, "assignment-show", "one assignment with bookings", "reference")
    helpers.leaf_table(
        wagon,
        (
            ("assignment-load", "mark an assignment loaded"),
            ("assignment-depart", "depart an assignment"),
            ("assignment-arrive", "arrive an assignment"),
            ("assignment-unload", "start unloading an assignment"),
            ("assignment-release", "release an assignment"),
            ("assignment-cancel", "cancel an assignment"),
        ),
        lambda parser: helpers.on(parser),
        "reference",
    )
    cycle = helpers.leaf(wagon, "cycle", "one wagon's cycle times", "unit")
    helpers.range_args(cycle)
    balance = helpers.leaf(
        wagon, "flow-balance", "loaded against empty legs by corridor"
    )
    helpers.range_args(balance)

    slot = helpers.leaf(
        wagon, "slot-create", "open a terminal handling slot", "terminal"
    )
    helpers.on(slot, required=True)
    helpers.option_flags(slot, "--start", "--end", "--kind", required=True)
    helpers.int_flags(slot, "--capacity", required=True)
    slots = helpers.leaf(wagon, "slots", "list handling slots")
    helpers.option_flags(slots, "--terminal", "--kind", "--date")
    helpers.status(slots)
    helpers.leaf(wagon, "slot-show", "one slot with its bookings", "reference")
    helpers.leaf_table(
        wagon,
        (
            ("slot-close", "close a handling slot"),
            ("slot-reopen", "reopen a handling slot"),
            ("slot-cancel", "cancel an empty handling slot"),
        ),
        None,
        "reference",
    )
    book = helpers.leaf(
        wagon, "slot-book", "book a wagon into a slot", "reference", "unit"
    )
    helpers.option_flags(book, "--assignment")
    bookings = helpers.leaf(wagon, "bookings", "list slot bookings")
    helpers.option_flags(bookings, "--unit", "--terminal")
    helpers.status(bookings)
    helpers.leaf_table(
        wagon,
        (
            ("booking-complete", "complete a slot booking"),
            ("booking-cancel", "cancel a slot booking"),
            ("booking-no-show", "mark a slot booking no-show"),
        ),
        None,
        "reference",
    )

    link = helpers.leaf(
        wagon, "link-add", "add a terminal shunting link", "terminal", "code"
    )
    helpers.option_flags(link, "--name", required=True)
    helpers.int_flags(link, "--capacity", required=True)
    helpers.option_flags(link, "--depot")
    helpers.int_flags(link, "--max-length-m")
    links = helpers.leaf(wagon, "links", "list shunting links")
    helpers.option_flags(links, "--terminal")
    helpers.status(links)
    helpers.leaf_table(
        wagon,
        (
            ("link-close", "close a shunting link"),
            ("link-reopen", "reopen a shunting link"),
        ),
        None,
        "reference",
    )
    shunt = helpers.leaf(
        wagon, "shunt-plan", "plan a wagon shunt over a link", "reference", "unit"
    )
    helpers.option_flags(
        shunt, "--direction", "--start", "--end", "--driver", "--shunter", required=True
    )
    helpers.on(shunt, required=True)
    _note(shunt)
    jobs = helpers.leaf(wagon, "shunt-jobs", "list shunt jobs")
    helpers.option_flags(jobs, "--terminal", "--unit")
    helpers.status(jobs)
    helpers.leaf_table(
        wagon,
        (
            ("shunt-authorise", "authorise a shunt job (second person)"),
            ("shunt-complete", "complete a shunt job"),
            ("shunt-cancel", "cancel a shunt job"),
        ),
        None,
        "reference",
    )
    board = helpers.leaf(wagon, "terminal-board", "one terminal's day", "terminal")
    helpers.on(board, required=True)

    for name, help_text in (
        ("demurrage-quote", "quote demurrage without assessing"),
        ("demurrage-assess", "assess demurrage on a released assignment"),
    ):
        demurrage_leaf = helpers.leaf(wagon, name, help_text, "reference")
        helpers.int_flags(demurrage_leaf, "--free-days")
        helpers.option_flags(demurrage_leaf, "--rate")
        helpers.on(demurrage_leaf)
    demurrage = helpers.leaf(wagon, "demurrage", "list demurrage assessments")
    helpers.option_flags(demurrage, "--terminal", "--customer")
    helpers.status(demurrage)
    helpers.leaf_table(
        wagon,
        (
            ("demurrage-waive", "waive demurrage (second person, reason)"),
            ("demurrage-dispute", "dispute a demurrage assessment"),
            ("demurrage-settle", "settle a demurrage assessment"),
        ),
        _note,
        "reference",
    )

    rules = helpers.leaf(wagon, "dg-rules", "list segregation rules")
    helpers.option_flags(rules, "--rule")
    helpers.status(rules)
    rule_add = helpers.leaf(
        wagon, "dg-rule-add", "add a segregation rule", "hazard_a", "hazard_b"
    )
    helpers.option_flags(rule_add, "--rule", "--note")
    helpers.int_flags(rule_add, "--separation")
    helpers.leaf(wagon, "dg-rule-retire", "retire a segregation rule", "reference")
    consist = helpers.leaf(
        wagon, "dg-consist", "judge an ordered consist of hazard classes", "hazards"
    )
    _note(consist)
    helpers.leaf(
        wagon, "dg-check-load", "segregation and placarding for a load", "reference"
    )
    helpers.leaf(wagon, "dg-board", "active rules and open loads judged")

    sla = helpers.leaf(
        wagon, "sla-create", "promise a customer service level", "customer"
    )
    helpers.option_flags(sla, "--metric", "--target", required=True)
    helpers.range_args(sla)
    helpers.option_flags(sla, "--origin", "--destination", "--penalty", "--bonus")
    sla_list = helpers.leaf(wagon, "sla-list", "list service levels")
    helpers.option_flags(sla_list, "--customer", "--metric")
    helpers.status(sla_list)
    helpers.leaf_table(
        wagon,
        (
            ("sla-suspend", "suspend a service level"),
            ("sla-reactivate", "reactivate a service level"),
            ("sla-end", "end a service level"),
        ),
        None,
        "reference",
    )
    for name, help_text in (
        ("sla-measure", "measure a period without assessing"),
        ("sla-assess", "assess a period and freeze the money"),
    ):
        sla_leaf = helpers.leaf(wagon, name, help_text, "reference")
        helpers.range_args(sla_leaf)
    assessments = helpers.leaf(wagon, "sla-assessments", "list SLA assessments")
    helpers.option_flags(assessments, "--customer")
    helpers.status(assessments)
    helpers.leaf_table(
        wagon,
        (
            ("sla-acknowledge", "acknowledge an SLA assessment"),
            ("sla-dispute", "dispute an SLA assessment"),
            ("sla-settle", "settle an SLA assessment"),
        ),
        _note,
        "reference",
    )
    sla_board = helpers.leaf(wagon, "sla-board", "live promises and money outstanding")
    helpers.on(sla_board, required=True)

    utilisation = helpers.leaf(wagon, "utilisation", "fleet utilisation over a window")
    helpers.range_args(utilisation)
    availability = helpers.leaf(wagon, "availability", "wagons assignable on a day")
    helpers.on(availability, required=True)
    helpers.option_flags(availability, "--type")
    digest = helpers.leaf(wagon, "digest", "the period's whole wagon story")
    helpers.range_args(digest)
    helpers.on(digest, required=True)
    trend = helpers.leaf(wagon, "trend", "weekly legs, defects and demurrage")
    helpers.range_args(trend)
    helpers.leaf(wagon, "export", "one wagon register as CSV", "kind")
    helpers.leaf(wagon, "snapshot", "every wagon register as one snapshot")

    helpers.reference_leaves(
        wagon, "wagon and terminal terms as enforced", "enforced wagon limits"
    )
