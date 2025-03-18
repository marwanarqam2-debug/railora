"""Structured domain events: one JSON line per mutation.

Split from :mod:`railora.observability` (health, metrics, command
logging) so the lifecycle plumbing in
:mod:`railora.record_transitions` can log every transition
without an import cycle through the reporting modules.
"""

from __future__ import annotations

import contextvars
import logging

LOGGER_NAME = "railora"

# One id per CLI invocation, set by the command logger and read
# here so a domain event line and the command line that caused it
# can be joined in one log stream -- the correlation an operator
# needs when a failure line names an entity but not the command,
# or the reverse. Outside a command (library use, tests) it is
# simply absent from the line, never invented per event.
COMMAND_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "railora_command_id", default=None
)


def current_command_id() -> str | None:
    """The running command's correlation id, if any."""
    return COMMAND_ID.get()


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
            "command_id": current_command_id(),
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
