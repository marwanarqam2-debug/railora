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
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
mypy
uv run python tools/duplication.py --check
```

## Licence

MIT. Copyright (c) 2022 Marwan Othman.

## What it models

- **Network** — stations with platforms and fare zones; track sections with
  length, track count, speed limit and electrification; shortest-route
  finding with minimum running times.
- **Timetable** — draft/published/completed/cancelled services with ordered
  stops; publishing refuses platform clashes, single-track conflicts,
  same-direction headway breaches and legs that break the speed limit.
- **Stock and crew** — unit state machine, formations that refuse
  unavailable, double-booked or non-electrified workings; crew route
  qualifications, twelve-hour rest and duty limits; derived readiness.
- **Commercial** — zone-based fares, ticket sales gated on remaining seats,
  a refund ladder with segregation of duties on large refunds, and freight
  consignments capped by wagon capacity.
- **Operations** — engineering possessions approved by a second person and
  checked against published services; incidents with slack-aware delay
  propagation; daily reports, departure boards and revenue summaries.
- **Data** — JSON export/import with per-row error reporting, CSV export
  with formula escaping, owner-only backup and integrity-checked restore,
  and an audit trail written in the same transaction as every change.

## Observability

`railora health` verifies database integrity and reports headline counts.
`railora report metrics` emits Prometheus text gauges. `--log-level info`
adds one structured JSON log line per command on stderr (command, exit
status, duration, error code) for automation to collect. No telemetry
leaves the machine.

## Running in Docker

```bash
docker build -t railora .
docker run --rm -v railora-data:/data railora init
docker run --rm -v railora-data:/data railora station list
```

The image installs from the committed `uv.lock`, runs as a non-root user,
and health-checks the database file.

## Design rules

Money is integer USD cents, parsed exactly. Clock times are minutes since
midnight with explicit day offsets for overnight trains. Invalid input
fails loudly with typed errors and stable codes — nothing is silently
clamped, defaulted or skipped. See [docs/architecture.md](docs/architecture.md)
and [docs/security.md](docs/security.md).
