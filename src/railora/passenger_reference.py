"""Passenger information handbook, glossary and standards.

Control-room staff, station teams and feed consumers share
words -- actual, predicted, expected, stale -- that must mean
one thing when passengers are told when their train comes.
The handbook states the working method per topic, the glossary
pins each term to the meaning the code enforces, and the
standards read the enforced constants back out of the domain
modules, so published guidance and refused behaviour cannot
drift apart.
"""

from __future__ import annotations

from railora import (
    departure_boards,
    feed_contract,
    passenger_notices,
    predictions,
    reference_table,
    running,
    values,
)

HANDBOOK: dict[str, values.Report] = {
    "recording_actuals": {
        "title": "Recording when trains actually called",
        "guidance": (
            "Record each arrival and departure against its stop "
            "event as it happens; the planned minute freezes from "
            "the timetable and delay derives. A delay of five "
            "minutes or more must carry a reason. One live record "
            "per event: correct a mistyped clock by superseding, "
            "never by editing, so the first report survives for "
            "audit. Actual times may not run backwards along a "
            "service."
        ),
        "command": (
            "passenger record IC1 2022-12-24 --seq 2 --event arrival --actual 09:21 --reason signal"
        ),
    },
    "predicting": {
        "title": "Predicting what passengers are told",
        "guidance": (
            "Propagate a service to refresh every unreported "
            "event from the furthest live delay, else a live "
            "retime, else the timetable; state a single event "
            "manually when control knows better. A prediction "
            "never precedes the minute it was issued, and an "
            "event already reported actual cannot be predicted. "
            "Reissuing supersedes; accuracy judges every "
            "prediction passengers saw, hindsight excluded."
        ),
        "command": "passenger predict IC1 2022-12-24 --issued 09:10",
    },
    "boards": {
        "title": "Reading a departure board",
        "guidance": (
            "A board joins timetable, live prediction, running "
            "record and alteration per row: cancelled trains "
            "stay visible as cancelled, retimed and short-turned "
            "trains state their change, and the basis says where "
            "the expected minute came from. The window and "
            "platform are explicit; truncation is stated, never "
            "silent. Live station notices ride along."
        ),
        "command": "passenger board ALP 2022-12-24 --at 09:00 --window 120",
    },
    "announcing": {
        "title": "Announcing to passengers",
        "guidance": (
            "Draft the notice on its channel, linked to the "
            "station, service, disruption or weather notice it "
            "concerns, with a validity window; publish before "
            "the window closes, expire or withdraw when it ends. "
            "Station, PA and display notices must name their "
            "station. Coverage names live disruptions and "
            "altered services with no published notice -- the "
            "silence passengers feel first."
        ),
        "command": (
            "passenger notice-create --headline 'Delays at Brookfield' --body 'Signal "
            "failure' --channel station --station BRK --on 2022-12-24 --from 09:00 "
            "--to 12:00"
        ),
    },
    "publishing_the_feed": {
        "title": "Publishing the passenger feed",
        "guidance": (
            "Export builds and contract-validates the payload "
            "without recording anything; publish validates, "
            "checksums and records the verdict either way, and "
            "refuses an invalid feed outright. A failed publish "
            "is evidence in the register, not a gap in it. JSON "
            "carries the whole payload; CSV carries one array "
            "with formula cells neutralised."
        ),
        "command": "passenger feed-publish 2022-12-24 --generated 09:10 --kind full",
    },
    "stale_feeds": {
        "title": "Detecting a stale feed",
        "guidance": (
            "Feed health ages the newest published feed of each "
            "kind against its threshold -- departures and "
            "running fifteen minutes, alterations thirty, "
            "notices sixty. A full feed refreshes every kind it "
            "carries. A kind never published that day is stale "
            "by absence, named as such."
        ),
        "command": "passenger feed-health 2022-12-24 --at 09:30",
    },
    "accuracy": {
        "title": "Measuring information accuracy",
        "guidance": (
            "Accuracy compares every prediction issued before "
            "its actual event with what happened: mean absolute "
            "error, bias, and the share within two and five "
            "minutes, by basis and confidence. Predictions "
            "issued after the event are hindsight, excluded and "
            "counted. A positive bias means trains ran earlier "
            "than passengers were told."
        ),
        "command": "passenger accuracy --from 2022-12-01 --to 2022-12-24",
    },
}

