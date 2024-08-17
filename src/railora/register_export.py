"""Shared register export: CSV per register and a JSON snapshot.

Operators live in spreadsheets for closure cases, vegetation
programmes and structure renewal bids, so each domain exports its
registers as CSV in register order with formula-safe text cells.
The rendering, snapshot gathering and file writing are one shape
for every domain; a domain module supplies only its register
table -- columns in register order and the loader that lists it --
so a new register joins the export by declaration, not by copying
the writer.
"""

from __future__ import annotations

import csv
import io
import pathlib
from collections.abc import Callable, Mapping

from railora import values
from railora.errors import ValidationError
from railora.store import Store

RegisterTable = Mapping[
    str, tuple[tuple[str, ...], Callable[[Store], list[values.Report]]]
]


def formula_safe(cell: object) -> object:
    """Neutralise spreadsheet formula injection in text cells."""
    if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@"):
        return "'" + cell
    return cell


def render_csv(columns: tuple[str, ...], rows: list[values.Report]) -> str:
    """One register as CSV text, columns in the declared order."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([formula_safe(row.get(column, "")) for column in columns])
    return buffer.getvalue()


def export_csv(store: Store, registers: RegisterTable, kind: str) -> str:
    """One register from a domain table as CSV text."""
    chosen = values.require_choice(kind, tuple(registers), field="csv kind")
    columns, loader = registers[chosen]
    return render_csv(columns, loader(store))


def snapshot(store: Store, format_name: str, registers: RegisterTable) -> values.Report:
    """A whole domain as one JSON-ready report with register counts."""
    gathered: values.Report = {"format": format_name, "version": 1}
    counts: dict[str, int] = {}
    for kind, (_columns, loader) in registers.items():
        rows = loader(store)
        gathered[kind] = rows
        counts[kind] = len(rows)
    gathered["counts"] = counts
    gathered["schema_version"] = store.schema_version
    return gathered


def write_csv(
    store: Store, registers: RegisterTable, kind: str, path: str
) -> values.Report:
    """Write one register CSV to a path, refusing an unknown kind first."""
    text = export_csv(store, registers, kind)
    if not path.strip():
        raise ValidationError("export path must not be empty", code="export_path")
    with pathlib.Path(path).open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return {
        "path": path,
        "kind": kind,
        "bytes": len(text.encode("utf-8")),
        "rows": max(0, text.count("\n") - 1),
    }


def rows_of(loader: object, store: Store) -> list[values.Report]:
    """Register rows as presentation dicts, for export tables."""
    return [row.to_dict() for row in loader(store)]  # type: ignore[operator]


def validated_snapshot(
    store: Store,
    format_name: str,
    registers: RegisterTable,
    validate: Callable[[values.Report], values.Report],
) -> values.Report:
    """A snapshot gathered and judged before it leaves.

    Every contract snapshot ends the same way -- gather, validate,
    stamp the verdict -- so the tail lives here and a domain
    supplies only its register table and contract judgement.
    """
    payload = snapshot(store, format_name, registers)
    judgement = validate(payload)
    payload.update(
        contract_valid=judgement["valid"],
        contract_violations=judgement["violations"],
        partial=not judgement["valid"],
    )
    return payload
