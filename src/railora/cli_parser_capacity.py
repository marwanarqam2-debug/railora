"""Capacity command declaration: profiles to contract check."""

from __future__ import annotations

from railora import cli_parser_helpers as helpers


def add_capacity_commands(commands: helpers.SubParsers) -> None:
    """Declare the capacity group: planning, paths, boards, contract."""
    capacity = helpers.group(
        commands, "capacity", "network capacity and timetable planning"
    )

    profile = helpers.leaf(
        capacity, "profile-create", "draft a capacity profile", "code"
    )
    helpers.option_flags(
        profile,
        "--section-from",
        "--section-to",
        "--period",
        "--valid-from",
        "--valid-to",
        "--window-start",
        "--window-end",
        required=True,
    )
    helpers.int_flags(profile, "--headway", "--buffer", "--max-utilisation-bp")
    helpers.leaf_table(
        capacity,
        (
            ("profile-activate", "activate a capacity profile (second person)"),
            ("profile-retire", "retire a capacity profile"),
        ),
        None,
        "code",
    )
    profiles = helpers.leaf(capacity, "profiles", "list capacity profiles")
    helpers.status(profiles)
    helpers.option_flags(profiles, "--period")
    helpers.section_pair(profiles)

    utilisation = helpers.leaf(
        capacity,
        "utilisation",
        "section utilisation in a window",
        "from_code",
        "to_code",
    )
    helpers.option_flags(utilisation, "--date", required=True)
    helpers.option_flags(utilisation, "--period", "--window-start", "--window-end")
    headway = helpers.leaf(
        capacity, "headway", "headway analysis on a section", "from_code", "to_code"
    )
    helpers.option_flags(headway, "--date", required=True)
    helpers.option_flags(headway, "--period")

    request = helpers.leaf(
        capacity, "path-submit", "submit a path request", "origin", "destination"
    )
    helpers.option_flags(
        request,
        "--kind",
        "--date",
        "--earliest",
        "--latest",
        "--desired",
        required=True,
    )
    helpers.int_flags(request, "--priority")
    helpers.leaf(
        capacity, "path-assess", "conflict depth for a path request", "reference"
    )
    retime = helpers.leaf(
        capacity, "path-retime", "retime an open path request", "reference"
    )
    helpers.option_flags(retime, "--desired", required=True)
    helpers.leaf_table(
        capacity,
        (
            ("path-accept", "accept a path request (second person)"),
            ("path-withdraw", "withdraw a path request"),
        ),
        None,
        "reference",
    )
    reject = helpers.leaf(capacity, "path-reject", "reject a path request", "reference")
    helpers.option_flags(reject, "--note", required=True)
    requests = helpers.leaf(capacity, "paths", "list path requests")
    helpers.status(requests)
    helpers.option_flags(requests, "--kind", "--date")

    allocation = helpers.leaf(
        capacity,
        "allocation-create",
        "draft a capacity allocation",
        "from_code",
        "to_code",
    )
    helpers.option_flags(
        allocation, "--date", "--window-start", "--window-end", required=True
    )
    helpers.int_flags(
        allocation, "--passenger", "--freight", "--empty", "--engineering", "--reserve"
    )
    helpers.leaf_table(
        capacity,
        (
            ("allocation-approve", "approve an allocation (second person)"),
            ("allocation-supersede", "supersede an allocation"),
        ),
        None,
        "reference",
    )
    helpers.leaf(capacity, "allocation", "one allocation judged", "reference")
    allocations = helpers.leaf(capacity, "allocations", "list capacity allocations")
    helpers.status(allocations)
    helpers.option_flags(allocations, "--date")
    helpers.section_pair(allocations)

    robustness = helpers.leaf(
        capacity, "robustness", "one service's buffer position", "code", "date"
    )
    helpers.int_flags(robustness, "--delay")
    assess = helpers.leaf(
        capacity, "robustness-assess", "freeze a robustness assessment", "code", "date"
    )
    helpers.on(assess)
    helpers.note(assess)
    helpers.leaf_table(
        capacity,
        (
            ("assessment-accept", "accept an assessment (second person)"),
            ("assessment-void", "void an assessment"),
        ),
        None,
        "reference",
    )
    assessments = helpers.leaf(capacity, "assessments", "list robustness assessments")
    helpers.status(assessments)
    helpers.option_flags(assessments, "--rating", "--service")

    proposal = helpers.leaf(
        capacity, "proposal-create", "propose a capacity enhancement", "code"
    )
    helpers.option_flags(proposal, "--title", "--kind", "--cost", required=True)
    helpers.int_flags(proposal, "--added-paths", required=True)
    helpers.option_flags(
        proposal, "--benefit", "--section-from", "--section-to", "--note"
    )
    helpers.leaf_table(
        capacity,
        (
            ("proposal-appraise", "appraise an enhancement proposal"),
            ("proposal-approve", "approve a proposal (second person)"),
            ("proposal-reject", "reject an enhancement proposal"),
            ("proposal-defer", "defer an enhancement proposal"),
        ),
        None,
        "code",
    )
    proposals = helpers.leaf(capacity, "proposals", "list enhancement proposals")
    helpers.status(proposals)
    helpers.option_flags(proposals, "--kind")
    helpers.section_pair(proposals)

    access = helpers.leaf(
        capacity, "access-plan", "plan engineering access", "from_code", "to_code"
    )
    helpers.option_flags(
        access, "--date", "--start", "--end", "--reason", required=True
    )
    helpers.int_flags(access, "--possession")
    helpers.leaf_table(
        capacity,
        (
            ("access-approve", "approve engineering access (second person)"),
            ("access-complete", "complete engineering access"),
            ("access-cancel", "cancel engineering access"),
        ),
        None,
        "reference",
    )
    access_list = helpers.leaf(capacity, "access", "list engineering access plans")
    helpers.status(access_list)
    helpers.option_flags(access_list, "--date")
    helpers.section_pair(access_list)

    for name, help_text in (
        ("bottlenecks", "sections ranked by utilisation"),
        ("request-board", "one date's path requests"),
        ("robustness-board", "one date's services rated by robustness"),
        ("allocation-board", "one date's allocations judged"),
        ("access-board", "one date's engineering-access trade-off"),
        ("digest", "one date's capacity attention list"),
    ):
        board = helpers.leaf(capacity, name, help_text)
        helpers.on(board, required=True)
        if name == "bottlenecks":
            helpers.option_flags(board, "--period")
    helpers.leaf(capacity, "proposal-board", "proposals ranked by benefit-cost")
    helpers.leaf(capacity, "export", "one capacity register as CSV", "kind")
    helpers.leaf(capacity, "snapshot", "all capacity registers, contract-validated")
    helpers.leaf(capacity, "contract", "capacity contract as JSON Schema")
    helpers.leaf(
        capacity, "contract-check", "live snapshot judged against the contract"
    )
