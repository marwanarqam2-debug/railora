"""Layering guards: the architecture the docs claim, checked.

``docs/architecture.md`` states the layering as rules -- the
parser declares, dispatch translates, domain modules judge,
the store is the one write choke point, migrations are
append-only data. Rules stated only in prose drift; these
guards read the import graph and fail the day a domain module
reaches for the CLI, a parser reaches for a register, or a
migration reaches for anything but its fellow migrations.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "railora"


def runtime_imports(path: Path) -> set[str]:
    """Railora modules one file imports at runtime.

    ``TYPE_CHECKING`` imports are excluded: a type-only edge
    (``errors`` naming ``values.Report``) is documentation for
    the checker, not a runtime dependency the layering judges.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.If):
            continue  # the TYPE_CHECKING guard lives at top level
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "railora":
                found.update(alias.name for alias in node.names)
            elif node.module.startswith("railora."):
                found.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            found.update(
                alias.name.split(".")[1]
                for alias in node.names
                if alias.name.startswith("railora.")
            )
    return found


def import_graph() -> dict[str, set[str]]:
    return {path.stem: runtime_imports(path) for path in sorted(SRC.glob("*.py"))}


class LayeringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.graph = import_graph()

    def test_domain_modules_never_import_the_cli(self) -> None:
        offenders = {
            module: sorted(name for name in imports if name.startswith("cli"))
            for module, imports in self.graph.items()
            if not module.startswith("cli")
            and module != "__main__"
            and any(name.startswith("cli") for name in imports)
        }
        self.assertEqual(offenders, {})

    def test_parser_modules_declare_without_domain_imports(self) -> None:
        for module, imports in self.graph.items():
            if module.startswith("cli_parser"):
                beyond_parser = {name for name in imports if not name.startswith("cli_parser")}
                self.assertLessEqual(beyond_parser, {"__version__"}, module)

    def test_migrations_import_only_migrations(self) -> None:
        for module, imports in self.graph.items():
            if module.startswith("migrations"):
                self.assertTrue(
                    all(name.startswith("migrations") for name in imports),
                    f"{module} imports {sorted(imports)}",
                )

    def test_store_is_a_leaf_below_the_registers(self) -> None:
        self.assertLessEqual(self.graph["store"], {"errors", "migrations", "values"})
        self.assertEqual(self.graph["errors"], set())

    def test_coherence_layer_imports_no_registers(self) -> None:
        # Data quality judges from the live schema precisely so it
        # needs no register imports; diagnostics composes the
        # bundle from health, export and coherence only.
        self.assertLessEqual(self.graph["data_quality"], {"errors", "store", "values"})
        self.assertLessEqual(
            self.graph["diagnostics"],
            {
                "__version__",
                "data_quality",
                "diagnostics_storage",
                "interchange",
                "interchange_contract",
                "observability",
                "store",
                "values",
            },
        )

    def test_every_dispatch_module_has_a_parser_counterpart(self) -> None:
        # Crew dispatch is declared with stock, and the depot,
        # energy and inspection groups are declared inside the
        # operations parser; every other group pairs by name.
        declared_elsewhere = {"crew", "depot", "energy", "inspection"}
        dispatch = {
            module.removeprefix("cli_commands_")
            for module in self.graph
            if module.startswith("cli_commands_")
        }
        parsers = {
            module.removeprefix("cli_parser_")
            for module in self.graph
            if module.startswith("cli_parser_")
        }
        self.assertLessEqual(dispatch - declared_elsewhere, parsers)


if __name__ == "__main__":
    unittest.main()
