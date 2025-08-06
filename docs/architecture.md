# Architecture

Railora is layered so each rule has exactly one home:

```
cli.py            parse arguments -> call one domain function -> render
cli_parser_*.py   command/option declaration, one module per group
cli_commands_*.py dispatch tables: parsed args -> one domain call
cli_handlers.py   shared handler plumbing (listed, dated, reference)
<domain>.py       domain rules and registers (see below)
records.py        dataclass <-> row/dict mapping, lifecycle transitions
record_presentation.py presentation mapping and money pairs
record_references.py minted register references
record_lists.py   listing factories, filters declared as data
reference_table.py handbook/glossary serving over entry tables
store.py          SQLite, migrations, transactions, audit choke point
values.py         exact money/clock/date/code parsing and envelopes
errors.py         typed errors, stable codes, exit-status contract
observability.py  structured logging, health warnings over registers
events.py         structured domain-event lines, command correlation id
diagnostics.py    support bundle: health, counts, fingerprint, contracts
diagnostics_storage.py  bundle storage shape: pages, objects, ranking
data_quality.py   cross-register coherence checks from the live schema
data_quality_core.py  coherence machinery: schema reader, count runner
data_quality_refs.py  orphan-reference families and register mapping
data_quality_catalogue.py  check families in plain words
data_quality_shapes.py  spelling families: padded identifiers, blank actors
observability_metrics.py  Prometheus gauges over registers
```

Coherence is judged, never assumed. Domain functions validate on
the way in and CHECK/foreign-key constraints refuse most incoherent
writes, but an imported, restored or hand-edited database can still
hold rows no domain path would write. `data_quality.py` therefore
declares check families over column shapes the schema itself
exposes -- a `code` or `status` column, a `station_code` or
`service_code` reference, a never-negative money column -- so a
new register is covered the day its migration lands, with no
second list to keep in step. Each family is one UNION ALL count
query; identifiers come from the schema and are quoted, values are
bound, and findings are counts only. Errors (blank keys/statuses,
orphan references, foreign-key violations) make the diagnostics
bundle and the `data-quality` command partial; warnings (negative
never-negative money) are stated for the owning register to
confirm. The same verdict publishes as Prometheus gauges stated at
zero, so alerting on coherence does not depend on scraping prose.
References spelled by role or into other registers are the one
declared mapping: column name to the register its domain
lookup resolves through, stated once in the module and guarded
by a test that every target still carries a `code`. Blank
references and invalid stored dates are errors beside the
blank-key and orphan families; negative minutes and
out-of-range basis points join negative money as warnings,
each with its one signed exception named.
Inverted date windows and invalid timestamps join the error
families; negative measures, percent bounds, blank labels and
implausible years join the warnings, each judged from the column
shape alone. Spelling families live in their own module beside
the reference families: padded identifiers, duplicate natural
keys and inverted instant pairs are errors; blank actors, blank
classifications, non-positive sequences and out-of-range scaled
tenths are warnings, each signed exception named where it is
declared. The family table extends itself from the shape
module's declared tuple, so the catalogue, the metrics gauges
and the report can never disagree about which families run.
Diagnostics composes the catalogue counts and the foreign-key
estate into the bundle without importing any register: wiring
is read from schema declarations, coherence from counts, and
neither judgement depends on the registers it judges. The diagnostics storage summary states the index
estate beside pages and schema objects, and the audit summary
the trail's span and action breadth. The contract judge refuses
spaced reference/status/kind tokens, blank labels, negative
seat/gauge/hour measures and dateless stamps, mirrored in the
published schema constraints. Layering guards pin the contract
and storage helpers as leaves, forbid importing the entry point,
and require every dispatch and parser group to be reachable
from its table. The layering
is likewise guarded: import-graph tests fail if a domain
module reaches for the CLI, a parser reaches for a register,
or a migration reaches for anything but its fellow migrations.
Contract semantics follow the same field-name discipline: the
row validator and the published JSON Schemas derive their
bounds -- non-negative cents, minutes, shares and measures,
calendar years, ISO dates and timestamps, unspaced codes --
from one statement, so an outside consumer and the importer
refuse the same rows.

