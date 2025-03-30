# Railora

Railora is a command-line tool for running a small railway network: stations
and track sections, timetabled train services with platform and section
conflict detection, rolling stock and formations, crew rostering with rest
rules, tickets, season passes and check-in, freight consignments with an
event history, engineering possessions, incident follow-up actions, stock
maintenance planning, station facilities with inspection clocks, and
delay propagation.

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

Releases are tag-driven: pushing a `v*` tag runs the release
workflow, which checks the tag matches the package version, runs
the test suite, builds the sdist and wheel, writes a `SHA256SUMS`
checksum manifest over them (`tools/release_manifest.py`),
smoke-tests the container, and only then publishes the artifacts
and manifest to the GitHub Release for that tag. Verify a
download with `sha256sum --check SHA256SUMS`. No package-index
credentials are involved.

## Licence

MIT. Copyright (c) 2022 Marwan Othman.

## What it models

- **Network** — stations with platforms and fare zones; station facilities
  (lifts, waiting rooms, parking) with opening hours, inspection due dates
  and a guard that keeps advertised step-free access real; track sections
  with length, track count, speed limit and electrification; shortest-route
  finding with minimum running times.
- **Timetable** — draft/published/completed/cancelled services with ordered
  stops; publishing refuses platform clashes, single-track conflicts,
  same-direction headway breaches and legs that break the speed limit.
- **Stock and crew** — unit state machine, formations that refuse
  unavailable, double-booked, non-electrified or maintenance-overdue
  workings; maintenance scheduling, due-date forecasts and unit audit
  history; crew route qualifications and a duty-rules engine (duty span,
  rest, weekly/consecutive/night caps, certificate currency) returning
  typed violations, roster periods that tighten limits and lock rosters,
  weekly templates with adherence, approved duty swaps, fatigue and
  uncovered-duty escalation; derived readiness with maintenance warnings.
- **Commercial** — zone-based fares, ticket sales gated on remaining seats,
  leg-anchored check-in, 7/30/90-day season passes, a refund ladder with
  segregation of duties on large refunds, freight consignments capped
  by wagon capacity with weight amendment and a full event history, and
  multi-leg freight flows between terminals routed around possessions
  and section capacity, consolidated into wagonloads and billed
  through freight invoicing.
- **Operations** — engineering possessions approved by a second person and
  checked against published services (publishing through a possession is
  refused); a safety management system -- hazard register scored
  likelihood x severity with residual risk, escalating safety actions,
  and risk assessments that gate possession approval -- beside incidents
  with slack-aware delay propagation and follow-up actions that block
  resolution while open; disruption management with
  declared events, validated service alterations (cancel, short-turn,
  divert, retime), passenger notices and compensation exposure; daily
  and range reports, departure boards, punctuality, possession
  calendars and revenue; customer complaints with severity SLA
  clocks, triage, investigation notes, escalating breaches and
  service-recovery outcomes -- apology, capped ticket refunds,
  loyalty vouchers and delay-ladder compensation -- reported by
  category, station, attainment and payout; revenue protection -- certified-conductor
  inspection shifts onboard or at a station, ticket checks ending in
  warning, penalty fare or prosecution with repeat-offender escalation
  and appeal feedback, validator fault logging, and coverage, invalid-
  rate and penalty-recovery reporting.
- **Signalling** — colour-light, semaphore and cab-zone signals on
  sections or at stations (sighting judged at line speed, overlap
  fitted inside the section, optionally linked to their signalling
  asset so inspections drive the clock), failure modes with severity
  floors, interlocking routes that conflict with set routes,
  possessions and open failures, pilotman/single-line degraded
  working authorised by a second person, AWS/TPWS/ETCS protection
  fitment checked at assignment and publication, SPAD recording
  tied to incidents, a range report of failures by place,
  degraded minutes, SPADs and protection coverage, and reliability
  and coverage analytics: per-signal availability and weighted
  scores, failure-mode Pareto, place and monthly trends, degraded
  and SPAD summaries, signal inventory, inspection and expiry
  forecasts, fleet and service protection coverage, and route
  utilisation.