GLOSSARY: dict[str, values.Report] = {
    "actual": {
        "term": "actual",
        "definition": "When a stop event really happened, as a live running record states it.",
    },
    "predicted": {
        "term": "predicted",
        "definition": (
            "What passengers were told to expect, issued at a stated minute before the event."
        ),
    },
    "expected": {
        "term": "expected",
        "definition": (
            "The board minute for a row: prediction, propagated delay, retime or "
            "plan, basis stated."
        ),
    },
    "delay": {
        "term": "delay",
        "definition": (
            "Actual or predicted minute minus planned minute; five or more is late "
            "and needs a reason."
        ),
    },
    "basis": {
        "term": "basis",
        "definition": (
            "The evidence behind a prediction: running data, an alteration, the "
            "timetable, or manual."
        ),
    },
    "superseded": {
        "term": "superseded",
        "definition": (
            "Replaced by a correction or reissue; kept for audit, never the current truth."
        ),
    },
    "live_notice": {
        "term": "live notice",
        "definition": (
            "A published passenger notice inside its validity window at the stated moment."
        ),
    },
    "coverage": {
        "term": "coverage",
        "definition": (
            "Whether live disruptions and altered services have a published notice telling anyone."
        ),
    },
    "feed": {
        "term": "feed",
        "definition": (
            "The contract-validated JSON or CSV payload of departures, alterations, "
            "notices and running."
        ),
    },
    "stale": {
        "term": "stale",
        "definition": (
            "A feed kind whose newest publication is older than its threshold, or never published."
        ),
    },
    "hindsight": {
        "term": "hindsight",
        "definition": (
            "A prediction issued at or after the actual event; excluded from accuracy and counted."
        ),
    },
    "alterations_feed": {
        "term": "alterations feed",
        "definition": (
            "Every planned or applied alteration and cancellation for a date, with "
            "notice cover stated."
        ),
    },
}


def _standards() -> dict[str, values.Report]:
    """Enforced limits read back from the domain constants."""
    return {
        "late_threshold": {
            "standard": "late threshold",
            "value": running.LATE_THRESHOLD_MIN,
            "unit": "minutes",
            "note": "delay at or past this is late and must carry a reason",
        },
        "delay_reasons": {
            "standard": "delay reasons",
            "value": ", ".join(running.DELAY_REASONS),
            "unit": "codes",
            "note": "the closed reason vocabulary running records accept",
        },
        "running_sources": {
            "standard": "running sources",
            "value": ", ".join(running.RUNNING_SOURCES),
            "unit": "codes",
            "note": "where an actual time may come from",
        },
        "prediction_bases": {
            "standard": "prediction bases",
            "value": ", ".join(predictions.PREDICTION_BASES),
            "unit": "codes",
            "note": "strongest evidence wins when propagating",
        },
        "confidence_horizon": {
            "standard": "confidence horizon",
            "value": predictions.CONFIDENCE_HORIZON_MIN,
            "unit": "minutes",
            "note": "past this horizon a propagated prediction drops a band",
        },
        "board_window": {
            "standard": "board window",
            "value": departure_boards.DEFAULT_WINDOW_MIN,
            "unit": "minutes",
            "note": "default board look-ahead; truncation is stated",
        },
        "notice_channels": {
            "standard": "notice channels",
            "value": ", ".join(passenger_notices.NOTICE_CHANNELS),
            "unit": "codes",
            "note": "station, pa and display notices must name their station",
        },
        "feed_staleness": {
            "standard": "feed staleness",
            "value": ", ".join(
                f"{kind} {minutes}m"
                for kind, minutes in feed_contract.STALE_AFTER_MIN.items()
            ),
            "unit": "minutes",
            "note": "age past which a published feed kind is stale",
        },
        "feed_contract": {
            "standard": "feed contract",
            "value": f"{feed_contract.FEED_FORMAT} v{feed_contract.FEED_VERSION}",
            "unit": "format",
            "note": "payloads are validated before publishing, verdict recorded",
        },
    }


serving = reference_table.ReferenceServing(HANDBOOK, GLOSSARY, _standards)
serving.install(globals())
