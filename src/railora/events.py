"""Structured domain events: one JSON line per mutation.

Split from :mod:`railora.observability` (health, metrics, command
logging) so the lifecycle plumbing in
:mod:`railora.record_transitions` can log every transition
without an import cycle through the reporting modules.
"""

from __future__ import annotations

import logging

LOGGER_NAME = "railora"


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
