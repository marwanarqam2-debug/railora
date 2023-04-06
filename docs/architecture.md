# Architecture

Railora is layered so each rule has exactly one home:

```
cli.py        parse arguments -> call one domain function -> render text/JSON
network.py    stations, sections, routing        (domain rules)
store.py      SQLite connection, migrations, transactions, audit choke point
values.py     exact money/clock/date/code parsing
errors.py     typed errors, stable codes, exit-status contract
```

Rules that hold across the codebase:

- **The CLI computes nothing.** Renderers format; derivations live in the
  domain modules. A handler that starts assembling answers is a bug.
- **One transaction per multi-row write.** Check-then-write rules re-read
  inside `BEGIN IMMEDIATE`; nested calls join the outer transaction; imports
  use a savepoint per row so one bad row is reported, not fatal to the file,
  while a crash rolls the whole import back.
- **Migrations are append-only** and contiguity-checked. A database newer
  than the build is refused, never guessed at.
- **SQL values are always bound parameters.** Identifiers reach SQL text
  only through a closed allowlist helper that raises a typed error otherwise.
  Optional filters are nullable bound parameters, not assembled SQL.
- **No queries in loops.** Whole-timetable scans preload one section map
  (`network.sections_by_pair`) and resolve every leg from it; reference
  checks are batched (`json_each`); aggregation happens in SQL where SQL
  can aggregate.
- **Money is integer USD cents**, parsed exactly with `Decimal`; fractional
  cents are refused. Energy and fuel quantities are integer milli-units
  (milli-kWh, milli-litres) under the same exactness rule. Clock times are
  minutes since midnight with an explicit day offset for overnight working.
- **Nothing fails silently.** Invalid input, missing references and unknown
  fields raise typed errors with stable codes; partial answers are reported
  as partial with the correct exit status.
- **Every mutation is audited** with a required non-blank actor, in the same
  transaction as the change.

The runtime has no third-party dependencies: Python 3.10+ standard library
and SQLite only. Development tooling (pytest, ruff, mypy, pip-audit) is an
optional extra, never imported by the package.
