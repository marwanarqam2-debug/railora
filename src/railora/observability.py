"""Structured logging, health and metrics.

Railora is a local CLI, so observability means: every command can emit one
structured JSON log line (command, outcome, duration) to stderr for
automation to collect; a health check that verifies database integrity and
schema; and metrics in Prometheus text format derived from the operational
tables. No telemetry leaves the machine.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from railora import __version__, reports, values
from railora.observability_metrics import metrics_text as metrics_text
from railora.observability_warnings import WARNING_COUNTS
from railora.store import Store
from railora.values import date_or_today

LOGGER_NAME = "railora"


class JsonFormatter(logging.Formatter):
    """One JSON object per log record, with stable field names."""

    def format(self, record: logging.LogRecord) -> str:
        payload: values.Report = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "service": "railora",
            "version": __version__,
            "message": record.getMessage(),
        }
        for field in (
            "command",
            "actor",
            "exit_status",
            "duration_ms",
            "error_code",
            "error_type",
            "event",
            "entity",
            "reference",
            "detail",
        ):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        return json.dumps(payload, sort_keys=True)


def configure_logging(level: str = "warning") -> logging.Logger:
    """Configure the railora logger once, writing JSON lines to stderr."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.WARNING))
    logger.propagate = False
    return logger


@contextmanager
def log_command(
    logger: logging.Logger, command: str, actor: str | None = None
) -> Iterator[dict[str, int | str]]:
    """Log one structured line when a command finishes, success or failure."""
    started = time.monotonic()
    outcome: dict[str, int | str] = {"exit_status": 0}
    try:
        yield outcome
    finally:
        duration_ms = round((time.monotonic() - started) * 1000, 1)
        raw_status = outcome.get("exit_status", 0)
        exit_status = raw_status if isinstance(raw_status, int) else 0
        logger.log(
            logging.INFO if exit_status == 0 else logging.WARNING,
            "command finished",
            extra={
                "command": command,
                "actor": actor,
                "exit_status": exit_status,
                "duration_ms": duration_ms,
                "error_code": outcome.get("error_code"),
                "error_type": outcome.get("error_type"),
            },
        )


def log_event(
    event: str,
    *,
    entity: str,
    reference: str,
    actor: str | None = None,
    detail: str = "",
) -> None:
    """One structured domain-event line, beside the command line.

    Command logging says a leaf ran; an event says what changed --
    a running record corrected, a notice published, a feed found
    stale -- with the entity and reference an operator needs to
    find it again. Domain modules call this after the mutation
    commits its audit row, never instead of it: the log is for
    automation watching, the audit table is the record. The
    child logger inherits the configured JSON handler, so events
    and commands arrive in one stream with one shape.
    """
    logging.getLogger(f"{LOGGER_NAME}.events").info(
        event,
        extra={
            "event": event,
            "entity": entity,
            "reference": reference,
            "actor": actor,
            "detail": detail or None,
        },
    )


def log_mutation(
    event: str, entity: str, reference: str, actor: str | None, detail: str = ""
) -> None:
    """Positional shorthand for a domain mutation event.

    Registers that log every lifecycle move state the event,
    entity, reference and actor in one line; the keyword form
    above stays for callers naming fields out of order.
    """
    log_event(event, entity=entity, reference=reference, actor=actor, detail=detail)


def health(store: Store, *, on_date: str | None = None) -> values.Report:
    """Database integrity, schema, headline counts and operational warnings.

    Warnings are counts an operator should act on -- open incident
    follow-ups, overdue maintenance and possessions currently closing a
    section -- evaluated as of ``on_date`` (today by default) so the
    answer is reproducible in tests and automation.
    """
    day = date_or_today(on_date, field="date")
    integrity = store.integrity_check()
    overview = reports.network_overview(store)
    # One query for every warning count in the table above.
    query = "SELECT " + ", ".join(f"{fragment} AS {alias}" for alias, fragment in WARNING_COUNTS)
    placeholders = sum(fragment.count("?") for _alias, fragment in WARNING_COUNTS)
    warning_row = store.fetchone(query, (day.isoformat(),) * placeholders)
    warnings = dict(warning_row) if warning_row is not None else {}
    return {
        "status": "ok" if integrity == "ok" else "degraded",
        "integrity": integrity,
        "schema_version": store.schema_version,
        "stations": overview["stations"],
        "services": overview["services"],
        "units_available": overview["units_available"],
        "as_of": day.isoformat(),
        "warnings": warnings,
    }


def healthcheck(store: Store, *, on_date: str | None = None) -> values.Report:
    """Probe verdict for automation: ok only when integrity holds.

    ``health`` reports; ``healthcheck`` decides. It answers the
    same counts plus a checks list and ``partial: true`` whenever
    the database is degraded, so container and scheduler probes
    (the Docker HEALTHCHECK among them) exit non-zero on a bad
    database instead of parsing prose. Warning counts alone do
    not fail the probe: open work is operations, not ill health.
    """
    probe = health(store, on_date=on_date)
    warnings = probe["warnings"]
    warning_total = (
        sum(value for value in warnings.values() if isinstance(value, int))
        if isinstance(warnings, dict)
        else 0
    )
    checks = [
        {"check": "integrity", "ok": probe["integrity"] == "ok", "detail": probe["integrity"]},
        {
            "check": "schema",
            "ok": True,
            "detail": f"schema version {probe['schema_version']}",
        },
        {
            "check": "warnings",
            "ok": True,
            "detail": f"{warning_total} operational warnings as of {probe['as_of']}",
        },
    ]
    return {
        **probe,
        "checks": checks,
        "warning_total": warning_total,
        "partial": probe["status"] != "ok",
    }