Domain modules group by register family, not by table: network and
timetable; stock, crew and rostering; tickets, freight and
invoicing; possessions, incidents, safety and disruptions; assets
and signalling; weather; crossings and lineside; station
operations; structures (`structures.py` register and fit,
`structure_inspections.py` examinations/defects,
`structure_works.py` remedial works,
`structure_systems.py` tunnel life safety,
`structure_events.py` strikes and watches,
`structure_restrictions.py` enforceable limits,
`structure_reports.py` health/plan/report,
`structure_analytics.py` ageing/compliance/burden, plus handbook,
glossary and standards as data); and power (`power_feeders.py`
grid connections, `electrification.py` electrical sections,
`power_compatibility.py` unit fit and clearance,
`power_permits.py` isolation permits, `power_events.py` events
and degraded working, `power_capacity.py` demand, regen credit
and pantographs, `power_reports.py` health/plan/report,
`power_reference.py` handbook/glossary/standards); and diagrams
(`diagrams.py` register, `diagram_legs.py` chaining and lifecycle,
`diagram_feasibility.py` whole-day feasibility and maintenance
windows, `diagram_swaps.py` set swaps and short formations,
`diagram_reports.py` efficiency/contingency/crew linkage,
`diagram_reference.py` handbook/glossary/standards); and
passenger information (`running.py` actual-time register,
`running_reports.py` delay reporting, `predictions.py`
propagation and accuracy, `departure_boards.py` boards and the
alterations feed, `passenger_notices.py` announcement
lifecycle and coverage, `feed_contract.py` the feed data
contract, `feed_export.py` export/publication/staleness,
`passenger_reference.py` handbook/glossary/standards); and
performance (`punctuality.py` measures and scopes judged from
running records, `delay_attribution.py` cause/party splits,
`performance_regimes.py` targets and evaluation,
`performance_plans.py` improvement plans and actions,
`performance_compensation.py` claim linkage and exposure,
`performance_reports.py` regulatory packs, trend and forecast,
`performance_reference.py` handbook/glossary/standards); and
welfare (`fatigue_risk.py` rostered/actual risk scoring,
`fatigue_patterns.py` rest compliance and shift patterns,
`fatigue_reports.py` reports and mitigations, `crew_welfare.py`
welfare checks and support cases, `competence.py` assessments,
knowledge currency and the medical board, `welfare_reports.py`
digest, trend and register export, `welfare_reference.py`
handbook/glossary/standards); and wagon (`wagons.py` fleet
register and compatibility, `wagon_inspections.py` inspections,
defects and detentions, `wagon_cycles.py` loaded/empty assignments
and cycle times, `terminal_ops.py` handling slots and bookings,
`terminal_shunting.py` shunting links and jobs, `demurrage.py`
demurrage assessments, `dangerous_goods.py` segregation rules judged over
consists and loads, `freight_sla.py` customer service levels,
`wagon_reports.py` utilisation, availability, digest and export,
`wagon_reference.py` handbook/glossary/standards); and capital
(`capital.py` programmes and appraisal maths,
`capital_years.py` year budgets and contingency,
`capital_funding.py` tranches and the programme board,
`capital_candidates.py` candidates and deferrals,
`capital_scoring.py` evidence scoring and assessments,
`capital_delivery.py` allocations, possession links and spend,
`capital_lifecycle.py` whole-life profiles and judgement,
`capital_reports.py` age profile, derived candidates and boards,
`capital_portfolio.py` bundles, concentration, scenarios, access,
`capital_analytics.py` digest, trend and export,
`capital_contract.py` the snapshot data contract over the shared
contract judgement, `capital_reference.py`
handbook/glossary/standards); and revenue (`revenue.py` fare
catalogue and refund policies, `revenue_pricing.py` dynamic
rules and the managed quote, `revenue_quotas.py` advance
quotas, `revenue_corporate.py` corporate accounts and charges
linked to freight invoicing, `revenue_allocation.py` operator
shares and agreements, `revenue_runs.py` allocation runs,
`revenue_forecasts.py` forecasts and evasion surveys,
`revenue_reports.py` the dated and range boards,
`revenue_analytics.py` digest, trend and export,
`revenue_contract.py` the snapshot contract,
`revenue_scenarios.py` what-if arithmetic and comparisons,
`revenue_links.py` loyalty, pass, group and inventory links,
`revenue_reference.py` handbook/glossary/standards).
Interchange
splits the same way: `contract_validation.py` states the shared
field-table judgement both data contracts read,
`interchange_contract.py` states the import contract and
validates payloads dry, `interchange_crosscheck.py` judges
rows against each other, `interchange.py` maps rows to domain
calls, `interchange_rows.py` states row normalisation,
idempotency keys and savepoint-per-row judgement,
`interchange_files.py` touches paths. A domain module owns its tables'
rules, its presentation dataclasses and its reports; cross-domain
consequences go through the owning module's functions, never by
writing another register's tables directly.

Rules that hold across the codebase:

- **The CLI computes nothing.** Renderers format; derivations live in the
  domain modules. A handler that starts assembling answers is a bug.
  Parser modules declare, command modules dispatch, `cli_handlers`
  holds the shared shapes (listed, dated, range and reference
  handlers) so a leaf is one expression.
