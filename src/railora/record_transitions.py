"""Register lifecycle transitions: the move every register shares.

Split from :mod:`railora.records` (dataclass/row mapping) because
lifecycle judgement is its own concern: validate the target,
re-read inside the mutation, judge the state machine, run the
register's guard, then set status and audit in one transaction.
Table and column names are checked against the live schema
allowlist before SQL text is built; every value stays a bound
parameter. Names are re-exported from :mod:`railora.records`, so
register modules keep one import surface.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypeVar

from railora import events, values
from railora.errors import require_transition
from railora.store import utc_now_iso

if TYPE_CHECKING:
    from railora.store import Store


class StatusRecord(Protocol):
    """A register row a lifecycle transition can judge.

    Surrogate-keyed rows also carry ``id`` and code-keyed rows
    ``code``; TransitionSpec.key says which identity the update
    uses, so the protocol only requires the status both share.
    """

    @property
    def status(self) -> str: ...


def identity_of(record: StatusRecord, field: str) -> str:
    """A register row's declared identity field, as audit text.

    The spec states which field identifies the row (``code`` for
    code-keyed registers, ``reference`` for surrogate-keyed ones);
    a row type that renames it fails here with the field named,
    instead of a bare ``KeyError`` from reaching into ``__dict__``.
    """
    value = getattr(record, field, None)
    if value is None:
        raise TypeError(
            f"{type(record).__name__} has no identity field {field!r} "
            "declared by its TransitionSpec"
        )
    return str(value)


S = TypeVar("S", bound=StatusRecord)
Getter = Callable[[], S]
Detail = Callable[[S, str], str]
Guard = Callable[[str, S, str], None]
Extra = Callable[[str, S, str], dict[str, object]]


def update_status(
    store: Store,
    who: str,
    table: str,
    row_id: int,
    status: str,
    audit: tuple[str, str, str, str],
    extra: dict[str, object] | None = None,
) -> None:
    """Set a register row's status (plus closing fields) and audit it.

    Every lifecycle transition ended with the same UPDATE-plus-audit
    pair, differing only in table, closing columns and audit words;
    stating the pair once keeps status and audit from drifting.
    Table and column names are checked against the live schema
    allowlist before SQL text is built; every value stays a bound
    parameter.
    """
    columns = {"status": status, **(extra or {})}
    store.require_table_columns(table, tuple(columns))
    assignments = ", ".join(f"{column} = ?" for column in columns)
    store.execute(
        f"UPDATE {table} SET {assignments} WHERE id = ?",  # noqa: S608
        (*columns.values(), row_id),
    )
    store.audit(who, *audit)


def update_by_code(
    store: Store,
    who: str,
    table: str,
    code: str,
    columns: dict[str, object],
    audit: tuple[str, str, str, str],
) -> None:
    """Set columns on a code-keyed register row and audit it.

    Code-keyed lifecycles (profiles, proposals, programmes,
    policies, catalogue entries) each restated the same
    assignments-plus-UPDATE-plus-audit tail; stating it once here
    puts every one of them through the schema identifier
    allowlist instead of a per-module f-string.
    """
    store.require_table_columns(table, (*columns, "code"))
    assignments = ", ".join(f"{column} = ?" for column in columns)
    store.execute(
        f"UPDATE {table} SET {assignments} WHERE code = ?",  # noqa: S608
        (*columns.values(), code),
    )
    store.audit(who, *audit)


@dataclass(frozen=True)
class TransitionSpec:
    """One register's lifecycle vocabulary, table and audit words.

    ``move`` runs the transition stated once for every register:
    validate the target against the closed vocabulary, re-read the
    row inside the mutation, judge the state machine, run the
    register's own guard (second person, live children), then set
    status and audit in the same transaction. Registers differ in
    table, words and guard; the shape does not, so it lives here
    beside update_status instead of being restated per register.
    ``get`` re-reads the row both inside and after the mutation. The
    audit action is ``{action_prefix}_{wanted}`` unless the prefix
    carries a ``{wanted}`` placeholder of its own, or ends in
    ``!`` for a literal action name.
    """

    statuses: tuple[str, ...]
    transitions: dict[str, tuple[str, ...]]
    table: str
    label: str
    action_prefix: str
    entity: str
    # ``id`` for surrogate-keyed registers, ``code`` for the
    # code-keyed ones (profiles, proposals, programmes) whose
    # lifecycle tail update_by_code states.
    key: str = "id"

    @classmethod
    def code(
        cls,
        statuses: tuple[str, ...],
        transitions: dict[str, tuple[str, ...]],
        table: str,
        label: str,
        action_prefix: str,
    ) -> TransitionSpec:
        """A spec for a code-keyed register; entity is the label underscored."""
        entity = label.replace(" ", "_")
        return cls(
            statuses, transitions, table, label, action_prefix, entity, key="code"
        )

    def move_code(
        self,
        store: Store,
        actor: str | None,
        target: str,
        fetch: Getter[S],
        detail: Detail[S],
        guard: Guard[S] | None = None,
        extra_for: Extra[S] | None = None,
    ) -> S:
        """``move`` for a code-keyed register: its code is its identity."""
        return self.move(
            store,
            actor,
            target,
            fetch,
            detail,
            guard,
            extra_for,
            entity_id=lambda row: identity_of(row, "code"),
        )

    def move(
        self,
        store: Store,
        actor: str | None,
        target: str,
        get: Getter[S],
        audit_detail: Detail[S],
        guard: Guard[S] | None = None,
        extra_for: Extra[S] | None = None,
        *,
        entity_id: Callable[[S], str] | None = None,
    ) -> S:
        identify = entity_id or (lambda row: identity_of(row, "reference"))
        wanted = values.require_choice(target, self.statuses, field="status")
        with store.mutation(actor) as who:
            record = get()
            require_transition(
                f"{self.label} {identify(record)}",
                record.status,
                wanted,
                self.transitions,
            )
            if guard is not None:
                guard(who, record, wanted)
            audit = (
                self.action_prefix.format(wanted=wanted)
                if "{" in self.action_prefix
                else self.action_prefix[:-1]
                if self.action_prefix.endswith("!")
                else f"{self.action_prefix}_{wanted}",
                self.entity,
                identify(record),
                audit_detail(record, wanted),
            )
            extra = extra_for(who, record, wanted) if extra_for is not None else None
            if self.key == "code":
                update_by_code(
                    store,
                    who,
                    self.table,
                    identity_of(record, "code"),
                    {"status": wanted, **(extra or {})},
                    audit,
                )
            else:
                update_status(
                    store,
                    who,
                    self.table,
                    int(identity_of(record, "id")),
                    wanted,
                    audit,
                    extra,
                )
        events.log_mutation(audit[0], self.entity, audit[2], actor, audit[3])
        return get()


def closing_extra(
    outcome_note: str | None, closing: tuple[str, ...] | None = None
) -> Extra[StatusRecord]:
    """The closed_by/at/note columns every judged register stamps.

    With ``closing`` named, only those moves stamp the columns;
    other moves leave the row's closing fields untouched.
    """

    def extra(who: str, _record: StatusRecord, wanted: str) -> dict[str, object]:
        if closing is not None and wanted not in closing:
            return {}
        return {
            "closed_by": who,
            "closed_at": utc_now_iso(),
            "outcome_note": outcome_note,
        }

    return extra


def closing_evidence_extra(
    evidence: str | Callable[[S], str], closing: tuple[str, ...]
) -> Extra[S]:
    """Evidence plus closed_by/at, stamped only on closing moves.

    Mitigations and improvement actions both close with evidence of
    what changed; stating the stamp once keeps the two registers
    from drifting on which moves count as closing.
    """

    def extra(who: str, record: S, wanted: str) -> dict[str, object]:
        if wanted not in closing:
            return {}
        return {
            "evidence": evidence(record) if callable(evidence) else evidence,
            "closed_by": who,
            "closed_at": utc_now_iso(),
        }

    return extra
