"""Parser/dispatch parity: every declared leaf is reachable.

The parser declares the command surface and the dispatch table
translates it; a leaf declared without a handler crashes at
runtime, and a handler without a leaf is dead code an operator
can never reach. The hand-wired top-level commands are named
here so adding one is a deliberate act, not drift.
"""

from __future__ import annotations

import unittest

from railora.cli_commands import COMMANDS
from railora.cli_parser import build_parser

# Top-level commands wired by hand in railora.cli._dispatch,
# outside the group tables.
HAND_WIRED = {
    "init",
    "health",
    "healthcheck",
    "diagnostics",
    "data-quality",
    "route",
    "journey",
    "export",
    "import",
    "import-schema",
    "validate-import",
    "backup",
    "restore",
}


def parser_surface() -> dict[str, set[str]]:
    """Group name to leaf names, from the built parser itself."""
    surface: dict[str, set[str]] = {}
    for action in build_parser()._actions:
        choices = getattr(action, "choices", None)
        if not isinstance(choices, dict):
            continue
        for name, sub in choices.items():
            leaves: set[str] = set()
            for sub_action in sub._actions:
                sub_choices = getattr(sub_action, "choices", None)
                if isinstance(sub_choices, dict):
                    leaves = set(sub_choices)
            surface[name] = leaves
    return surface


class DispatchParityTests(unittest.TestCase):
    def test_every_group_leaf_has_a_handler(self) -> None:
        surface = parser_surface()
        for group, leaves in surface.items():
            if leaves:
                self.assertEqual(set(COMMANDS[group]), leaves, group)

    def test_no_dispatch_group_is_undeclared(self) -> None:
        surface = parser_surface()
        self.assertEqual(set(COMMANDS), {g for g, leaves in surface.items() if leaves})

    def test_hand_wired_commands_are_exactly_the_named_set(self) -> None:
        surface = parser_surface()
        leafless = {group for group, leaves in surface.items() if not leaves}
        self.assertEqual(leafless, HAND_WIRED)

    def test_surface_is_the_whole_cli(self) -> None:
        surface = parser_surface()
        total_leaves = sum(len(leaves) for leaves in surface.values())
        self.assertGreater(total_leaves, 1000)
        self.assertGreater(len(surface), 50)


if __name__ == "__main__":
    unittest.main()