- **One transaction per multi-row write.** Check-then-write rules re-read
  inside `BEGIN IMMEDIATE`; nested calls join the outer transaction; imports
  use a savepoint per row so one bad row is reported, not fatal to the file,
  while a crash rolls the whole import back. `store.mutation(actor)`
  is the choke point: it validates the actor, opens the transaction
  and hands back the name every audit row is written under.
- **Migrations are append-only** and contiguity-checked, one module
  per domain family (`migrations_structures.py` is schema v55,
  `migrations_power.py` schema v56). A
  database newer than the build is refused, never guessed at.
  Shipped migration text is never edited; a correction is a new
  version.
- **SQL values are always bound parameters.** Identifiers assembled
  into SQL text are checked at runtime against the live schema
  allowlist (`Store.require_table_columns`: the table must exist
  and every column must belong to it) or a closed tuple (the
  reference-table tuple in `records.py`), raising a typed error
  otherwise. Optional filters are nullable bound parameters, not
  assembled SQL.
- **Lifecycle transitions are declared, not restated.** A
  register's state machine is a `records.TransitionSpec` --
  statuses, transition table, table name, label and audit words
  -- and `spec.move` runs the one shared shape: validate the
  target against the closed vocabulary, re-read the row inside
  the mutation, judge the transition, run the register's own
  guard (second person, live children, evidence), stamp the
  closing columns the move states, set status and audit in the
  same transaction. Registers differ in vocabulary, guard and
  closing fields; the shape does not, so a new register states
  its spec and guard instead of restating the plumbing, and
  audit actions, segregation checks and closing stamps cannot
  drift between registers. The CLI mirrors the same shape:
  `handlers.transition_handler` and `reference_transitions`
  declare lifecycle leaves as name/status pairs over one domain
  function.
- **Listings are declared, not restated.** `records` listing
  factories take filter specifications — keyword, column, validator
  — including store-aware filters and section pairs, refuse unknown
  keywords, and bind every value. A register list is data: select,
  row factory, order, filters.
- **Presentation is derived from the dataclass.** `records.Record`
  maps fields to presentation with declared drops and extras;
  `ReferencedRecord` hides the surrogate id for reference-addressed
  registers. Money presents as formatted-plus-cents pairs from one
  helper, dated answers share the `values.dated_entry` envelope,
  range reports share `values.range_entry`.
- **Cross-register enforcement lives with the rule.** Structural
  restrictions are imposed in `structure_restrictions` and judged
  in scheduling's formation bars and stock assignment through that
  module's `service_problems`/`require_unit_fit`, alongside
  signalling protection, so publishing and diagramming meet the
  same bars. Weather, incidents, crossings, assets and possessions
  link into structure records by validated reference, not by
  copied text.
- **Reference data is served, not duplicated.** Handbooks,
  glossaries and standards are entry tables served whole, by key
  or by search through `reference_table`; standards read the same
  constants the domain enforces (examination cycles, defect
  clocks, test intervals, health weights), so published and
  enforced numbers cannot drift. Tables grow shelf by shelf (a
  `*_more` module, then one per desk) and merge through
  `reference_table.merge_shelves`, which refuses a duplicate key
  by name at import instead of letting a later shelf silently
  shadow an earlier entry.
- **Health and metrics read every register.** `observability`
  declares warning counts as a fragment table — one scalar
  subquery per warning, all bound to the as-of day — and status
  gauges per register table, so a new domain adds rows to tables,
  not new query plumbing.
- **No queries in loops.** Whole-timetable scans preload one section map
  (`network.sections_by_pair`) and resolve every leg from it; reference
  checks are batched (`json_each`); aggregation happens in SQL where SQL
  can aggregate. The departure board is one indexed join (the day's
  published services to this station's stops, final stop as destination,
  `LIMIT shown + 1` to judge truncation), not a Python scan of every
  published service. Overlap checks declare their key structurally --
  equality columns with bound values plus an optional live-status set,
  every column checked against the live schema allowlist -- never as a
  free-form SQL fragment guarded by a substring blacklist.
- **Money is integer USD cents**, parsed exactly with `Decimal`; fractional
  cents are refused. Energy and fuel quantities are integer milli-units
  (milli-kWh, milli-litres) under the same exactness rule. Axle loads
  are tenths of a tonne for the same reason. Clock times are
  minutes since midnight with an explicit day offset for overnight working.
- **Nothing fails silently.** Invalid input, missing references and unknown
  fields raise typed errors with stable codes; partial answers are reported
  as partial with the correct exit status.
