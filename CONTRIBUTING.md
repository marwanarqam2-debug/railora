# Contributing

```bash
python -m pip install -e ".[dev]"
python -m pytest
ruff check . && ruff format --check .
mypy
python tools/duplication.py --check
```

Ground rules:

- One real, self-contained change per commit; the tree stays green at every
  commit. Conventional-commit prefixes (`feat:`, `fix:`, `refactor:`,
  `test:`, `docs:`, `chore:`) where natural.
- When refactoring, delete the old code in the same commit that replaces it.
  Dead code, shims and copied helpers are removed, not left behind.
- Tests assert outcomes (exact values, error codes, exit codes), never just
  structure. Seed through domain functions, not raw inserts, unless the
  domain cannot express the state — and say why at the call site.
- Documentation must match the parser and the code; the docs-examples test
  executes every documented command.
- No internal working notes in the repository. The hygiene test enforces it.
