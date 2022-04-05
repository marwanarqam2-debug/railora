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

from railora import reports
from railora.store import Store

LOGGER_NAME = "railora"


class JsonFormatter(logging.Formatter):
    """One JSON object per log record, with stable field names."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in ("command", "exit_status", "duration_ms", "error_code"):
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
def log_command(logger: logging.Logger, command: str) -> Iterator[dict[str, int | str]]:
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
                "exit_status": exit_status,
                "duration_ms": duration_ms,
                "error_code": outcome.get("error_code"),
            },
        )


def health(store: Store) -> dict[str, object]:
    """Database integrity, schema version and headline counts."""
    integrity = store.integrity_check()
    overview = reports.network_overview(store)
    return {
        "status": "ok" if integrity == "ok" else "degraded",
        "integrity": integrity,
        "schema_version": store.schema_version,
        "stations": overview["stations"],
        "services": overview["services"],
        "units_available": overview["units_available"],
    }


def metrics_text(store: Store) -> str:
    """Prometheus text exposition of headline operational gauges."""
    overview = reports.network_overview(store)
    lines: list[str] = []
    gauges = {
        "railora_stations": overview["stations"],
        "railora_sections": overview["sections"],
        "railora_route_length_km": overview["route_length_km"],
        "railora_units_available": overview["units_available"],
        "railora_units_total": overview["units_total"],
        "railora_crew_members": overview["crew"],
        "railora_services": overview["services"],
        "railora_schema_version": overview["schema_version"],
    }
    for name, value in gauges.items():
        lines.append(f"# TYPE {name} gauge")
        lines.append(f"{name} {value}")
    rows = store.fetchall(
        "SELECT status, COUNT(*) AS n FROM services GROUP BY status ORDER BY status"
    )
    lines.append("# TYPE railora_services_by_status gauge")
    for row in rows:
        lines.append(f'railora_services_by_status{{status="{row["status"]}"}} {row["n"]}')
    rows = store.fetchall(
        "SELECT status, COUNT(*) AS n FROM incidents GROUP BY status ORDER BY status"
    )
    lines.append("# TYPE railora_incidents_by_status gauge")
    for row in rows:
        lines.append(f'railora_incidents_by_status{{status="{row["status"]}"}} {row["n"]}')
    return "\n".join(lines) + "\n"