- **Weather and seasons** — forecast and observed readings (wind,
  rain, snow, ice, heat, fog, leaf-fall adhesion, flood) assessed
  against stated thresholds, speed restrictions and closures that
  cannot run looser than the weather warrants and carry their
  disruption and inspection possession, timetable impact priced per
  leg, adhesion treatment runs crewed and conflict-checked with
  twelve-hour decay, seasonal leaf-fall/winter/heat/flood plans with
  measured activation thresholds, readiness checklists and a priced
  timetable allowance, forecast accuracy scored against observations,
  weather delay attribution, and a heat buckling watch over rail
  assets. Analytics rank phenomena, places and months; coverage
  names unwatched sections; scenarios stress-test a hypothetical
  phenomenon, brief the morning, judge recovery, propose treatment
  runs, re-time the seasonal variant and publish passenger alerts.
  Plans clone forward with their checklists, forecasts keep their
  supersede chains, and every register exports as CSV. A weather
  diary files each day whole, the outlook and risk register plan
  the coming week, sand stock reconciles material with treatment
  runs, passenger notices publish advice tied to its cause, and
  cross-register audit names critical readings nobody answered,
  closures without inspection and sand laid that no store issued.
  Effectiveness review and the annual review close the loop the
  next season plan is written from. Weather equipment checks judge
  each powered unit's sanders, wipers, demisters, heating, cooling
  and de-icing kit, and fleet readiness names the units whose kit
  is failed, conditional or stale before the season arrives.
  Forecast verification calibrates severity against what arrived,
  signs the measure bias, and ranks phenomenon, place and source
  skill for the season review. Climate accumulates observed
  exposure into degree-days, frost and heat days, precipitation
  totals, monthly rows, extremes and place exposure. Passenger
  impact joins restrictions to tickets, revenue and compensation
  exposure, with station exposure checked against published
  notices. Asset watch ranks the infrastructure each phenomenon
  threatens -- frost, flood, wind and the rest -- inspect-first.
  Weather energy prices degree-days, slip excess and consumption
  variance on weather days, and plans depot preheating. Crew
  exposure weights rostered duties against the day's weather, with
  relief watch and season exposure by person and phenomenon.
- **Level crossings and lineside** — passive and active crossings on
  sections with barriers, lights and bells judged against the kit
  fitted, road traffic counts and sight distance set against nine
  seconds of train approach, misuse, near-miss, collision and
  kit-failure events with severity floors, incident linkage and
  degraded working that holds until restored, risk assessments
  scoring exposure, sighting, speed, protection and history into
  bands with review clocks, closure and upgrade proposals priced in
  cents with derived payback and second-person decisions that apply
  to the register on completion, fencing, boundary and vegetation
  inspections whose remedial work falls due by condition grade and
  whose obstructed sighting names the crossing it blinds, and
  trespass reports clustered into weighted hotspots.
- **Station operations and crowd management** — staffing rosters with
  qualification, certificate-currency and double-booking rules and
  minimum-duty coverage, platform dispatch with a train-ready
  checklist, hold reasons and derived delay, crowd counts judged
  against area capacity with queue/one-way/holding controls that may
  not contradict each other, evacuation drills whose pass must
  account for everyone at the muster point, lost-child and
  vulnerable-passenger cases with a reunion clock and safeguarding
  referral flag, cleaning and presentation inspections with remedial
  debt, gateline throughput, rejection rates and crowd-risk gate
  failures linked to revenue protection, passenger-information
  accuracy checks with a wrong-for clock, and per-station scorecards
  whose unjudged components are stated, never scored as perfect.
- **Tunnels, bridges and structures** — a structure register on
  sections with span, clearance, axle-load and gauge limits judged
  against stock (unstated dimensions never fit), principal,
  detailed and general examination regimes restating condition,
  defects graded one to five with remedial clocks and works under
  possessions, tunnel ventilation, lighting, fire and
  cross-passage systems whose status is earned by tests and
  judged for evacuation readiness, bridge strikes freezing the
  day's clearance and raising graded defects, scour and flood
  watches escalating at stated river thresholds, and speed,
  axle-load, gauge and closure restrictions enforced when
  services publish and units are assigned, with a health index,
  forward plan, ageing/compliance/burden analytics, handbook,
  glossary and standards read from the enforced constants.
