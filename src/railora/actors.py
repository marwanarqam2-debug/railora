"""Actor registry and strict-actor mode.

By default an actor is a name recorded for attribution. An operator can
register actors with roles (admin, operator, viewer) and switch on strict
mode, after which mutations require a registered non-viewer actor and
registry changes require an admin. The first actor may register themselves
as admin to bootstrap; after that the registry is admin-managed. This is
attribution hardening, not authentication -- see SECURITY.md.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from railora import records
from railora.errors import ConflictError, NotFoundError, ValidationError, require_actor
from railora.store import Store, utc_now_iso
from railora.values import require_choice, require_text

ACTOR_ROLES = ("admin", "operator", "viewer")


@dataclass(frozen=True)
class Actor:
    name: str
    role: str

    def to_dict(self) -> dict[str, object]:
        return records.to_dict(self)


def _from_row(row: sqlite3.Row) -> Actor:
    return records.from_row(Actor, row)


def _require_admin(store: Store, who: str) -> None:
    row = store.fetchone("SELECT role FROM actors WHERE name = ?", (who,))
    if row is None or row["role"] != "admin":
        raise ValidationError(
            f"actor {who!r} is not an admin; registry changes need an admin",
            code="admin_required",
        )


def register_actor(
    store: Store, actor: str | None, name: str, *, role: str = "operator"
) -> Actor:
    who = require_actor(actor)
    actor_name = require_text(name, field="actor name", max_length=80)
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
            raise ConflictError(f"actor {actor_name!r} already exists", code="actor_exists")
        store.execute(
            "INSERT INTO actors(name, role, created_by, created_at) VALUES (?, ?, ?, ?)",
            (actor_name, actor_role, who, utc_now_iso()),
        )
        store.audit(who, "actor.register", "actor", actor_name, actor_role)
    return get_actor(store, actor_name)


def get_actor(store: Store, name: str) -> Actor:
    row = store.fetchone(
        "SELECT name, role FROM actors WHERE name = ?", (name.strip(),)
    )
    if row is None:
        raise NotFoundError(f"actor {name!r} is not registered", code="actor_not_found")
    return _from_row(row)


def list_actors(store: Store) -> list[Actor]:
    return store.query("SELECT name, role FROM actors ORDER BY name", (), _from_row)


def set_strict_actors(store: Store, actor: str | None, enabled: bool) -> dict[str, object]:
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
        store.audit(who, "settings.strict_actors", "settings", "strict_actors",
                    "on" if enabled else "off")
    return {"strict_actors": enabled}