- **Every mutation is audited** with a required non-blank actor, in the same
  transaction as the change. Actor names are canonicalised
  (whitespace collapsed, case folded) at the choke point, so the
  audit trail, the strict registry and segregation-of-duties
  checks all see one identity per person. Created-by/at inserts and their audit
  row are one step (`store.insert_audited`) so attribution cannot
  drift between registers.

The runtime has no third-party dependencies: Python 3.10+ standard library
and SQLite only. Development tooling (pytest, ruff, mypy, pip-audit) is an
optional extra, never imported by the package.

Report envelopes are stated once in `report_decorators.py`
(re-exported from `values.py`) the same way.
A dated board declares its parsed day parameter and returns
only its fields under `@values.dated_report`, which parses the
caller's `on_date`, supplies the day and adds the envelope;
a range board declares its validated bounds under
`@values.range_report`, which validates the year-capped span
once and adds the `from`/`to` envelope. Boards therefore state
what they judge, not the calendar plumbing around it, and the
envelope keys cannot drift between registers. The capital
portfolio boards (`capital_portfolio.py`) read the same live
registers as ranking and readiness and write nothing: bundles,
concentration, scaled-budget scenarios and access at scale are
questions a planner asks, while proposing, allocating,
linking and spending remain the audited acts.

Lifecycle transitions follow the same rule. A register
declares a `records.TransitionSpec` -- statuses, transition
table, table name, label and audit words -- and `spec.move`
runs the one shared shape: validate the target, re-read the
row inside the mutation, judge the state machine, run the
register's guard, stamp closing columns, set status and
audit in the same transaction. Registers differ in
vocabulary, guard and closing fields; the shape does not.

## Observability and structured logging

`observability.py` owns structured logging, health and metrics;
`events.py` owns mutation/event log records. Every CLI command
runs inside `observability.log_command`, which emits exactly one
JSON log line to stderr when the command finishes (success or
failure) at `--log-level info` or lower. Each line is one JSON
object with stable fields: `timestamp`, `level`, `logger`,
`service`, `version`, `message`, `command`, `command_id`, `actor`,
`exit_status`, `duration_ms`, and on failure `error_code` and
`error_type` -- so automation can collect, parse and alert on
failures by stable error code without scraping prose. Domain
mutations additionally emit structured event lines (`event`,
`entity`, `reference`, `detail`) through `events.log_mutation`,
carrying the same `command_id` as the command line that caused
them, so an event and its command join in one log stream.
Error tracking is local and complete at the CLI boundary: a typed
`RailoraError` leaves with its stable code, and anything else --
a defect, not an answer -- leaves as exit 2 with code
`internal_error`, the exception type in `error_type`, and the
`command_id` printed beside the message, never as a bare
traceback with a Python exit status. No error report leaves the
machine; collecting stderr is the operator's choice, as above.
`railora health`/`healthcheck` report database integrity and
operational warnings; `railora report metrics` emits Prometheus
text. No telemetry leaves the machine: logs go to stderr only,
and collecting them is the operator's choice.

## Error contract at the store boundary

`store.execute` is the single write choke point, and it
translates database failures into the typed error contract:
a `sqlite3.IntegrityError` (UNIQUE, CHECK or FOREIGN KEY) becomes
`IntegrityConflictError` (exit 1, code `integrity_conflict`), and
other storage failures become `StorageError` (exit 2). A domain
module that can name a collision more precisely catches the
typed conflict and re-raises its own code; nothing that escapes
domain validation can surface as a traceback. The same
judge-at-the-boundary rule applies to data contracts:
`contract_validation` checks row values, not only JSON types --
non-negative `*_cents` and `*_min`, real ISO `*_date`/`*_on`
dates, non-blank codes -- and to service listing, where
`timetable.list_services` takes code, date-span and status-set
filters and judges them in SQL instead of loading the whole
timetable for callers to filter in Python. Import lineage is a
payload fingerprint: `interchange_contract.payload_fingerprint`
is the SHA-256 of the canonical JSON form (key order and
whitespace do not change it, any content change does), reported
by both the dry validator (`validate-import`) and the importer,
so the file that was validated is provably the file that was
imported and a retry is recognisable as the same payload.
Reference standards are declared as `(standard, value, unit,
note)` tuples through `reference_table.standards_table`, beside
the handbook and glossary tuple tables, so the served shape is
stated once instead of four keys restated per entry. Registers
that outgrow one module split by register -- allocation runs
(`revenue_runs.py`), programme years (`capital_years.py`), import
row machinery (`interchange_rows.py`) -- with the parent module
re-exporting the names, and a guard test caps every source
module at 535 lines (the append-only migration shelf is the
largest, by design).