- **Electrification and traction power** — feeder stations with
  total and firm (N-1) capacity supplying overhead, third-rail and
  neutral electrical sections over electrified track, compatibility
  of collector, voltage and current judged against stock (unstated
  traction figures never fit), electrical clearance against
  structures, second-person isolation and earthing permits under
  possessions, dewirement/trip/outage events linked to incidents
  and disruptions with a degraded-working board, peak demand from
  the published timetable judged against firm capacity,
  regenerative-braking credit accounting, and pantograph carbon
  inspections whose result must agree with the measurements, with
  a health index, forward plan, handbook, glossary and standards.
- **Train planning and unit diagramming** — unit diagrams chaining
  services with turnarounds, empty-stock moves, stabling and
  maintenance, feasibility judged whole against power, structures,
  maintenance windows and depot roads, set swaps applied to
  formations transactionally, short-formation recording and
  detection, contingency diagrams for disruption, crew-diagram
  linkage against the roster, and efficiency/utilisation reporting
  with handbook, glossary and standards.
- **Passenger information and real-time running** — actual
  arrival/departure records against the timetable with delay
  reasons and superseding corrections, propagated predictions
  with measured accuracy, departure/arrival boards and an
  alterations/cancellations feed, the announcement lifecycle
  across station/onboard/online channels with coverage of
  silent disruptions, and a contract-validated JSON/CSV data
  feed with publication checksums and stale-feed detection,
  with handbook, glossary and standards.
- **Performance and punctuality management** — right-time and
  PPM-style threshold measures judged from live running records
  with cancellations and measured coverage stated beside them,
  delay attribution split by cause and responsible party under
  second-party agreement, regimes holding a network, route,
  station or service kind to exact-tenths targets with bonus and
  penalty per whole PPM point, improvement plans with frozen
  baselines and judged completion, compensation linkage against
  measured delay with unclaimed exposure, checksummed regulatory
  packs with drift detection, and trend/forecast analytics that
  state their measured basis, with handbook, glossary and
  standards.
- **Crew fatigue, welfare and competence** — fatigue risk scored
  from rostered and actual hours with named components, rest
  compliance and shift-pattern risk in depth, fatigue reports
  under second-party triage with owned mitigations, welfare checks
  and post-incident support cases with phased returns, competence
  assessments linked to certificates, route and traction knowledge
  currency from last-worked dates, a medical fitness expiry board,
  and digest/trend analytics with register export, with handbook,
  glossary and standards.
- **Wagon fleet and freight terminal operations** — a fleet
  register behind every wagon unit (type, tare, volume, brake and
  coupler, loading gauge, owner, permitted hazards, inspection
  interval) with whole compatibility judging, inspections, defects
  on severity clocks and detentions barring assignment, loaded and
  empty assignments with cycle times and empty-running shares,
  terminal handling slots and bookings, shunting links and
  second-person-authorised jobs, demurrage assessed once on
  release, dangerous-goods segregation rules as data judged over
  consists and loads with placarding, freight customer service
  levels measured from the assignments themselves, and
  utilisation/availability reporting with handbook, glossary and
  standards.
- **Asset renewal and capital planning** — programmes over a
  span of years at one discount rate, year budgets with
  contingency held back from allocation, funding tranches
  confirmed by a second person, renewal candidates scored from
  asset condition, age and defect evidence beside discounted
  benefit-cost, allocations judged against tranche, year and
  estimate envelopes at once, possession access links, deferrals
  with accepted risk on the record, spend by kind, whole-life
  renew-or-stand-still judgement with discount-rate
  sensitivity, age profiles and derived candidates across
  assets, structures, power and signalling, the renewal wave
  by expiry year, candidate ranking and delivery readiness,
  funding plans against year headroom, renewal bundles sharing
  one possession, portfolio concentration, scaled-budget
  scenarios, possession access at scale, budget reprofiling
  between planned years, straight-line spend forecasts, and a
  snapshot validated against a published data contract.
