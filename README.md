# Railora

Railora is a command-line tool for running a small railway network: stations
and track sections, timetabled train services with platform and section
conflict detection, rolling stock and formations, crew rostering with rest
rules, tickets and fares, freight consignments, engineering possessions, and
incident recording with delay propagation.

It stores everything in a single SQLite database file that you own. There is
no server, no account, and no network access at runtime.

## Quick start

```bash
python -m pip install .
railora --db network.db init
railora --db network.db --actor sam station add ALP "Alpine Central" --platforms 4
railora --db network.db --actor sam station add BRK "Brookfield" --platforms 2
railora --db network.db --actor sam section add ALP BRK --length-m 18400 --tracks 2 --max-speed-kmh 120
railora --db network.db station list
```

Every command accepts `--json` for machine-readable output. Mutating commands
require `--actor` so the audit trail always names who made a change.

See [docs/guide.md](docs/guide.md) for the full walkthrough and
[docs/reference.md](docs/reference.md) for every command.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Answered successfully |
| 1 | Negative or partial answer (not found, conflict, illegal state) |
| 2 | Unusable input or environment (bad values, missing actor, unreadable database) |

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest
ruff check . && ruff format --check .
mypy
python tools/duplication.py --check
```

## Licence

MIT. Copyright (c) 2022 Marwan Othman.
