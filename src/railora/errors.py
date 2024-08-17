"""Typed errors with stable codes and a documented exit-status contract.

Exit statuses, applied by every CLI handler without exception:

* ``0`` -- the question was answered.
* ``1`` -- a negative or partial answer: the thing was not found, a domain
  conflict prevented the change, or a state transition is not allowed.
* ``2`` -- unusable input or environment: malformed values, a missing actor,
  an unreadable database, a broken import file. An unexpected internal
  defect also exits ``2`` with code ``internal_error`` and the command's
  correlation id, never as a bare traceback.

Nothing in Railora silently clamps, defaults, or skips bad input; it raises
one of these errors instead, so callers can branch on ``code`` rather than
parsing message text.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from railora import values


class RailoraError(Exception):
    """Base class for every error Railora raises on purpose."""

    code = "railora_error"
    exit_status = 2

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code

    def to_dict(self) -> values.Report:
        return {
            "error": self.code,
            "message": self.message,
            "exit_status": self.exit_status,
        }


class ValidationError(RailoraError):
    """A supplied value is malformed or out of range (exit 2)."""

    code = "validation_error"
    exit_status = 2


class NotFoundError(RailoraError):
    """A referenced entity does not exist (exit 1, a negative answer)."""

    code = "not_found"
    exit_status = 1


class ConflictError(RailoraError):
    """The change collides with existing data or a domain rule (exit 1)."""

    code = "conflict"
    exit_status = 1


class IntegrityConflictError(ConflictError):
    """A database integrity rule refused the write (exit 1).

    The store translates ``sqlite3.IntegrityError`` into this typed
    conflict at the single write choke point, so a UNIQUE/CHECK/
    FOREIGN KEY violation that escapes domain validation still
    answers with the documented exit status and a stable code
    instead of a traceback. Domain modules that can name the
    collision more precisely catch this type and re-raise their
    own ``ConflictError`` code.
    """

    code = "integrity_conflict"
    exit_status = 1


class StateError(RailoraError):
    """A state transition is not allowed from the current state (exit 1)."""

    code = "illegal_state"
    exit_status = 1


class StorageError(RailoraError):
    """The database or filesystem cannot be used as asked (exit 2)."""

    code = "environment_error"
    exit_status = 2


def canonical_actor(actor: str) -> str:
    """One actor identity: whitespace collapsed, case folded.

    Attribution hardening starts with identity not multiplying:
    ``Sam``, ``sam`` and `` sam `` are one person for the audit
    trail, the strict registry and segregation-of-duties checks,
    so a case or spacing variant cannot approve its own work or
    slip past a viewer registration. This is still attribution,
    not authentication -- see docs/security.md.
    """
    return " ".join(actor.split()).casefold()


def require_actor(actor: str | None) -> str:
    """Return the canonical actor, refusing blank attribution.

    Every mutation is audited, and an audit row without a name is worse than
    no audit row because it looks like accountability. So a missing or blank
    actor is unusable input, never a silent default.
    """
    if actor is None or not actor.strip():
        raise ValidationError(
            "an actor is required for every change (--actor)", code="actor_required"
        )
    return canonical_actor(actor)


Transitions = dict[str, tuple[str, ...]]


def require_transition(
    label: str, current: str, target: str, transitions: Transitions
) -> None:
    """Refuse a state transition the entity's state machine does not allow.

    One guard for every state machine in the product, so the error code and
    message shape cannot drift between modules.
    """
    if target not in transitions.get(current, ()):
        raise StateError(
            f"{label} cannot go from {current} to {target}",
            code="illegal_transition",
        )


def second_person(who: str, other: str | None, message: str) -> None:
    """Refuse self-approval: the actor must differ from the originator.

    Segregation of duties recurs across approvals -- possessions,
    estimates, appeals, payslips, shunt authorisation -- with one
    error code, so the guard lives here rather than as a copied
    comparison and raise in every domain module.
    """
    if other is not None and canonical_actor(who) == canonical_actor(other):
        raise ConflictError(message, code="segregation_of_duties")
