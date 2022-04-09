"""Import, export, backup and restore.

Exports are plain JSON/CSV an operator can read and diff. Imports apply in
one transaction with a savepoint per row: a bad row is reported by number
with its typed error and skipped, good rows commit, and a crash rolls the
whole file back. Unknown fields in an import row are refused, never
silently ignored. Backups use SQLite's online backup into an owner-only
file; restore validates integrity before it touches the target.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from railora import network, tickets
from railora.errors import RailoraError, StorageError, ValidationError, require_actor
from railora.store import Store

EXPORT_FORMAT = "railora-export"
EXPORT_VERSION = 1
_STATION_FIELDS = {"code", "name", "platforms", "zone", "step_free", "opened_on"}
_SECTION_FIELDS = {"from", "to", "length_m", "tracks", "max_speed_kmh", "electrified"}


def export_network(store: Store) -> dict[str, object]:
    return {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "stations": [station.to_dict() for station in network.list_stations(store)],
        "sections": [
            {
                "from": section.from_code,
                "to": section.to_code,
                "length_m": section.length_m,
                "tracks": section.tracks,
                "max_speed_kmh": section.max_speed_kmh,
                "electrified": section.electrified,
            }
            for section in network.list_sections(store)
        ],
        "fares": [fare.to_dict() for fare in tickets.list_fares(store)],
    }


def _require_row_object(row: Any, kind: str, index: int) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise ValidationError(f"{kind} row {index} must be an object")
    return row


def _reject_unknown(row: dict[str, Any], allowed: set[str], kind: str, index: int) -> None:
    unknown = sorted(set(row) - allowed)
    if unknown:
        raise ValidationError(
            f"{kind} row {index} has unknown fields: {', '.join(unknown)}",
            code="unknown_field",
        )


def _import_rows(
    store: Store,
    kind: str,
    rows: list[Any],
    fields: set[str],
    add: Callable[[dict[str, Any]], None],
) -> tuple[int, list[dict[str, object]]]:
    """Apply one kind of import row, savepoint per row, errors by number."""
    imported = 0
    errors: list[dict[str, object]] = []
    for index, raw in enumerate(rows, 1):
        try:
            with store.savepoint(f"{kind}_{index}"):
                row = _require_row_object(raw, kind, index)
                _reject_unknown(row, fields, kind, index)
                add(row)
            imported += 1
        except (RailoraError, KeyError, TypeError, ValueError) as exc:
            errors.append({"kind": kind, "row": index, "error": _error_text(exc)})
    return imported, errors


def import_network(store: Store, actor: str | None, payload: Any) -> dict[str, object]:
    """Import stations and sections; per-row failures are reported, not fatal.

    The result carries ``partial: true`` when any row failed, so the CLI can
    answer with exit 1 instead of presenting a partial import as success.
    """
    who = require_actor(actor)
    if not isinstance(payload, dict):
        raise ValidationError("import payload must be a JSON object")
    if payload.get("format") != EXPORT_FORMAT:
        raise ValidationError(f"import format must be {EXPORT_FORMAT!r}", code="bad_format")
    if payload.get("version") != EXPORT_VERSION:
        raise ValidationError(
            f"unsupported export version {payload.get('version')!r}", code="bad_version"
        )
    stations = payload.get("stations", [])
    sections = payload.get("sections", [])
    if not isinstance(stations, list) or not isinstance(sections, list):
        raise ValidationError("stations and sections must be arrays")
    imported = {"stations": 0, "sections": 0}
    errors: list[dict[str, object]] = []

    def add_station(row: dict[str, Any]) -> None:
        network.add_station(
            store,
            who,
            str(row["code"]),
            str(row["name"]),
            platforms=int(row["platforms"]),
            zone=int(row.get("zone", 1)),
            step_free=bool(row.get("step_free", False)),
            opened_on=row.get("opened_on"),
        )

    def add_section(row: dict[str, Any]) -> None:
        network.add_section(
            store,
            who,
            str(row["from"]),
            str(row["to"]),
            length_m=int(row["length_m"]),
            tracks=int(row.get("tracks", 2)),
            max_speed_kmh=int(row.get("max_speed_kmh", 100)),
            electrified=bool(row.get("electrified", False)),
        )

    with store.transaction():
        for kind, rows, fields, add in (
            ("station", stations, _STATION_FIELDS, add_station),
            ("section", sections, _SECTION_FIELDS, add_section),
        ):
            imported[f"{kind}s"], kind_errors = _import_rows(store, kind, rows, fields, add)
            errors.extend(kind_errors)
    return {"imported": imported, "errors": errors, "partial": bool(errors)}


def _error_text(exc: BaseException) -> str:
    if isinstance(exc, RailoraError):
        return f"{exc.code}: {exc.message}"
    if isinstance(exc, KeyError):
        return f"missing_field: {exc.args[0]}"
    return f"invalid_row: {exc}"


def _csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in exported text cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_stations_csv(store: Store) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["code", "name", "platforms", "zone", "step_free", "opened_on"])
    for station in network.list_stations(store):
        writer.writerow(
            [
                _csv_safe(value)
                for value in (
                    station.code,
                    station.name,
                    station.platforms,
                    station.zone,
                    int(station.step_free),
                    station.opened_on or "",
                )
            ]
        )
    return buffer.getvalue()


def write_export(
    store: Store, path: str | Path, *, csv_stations: bool = False
) -> dict[str, object]:
    target = Path(path)
    try:
        if csv_stations:
            target.write_text(export_stations_csv(store), encoding="utf-8")
        else:
            target.write_text(
                json.dumps(export_network(store), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
    except OSError as exc:
        raise StorageError(f"cannot write export {target}: {exc}") from exc
    return {"path": str(target), "bytes": target.stat().st_size}


def read_import(path: str | Path) -> Any:
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise StorageError(f"cannot read import {source}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"import file is not valid JSON: {exc}", code="bad_json") from exc


def backup(store: Store, path: str | Path) -> dict[str, object]:
    target = Path(path)
    if target.exists():
        raise StorageError(f"backup target {target} already exists; refusing to overwrite")
    try:
        destination = sqlite3.connect(str(target))
        try:
            store.backup_to(destination)
        finally:
            destination.close()
        target.chmod(0o600)
    except (sqlite3.Error, OSError) as exc:
        raise StorageError(f"backup failed: {exc}") from exc
    return {
        "path": str(target),
        "bytes": target.stat().st_size,
        "schema_version": store.schema_version,
    }


def restore(
    backup_path: str | Path, target_path: str | Path, *, force: bool = False
) -> dict[str, object]:
    source = Path(backup_path)
    target = Path(target_path)
    if not source.exists():
        raise StorageError(f"backup {source} does not exist")
    if target.exists() and not force:
        raise StorageError(f"target {target} already exists; pass --force to replace it")
    # Validate the backup before touching the target: a corrupt backup must
    # never destroy a working database.
    try:
        probe = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        try:
            integrity = probe.execute("PRAGMA integrity_check").fetchone()[0]
            version = probe.execute("PRAGMA user_version").fetchone()[0]
        finally:
            probe.close()
    except sqlite3.Error as exc:
        raise StorageError(f"backup {source} is not a readable database: {exc}") from exc
    if integrity != "ok":
        raise StorageError(f"backup {source} failed integrity check: {integrity}")
    try:
        source_conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        try:
            destination = sqlite3.connect(str(target))
            try:
                source_conn.backup(destination)
            finally:
                destination.close()
        finally:
            source_conn.close()
        target.chmod(0o600)
    except (sqlite3.Error, OSError) as exc:
        raise StorageError(f"restore failed: {exc}") from exc
    return {"path": str(target), "schema_version": int(version), "integrity": integrity}