- **Revenue management and fare products** — a fare catalogue
  wrapping fare products by channel, class scope, validity and
  advance-purchase window at stated discounts, refund/exchange
  policies as stated hour-tier ladders frozen on activation,
  dynamic pricing rules by demand, notice, peak, weekend, group,
  corporate and loyalty with every quote step stated between a
  price floor and ceiling, advance-purchase quotas capping cheap
  seats per service, corporate accounts with credit headroom,
  ticket-priced charges and freight-invoice links, operator
  allocation agreements and frozen period runs splitting retained
  revenue to the cent, forecasts judged against actuals, and
  fare-evasion surveys pricing leakage beside inspection counts
  and penalty recovery, with boards, digest, export and a
  contract-validated snapshot, what-if scenarios at stated
  elasticity with break-even thresholds, fare calendars, entry
  and policy comparisons, allocation previews, forecast
  calibration, and loyalty, season-pass, group and inventory
  links beside the managed fare.
- **Network capacity and timetable planning** — capacity profiles
  stating headway, buffer and utilisation ceiling per section and
  period, utilisation and headway analysis measured live from the
  published timetable, path requests judged for conflict depth
  against services, possessions and accepted paths with the
  nearest clear departure named, passenger/freight/engineering
  allocation of a window's paths, timetable robustness ratings
  with delay-absorption scenarios, enhancement proposals appraised
  by derived payback, and engineering-access plans counting the
  paths a closure displaces, with boards, digest, export and a
  contract-validated snapshot.
- **Data** — JSON export/import with per-row error reporting,
  idempotent re-import of identical rows, and a
  dry-run data-contract check (`validate-import`) that reports
  unknown fields, wrong types, duplicates and disagreeing rows by
  field before anything is written and answers a verdict for any
  payload shape, however hostile, CSV export with formula
  escaping, owner-only backup and integrity-checked restore, and
  an audit trail written in the same transaction as every change.

## Observability

`railora health` verifies database integrity and reports headline counts
and operational warnings; `railora healthcheck` is the probe verdict
over the same counts, exiting non-zero when degraded (the Docker
image health-checks with it). `railora diagnostics` is the support
bundle: health, a row count for every table, the export payload's
SHA-256 lineage fingerprint, and the logging and exit contracts --
counts and fingerprints only, never row contents.
`railora report metrics` emits Prometheus text gauges. `--log-level info`
adds one structured JSON log line per command on stderr (timestamp,
service, version, command, command_id, actor, exit status, duration,
error code and type) for automation to collect; domain events carry
the same `command_id`, and an unexpected defect leaves as exit 2 with
code `internal_error` and that id, never as a bare traceback. No
telemetry leaves the machine. The import data contract is also
published as JSON Schema (`railora import-schema`,
`schemas/railora-export.schema.json`), generated from the same field
table the importer reads, and both `validate-import` and `import`
report the payload fingerprint so the validated file is provably the
imported file.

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

## Operator notes

- Back up the database file with `railora backup PATH`; restore refuses to
  overwrite an existing database unless `--force` is given and verifies
  integrity before swapping files.
- `railora health --on DATE` reports integrity plus warning counts (open
  and overdue incident actions, overdue maintenance, active possessions)
  as of a stated date, so automation gets reproducible answers.
- Every mutation names an `--actor` and writes its audit row in the same
  transaction as the change. Enable strict actors when the registry should
  gate who may mutate; viewers are read-only.
- Schema migrations are append-only and applied atomically. A database
  from a newer build is refused rather than guessed at.

## Architecture in one paragraph

Domain modules (`network`, `timetable`, `scheduling`, `stock`,
`maintenance`, `crew`, `tickets`, `passes`, `freight`, `possessions`,
`incidents`, `reports`) own the rules and write through one store choke
point that enforces actor attribution, transactions and audit. The CLI is
a thin dispatch table over those functions; presentation mapping, value
parsing and date-range rules each have a single home. See
[docs/architecture.md](docs/architecture.md) for the full picture and
[docs/security.md](docs/security.md) for the trust model.
