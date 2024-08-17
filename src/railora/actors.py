"""Actor registry and strict-actor mode.

By default an actor is a name recorded for attribution. An operator can
register actors with roles (admin, operator, viewer) and switch on strict
mode, after which mutations require a registered non-viewer actor and
registry changes require an admin. The first actor may register themselves
as admin to bootstrap; after that the registry is admin-managed. This is
attribution hardening, not authentication -- see SECURITY.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import records, values
from railora.errors import (
    ConflictError,
    ValidationError,
    canonical_actor,
    require_actor,
)
from railora.records import insert_register
from railora.store import Store
from railora.values import require_choice, require_text

ACTOR_ROLES = ("admin", "operator", "viewer")


@dataclass(frozen=True)
class Actor(records.Record):
    name: str
    role: str


_from_row = records.row_factory(Actor)


def _require_admin(store: Store, who: str) -> None:
    actor_row = store.fetchone("SELECT role FROM actors WHERE name = ?", (who,))
    if actor_row is None or actor_row["role"] != "admin":
        raise ValidationError(
            f"actor {who!r} is not an admin; registry changes need an admin",
            code="admin_required",
        )


def register_actor(
    store: Store, actor: str | None, name: str, *, role: str = "operator"
) -> Actor:
    who = require_actor(actor)
    actor_name = canonical_actor(require_text(name, field="actor name", max_length=80))
    actor_role = require_choice(role, ACTOR_ROLES, field="role")
    with store.transaction():
        existing = store.fetchone("SELECT COUNT(*) AS n FROM actors")
        count = int(existing["n"]) if existing else 0
        if count == 0:
            if who != actor_name or actor_role != "admin":
                raise ValidationError(
                    "the first registered actor must register themselves as admin",
                    code="bootstrap_admin",
                )
        else:
            _require_admin(store, who)
        if store.fetchone("SELECT name FROM actors WHERE name = ?", (actor_name,)):
            raise ConflictError(
                f"actor {actor_name!r} already exists", code="actor_exists"
            )
        insert_register(
            store,
            who,
            "actors",
            ("actor.register", "actor", actor_name, actor_role),
            name=actor_name,
            role=actor_role,
        )
    return get_actor(store, actor_name)


def get_actor(store: Store, name: str) -> Actor:
    actor_row = store.fetchone(
        "SELECT name, role FROM actors WHERE name = ?", (canonical_actor(name),)
    )
    actor_row = records.require_found(
        actor_row, f"actor {name!r} is not registered", "actor_not_found"
    )
    return _from_row(actor_row)


def list_actors(store: Store) -> list[Actor]:
    return store.query("SELECT name, role FROM actors ORDER BY name", (), _from_row)


def set_strict_actors(
    store: Store, actor: str | None, *, enabled: bool
) -> values.Report:
    who = require_actor(actor)
    with store.transaction():
        if store.fetchone("SELECT name FROM actors LIMIT 1") is not None:
            _require_admin(store, who)
        elif enabled:
            raise ValidationError(
                "register an admin actor before enabling strict actors",
                code="bootstrap_admin",
            )
        store.execute(
            "INSERT INTO settings(key, value) VALUES ('strict_actors', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("1" if enabled else "0",),
        )
        store.audit(
            who,
            "settings.strict_actors",
            "settings",
            "strict_actors",
            "on" if enabled else "off",
        )
    return {"strict_actors": enabled}
