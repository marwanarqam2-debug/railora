"""Passenger command declaration: running records to feed health."""

from __future__ import annotations

from typing import TYPE_CHECKING

from railora import cli_parser_helpers as helpers

if TYPE_CHECKING:
    import argparse


def _event_options(parser: argparse.ArgumentParser) -> None:
    """The stop-event address record and prediction leaves share."""
    helpers.int_flags(parser, "--seq", required=True)
    helpers.option_flags(parser, "--event", required=True)
    helpers.int_flags(parser, "--day-offset")


def _clock_option(parser: argparse.ArgumentParser, flag: str) -> None:
    helpers.option_flags(parser, flag, required=True)


def add_passenger_commands(commands: helpers.SubParsers) -> None:
    """Declare the passenger group: information and real-time running."""
    passenger = helpers.group(commands, "passenger", "passenger information and real-time running")

    record = helpers.leaf(
        passenger, "record", "record an actual arrival or departure", "service", "date"
    )
    _event_options(record)
    _clock_option(record, "--actual")
    helpers.option_flags(record, "--reason", "--source", "--note")
    correct = helpers.leaf(passenger, "correct", "correct a live running record", "reference")
    _clock_option(correct, "--actual")
    helpers.option_flags(correct, "--reason", "--source", "--note")
    helpers.int_flags(correct, "--day-offset")
    records = helpers.leaf(passenger, "records", "list running records")
    helpers.on(records)
    helpers.option_flags(records, "--service", "--station", "--reason", "--source")
    helpers.status(records)
    helpers.leaf(passenger, "record-show", "show one running record", "reference")
    helpers.leaf(passenger, "running", "planned against actual for one service", "service", "date")
    delay = helpers.leaf(passenger, "delay-report", "delay over a range")
    helpers.range_args(delay)

    predict = helpers.leaf(
        passenger, "predict", "propagate predictions for a service", "service", "date"
    )
    _clock_option(predict, "--issued")
    helpers.int_flags(predict, "--day-offset")
    prediction = helpers.leaf(
        passenger, "prediction", "state one predicted event", "service", "date"
    )
    _event_options(prediction)
    _clock_option(prediction, "--predicted")
    _clock_option(prediction, "--issued")
    helpers.option_flags(prediction, "--basis", "--confidence")
    predictions = helpers.leaf(passenger, "predictions", "list predictions")
    helpers.on(predictions)
    helpers.option_flags(predictions, "--service", "--station", "--basis")
    helpers.status(predictions)
    helpers.leaf(passenger, "prediction-show", "show one prediction", "reference")
    helpers.leaf(passenger, "prediction-withdraw", "expire one live prediction", "reference")
    expire = helpers.leaf(passenger, "predictions-expire", "expire passed live predictions", "date")
    _clock_option(expire, "--at")
    accuracy = helpers.leaf(passenger, "accuracy", "predicted against actual over a range")
    helpers.range_args(accuracy)

    board = helpers.leaf(passenger, "board", "departure or arrival board", "station", "date")
    helpers.option_flags(board, "--at", "--kind")
    helpers.int_flags(board, "--platform", "--window", "--limit")
    helpers.leaf(passenger, "alterations", "alterations and cancellations feed", "date")

    create = helpers.leaf(passenger, "notice-create", "draft a passenger notice")
    helpers.option_flags(create, "--headline", "--body", "--channel", required=True)
    helpers.on(create, required=True)
    create.add_argument("--from", dest="from_time", required=True)
    create.add_argument("--to", dest="to_time", required=True)
    helpers.option_flags(
        create,
        "--severity",
        "--station",
        "--service",
        "--service-date",
        "--disruption",
        "--weather-notice",
    )
    notices = helpers.leaf(passenger, "notices", "list passenger notices")
    helpers.on(notices)
    helpers.option_flags(notices, "--station", "--channel", "--severity")
    helpers.status(notices)
    helpers.leaf(passenger, "notice-show", "show one passenger notice", "reference")

    def _notice_transition(parser: argparse.ArgumentParser) -> None:
        _clock_option(parser, "--at")
        helpers.option_flags(parser, "--reason")

    helpers.leaf_table(
        passenger,
        (
            ("notice-publish", "publish a drafted notice"),
            ("notice-expire", "expire a published notice"),
            ("notice-withdraw", "withdraw a notice"),
        ),
        _notice_transition,
        "reference",
    )
    live = helpers.leaf(passenger, "notices-live", "notices live at a moment", "date")
    _clock_option(live, "--at")
    helpers.option_flags(live, "--station", "--service")
    helpers.leaf(passenger, "coverage", "disruptions and services without a notice", "date")

    def _feed_options(parser: argparse.ArgumentParser) -> None:
        _clock_option(parser, "--generated")
        helpers.option_flags(parser, "--kind", "--format", "--station")

    export = helpers.leaf(passenger, "feed-export", "build and validate a feed", "date")
    _feed_options(export)
    publish = helpers.leaf(passenger, "feed-publish", "validate and publish a feed", "date")
    _feed_options(publish)
    publications = helpers.leaf(passenger, "feed-publications", "list feed publications")
    helpers.on(publications)
    helpers.option_flags(publications, "--kind")
    helpers.status(publications)
    helpers.leaf(passenger, "feed-publication-show", "show one feed publication", "reference")
    health = helpers.leaf(passenger, "feed-health", "stale-feed detection", "date")
    _clock_option(health, "--at")

    handbook = helpers.leaf(passenger, "handbook", "operator handbook by topic")
    helpers.option_flags(handbook, "--topic", "--search")
    glossary = helpers.leaf(passenger, "glossary", "passenger terms as enforced")
    helpers.option_flags(glossary, "--term", "--search")
    standards = helpers.leaf(passenger, "standards", "enforced limits and thresholds")
    helpers.option_flags(standards, "--standard", "--search")
