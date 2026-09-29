# Command reference

Global options come before the command:

| Option | Meaning |
|--------|---------|
| `--db PATH` | Database file (default `railora.db`) |
| `--actor NAME` | Who is making changes; required for every mutation, recorded in the audit trail |
| `--json` | Machine-readable JSON output |
| `--log-level LEVEL` | Structured JSON logging: debug, info, warning, error |
| `--version` | Print the version and exit |

## init

`railora init` — create the database if needed, apply pending migrations,
report the schema version.

## health

`railora health [--on DATE]` — database integrity, schema version,
headline counts and operational warning counts as of the date.

## healthcheck

`railora healthcheck [--on DATE]` — probe verdict over the same
counts: a checks list (integrity, schema, warning total) and exit 1
when the database is degraded, so container and scheduler probes
need not parse prose. The Docker image health-checks with it.

## diagnostics

`railora diagnostics [--on DATE]` — the support bundle in one answer:
health and integrity, a row count for every table, the export
payload's `payload_sha256` lineage fingerprint with per-array counts,
audit-trail shape (mutations, actors, action families, last write),
storage shape (page size/count, freelist share a VACUUM would
reclaim, journal mode, encoding, schema-object counts, largest and
empty tables), the cross-register data-quality verdict below, and
the structured-logging and exit-status contracts. Counts and
fingerprints only, never row contents. `partial: true` (exit 1)
when health is degraded or data-quality checks find errors;
operational warning counts alone do not degrade it.

## data-quality

`railora data-quality [--min-severity warning|error] [--check FAMILY]` — coherence
checks over what is already stored, judged from the live schema so
every register is covered the day its migration lands. Check
families: blank `code` natural keys, blank lifecycle `status`,
`station_code` / `service_code` references naming no station or
service, SQLite foreign-key violations (all errors: no domain path
writes one), and negative amounts in never-negative money columns
such as `price_cents`, `fee_cents` or `budget_cents` (warnings:
only the owning register can say whether a signed correction was
intended; signed columns like `amount_cents` are not flagged).
Findings are counts per table and column, never row contents.
`partial: true` (exit 1) exactly when errors exist, so a scheduler
can branch on the exit status; `--min-severity error` drops
warnings from the findings list while the totals still count them.
The same verdict publishes in `report metrics` as
`railora_data_quality_issues{severity}` and
`railora_data_quality_by_check{check}` gauges, stated at zero on a
coherent database so an alert on `> 0` never goes silent because
the series vanished, beside `railora_tables_scanned`.
Newer families add inverted date windows (`valid_from` after
`valid_to` and its period spellings) and invalid `*_at`
timestamps as errors, and negative measures (`*_count`, `*_days`,
`*_seats`, `*_kg`, `*_mm`, `*_kmh`, `*_points`, `*_litres`,
`capacity`), negative or over-whole percents (only
`score_percent` and `discount_percent` are bounded above; a
first-class fare legitimately passes 100), blank `name`/`title`
labels, and calendar years outside 1800-2200 as warnings. The
diagnostics storage section carries an `indexes` estate summary
and the audit section `first_at` and distinct `actions`.
Contract validation likewise refuses spaced or blank
`reference`/`status`/`kind` tokens, blank `name`/`title` labels,
negative seat/gauge/hour measures, and bare dates in `*_at`
fields, with the published JSON Schemas stating the same bounds.
Further families judge blank public `reference` values,
role-spelled station references (a ticket's `origin_code`, a
section's `from_code` / `to_code`, a unit's `home_station`),
register references naming no row in their own register
(`unit_code`, `depot_code`, `programme_code`, crew-role codes
and their kin, mapped once from the domain's own lookups), and
stored `*_date` / `*_on` values that are not real ISO calendar
dates, all as errors. Warning families add negative
clock/duration minutes (`delay_min` excepted: early is a fact)
and share basis points outside 0..10000 (`adjustment_bp`
excepted: a pricing adjustment is signed by design). The
report states a `by_check` catalogue with every family at
zero, so a clean family is stated rather than inferred from
absence, and a `worst_tables` roll-up ranking registers by
errors then issues. `--check FAMILY` narrows the findings
list to one family while the totals, catalogue and roll-up
still count every family; an unknown family is refused.
`--table REGISTER` narrows the findings to one register for an
operator repairing that register, with the same whole-database
totals; an unknown register name is refused rather than answered
empty, so a mistyped name cannot read as a clean register.
`--catalogue` lists every family with its severity and plain
meaning without scanning, for a probe author wiring an alert per
family or an operator handed a family name in a bug report.

Shape families judge how a stored value is spelled. A code or
reference padded with surrounding whitespace is an error: it is
not blank, so it passes every presence check, yet no lookup
spelled without the padding will ever address the row. Rows
sharing a code or reference with another row in the same
register are errors counted per twin, because a restore that
dropped the unique index leaves every lookup answering with
whichever row is visited first. Instant pairs whose end
precedes their start -- a resolution before its report, an
update before its creation -- are errors beside the inverted
date windows, with an unset end still a stated fact. Actor
columns filled in with blank text are warnings: a null
`approved_by` says the approval has not happened, while a blank
one claims somebody acted and refuses to say who. Kind,
category and severity columns recorded as blank text are
warnings for the same reason, beside the blank name/title
labels. Sequence numbers at or below zero cannot be ordered
and are warnings, as are negative scaled tenths and
punctuality shares over 1000 tenths; temperature tenths are
signed by design and never flagged. Negative lengths in
metres join the negative-measure family. Reason and owner
columns blank but present are warnings beside the blank actor:
a null reason says nothing was decided yet, a blank one is a
decision with an empty justification, and a blank owner is work
that falls out of every queue. A status padded with whitespace
is an error beside the padded identifier, because no lifecycle
filter spelled without the padding will ever match it. Negative
quantities, per-day and per-hour rates and power ratings are
warnings beside the measures, and platform counts, fare zones
and track counts outside their declared spans (1..40, 1..99,
1..4) are warnings: the row is addressable, its shape is the
lie. The contract validator and the published JSON Schemas
state the same quantity and dimension bounds on the way in.

The diagnostics bundle states the coherence catalogue counts
beside the findings -- how many families judged the database,
split by severity -- so a clean verdict from a build that asked
different questions does not silently transfer. Its coherence
summary states how the findings spread: families with findings,
clean families, and the worst family by issue count, so one
family's corruption is told apart from a damaged restore. It
also splits the dirty families by severity and names the worst
error family, so warning-only findings -- signed corrections a
register must confirm -- are never mistaken for the hard
incoherence that makes the bundle partial. Its storage
section states the foreign-key estate: declared references,
child and parent register counts, the most-referenced
registers, and the delete rules, so a restore that rebuilt
tables without their references differs visibly while every
row count still matches. The checklist carries a
`foreign_key_wiring` verdict that fails only when no reference
is declared at all.

Form families judge values outside their declared form: a
boolean flag holding neither 0 nor 1 and a weekday list no
calendar can read are errors, while scores outside 0..100,
risk ratings outside 1..5, blank notice text, padded
name/title labels and blank named-person columns are
warnings beside the families they neighbour. The diagnostics
coherence summary also splits the clean families by severity,
so the strength of a clean verdict is stated, not inferred.

Link families judge the references one register holds to
another: a `*_code` or `*_reference` padded with whitespace is
an error no exact lookup will follow, while the same link
recorded as blank text, an escalation or protection level
outside 0..3, a priority outside every declared span and a
checksum that is not a 64-digit lowercase hex digest are
warnings. The coherence summary also states the error share
of all coherence issues as a percentage a probe can
threshold, with a clean bundle stating zero.

Declared families judge values outside the form their column
declares: a suffixed status (`compensation_status`,
`remedial_status`) blank or padded away from its CHECK
vocabulary, and a confidence, risk-band or age-band spelling
padded with whitespace, are errors, while a blank confidence
or risk band, a structure grade outside 1..5 and a blank
serial are warnings. The age band's declared blank spelling
is honest and stays unflagged. The coherence summary also
states the warning share of all coherence issues beside the
error share, so a probe thresholds on the number it branches
on rather than deriving the complement.

Bounds families judge values past the bound their column
declares: a clock minute past 1439 (the last minute of the
day; timetable minutes past midnight and duration minutes
stay out), a signal aspect count outside 1..6, a padded
actor, a blank station area and a blank candidate verdict
are warnings, while a station area or verdict padded away
from its CHECK vocabulary is an error. The coherence
summary also states the dirty-family share of the whole
catalogue, so the spread itself is a proportion a probe can
threshold beside the issue shares.

Limits families judge engineering values past their declared
limit: a declared speed below 5 or past 400 km/h (weather
wind and gust readings stay out), a supply voltage past the
50000 volt ceiling, a track gauge outside 600..3000 mm, a
service headway of zero or past 120 minutes, a catering line
quantity outside 1..10 and a blank step-free route are
warnings, while a step-free route padded away from its CHECK
vocabulary (full, partial, none) is an error. The coherence
summary also states the clean-family share beside the
dirty-family share, so a probe gating on how much of the
catalogue judged clean thresholds on the number it branches
on rather than deriving the complement.

Span families judge values outside the span their column
declares: a sight distance past 5000 metres, a daily train
or road volume past its declared ceiling (2000 trains,
200000 road vehicles), an inspection interval of zero or
past 3650 days, a structure clearance outside
2000..10000 mm, a contact wire height outside
3000..8000 mm, a diagrammed consist of zero or past 20
units and a blank system spelling are warnings, while a
system spelling padded away from its CHECK vocabulary is
an error. The negative side of each span stays with the
measure, quantity or minute family that already claims
the column. The coherence summary also states the worst
family's share of all issues, so one damaged shape
carrying the whole total is told apart from a damaged
restore spreading findings across the catalogue.

Range families judge values outside the range their column
declares: a chainage past 500000 metres, a seat count past
the ceiling its column declares (1000 vehicle seats, 5000
diagram seats, 10000 quota seats), an axle load outside
its declared span in tenths of a tonne, a timetable buffer
past its ceiling (60 minutes a path, 10000 a study total),
an advance-booking window past 365 days, a height outside
its declared span and a blank condition grade are
warnings, while a condition grade padded away from its
CHECK vocabulary (good, fair, poor, critical) is an error.
The negative side of each range stays with the measure,
minute or quantity family that already claims the column.
The coherence summary also states the worst family's share
within its own severity, so one error family carrying the
whole error queue is told apart from a share diluted by
the warnings beside it.

Extent families judge values outside the extent their column
declares: a structure width outside 1000..30000 mm, a metre
extent outside its declared span (cross-passage spacing
10..5000 m, a span 1..10000 m), a journey distance past
2000000 metres, a wagon capacity outside its declared span,
an expected life outside 1..150 years, a crew duty limit
outside its declared span, a day window past the ceiling its
column declares (notice 730 days, free days 90, terms 180)
and a blank side spelling are warnings, while a side padded
away from its CHECK vocabulary (up, down, both) is an error.
The negative side of each extent stays with the measure,
minute or quantity family that already claims the column.
The coherence summary also states the dirty and clean family
shares within each severity, so a probe gating on how much
of the error catalogue judged clean thresholds on that share
rather than deriving it from counts beside a growing
catalogue.

Magnitude families judge values past the magnitude their
column declares: a service minute outside the two-day
0..2879 clock, a closing minute outside 1..1440, a power
capacity outside its declared span, a weight or unit rate
past the widest ceiling its spelling declares, basis
points or percents outside the narrower span their column
declares, points past their ceiling and a blank required
certificate are warnings, while a required certificate
padded away from its CHECK vocabulary is an error. The
coherence summary also states the dirty and clean shares
within each severity's own catalogue.

Reading families judge stored readings past the span
their column declares: a wind or gust past its ceiling
(300 and 350 km/h; the speed family leaves weather
readings to this one), a temperature outside -600..600
tenths, precipitation past 20000 tenths of a millimetre,
snow or vegetation past its ceiling, visibility or a
sighting distance past its ceiling, an adhesion risk
outside 0..100, a river level or flood threshold past
50000 mm, carbon wear or grams past its ceiling and a
blank mitigation are warnings, while a mitigation padded
away from its CHECK vocabulary (none, step_up,
strengthen, accept, cancel_service) is an error. The
negative side of each reading stays with the measure,
scaled-measure or quantity family that already claims
the column, except the signed temperature and the
adhesion span, which are judged whole. The coherence
summary also states each severity's worst family as a
share of all issues beside its within-queue share, so a
probe can tell whether one queue's worst shape dominates
the bundle or only its own queue.

Gauge families judge tallies and forces past the top
their column declares: a gateline tally past 1000000, a
brake or uplift force past its ceiling, a feeder
current past 20000 A, a retail area of zero or past
100000 square metres, a delay past the widest declared
10000 minutes (the signed side stays honest), a tunnel
measurement outside 0..100000000, refund tier hours
outside 0..8760, a fare bucket rank past 20 and a
blank phenomenon are warnings, while a phenomenon
padded away from its CHECK vocabulary (wind, rain,
snow, ice, heat, fog, leaf_fall, flood) is an error.
The negative side of each gauge stays with the tally,
scaled-measure or position family that already claims
the column, except the measured value and tier hours,
which are judged whole. The coherence summary also
states the total issue count and the worst family's
severity beside its name, so a probe can tell whether
the dominant shape can make the bundle partial without
summing the per-severity counts.

Count families judge stated counts past the top their
column declares: a crowd capacity past 1000000, a drill
or disruption crowd past its ceiling (100000 at a
muster, 1000000 passengers affected), a forecast past
10000000 expected tickets, an evasion survey count of
zero checked or past 1000000, a length or position
past the widest declared 500000 metres, a pass freeze
outside 1..90 days, expected consumption outside
1..1000000 milli-units per kilometre, a path or leg
allowance past 120 and a blank scenario are warnings,
while a scenario padded away from its CHECK vocabulary
(leaf_fall, winter, heat, flood, fog, wind) is an
error. The negative side of each count stays with the
measure, tally or quantity family that already claims
the column, except the freeze days and consumption,
which are judged whole. The coherence summary also
states the runner-up family and the worst family's
margin over it, so a tie between two damaged shapes
is told apart from one shape carrying the bundle.

Amount families judge stated amounts past the top
their column declares: capital or maintenance money
past 100000000000 cents, an appraisal ratio past
100000 tenths, a regime cap past its ceiling, a minute
amount of zero where forbidden or past its ceiling
(an expiry on the two-day clock, a duration, a
punctuality threshold), a treatment interval of zero
or past 90 days, a wagon volume past 10000000 litres,
a scaled energy or fuel amount past its ceiling, an
amount below its declared minimum (a group request
under two seats, a zero life or award) and a blank
target measure are warnings, while a target measure
padded away from its CHECK vocabulary (right_time,
ppm, cancellations, mean_delay) is an error. The
negative side of each amount stays with the money,
minute, measure, tenths or scaled family that already
claims the column, bare `minutes` and `points`
included. The coherence summary also states the
runner-up family's share, the worst family's margin
share and the two worst families together, so a bundle
two shapes carry between them is told apart from one
spread over the whole catalogue.

Residual families judge the declared shapes no neighbour
states: a pricing adjustment outside its signed
-9000..20000 basis-point span or zero, a delay earlier
than -720 minutes or a mean delay earlier than -7200
tenths, a compensation percent outside the 25, 50, 100
tiers, a rate, price, value, rent or component life
stated as zero, a blank vocabulary spelling (cause,
damage, format, hazard, load state, metric, rating,
regime, rule, scope), a part larger than its whole
(cancelled of services, remaining of points, reorder of
capacity) and a deadline before the day it runs from
are warnings, while a vocabulary spelling padded away
from its CHECK list and a pair whose ends are stated
the same (origin and destination, requester and
authoriser) are errors. The signed sides stay honest:
early running inside its floor, a negative adjustment
inside its span and a bare `level` -- an integer in one
register, a word in another -- are left alone. The
coherence summary also states each severity queue's
runner-up family, margin and worst-two shares, so a tie
inside one queue is told apart from a rout.

The full family catalogue, in report order. Errors make the
answer partial; warnings never do.

| family | severity | judges |
| --- | --- | --- |
| `blank_code` | error | natural-key codes blank or whitespace |
| `blank_status` | error | lifecycle statuses blank |
| `blank_reference` | error | public references blank |
| `orphan_station_code` | error | `station_code` naming no station |
| `orphan_service_code` | error | `service_code` naming no service |
| `orphan_route_station` | error | role-spelled station references |
| `orphan_register_code` | error | register references naming no row |
| `invalid_date` | error | stored dates that are not ISO dates |
| `inverted_date_range` | error | date windows ending before they start |
| `invalid_timestamp` | error | `*_at` stamps no parser can read |
| `negative_money` | warning | negative never-negative money |
| `negative_minutes` | warning | negative minutes, signed delay excepted |
| `basis_points_out_of_range` | warning | shares outside 0..10000 |
| `negative_measure` | warning | negative counts, weights, lengths |
| `percent_out_of_range` | warning | negative or over-whole percents |
| `blank_label` | warning | blank `name` or `title` labels |
| `implausible_year` | warning | years outside 1800..2200 |
| `padded_identifier` | error | codes/references padded with whitespace |
| `blank_actor` | warning | actor columns blank but present |
| `blank_classification` | warning | kind/category/severity blank |
| `duplicate_key` | error | rows sharing a code or reference |
| `inverted_timestamp_range` | error | instant pairs ending before they start |
| `non_positive_sequence` | warning | sequence numbers at or below zero |
| `tenths_out_of_range` | warning | negative or over-whole scaled tenths |
| `blank_reason` | warning | reason columns blank but present |
| `blank_owner` | warning | owner columns blank but present |
| `padded_status` | error | statuses padded with whitespace |
| `negative_quantity` | warning | negative quantities, rates, power ratings |
| `dimension_out_of_range` | warning | platforms/zone/tracks out of span |
| `blank_annotation` | warning | note/description columns blank but present |
| `padded_classification` | error | kind/category/severity padded with whitespace |
| `inverted_span` | error | stop/metre/chainage/year spans running backwards |
| `non_positive_id` | error | surrogate or reference ids at or below zero |
| `negative_scaled_measure` | warning | negative scaled energy/carbon/area/electrical measures |
| `blank_enum_spelling` | warning | role/channel/class/outcome columns blank but present |
| `padded_enum_spelling` | error | role/channel/class spellings padded with whitespace |
| `negative_tally` | warning | negative headcounts, fitting counts and path tallies |
| `non_positive_position` | error | platform or fare-bucket rank at or below zero |
| `blank_contact` | warning | email/contact columns blank but present |
| `malformed_email` | warning | email addresses with no at-sign or dotted domain |
| `invalid_boolean` | error | declared boolean flags holding neither 0 nor 1 |
| `score_out_of_range` | warning | audit/risk scores outside 0..100 |
| `risk_rating_out_of_range` | warning | likelihood/residual ratings outside 1..5 |
| `malformed_weekdays` | error | weekday lists blank or holding days outside 0..6 |
| `blank_notice_text` | warning | headline/body/message blank but present |
| `padded_label` | warning | name/title labels padded with whitespace |
| `blank_person` | warning | actor/author/assessor/assignee blank but present |
| `padded_code_reference` | error | `*_code` references padded with whitespace |
| `blank_code_reference` | warning | `*_code` references blank but present |
| `padded_linked_reference` | error | `*_reference` links padded with whitespace |
| `blank_linked_reference` | warning | `*_reference` links blank but present |
| `level_out_of_range` | warning | escalation/protection levels outside 0..3 |
| `priority_out_of_range` | warning | priorities outside every declared span |
| `malformed_checksum` | warning | checksums that are not a hex digest |
| `blank_suffixed_status` | error | `*_status` sub-lifecycles blank but present |
| `padded_suffixed_status` | error | `*_status` spellings padded with whitespace |
| `blank_declared_spelling` | warning | confidence/risk-band blank but present |
| `padded_declared_spelling` | error | confidence/risk-band/age-band padded |
| `grade_out_of_range` | warning | structure grades outside 1..5 |
| `blank_serial` | warning | serials blank but present |
| `clock_minute_out_of_range` | warning | clock minutes past 1439 |
| `signal_aspects_out_of_range` | warning | signal aspects outside 1..6 |
| `padded_actor` | warning | actor columns padded with whitespace |
| `blank_area` | warning | station-area columns blank but present |
| `padded_area` | error | station-area spellings padded with whitespace |
| `blank_verdict` | warning | candidate verdicts blank but present |
| `padded_verdict` | error | candidate verdicts padded with whitespace |
| `speed_out_of_range` | warning | declared speeds below 5 or past 400 km/h |
| `voltage_out_of_range` | warning | supply voltages past 50000 volts |
| `gauge_out_of_range` | warning | track gauges outside 600..3000 mm |
| `headway_out_of_range` | warning | headways of zero or past 120 minutes |
| `order_quantity_out_of_range` | warning | catering quantities outside 1..10 |
| `blank_step_free_route` | warning | step-free route blank but present |
| `padded_step_free_route` | error | step-free route padded with whitespace |
| `sight_distance_out_of_range` | warning | sight distances past 5000 metres |
| `traffic_volume_out_of_range` | warning | daily volumes past declared ceilings |
| `inspection_interval_out_of_range` | warning | inspection intervals zero or past 3650 days |
| `clearance_out_of_range` | warning | clearances outside 2000..10000 mm |
| `contact_height_out_of_range` | warning | contact heights outside 3000..8000 mm |
| `planned_units_out_of_range` | warning | planned units zero or past 20 |
| `blank_system` | warning | system blank but present |
| `padded_system` | error | system padded with whitespace |
| `chainage_out_of_range` | warning | chainages past 500000 metres |
| `seat_count_out_of_range` | warning | seat counts past declared ceilings |
| `axle_load_out_of_range` | warning | axle loads outside declared spans |
| `buffer_out_of_range` | warning | buffers past declared ceilings |
| `advance_days_out_of_range` | warning | advance windows past 365 days |
| `height_out_of_range` | warning | heights outside declared spans |
| `blank_condition_grade` | warning | condition grade blank but present |
| `padded_condition_grade` | error | condition grade padded with whitespace |
| `width_out_of_range` | warning | structure widths outside 1000..30000 mm |
| `extent_out_of_range` | warning | metre extents outside declared spans |
| `distance_out_of_range` | warning | journey distances past 2000000 metres |
| `wagon_capacity_out_of_range` | warning | wagon capacities outside declared spans |
| `life_years_out_of_range` | warning | expected lives outside 1..150 years |
| `duty_limit_out_of_range` | warning | crew duty limits outside declared spans |
| `day_window_out_of_range` | warning | day windows past declared ceilings |
| `blank_side` | warning | side blank but present |
| `padded_side` | error | side padded with whitespace |
| `service_minute_out_of_range` | warning | service minutes outside the two-day 0..2879 clock |
| `closing_minute_out_of_range` | warning | closing minutes outside 1..1440 |
| `power_out_of_range` | warning | power capacities outside declared spans |
| `weight_out_of_range` | warning | weights past widest declared ceilings |
| `rate_out_of_range` | warning | unit rates in cents past declared ceilings |
| `declared_bp_out_of_range` | warning | basis points outside narrower declared spans |
| `declared_percent_out_of_range` | warning | percents outside declared spans |
| `points_out_of_range` | warning | points past declared ceilings |
| `blank_required_cert` | warning | required certificate blank but present |
| `padded_required_cert` | error | required certificate padded with whitespace |
| `wind_out_of_range` | warning | wind/gust readings past declared ceilings |
| `temperature_out_of_range` | warning | temperatures outside -600..600 tenths |
| `precipitation_out_of_range` | warning | precipitation past 20000 tenths ceiling |
| `ground_cover_out_of_range` | warning | snow/vegetation past declared ceilings |
| `visibility_out_of_range` | warning | visibility/sighting past declared ceilings |
| `adhesion_out_of_range` | warning | adhesion risks outside 0..100 |
| `water_level_out_of_range` | warning | river levels past 50000 mm ceiling |
| `carbon_out_of_range` | warning | carbon wear/grams past declared ceilings |
| `blank_mitigation` | warning | mitigation blank but present |
| `padded_mitigation` | error | mitigation padded with whitespace |
| `tally_out_of_range` | warning | gateline tallies past 1000000 ceiling |
| `force_out_of_range` | warning | brake/uplift forces past declared ceilings |
| `current_out_of_range` | warning | feeder currents past 20000 A ceiling |
| `area_out_of_range` | warning | retail areas outside 1..100000 sqm |
| `delay_out_of_range` | warning | delay minutes past widest 10000 ceiling |
| `measured_value_out_of_range` | warning | tunnel measurements outside 0..100000000 |
| `min_hours_out_of_range` | warning | refund tier hours outside 0..8760 |
| `rank_out_of_range` | warning | fare bucket ranks past 20 ceiling |
| `blank_phenomenon` | warning | phenomenon blank but present |
| `padded_phenomenon` | error | phenomenon padded with whitespace |
| `capacity_out_of_range` | warning | capacities past 1000000 ceiling |
| `crowd_out_of_range` | warning | drill/disruption crowds past declared ceilings |
| `expected_tickets_out_of_range` | warning | forecast tickets past 10000000 ceiling |
| `survey_count_out_of_range` | warning | evasion survey counts past 1000000 ceiling |
| `metre_out_of_range` | warning | lengths/positions past 500000 metre ceiling |
| `freeze_days_out_of_range` | warning | pass freezes outside 1..90 days |
| `consumption_out_of_range` | warning | expected consumption outside 1..1000000 |
| `allowance_out_of_range` | warning | path/leg allowances past 120 ceiling |
| `blank_scenario` | warning | scenario blank but present |
| `padded_scenario` | error | scenario padded with whitespace |
| `money_amount_out_of_range` | warning | money past 100000000000 cents |
| `appraisal_tenths_out_of_range` | warning | appraisal tenths past 100000 |
| `regime_tenths_out_of_range` | warning | regime tenths past their ceiling |
| `minute_ceiling_out_of_range` | warning | minutes zero or past their ceiling |
| `treatment_interval_out_of_range` | warning | treatment interval zero or past 90 |
| `volume_out_of_range` | warning | wagon volume past 10000000 litres |
| `scaled_amount_out_of_range` | warning | scaled amounts past their ceiling |
| `minimum_out_of_range` | warning | amounts below their declared minimum |
| `blank_target_measure` | warning | target measure blank but present |
| `padded_target_measure` | error | target measure padded with whitespace |
| `adjustment_bp_out_of_range` | warning | pricing adjustments outside -9000..20000, or zero |
| `early_delay_out_of_range` | warning | delays earlier than -720 minutes |
| `early_mean_delay_out_of_range` | warning | mean delays earlier than -7200 tenths |
| `compensation_percent_out_of_range` | warning | compensation percents outside 25, 50, 100 |
| `positive_amount_out_of_range` | warning | rates, prices, values, rents, lives at zero |
| `blank_vocabulary_spelling` | warning | cause/damage/format/scope columns blank but present |
| `padded_vocabulary_spelling` | error | vocabulary spellings padded with whitespace |
| `part_exceeds_whole` | warning | parts larger than the whole they are part of |
| `identical_pair_ends` | error | pair ends stated as the same end twice |
| `inverted_deadline_date` | warning | deadlines before the day they run from |
| `status_date_mismatch` | warning | closed/cleared/lifted/settled status apart from its date |
| `status_actor_mismatch` | warning | withdrawn/applied status apart from its actor |
| `scope_target_mismatch` | warning | scope word apart from section, station or code scoped |
| `remedial_date_mismatch` | warning | remedial status apart from due or done date |
| `area_target_mismatch` | warning | area word apart from facility, platform or unit named |
| `kind_measure_mismatch` | warning | kind word apart from height, price or spacing declared |
| `conditional_link_mismatch` | warning | leg, outcome or result word apart from its link |
| `companion_pair_mismatch` | warning | companion fields stated one without the other |
| `either_or_missing` | error | stop with neither time, life with neither bound |
| `approval_without_approver` | error | approved status with no approver named |
| `status_reason_missing` | warning | escalated/held/reunited status with no reason |
| `status_evidence_missing` | warning | surrendered/dispatched/invoiced status with no evidence |
| `kind_requirement_missing` | warning | kind word apart from measure or feeder required |
| `trigger_link_missing` | warning | trigger or leg word apart from link named |
| `explanation_missing` | warning | failed result or damage with no explanation |
| `exactly_one_link` | error | invoice line naming not exactly one billing |
| `at_least_one_link` | error | action or plan naming none of its links |
| `inverted_window_minute` | warning | minute window closing before it opens |
| `inverted_event_date` | warning | closure/removal/release before the day followed |
| `measure_order_inverted` | warning | gust, advance window or target running backwards |
| `stated_word_mismatch` | warning | repaired/valid/pass/good word apart from its companion |
| `companion_presence_mismatch` | warning | companions stated one without the other |
| `publication_state_mismatch` | warning | valid flag apart from published status or zero problems |
| `neutral_voltage_mismatch` | warning | neutral section apart from the zero voltage declared |
| `sighting_link_missing` | error | obstructed sighting naming no crossing |
| `vegetation_measure_mismatch` | warning | vegetation height beside a kind that is not vegetation |
| `turnaround_station_mismatch` | error | turnaround leg whose ends are not the same station |
| `delay_statement_mismatch` | warning | delay of 5 minutes or more with no reason stated |
| `shortfall_explanation_missing` | warning | score below 70 or inaccurate check, no explanation |
| `movement_sign_mismatch` | error | delivery not positive, issue not negative |
| `foreign_key` | error | SQLite foreign-key violations |

Every family is stated in `by_check` even at zero, and every
family publishes a `railora_data_quality_by_check` gauge at
zero, so a family that stops running is a shape change, not a
silent clean bill. Findings name the table and column and
count the rows; they never carry row contents, so the report
is safe to paste beside the diagnostics bundle in a bug
report. The diagnostics `coherence_summary` states the
dirty and clean splits per severity both as shares of
the whole catalogue (`dirty_error_family_share_percent`
and kin) and as shares of each severity's own
catalogue (`dirty_error_catalogue_share_percent`,
`clean_warning_catalogue_share_percent` and kin), so a
probe can threshold how much of the error catalogue is
dirty without dividing by a catalogue mostly warnings,
and each severity's worst family as a share of all
issues (`worst_error_family_total_share_percent`,
`worst_warning_family_total_share_percent`) beside its
within-queue share, and the total issue count with the
worst family's severity (`total_issues`,
`worst_family_severity`) beside its name, and the
runner-up family with the worst family's margin over
it (`second_worst_family`, `second_worst_family_issues`,
`worst_family_margin_issues`), and their shares of
the whole (`second_worst_family_share_percent`,
`worst_family_margin_share_percent`,
`worst_two_families_share_percent`), and the same
runner-up, margin and worst-two shares inside each
severity queue (`second_worst_error_family`,
`worst_warning_margin_share_percent`,
`worst_two_warning_families_share_percent` and kin), and the
third family with the worst-three share whole and per
severity queue (`third_worst_family`,
`third_worst_family_share_percent`,
`worst_three_families_share_percent`,
`third_worst_warning_family_share_percent`,
`worst_three_error_families_share_percent` and kin), so a
probe can tell a podium of three damaged shapes from a
tail without dividing the counts itself, and the fourth
family with the worst-four share whole and per severity
queue (`fourth_worst_family`,
`fourth_worst_family_share_percent`,
`worst_four_families_share_percent`,
`fourth_worst_warning_family_share_percent`,
`worst_four_error_families_share_percent` and kin), and the
fifth family with the worst-five share whole and per
severity queue (`fifth_worst_family`,
`fifth_worst_family_share_percent`,
`worst_five_families_share_percent`,
`fifth_worst_warning_family_share_percent`,
`worst_five_error_families_share_percent` and kin), so
the tail past the podium is stated rather than inferred.
Implication families judge one direction only -- an
escalated case owes its reason, a bridge its span, a
failed result its findings, an invoice line exactly one
of what it bills -- where the conditional families judge
the equivalence, and a pair is claimed only where every
register holding both columns declares the same
implication, so a structure closure stating its limit
and an asset inspection owing no findings stay honest.
Correspondence families judge two stated facts that must
agree -- a valid result exactly a none outcome, a neutral
section exactly zero volts, a turnaround leg ending where
it starts, a delivery positive and an issue negative --
claimed only where every register holding both columns
declares the same correspondence, so a restored power
event closed with its restored date kept and a retail
lease ended beside its end date stay honest. The summary counts (`errors`, `warnings`, `issues`)
always describe the whole database, whatever `--check`,
`--table` or `--min-severity` narrowed the findings list to,
and `partial` follows the error total alone.

## station

- `station add CODE NAME --platforms N [--zone N] [--step-free] [--opened-on YYYY-MM-DD]`
- `station list [--zone N]`
- `station show CODE`
- `station facility-add STATION CODE --kind lift|ramp|escalator|hearing_loop|waiting_room|toilets|cafe|ticket_office|parking|cycle_storage|help_point|left_luggage --name NAME [--capacity N] [--step-free] [--opens HH:MM --closes HH:MM] [--inspection-days N] [--inspected-on DATE]`
- `station facility-list [--station CODE] [--status STATUS] [--kind KIND]`
- `station facility-show STATION CODE`
- `station facility-close STATION CODE --reason TEXT [--status closed|maintenance]`
  — a planned closure is refused when it would remove the last open
  lift/ramp from a station advertised as step-free.
- `station facility-reopen STATION CODE`
- `station facility-inspect STATION CODE --on DATE [--outcome pass|fail]
  [--interval-days N]` — a failure sends the facility to maintenance
  (even when that removes step-free access; the gap is then reported),
  a pass after a failure reopens it, and the next due date moves by the
  inspection interval.
- `station facility-overdue --on DATE` — inspections past due, oldest first.
- `station facility-access STATION` — advertised step-free status against
  the open lifts/ramps that actually provide it.
- `station facility-report` — facilities by kind and status, with
  step-free access gaps named.
- `station access-profile-set STATION --route full|partial|none
  [--tactile-paving] [--hearing-loops] [--accessible-toilets]
  [--staffed-from HH:MM --staffed-to HH:MM] [--assistance-point TEXT]
  [--notes TEXT]` — record or replace the accessibility profile.
- `station access-profile STATION [--on DATE]` — profile, audit state,
  open outages, blockers and warnings for step-free travel.
- `station access-audit-record STATION --on DATE --auditor NAME
  --outcome pass|conditional|fail --score N [--findings TEXT]
  [--validity-days N]` — supersedes the active audit; the score must
  sit in the outcome band (pass 80-100, conditional 50-79, fail 0-49).
- `station access-audit-list [--station CODE] [--status STATUS]`
- `station access-audits-due --on DATE [--within-days N]` — active
  audits expired or expiring inside the horizon.
- `station access-outage-open STATION CODE --cause
  fault|planned|inspection|power|vandalism --on DATE
  [--expected-restore DATE] [--note TEXT]` — closes the facility and
  names affected live assistance bookings; a planned outage may not
  remove the last step-free access.
- `station access-outage-restore REFERENCE --on DATE` — reopen it.
- `station access-outage-show REFERENCE` / `access-outage-list
  [--station CODE] [--status STATUS]`
- `station access-journey ORIGIN DESTINATION DATE [--earliest HH:MM]
  [--min-connection N]` — itineraries judged feasible,
  feasible-with-warnings or not feasible, station by station.
- `station access-compliance --on DATE [--station CODE]
  [--service CODE --date DATE]` — compliant, attention or
  non-compliant per station, or along one service's route.
- `station retail-unit-add STATION CODE KIND NAME --area-sqm N` — kinds:
  cafe, shop, kiosk, vending, office, storage, advertising.
- `station retail-unit-list [--station CODE] [--status STATUS]
  [--kind KIND]` — status is available, maintenance or closed;
  occupancy itself is derived from leases, never stored.
- `station retail-unit-show STATION CODE`
- `station retail-unit-status STATION CODE --status STATUS
  [--reason TEXT] [--on DATE]` — a unit under a live lease cannot be
  withdrawn; with `--on`, only a lease covering that day blocks.
- `station retail-tenant-add CODE NAME [--contact TEXT]
  [--credit-limit AMOUNT] [--terms-days N]` — also registers the
  billing customer rent invoices are raised against, unless that code
  already bills freight, in which case its limit and terms stand.
- `station retail-tenant-list [--status STATUS]`
- `station retail-tenant-show CODE` — tenant plus billing customer.
- `station retail-tenant-suspend CODE` / `retail-tenant-reactivate
  CODE` — suspension blocks new leases, not rent billing.
- `station retail-lease-create STATION UNIT TENANT --from DATE
  --to DATE --rent AMOUNT [--escalation-percent N] [--deposit AMOUNT]
  [--break-on DATE] [--notice-days N]` — one lease may cover a unit
  on any given day; the station must have opened by the start date
  and a tenant in rent arrears cannot take another unit.
- `station retail-lease-list [--station CODE] [--tenant CODE]
  [--status STATUS]`
- `station retail-lease-show REFERENCE` — lease, deposit ledger and
  rent invoices with balances.
- `station retail-lease-renew REFERENCE --to DATE [--from DATE]
  [--rent AMOUNT] [--escalation-percent N] [--deposit AMOUNT]
  [--break-on DATE] [--notice-days N]` — successor term from the day
  after the current term ends; unstated rent carries the escalated
  rent at the new start.
- `station retail-lease-terminate REFERENCE --on DATE
  --notice-on DATE --reason TEXT` — early termination needs a reached
  break date and the notice period served.
- `station retail-lease-expire REFERENCE --on DATE` — mark a lease
  ended once its term has run out.
- `station retail-rent-invoice REFERENCE --period YYYY-MM [--on DATE]`
  — bill one month at the escalated rent, issued through the invoice
  lifecycle against the tenant's credit limit; one live invoice per
  lease and period, voiding releases the period.
- `station retail-deposit-apply REFERENCE INVOICE --amount AMOUNT
  --on DATE [--reason TEXT]` — apply held deposit as a credit note;
  never by the rent invoice's creator.
- `station retail-deposit-return REFERENCE --amount AMOUNT --on DATE`
  — only once the lease is over and its rent is settled.
- `station retail-occupancy --on DATE [--station CODE]` —
  area-weighted occupancy with vacant units named.
- `station retail-rent-roll --on DATE [--expiring-within-days N]` —
  live leases at the day's escalated rent, annualised, with expiries.
- `station retail-arrears --on DATE` — rent invoices past due, oldest
  first, with the deposit held against each lease.
- `station lost-register CATEGORY --description TEXT --station CODE
  --found-on DATE [--service CODE] [--value AMOUNT]`
- `station lost-list [--status STATUS] [--category CATEGORY] [--station CODE]`
- `station lost-show REFERENCE`
- `station lost-claim REFERENCE --claimant NAME --proof TEXT --claimed-on DATE`
- `station lost-decide REFERENCE [--approve] --decided-on DATE
  [--identification TEXT] [--reason TEXT]` — decider differs from the
  person who registered the item; approval needs identification.
- `station lost-dispose REFERENCE --disposed-on DATE --method METHOD
  [--witness NAME]` — only after 90 days' retention; valuables need a
  witness.
- `station lost-due --on DATE`
- `station lost-search CATEGORY [--station CODE]` — public search,
  descriptions never shown.
- `station lost-report --from DATE --to DATE`
- `station assist-request TICKET KIND --passenger NAME --from-station CODE
  --to-station CODE --requested-on DATE [--notes TEXT]` — kinds ramp,
  wheelchair_space, guidance, luggage, boarding; stations must be stops
  on the ticket's leg.
- `station assist-show REFERENCE`
- `station assist-confirm REFERENCE --staff NAME`
- `station assist-complete|assist-cancel|assist-no-show REFERENCE`
- `station assist-list [--date DATE] [--station CODE] [--status STATUS]`
- `station assist-day STATION DATE` — boardings/alightings needing staff.
- `station assist-report --from DATE --to DATE`
- `station assist-pending --on DATE [--within-days N]`
- `station assist-missed REFERENCE --reason TEXT` — confirmed
  assistance the railway failed to meet; compensation at the full net
  ticket price becomes due.
- `station assist-compensation REFERENCE --outcome paid|waived
  [--note TEXT]` — settle it, never by whoever recorded the miss; a
  waiver needs a note.
- `station assist-sla --from DATE --to DATE` — lead-time buckets,
  booked-in-advance and fulfilment percentages, missed count and
  compensation due, paid and waived, by station.

## section

- `section add FROM TO --length-m N [--tracks N] [--max-speed-kmh N] [--electrified]`
- `section list [--station CODE]`

## route

`route ORIGIN DESTINATION` — shortest route by distance, with the minimum
running time implied by section speed limits.

## service

- `service create CODE DATE [--kind passenger|freight|empty]`
- `service stop CODE DATE STATION [--arr HH:MM] [--dep HH:MM] [--day-offset N] [--platform N]`
- `service list [--date DATE] [--status STATUS]`
- `service show CODE DATE`
- `service publish|complete|cancel CODE DATE`
- `service copy CODE DATE NEW_CODE NEW_DATE`
- `service repeat CODE DATE --from DATE --to DATE [--weekdays 0,1,2,3,4]`
- `service pattern-create CODE [--kind passenger|freight|empty]
  [--weekdays 0,1,2,3,4] --valid-from DATE --valid-to DATE` — standing
  weekday timetable for a service code.
- `service pattern-stop CODE STATION [--arr HH:MM] [--dep HH:MM]
  [--day-offset N] [--platform N]` — same structural rules as draft stops.
- `service pattern-show CODE` / `service pattern-list [--status STATUS]`
- `service pattern-activate|pattern-deactivate CODE`
- `service pattern-generate CODE --from DATE --to DATE` — draft services
  for matching weekdays inside validity; existing dates are skipped.
- `service pattern-coverage CODE` — expected dates vs generated, by status.
- `service pattern-clone CODE NEW_CODE --valid-from DATE --valid-to DATE`
- `service conflicts CODE DATE` — platform, section and possession
  conflicts with published services and approved closures that day.
- `service validate CODE DATE` — every structural and conflict problem
  at once; exit 1 when invalid.
- `service conflict-diagnose CODE DATE [--include-drafts]` — every
  clash measured: kind, other service, shared overlap minutes, buffer,
  severity, shared window, plus crew/stock/ticket knock-on warnings;
  exit 1 while conflicts stand.
- `service conflict-proposals CODE DATE [--include-drafts]` — scored
  ways out (retime either way, platform reassignment, crossing-loop
  hold, cancel the lowest-priority service), evaluated on a
  hypothetical timetable and applied to nothing.
- `service conflict-apply CODE DATE PROPOSAL [--include-drafts]` —
  apply one feasible proposal id (e.g. `retime:+17`,
  `platform:BRK:2`, `hold:CRD:+10`, `cancel:FR1`); the proposal is
  re-derived and revalidated inside the write transaction, and a
  stale or infeasible id is refused.
- `service conflict-day DATE [--published-only]` — the whole day's
  clashes with each pair counted once and peak platform demand per
  station against its platform count.
- `service conflict-recurring CODE --from DATE --to DATE` — conflicts
  grouped by clash shape across the code's dated instances, so a
  pattern that collides every time it runs stands out.
- `service publish-check CODE DATE [--strict]` — the conflict-free
  publication gate verdict; `--strict` also counts draft services and
  reports knock-on warnings. Exit 1 while blocked.

## stock

- `stock add CODE --kind locomotive|dmu|emu|coach|wagon --power diesel|electric|none --home STATION [--seats N] [--capacity-kg N] [--max-speed-kmh N]
  [--regenerative] [--length-m N] [--axle-load-tenths-t N]
  [--gauge-mm N] [--height-mm N] [--collector KIND]
  [--supply-voltage-v N] [--max-current-a N] [--rated-power-kw N]` —
  regenerative braking is electric-only; length (default 20 m) is
  what depot road capacity charges. Traction figures (collector
  `pantograph|third_rail_shoe|dual`, supply voltage, current limit,
  rated power) are electric-only and judged by `power check-unit`
  and the capacity board; unstated figures never fit by silence.
- `stock list [--status STATUS]`
- `stock status CODE available|maintenance|failed|withdrawn`
- `stock assign|unassign SERVICE DATE UNIT` — assignment is refused
  on or after an open maintenance due date, or while a major/critical
  defect is open on the unit.
- `stock maintenance-schedule UNIT --kind scheduled|unscheduled --description TEXT --due DATE [--estimate AMOUNT]`
- `stock maintenance-list [--unit UNIT] [--status STATUS]`
- `stock maintenance-start ID [--on DATE]` — starting moves the unit
  to maintenance.
- `stock maintenance-complete ID [--on DATE] [--actual AMOUNT]
  [--parts AMOUNT]` — completing returns the unit to available
  (unless withdrawn meanwhile); parts must not exceed the actual
  cost, and labour and estimate variance are derived, never entered.
- `stock maintenance-cancel ID`
- `stock maintenance-overdue --on DATE`
- `stock maintenance-report --from DATE --to DATE` — by kind and
  status, with mean completion duration, overdue-at-range-end and
  estimate-vs-actual cost variance over priced completions.
- `stock maintenance-costs --from DATE --to DATE` — completed cost
  by unit (estimate, actual, parts, labour, variance), worst
  variance first.
- `stock show CODE`
- `stock maintenance-due --from DATE [--within-days N]` — overdue
  listed separately from upcoming, upcoming counted by home station.
- `stock history CODE [--limit N]` — audit entries for the unit's
  status, formation and maintenance changes, newest first.
- `stock defect-report UNIT --severity minor|major|critical
  --description TEXT` — open major/critical defects block assignment
  and readiness; minor defects are advisory warnings.
- `stock defect-list [--unit UNIT] [--status open|resolved]
  [--severity SEVERITY]`
- `stock defect-resolve ID --resolution TEXT`
- `stock defect-summary --from DATE --to DATE` — by severity and
  status, with the current open blocking count.
- `stock component-install UNIT KIND SERIAL --installed-on DATE
  [--life-km N] [--life-days N]` — serialised part (engine, bogie, brake,
  wheelset, door, hvac, battery) with a mileage and/or calendar life.
- `stock component-remove ID --removed-on DATE`
- `stock component-inspect ID --inspected-on DATE [--extend-days N]`
- `stock component-replace ID SERIAL --on DATE [--life-km N] [--life-days N]`
- `stock component-show ID [--on DATE]` — derived worked kilometres from
  formation services and remaining life.
- `stock component-list [--unit UNIT] [--status STATUS] [--kind KIND] [--on DATE]`
- `stock component-due --on DATE` — overdue and due-soon components.
- `stock component-report --on DATE` — installed by kind and health.
- `stock component-horizon --on DATE [--within-days N]` — calendar-life
  components expiring inside the horizon.
- `stock component-summary UNIT [--on DATE]` — worst health and next expiry.
- `stock defect-stale --on DATE [--min-age-days N]` — open defects
  at least N days old, blocking ones first.

## crew

- `crew add CODE NAME --role driver|conductor|shunter --home STATION`
- `crew list [--role ROLE]`
- `crew qualify CODE STATION`
- `crew assign SERVICE DATE CREW`
- `crew readiness SERVICE DATE`
- `crew unassign SERVICE DATE CREW`
- `crew replace SERVICE DATE OLD_CREW NEW_CREW` — atomic, rule-checked swap.
- `crew duties CODE --from DATE --to DATE` — duties, rest gaps, weekly totals
  (60-hour weekly cap), and unavailability overlapping the range.
- `crew unavailable-add CODE --kind leave|sick|training|other --from DATE --to DATE --reason TEXT`
  — refused when it overlaps another active absence or a rostered duty;
  rostering inside an active absence is refused.
- `crew unavailable-list [--crew CODE] [--status STATUS]`
- `crew unavailable-cancel ID`
- `crew coverage-gaps --from DATE --to DATE` — uncovered required roles on
  draft/published services, with eligible-candidate counts and best fill.
- `crew coverage-candidates SERVICE DATE ROLE` — every member of the role,
  eligible first (home at origin, lightest week, widest rest margin);
  ineligible members carry the rostering rule that refuses them.
- `crew coverage-fill SERVICE DATE ROLE [--crew CODE]` — roster the named
  member or the best candidate into a missing role, rule-checked.
- `crew coverage-auto --from DATE --to DATE` — fill every gap in order,
  re-ranking after each assignment; unfillable gaps report their reason.
- `crew pay-rate-add ROLE --hourly AMOUNT [--overtime-percent N] --from DATE`
  — versioned hourly rate; old duties keep the rate in force on their date.
- `crew pay-rate-list [--role ROLE]`
- `crew payslip-generate CODE --from DATE --to DATE` — draft payslip pricing
  every rostered duty in the period; minutes past 40 hours in an ISO week
  earn the overtime percentage. Only drafts regenerate.
- `crew payslip-show ID` — duty lines with base/overtime split.
- `crew payslip-list [--crew CODE] [--status STATUS]`
- `crew payslip-approve|payslip-pay|payslip-void ID` — approval by someone
  other than the generator.
- `crew payroll-report --from DATE --to DATE` — by role and status.
- `crew cert-grant CODE KIND --issued-on DATE --valid-days N --issuer NAME`
  — kinds medical/traction/route/safety/first_aid; a live certificate of
  the kind blocks a second grant.
- `crew cert-renew ID --renewed-on DATE --valid-days N` — extends from
  the current expiry when renewed early.
- `crew cert-revoke ID --reason TEXT`
- `crew cert-list [--crew CODE] [--kind KIND] [--on DATE]`
- `crew cert-compliance CODE [--on DATE]` — role requirements held/gaps.
- `crew cert-gaps [--on DATE]` — members who may not work their role.
- `crew cert-horizon --on DATE [--within-days N]`
- `crew cert-report [--on DATE]`
- `crew cert-matrix [--on DATE]` — required kinds per role, satisfied counts.
- `crew roster-period-create CODE NAME --from DATE --to DATE
  [--max-duty-min N] [--min-rest-min N] [--weekly-cap-min N]
  [--max-consecutive-days N] [--max-night-duties N]
  [--require-certificates]` — a planning horizon carrying the duty-rule
  limits its dates are judged by; defaults are the railway-wide limits
  (12h duty, 12h rest, 60h week, 6 consecutive days, 3 night duties).
  An expired or revoked required certificate blocks a duty even without
  a period; a certifying period also blocks never-granted certificates.
- `crew roster-period-list [--status STATUS]`
- `crew roster-period-show CODE` — period with template members and
  uncovered-role counts.
- `crew roster-period-publish CODE` — draft -> published.
- `crew roster-period-lock CODE` — published -> locked; a locked period
  freezes assign/unassign/replace and approved swaps inside its dates.
- `crew roster-template-create CODE NAME --role ROLE --pattern DDDD.OO`
  — seven marks, Monday first: D day, N night, O off, . unplanned.
- `crew roster-template-list [--role ROLE]`
- `crew roster-template-assign PERIOD TEMPLATE CREW` — one template per
  member per period, role must match.
- `crew roster-template-adherence PERIOD` — planned pattern against the
  actual roster, mismatches named by date.
- `crew roster-check SERVICE DATE CREW` — dry-run every rostering rule;
  all typed violations at once, exit 1 when ineligible.
- `crew swap-request SERVICE DATE FROM_CREW TO_CREW --reason TEXT` —
  same-role handover request; current violations ride along, the binding
  judgement is revalidation at approval.
- `crew swap-list [--status STATUS] [--crew CODE]`
- `crew swap-approve REFERENCE [--note TEXT]` — decider differs from
  requester; revalidates the incoming member, then swaps atomically.
- `crew swap-reject REFERENCE [--note TEXT]` / `crew swap-cancel REFERENCE`
- `crew fatigue-report --from DATE --to DATE` — transparent fatigue
  score per member (duty hours, night duties, consecutive run, weekly
  excess) with payslip minutes priced in the range.
- `crew escalation-report --from DATE --to DATE --on DATE` — uncovered
  duties ranked critical/high/medium/low by days until the service.

## fare

- `fare add CODE NAME --base AMOUNT --per-zone AMOUNT [--first-percent N] [--non-refundable]`
- `fare list`
- `fare quote FARE ORIGIN DESTINATION [--class standard|first]`

## ticket

- `ticket sell SERVICE DATE FARE ORIGIN DESTINATION [--class standard|first]
  [--bucket CODE]` — the bucket is required once fare buckets exist for
  the class, and the sale draws from that bucket's nested limit.
- `ticket refund REFERENCE`
- `ticket list SERVICE DATE [--status STATUS]`
- `ticket show REFERENCE`
- `ticket check-in REFERENCE` — inside the window from 180 minutes before
  origin departure to 30 minutes after destination arrival.
- `ticket change-class REFERENCE --class standard|first` — sold tickets
  only, before departure. Upgrades charge the full fare difference;
  downgrades refund the difference through the refund ladder (large
  refunds need a second person; non-refundable fares cannot downgrade).
  The net adjustment is reported as `class_change` and counted in revenue.
- `ticket exchange REFERENCE SERVICE DATE` — move a sold ticket to
  another published passenger service for the same leg, fare and
  class, while seats remain. Free 48+ hours before departure on
  refundable fares, otherwise a flat 5.00 fee accumulates on the
  ticket; the original service is remembered. Closes at departure.
- `ticket penalty-issue SERVICE DATE FARE ORIGIN DESTINATION --station CODE
  --reason no_ticket|invalid_ticket|expired_pass|wrong_class|overstay
  --passenger NAME [--class standard|first] [--on DATE]` — priced at the
  greater of a published floor and a multiple of the leg fare, due in
  21 days; one live notice per passenger, service and reason.
- `ticket penalty-list [--status STATUS] [--service CODE]`
- `ticket penalty-show REFERENCE`
- `ticket penalty-appeal REFERENCE --reason TEXT --on DATE` — within
  14 days of issue; payment waits for the decision.
- `ticket penalty-decide REFERENCE --decision upheld|cancelled --on DATE
  [--note TEXT]` — decided by someone other than the issuer; upholding
  extends the due date.
- `ticket penalty-pay REFERENCE --on DATE` — paying after the due date
  adds a 50% late fee; large payments need a second person.
- `ticket penalty-overdue --on DATE` — unpaid notices past due, with the
  late fee payment would now carry.
- `ticket penalty-report --from DATE --to DATE` — by reason and status,
  paid cash and outstanding exposure stated separately. Paid penalties
  join `report revenue-range` as their own stream.
- `ticket waitlist-join SERVICE DATE FARE ORIGIN DESTINATION --passenger NAME
  [--class standard|first] [--expires DATE] [--on DATE]` — queue for a full
  service at today's quoted fare; refused while seats remain, and one live
  entry per passenger, leg and class.
- `ticket waitlist-list [--service CODE] [--date DATE] [--status STATUS]` —
  queue order with positions.
- `ticket waitlist-show REFERENCE` / `ticket waitlist-cancel REFERENCE`
- `ticket waitlist-promote SERVICE DATE --on DATE` — expire stale entries,
  then promote oldest waiting entries into free seats as ordinary tickets.
- `ticket waitlist-expire --on DATE` — expire entries past their expiry date.
- `ticket waitlist-report --from DATE --to DATE` — by status and class, with
  conversion percent and quoted money.
- `ticket group-create SERVICE DATE FARE ORIGIN DESTINATION --organiser NAME
  --name TEXT --seats N [--class standard|first] [--hold-expires DATE]` —
  enquiry priced at today's fare; discount tiers 10+ seats 10%, 20+ 20%,
  50+ 30%.
- `ticket group-member-add|group-member-remove REFERENCE --passenger NAME`
- `ticket group-confirm REFERENCE [--on DATE]` — reserves the block against
  remaining capacity; individual sales see the reservation.
- `ticket group-pay REFERENCE` — every seat named first; issues one ticket
  per member at the discounted total.
- `ticket group-cancel REFERENCE` — paid groups refund member tickets.
- `ticket group-show REFERENCE` / `ticket group-check-in REFERENCE`
- `ticket group-list [--status STATUS] [--service CODE]`
- `ticket group-report --from DATE --to DATE`
- `ticket group-occupancy SERVICE DATE` — individual vs group seat commitment.
- `ticket bike-capacity SERVICE DATE --spaces N` — set bicycle spaces
  for one service date (never below live bookings).
- `ticket bike-spaces SERVICE DATE`
- `ticket bike-reserve TICKET --booked-on DATE [--fee AMOUNT]` — one
  space per ticket; capacity checked against overlapping legs, so a
  space freed mid-journey can be resold.
- `ticket bike-check-in|bike-cancel|bike-no-show|bike-show REFERENCE`
- `ticket bike-summary SERVICE DATE`
- `ticket bike-leg SERVICE DATE ORIGIN DESTINATION` — free spaces on a leg.
- `ticket bike-list [--service CODE] [--date DATE] [--status STATUS]`
- `ticket bike-report --from DATE --to DATE`
- `ticket bike-full --on DATE [--within-days N]`

## inventory

- `inventory set SERVICE DATE [--class standard|first] [--capacity N]
  [--overbook N]` — capacity defaults to formation seats; overbook is
  at most a fifth of capacity, and capacity never drops below seats
  already sold or below an existing bucket limit.
- `inventory show SERVICE DATE [--class standard|first]` — capacity,
  sell-through, load factor, revenue and per-bucket nested remaining.
- `inventory list [--service CODE] [--date DATE] [--status STATUS]`
- `inventory bucket-set SERVICE DATE BUCKET --rank N --limit N
  [--class standard|first]` — rank 1 is the highest fare; limits must
  nest (never rise as rank falls) and stay within capacity plus
  overbook allowance.
- `inventory open|close SERVICE DATE [--class standard|first]` and
  `inventory bucket-open|bucket-close SERVICE DATE BUCKET
  [--class standard|first]` — closed inventory or buckets refuse sales.
- `inventory yield-report --from DATE --to DATE` — per-inventory load
  factor, revenue per available seat, bucket mix and oversold count.
- `inventory denied-board REFERENCE --compensation AMOUNT` — only on
  an oversold service, once per ticket; large compensation needs a
  second person.

## loyalty

- `loyalty enrol CODE NAME --email EMAIL --joined-on DATE`
- `loyalty suspend|reactivate CODE`
- `loyalty earn CODE TICKET --earned-on DATE` — one point per whole
  dollar of net fare, doubled in first class, once per ticket; lots
  expire after a year.
- `loyalty balance CODE [--on DATE]` — live balance, lifetime, tier,
  expiring points and lots.
- `loyalty redeem CODE --points N --redeemed-on DATE` — minimum 100,
  oldest lots first, mints a voucher worth one cent per point.
- `loyalty voucher-apply REFERENCE TICKET --applied-on DATE` — discount
  capped at the ticket's net price; voucher then spent.
- `loyalty voucher-show REFERENCE`
- `loyalty list [--status STATUS] [--on DATE]`
- `loyalty report [--on DATE]` — tiers and outstanding liability.

## catering

- `catering item-add CODE NAME --category drink|food|snack|meal --price AMOUNT`
- `catering item-list [--category CATEGORY] [--active-only]`
- `catering item-deactivate|item-activate CODE`
- `catering item-reprice CODE --price AMOUNT` — placed orders keep
  their frozen line prices.
- `catering order-place TICKET --placed-on DATE` — not after the
  service date, never for a refunded ticket.
- `catering line-add REFERENCE CODE [--qty N]` / `line-remove REFERENCE CODE`
  — lines change only while the order is placed; repeats merge.
- `catering order-prepare|order-deliver|order-cancel|order-show REFERENCE`
- `catering order-list [--service CODE] [--date DATE] [--status STATUS]`
- `catering manifest SERVICE DATE` — trolley load by item.
- `catering report --from DATE --to DATE`
- `catering popular [--limit N] [--on DATE]`

## pass

- `pass sell FARE ORIGIN DESTINATION --from DATE --days 7|30|90 [--class standard|first]`
  — priced at 8/24/60 single fares respectively.
- `pass show REFERENCE`
- `pass list [--status STATUS] [--valid-on DATE]`
- `pass validate REFERENCE ORIGIN DESTINATION --on DATE` — exit 1 with
  reasons when the pass does not cover the journey.
- `pass refund REFERENCE` — pro-rata by unused travel days, 10% fee
  once started; frozen days in the future do not count as unused.
- `pass freeze REFERENCE --from DATE --days N --reason TEXT` — frozen
  days do not cover travel and the end date shifts by the frozen
  length; freezes may not overlap or exceed the travel days bought.
- `pass freezes REFERENCE`
- `pass extend REFERENCE --days 7|30|90` — priced at the same season
  multiple as a new pass for that period; expired passes cannot extend.
- `pass report --from DATE --to DATE` — passes starting in the range
  by class, with extension money, refunds and frozen days apart.

## inspection

- `inspection shift-plan INSPECTOR --start HH:MM --end HH:MM
  (--service CODE --date DATE | --station CODE --on DATE)
  [--kind onboard|station|gateline] [--note TEXT]` — the inspector is a
  conductor with current role certificates on the shift date, qualified
  at the starting station; onboard shifts work one published passenger
  service, station/gateline shifts one station, 15 minutes to 12 hours,
  and one inspector cannot hold overlapping shifts.
- `inspection shift-list [--status STATUS] [--inspector CODE] [--on DATE]
  [--station CODE] [--service CODE]`
- `inspection shift-show REFERENCE` — the shift with its checks and counts.
- `inspection shift-start|shift-complete|shift-cancel REFERENCE` — checks
  need an active shift; a shift with recorded checks cannot be cancelled.
- `inspection check-record SHIFT --passenger NAME
  --result valid|invalid|no_ticket [--outcome warning|penalty|prosecution]
  [--reason no_ticket|invalid_ticket|expired_pass|wrong_class|overstay]
  [--ticket REFERENCE | --pass REFERENCE --origin CODE --destination CODE]
  [--station CODE] [--fare CODE] [--service CODE --date DATE]
  [--class standard|first] [--detail TEXT]` — a valid check names the
  ticket or pass seen and it must cover the journey; an invalid check
  ends in a warning, a penalty notice issued in the same transaction
  (fare and leg required; a station shift also names the service), or
  prosecution. One check per passenger per shift. A warning is refused
  with two offences in the prior 180 days and prosecution needs a prior
  offence; a penalty cancelled on appeal stops counting as an offence.
- `inspection check-list [--shift REFERENCE] [--passenger NAME]
  [--result RESULT] [--outcome OUTCOME]`
- `inspection check-show REFERENCE`
- `inspection repeat --from DATE --to DATE [--min-offences N]` — repeat
  offenders with warnings, penalties, prosecutions, paid and outstanding
  penalty money; appeal-cancelled penalties excluded.
- `inspection fault-report STATION DEVICE --kind validator|gate|handheld
  --fault TEXT --on DATE [--shift REFERENCE]` — one open fault per device;
  a shift-linked fault is reported on the shift date at its station.
- `inspection fault-list [--status STATUS] [--station CODE]`
- `inspection fault-repair REFERENCE --on DATE [--note TEXT]`
- `inspection board --on DATE` — the day's shifts with checks, invalid
  counts and penalties per shift, plus open device faults with their age;
  exit 1 while a fault stands open.
- `inspection report --from DATE --to DATE` — published passenger services
  inspected (a check recorded against a shift working the service),
  coverage percent and uncovered services, invalid rate, penalty
  recovery (paid over standing notices, appeal-cancelled counted apart),
  repeat offenders, per-inspector and per-station checks, device faults.

## freight

- `freight book SERVICE DATE ORIGIN DESTINATION --commodity TEXT --weight-kg N --rate-per-kg AMOUNT`
- `freight load|depart|cancel REFERENCE [--note TEXT]` — moves are
  refused when the service state makes them impossible (for example
  departing on a draft or loading onto a completed service).
- `freight deliver REFERENCE --received-by NAME --proof TEXT
  [--on DATE] [--note TEXT]` — proof of receipt is required; storage
  past two free days after the service date is charged as demurrage
  per started day per tonne, rounded up.
- `freight show REFERENCE`
- `freight events REFERENCE` — booking, amendment and transition history.
- `freight amend REFERENCE --weight-kg N [--note TEXT]` — booked only;
  reprices at the original rate and rechecks formation capacity.
- `freight split REFERENCE --weight-kg N [--note TEXT]` — booked only;
  both parts keep service, leg, commodity and rate, total weight and
  price are conserved, and both histories record the split.
- `freight merge REFERENCE OTHER_REFERENCE [--note TEXT]` — booked only,
  identical service/leg/commodity/rate required; the absorbed
  consignment is cancelled with the merge on its history, never deleted.
- `freight report --from DATE --to DATE` — by commodity and status;
  revenue excludes cancelled consignments, demurrage stated apart.
- `freight list SERVICE DATE [--status STATUS]`
- `freight customer-add CODE NAME --credit-limit AMOUNT [--terms-days N]`
- `freight customer-list [--status STATUS]`
- `freight customer-suspend|customer-reactivate CODE`
- `freight invoice-create CUSTOMER REFERENCE...` — draft over delivered,
  not-yet-invoiced consignments at their frozen totals.
- `freight invoice-issue REFERENCE [--on DATE]` — within the customer's
  credit limit; due date follows their terms.
- `freight invoice-show REFERENCE` — lines, payments and credit notes.
- `freight invoice-list [--customer CODE] [--status STATUS]`
- `freight invoice-void REFERENCE --reason TEXT` — unpaid only, second
  person for issued invoices; releases consignments to re-invoice.
- `freight invoice-pay REFERENCE --amount AMOUNT [--method cash|card|
  bank_transfer] [--on DATE]` — part payments allowed, overpayment refused.
- `freight invoice-credit REFERENCE --amount AMOUNT --reason TEXT [--on DATE]`
  — never by the invoice creator, never beyond the balance.
- `freight invoice-overdue --on DATE`
- `freight customer-statement CUSTOMER --from DATE --to DATE`
- `freight invoice-report --from DATE --to DATE`
- `freight invoice-aging --on DATE` — open balances in current, 1-30,
  31-60, 61-90 and over-90-days-overdue buckets.
- `freight terminal-add CODE STATION NAME --capacity-kg N
  [--handling-fee AMOUNT] [--dwell-fee AMOUNT]` — one terminal per
  station; capacity is handling kg per day, fees are per tonne and
  per tonne-day of dwell.
- `freight terminal-list [--status STATUS]`
- `freight terminal-close|terminal-reopen CODE`
- `freight section-capacity ORIGIN DESTINATION --capacity-kg N` —
  daily freight kg a section carries for flow routing; zero closes
  it to flows.
- `freight flow-plan ORIGIN DESTINATION --commodity TEXT
  --weight-kg N --rate-per-tonne-km AMOUNT --on DATE
  [--hazard CLASS] [--customer CODE]` — routes leg by leg over
  sections, avoiding approved possessions and sections out of daily
  capacity that day; price is tonne-kilometres plus handling at
  every active terminal touched. Hazard classes: none, flammable,
  corrosive, toxic, explosive.
- `freight flow-list [--status STATUS] [--on DATE]`
- `freight flow-show REFERENCE` — legs, events, dwell, billable total.
- `freight flow-reroute REFERENCE [--note TEXT]` — replans a routed
  flow around possessions and full sections and reprices it.
- `freight flow-depart|flow-arrive|flow-deliver|flow-cancel
  REFERENCE [--note TEXT]`
- `freight flow-hub-arrive|flow-hub-depart REFERENCE TERMINAL
  --on DATE [--note TEXT]` — dwell past the first free day charges
  per tonne-day at that terminal.
- `freight flow-invoice REFERENCE` — draft invoice for a delivered
  flow at price plus handling plus dwell, billed to its customer.
- `freight flow-report --from DATE --to DATE` — tonnage and revenue
  by terminal corridor, hub handling against daily capacity, and
  bottleneck sections against their daily freight capacity.
- `freight load-create ORIGIN DESTINATION --on DATE --capacity-kg N`
  — open a wagonload consolidation for one corridor and day.
- `freight load-add REFERENCE FLOW` — consolidate a routed flow;
  capacity and dangerous-goods segregation are enforced.
- `freight load-seal|load-depart|load-cancel|load-show REFERENCE` —
  departing a load moves every member flow to in transit.
- `freight load-list [--status STATUS]`

## possession

- `possession propose FROM TO DATE --start HH:MM --end HH:MM --reason TEXT`
- `possession approve|activate|complete|cancel|show|conflicts ID`
  — approval is refused while a high-residual safety hazard on the
  section or either end station lacks an approved risk assessment
  covering it for this possession (`safety_hazard_blocking`).
- `possession propose-series FROM TO --from DATE --to DATE [--weekdays 0,1,2] --start HH:MM --end HH:MM --reason TEXT`
  — atomic: one clashing occurrence refuses the whole series.
- `possession impact ID` — draft/published services traversing during
  the window, with tickets sold, freight booked, crew rostered and
  units formed on them; exit 1 when services are affected.
- `possession list [--date DATE] [--status STATUS]`
- `possession cost-estimate ID --category labour|materials|plant|compensation|other --amount AMOUNT`
  — one live draft per category.
- `possession cost-approve ESTIMATE_ID` — approved by someone other than
  the estimate's creator; supersedes the category's previous budget.
- `possession cost-record ID --category CATEGORY --amount AMOUNT
  --description TEXT [--on DATE]` — actuals need an approved estimate
  for the category and may not exceed 120% of it; re-estimate first.
- `possession cost-list ID` — estimates and recorded entries.
- `possession cost-summary ID` — estimate vs actual by category with
  derived variance and overrun categories named.
- `possession cost-report --from DATE --to DATE` — approved estimates
  and actuals by category over the possession dates in range.
  `possession impact` also states the approved estimate and actuals.

## incident

- `incident report SERVICE DATE --category CATEGORY --severity SEVERITY --delay-min N --description TEXT [--at-station CODE]`
- `incident investigate|resolve|show|propagation ID` — resolving is
  refused while follow-up actions are still open.
- `incident list [--status STATUS] [--service CODE]`
- `incident action-add ID --title TEXT --owner NAME --due DATE`
- `incident actions ID [--status STATUS]`
- `incident action-done|action-cancel ACTION_ID`
- `incident overdue --on DATE` — open actions past due, oldest first.
- `incident summary --from DATE --to DATE` — by category, severity
  and status, with delay, open-action and compensation-claim counts.
- `incident review-open INCIDENT_ID` — open the one root-cause review an
  incident may have (investigating or resolved incidents only).
- `incident review-findings REVIEW_ID --root-cause-category equipment|
  infrastructure|human_factors|process|external|undetermined
  --root-cause TEXT [--contributing-factors TEXT] --lessons TEXT`
- `incident review-submit REVIEW_ID` / `incident review-show REVIEW_ID`
- `incident review-decide REVIEW_ID --decision approved|returned [--note TEXT]`
  — decided by someone other than the submitter; returning needs a note.
  A critical incident cannot resolve until its review is approved.
- `incident review-list [--status STATUS] [--root-cause-category CATEGORY]`
- `incident review-queue` — major/critical incidents without an approved
  review, critical first.
- `incident recurrence --from DATE --to DATE` — approved root causes by
  category with delay totals and recurring causes flagged.
- `incident claim-file ID TICKET_REFERENCE` — delay compensation on
  the published ladder: 30+ minutes pays 25% of net paid, 60+ pays
  50%, 120+ pays 100%. One live claim per ticket, same service only.
- `incident claim-list [--incident ID] [--status STATUS]`
- `incident claim-approve|claim-reject|claim-pay CLAIM_ID [--note TEXT]`
  — large amounts need a second person at approval and again at payment.
- `incident claim-report --from DATE --to DATE` — filed exposure,
  approved commitment and paid cash stated separately.

## safety

- `safety hazard-add --title TEXT --category infrastructure|operations|
  rolling_stock|level_crossing|station|weather|human_factors|other
  --scope station|section|network [--station CODE]
  [--section-from CODE --section-to CODE] --likelihood 1-5
  --severity 1-5 [--controls TEXT] [--residual-likelihood 1-5]
  [--residual-severity 1-5] --owner NAME --review-due DATE` — residual
  defaults to the uncontrolled score and may not exceed it.
- `safety hazard-list --on DATE [--status STATUS] [--scope SCOPE]
  [--category CATEGORY] [--station CODE]` — worst residual first,
  expired reviews flagged.
- `safety hazard-show REFERENCE`
- `safety hazard-mitigate REFERENCE --controls TEXT
  --residual-likelihood 1-5 --residual-severity 1-5` — must lower the
  residual score.
- `safety hazard-review REFERENCE --on DATE --next-review DATE`
- `safety hazard-close REFERENCE` — refused while safety actions
  against it are open. `safety hazard-reopen REFERENCE --review-due DATE`
- `safety action-add --title TEXT --owner NAME --due DATE
  [--hazard REFERENCE] [--incident ID] [--review ID]` — at least one
  link is required.
- `safety action-list [--status STATUS] [--hazard REFERENCE]
  [--owner NAME]`
- `safety action-done|action-cancel REFERENCE`
- `safety overdue --on DATE` — open actions past due with derived
  escalation: supervisor to 7 days, manager to 30, executive beyond.
- `safety assessment-create --kind possession|service_change
  --title TEXT --hazard REFERENCE [--hazard REFERENCE ...]
  [--possession ID] [--description TEXT] [--controls TEXT]
  --residual-likelihood 1-5 --residual-severity 1-5`
- `safety assessment-submit REFERENCE` / `safety assessment-show REFERENCE`
- `safety assessment-decide REFERENCE --decision approved|refused
  [--note TEXT]` — decided by someone other than the author; extreme
  residual risk cannot be approved; refusal needs a note.
- `safety assessment-list [--status STATUS] [--kind KIND]
  [--possession ID]`
- `safety report --from DATE --to DATE --on DATE` — open hazards by
  residual band, overdue actions by escalation, expired reviews,
  assessments by status and incidents per 100,000 service-kilometres;
  exit 1 while overdue actions or extreme hazards stand.

## complaint
- `complaint file --channel station|phone|email|online|onboard|letter --category
  delay|cancellation|crowding|cleanliness|staff|accessibility|ticketing|facilities|safety|other
  --severity low|standard|high|critical --name TEXT --contact TEXT --summary TEXT --on DATE
  [--detail TEXT] [--ticket REFERENCE] [--service CODE --date DATE] [--station CODE] [--incident ID]
  [--member CODE]` — at least one link (ticket, service, station or incident) is required; a ticket
  or incident link fixes the service and a contradicting service is refused, as is a second open
  complaint from the same contact in the same category on one ticket. Severity freezes the SLA
  clocks: first response / resolution in days are critical 1/3, high 1/7, standard 3/14, low 5/28.
- `complaint show REFERENCE` — the complaint with its notes.
- `complaint notes REFERENCE`
- `complaint list [--status STATUS] [--category CATEGORY] [--station CODE] [--assignee NAME]
  [--severity SEVERITY]` — soonest resolution due first.
- `complaint triage REFERENCE --assign NAME --on DATE [--severity SEVERITY]` — assigns the owner;
  severity may only rise, tightening both clocks.
- `complaint investigate REFERENCE --on DATE`
- `complaint note REFERENCE --note TEXT --on DATE [--kind investigation|response|internal]` —
  append-only; a response note stamps the first response. Closed or resolved complaints take no
  notes.
- `complaint resolve REFERENCE --outcome apology|explanation|refund|voucher|compensation --on DATE
  [--amount MONEY] [--note TEXT] [--root-cause-category CATEGORY] [--root-cause TEXT]` —
  apology/explanation carry no money; a refund is capped at the linked ticket's net paid less
  earlier complaint refunds on it; a voucher mints a loyalty voucher for the linked active member;
  compensation must equal the delay-ladder amount for the linked incident and ticket and creates the
  approved claim (`incident claim-pay` settles it), refused if a live claim exists. Payouts over
  50.00 need a resolver who is neither filer nor assignee. Safety and critical complaints need a
  root-cause tag.
- `complaint close REFERENCE --on DATE`
- `complaint reopen REFERENCE --reason TEXT --on DATE` — within 28 days of resolution and only when
  no payout was made; restarts the resolution clock and clears the outcome.
- `complaint escalate --on DATE` — open complaints past either clock rise one escalation level (cap
  three, once a day); exit 1 while anyone escalated.
- `complaint sla --on DATE` — open complaints against their clocks, worst breach first; exit 1 while
  any clock is breached.
- `complaint report --from DATE --to DATE` — volume by category, station, channel, severity and
  status, first-response and resolution SLA attainment, payouts by outcome, repeat complainants,
  reopened and escalated counts, root-cause counts.

## energy

Quantities are decimals with at most three places, stored as integer
milli-units (milli-kWh, milli-litres); money is USD cents.

- `energy rate-list` — expected consumption per service-km, price per
  unit and carbon grams per unit for electric and diesel traction.
- `energy rate-set KIND --expected-per-km QTY --price-cents N
  --carbon-grams N` — reprices future consumption records only;
  recorded cost and carbon stay frozen.
- `energy meter-add CODE --kind section|unit --installed DATE
  [--section-from CODE --section-to CODE] [--unit CODE]` — one active
  meter per section or unit; section meters need an electrified
  section, unit meters an electric unit.
- `energy meter-list [--status STATUS]`, `energy meter-retire CODE` —
  retiring frees the section or unit for a replacement meter.
- `energy reading-add CODE --on DATE --kwh QTY
  [--regenerated-kwh QTY]` — cumulative counters; a reading that
  would move either counter backwards against a neighbour, repeat a
  date, or predate installation is refused.
- `energy reading-list CODE`
- `energy meter-usage CODE --from DATE --to DATE` — net kWh between
  the readings bracketing the range, priced and carbon-costed at the
  electric rate; refused without both brackets.
- `energy consumption-record SERVICE DATE --unit CODE --quantity QTY
  [--regenerated QTY]` — the unit must be in the service formation;
  quantity is kWh for electric units and litres for diesel.
  Regenerated credit needs a unit fitted with regenerative braking
  (`stock add --regenerative`) and may not exceed gross consumption.
  Expected quantity, variance, cost and carbon are frozen on the
  record.
- `energy consumption-list [--service CODE] [--unit CODE]`
- `energy report --from DATE --to DATE` — consumption, cost and
  carbon allocated by service, by corridor (first-to-last stop) and
  by power kind, with variance against expectation and cost per
  service-kilometre.
- `energy depot-add CODE --station CODE --name TEXT
  --capacity-litres QTY [--reorder-litres QTY]`
- `energy depot-list [--status STATUS]`, `energy depot-close CODE` —
  a depot still holding fuel cannot close.
- `energy fuel-deliver CODE --litres QTY --price-cents N --on DATE` —
  refused if it would overflow the depot capacity.
- `energy fuel-issue CODE --unit CODE --litres QTY --on DATE` —
  diesel units only, never more than the stock on hand, valued at
  the depot weighted-average cost.
- `energy fuel-stock` — derived level, book value, percent full and
  reorder alerts per depot.
- `energy fuel-movements [--depot CODE] [--kind delivery|issue]`

## disruption

- `disruption declare --cause CAUSE --severity minor|major|severe
  --title TEXT --on DATE --at HH:MM [--station CODE]
  [--section-from CODE --section-to CODE] [--expected-end HH:MM]` —
  causes: signal_failure, track_defect, stock_failure, crew_shortage,
  weather, trespass, level_crossing, power_failure, other. One live
  disruption per cause at one location.
- `disruption activate|show|summary|eligibility REFERENCE` — summary
  gives duration, services affected and the alteration mix; eligibility
  prices delay-ladder compensation on cancelled/retimed services.
- `disruption resolve REFERENCE --on DATE --at HH:MM` — stamps the end
  (never before declaration) and withdraws planned alterations.
- `disruption cancel REFERENCE` — only before activation.
- `disruption list [--status STATUS] [--cause CAUSE]
  [--severity SEVERITY] [--date DATE]`
- `disruption affected REFERENCE [--date DATE]` — published services
  touching the location, flagging ones already altered.
- `disruption alter REFERENCE SERVICE DATE --kind
  cancel|short_turn|divert|retime [--at-station CODE] [--via CODE]
  [--delay-min N] [--note TEXT]` — published, affected services only;
  one live alteration per dated service; retimes are checked against
  approved possessions.
- `disruption alterations [--disruption REFERENCE] [--service CODE]
  [--status STATUS]`
- `disruption alteration-apply|alteration-withdraw|alteration-show
  REFERENCE` — applying a cancellation cancels the service itself.
- `disruption notice REFERENCE --channel station|onboard|online
  --message TEXT --on DATE --at HH:MM [--station CODE]`
- `disruption notices REFERENCE [--status STATUS]`
- `disruption notice-withdraw REFERENCE`
- `disruption board STATION --on DATE` — live notices for a station.
- `disruption report --from DATE --to DATE` — by cause, severity and
  status, with resolved durations and cancellation counts.

## journey

- `journey ORIGIN DESTINATION DATE [--after HH:MM] [--max-changes 0|1]
  [--min-connection N] [--limit N]` — direct and one-change itineraries
  on published passenger services, earliest arrival first; a change is
  only offered when the connection respects the minimum connection
  time. Exit 1 when the list is truncated by the limit.

## depot

- `depot add CODE --station CODE --name TEXT`
- `depot list [--status active|closed] [--station CODE]`
- `depot show CODE` — the depot with its roads.
- `depot close CODE` — refused while units are stabled or shunt moves live.
- `depot road-add DEPOT CODE --kind stabling|maintenance|reception|wash|fuel
  --length-m N [--electrified]`
- `depot road-list DEPOT [--status open|closed]`
- `depot road-close|road-open DEPOT CODE` — closing needs an empty road.
- `depot stable DEPOT ROAD UNIT --on DATE --at HH:MM
  [--planned-out-on DATE --planned-out-at HH:MM] [--service CODE --date DATE]`
  — one live allocation per unit, length capacity per road, electric units
  need electrified roads; an arrival service ends at the depot station with
  the unit in its formation, and no other booked service may fall inside
  the stabling window.
- `depot stable-formation DEPOT ROAD SERVICE DATE --at HH:MM
  [--planned-out-on DATE --planned-out-at HH:MM]` — every unit of the
  arriving service together on one road, atomically.
- `depot depart REFERENCE --on DATE --at HH:MM [--service CODE --date DATE]`
  — a departure service starts at the depot station with the unit formed.
- `depot depart-formation DEPOT SERVICE DATE --at HH:MM` — the whole
  formation off its one road together.
- `depot stabling-list [--depot CODE] [--road CODE] [--unit CODE]
  [--status stabled|departed]`
- `depot shunt-plan DEPOT UNIT --from-road CODE --to-road CODE --on DATE
  --start HH:MM --end HH:MM --driver CODE --shunter CODE [--reason TEXT]`
  — 5 to 240 minutes; driver and shunter qualified at the depot station;
  conflicting live moves on either road, the unit or the crew refused;
  destination capacity and electrification checked.
- `depot shunt-list [--depot CODE] [--status STATUS] [--on DATE] [--unit CODE]`
- `depot shunt-authorise|shunt-complete|shunt-cancel REFERENCE` — planned to
  authorised (a second person) to completed, when the allocation changes
  road; capacity is rechecked at completion.
- `depot report [--depot CODE] [--on DATE]` — occupancy per road and depot,
  stabled units with maintenance due within seven days, and a seven-day
  capacity forecast from planned departures; exit 1 while overdue
  maintenance is stabled or a depot is full.

## asset

- `asset add CODE --kind rail|sleeper|ballast|signalling|points|level_crossing|bridge|tunnel|overhead_line
  --name TEXT --installed DATE [--station CODE | --section-from CODE --section-to CODE]
  [--condition good|fair|poor|critical] [--life-years N] [--renewed-on DATE]
  [--renewal-cost AMOUNT] [--interval-days N]` — exactly one station or section;
  life and inspection interval default by kind.
- `asset list [--kind KIND] [--status active|retired] [--condition GRADE]
  [--station CODE] [--section-from CODE --section-to CODE] [--on DATE]` — worst
  condition first, with remaining life and inspection-overdue flags as of the date.
- `asset show CODE [--on DATE]` — the asset with recent inspections, open work
  orders and speed restrictions.
- `asset renew CODE --on DATE [--condition GRADE] [--renewal-cost AMOUNT]` —
  life restarts from the renewal date.
- `asset retire CODE` — refused while work orders or restrictions are live.
- `asset inspect CODE --on DATE --inspector NAME --condition GRADE
  [--severity none|minor|major|critical] [--findings TEXT] [--owner NAME]
  [--restrict-kmh N] [--restrict-days N] [--section-from CODE --section-to CODE]`
  — restates condition; major/critical findings raise a work order, critical
  also a safety hazard and action; a restriction needs poor condition or a
  serious finding.
- `asset inspections [--asset CODE] [--severity SEVERITY]`
- `asset work-add CODE --title TEXT --severity minor|major|critical --due DATE
  [--estimate AMOUNT] [--hazard REFERENCE]`
- `asset work-list [--asset CODE] [--status STATUS] [--possession ID]`
- `asset work-plan REFERENCE --possession ID` — the possession must close the
  asset's section or touch its station, and not be completed or cancelled.
- `asset work-complete REFERENCE --on DATE [--note TEXT] [--renew]
  [--condition GRADE]` — `--renew` renews the asset on completion.
- `asset work-cancel REFERENCE [--note TEXT]`
- `asset restrict CODE --limit-kmh N --on DATE --expires DATE --reason TEXT
  [--section-from CODE --section-to CODE]` — below line speed, justified by
  poor/critical condition or a serious finding on record.
- `asset restrictions [--status active|lifted] [--section-from CODE
  --section-to CODE] [--on DATE]` — `--on` keeps only restrictions in force.
- `asset restriction-lift REFERENCE --on DATE [--note TEXT]` — a second person.
- `asset speed FROM TO --on DATE` — line speed as slowed by restrictions in force.
- `asset inspection-plan --on DATE [--horizon-days N]` — overdue and due soon.
- `asset renewal-plan --on DATE [--horizon-days N]` — past-life and expiring
  assets ranked by risk, with estimated renewal cost by kind.

## signal

- `signal add CODE --kind colour_light|semaphore|cab_zone --name TEXT
  --installed DATE [--station CODE | --section-from CODE --section-to CODE]
  [--asset CODE] [--direction up|down|bidirectional] [--position-m N]
  [--aspects N] [--sighting-m N] [--overlap-m N] [--protection-level 0-3]
  [--interval-days N]` — exactly one station or section; sighting must give
  eight seconds at line speed (cab zones need none but require level 2+);
  the overlap must fit inside the section; a linked asset must be live
  signalling kit at the same place.
- `signal list [--kind KIND] [--status active|retired] [--station CODE]
  [--section-from CODE --section-to CODE] [--on DATE]` — open failures
  first, with inspection-overdue flags as of the date.
- `signal show CODE [--on DATE]` — the signal with failures and routes.
- `signal inspect CODE --on DATE --inspector NAME [--condition GRADE]
  [--severity SEVERITY] [--findings TEXT]` — a linked asset records an
  asset inspection (findings, work orders, hazards); otherwise the
  signal's own inspection clock restarts.
- `signal retire CODE` — refused with an open failure or a set route.
- `signal failure-report CODE --mode dark|aspect_failure|intermittent|
  track_circuit|power|wrong_side --severity minor|major|critical
  --description TEXT --on DATE --at HH:MM` — wrong-side is always
  critical, dark at least major; one open failure per mode.
- `signal failure-restore REFERENCE --on DATE --at HH:MM [--note TEXT]`
  — outage duration is derived from report to restoration.
- `signal failures [--signal CODE] [--status open|restored] [--mode MODE]`
- `signal route-set FROM TO --on DATE --start HH:MM --end HH:MM
  [--service CODE --service-date DATE]` — both signals on one section,
  facing compatibly; a set route, an approved possession or an open
  failure on the section conflicts unless degraded working covers it.
- `signal route-release|route-cancel REFERENCE`
- `signal routes [--status set|released|cancelled] [--on DATE]
  [--section-from CODE --section-to CODE]`
- `signal degraded-authorise FROM TO --kind pilotman|single_line
  --on DATE --start HH:MM --end HH:MM --pilotman NAME
  --requested-by NAME --reason TEXT [--failure REFERENCE]` — pilotman
  for single track, single-line for multi-track; authorised by a second
  person against an open failure or a closing possession; one
  authorisation covers a section at a time.
- `signal degraded-complete REFERENCE [--end HH:MM]` — states when
  working actually ended; minutes are derived.
- `signal degraded-cancel REFERENCE`
- `signal degraded-list [--status active|completed|cancelled] [--on DATE]
  [--section-from CODE --section-to CODE]`
- `signal protection-fit UNIT --system none|aws|tpws|etcs
  --fitted DATE [--expires DATE]` — powered units only; a fitted system
  needs a certification expiry, checked on the service date when stock
  is assigned and when the service is published.
- `signal protection-list [--system SYSTEM]` — every powered unit,
  unfitted included. `signal protection-show UNIT`
- `signal protection-check SERVICE DATE --unit UNIT` — the unit's level
  against the highest level signals on the route demand.
- `signal spad-record CODE SERVICE DATE --at HH:MM --description TEXT
  [--overshoot-m N] [--driver CODE] [--incident ID]` — the signal must
  be on the service's route; a linked incident must be a signal
  incident on that service; one SPAD per signal and service.
- `signal spad-list [--signal CODE] [--from DATE] [--to DATE]`
- `signal report --from DATE --to DATE` — failures by place, degraded
  minutes, SPAD count, protection coverage and overdue inspections;
  exit 1 while a critical failure is open or an inspection is overdue.
- `signal inspection-plan --on DATE [--horizon-days N]` — overdue and
  upcoming signal inspections, worst first.
- `signal route-conflicts FROM TO --on DATE --start HH:MM --end HH:MM`
  — read-only preview of whether a route could be set then.
- `signal protection-expiry --on DATE [--horizon-days N]` — expired
  and expiring protection certifications.
- `signal failure-history CODE` — failure counts by mode and outage
  durations for one signal.
- `signal reliability --from DATE --to DATE` — per-signal failures,
  outage minutes, availability and weighted severity score, worst
  first; open outages count to the end of the range; exit 1 while
  a critical failure is open.
- `signal mode-pareto --from DATE --to DATE` — failure modes by
  share and cumulative share, with the vital few named.
- `signal place-reliability --from DATE --to DATE` — failures,
  degraded minutes and SPADs collected per section or station.
- `signal degraded-summary --from DATE --to DATE` — degraded
  working planned against actual minutes, by kind, section and
  pilotman; cancelled authorisations count in neither.
- `signal spad-summary --from DATE --to DATE` — SPADs by signal,
  driver and overshoot band, with repeat signals and drivers.
- `signal monthly-trend --from DATE --to DATE` — month-by-month
  failures, outage, degraded minutes and SPADs, quiet months
  included, with a direction of travel.
- `signal route-utilisation --from DATE --to DATE` — interlocking
  route minutes by section and status, busiest section and peak
  day.
- `signal inventory --on DATE` — the register counted by kind,
  direction, place, protection level and aspects, with overdue
  inspections; exit 1 while any inspection is overdue.
- `signal inspection-forecast --on DATE [--horizon-days N]` —
  signal inspections bucketed by how soon they fall due.
- `signal protection-coverage --on DATE` — powered-fleet coverage
  against the highest level active signals demand, naming every
  shortfall and its reasons; exit 1 while any unit falls short.
- `signal expiry-forecast --on DATE` — protection certifications
  bucketed by time left to run, out to a year and beyond.
- `signal service-coverage --on DATE` — one day's services against
  their route's protection demand; unformed services are named,
  uncovered formed services exit 1.
- `signal coverage-report --on DATE` — inventory, protection and
  service coverage in one dated headline answer.
- `signal severity-summary --from DATE --to DATE` — failures by
  severity with weighted share of the risk each carried.
- `signal restoration-summary --from DATE --to DATE` — median and
  upper-quartile restoration times, slowest failure named; open
  failures counted separately, never averaged in.
- `signal demand-map --on DATE` — highest protection level demanded
  by each section and station.
- `signal level-matrix --on DATE` — signals demanding and units
  carrying each protection level, certified supply against demand.

## weather

- `weather forecast|observe --phenomenon wind|rain|snow|ice|heat|fog|leaf_fall|flood
  --severity minor|major|critical --on DATE --start HH:MM --end HH:MM
  (--station CODE | --section-from CODE --section-to CODE) [--source TEXT]
  [--temp-tenths-c N] [--wind-kmh N] [--gust-kmh N] [--precip-tenths-mm N]
  [--snow-cm N] [--visibility-m N] [--adhesion-risk N]` — each phenomenon
  carries its defining measurement (gust, visibility, adhesion risk,
  temperature, precipitation) and incoherent readings are refused. A
  forecast may add `--supersedes REFERENCE` to replace an active forecast
  of the same phenomenon at the same place. Every reading is assessed:
  the answer names the speed limit the weather warrants, or a closure.
- `weather readings [--kind forecast|observed] [--phenomenon KIND]
  [--severity LEVEL] [--status active|superseded|withdrawn] [--on DATE]
  [--station CODE] [--section-from CODE --section-to CODE]`
- `weather reading-show REFERENCE` — the reading with its restrictions
  and treatment runs. `weather assess REFERENCE` — the reading and its
  threshold assessment alone.
- `weather reading-withdraw REFERENCE --note TEXT` — a second person;
  refused while a restriction from the reading is still active.
- `weather restrict REFERENCE --on DATE --at HH:MM --expires-on DATE
  --expires-at HH:MM --reason TEXT (--limit-kmh N | --closure)
  [--section-from CODE --section-to CODE] [--declare-disruption]
  [--propose-possession]` — never looser than the reading warrants,
  never a mere restriction where closure is warranted, at most 72
  hours. A closure may declare (or link) its weather disruption and
  propose the inspection possession.
- `weather lift REFERENCE --on DATE --at HH:MM [--note TEXT]
  [--resolve-disruption]` — a second person, never the imposer.
- `weather restrictions [--status active|lifted] [--kind restriction|closure]
  [--phenomenon KIND] [--section-from CODE --section-to CODE]
  [--on DATE --at HH:MM]` — closures first; `--on` keeps only those in force.
- `weather effective FROM TO --on DATE [--at HH:MM]` — line speed as
  slowed by asset restrictions, weather restrictions and any seasonal
  cap together; exit 1 while the section is closed.
- `weather impact FROM TO --on DATE --start HH:MM --end HH:MM
  [--limit-kmh N | --closure]` — published services the limit would
  catch, extra minutes and slack per leg; without a limit the
  effective limit is judged. Exit 1 on a timetable conflict.
- `weather treatment-plan FROM TO --kind sanding|railhead_treatment|de_icing|snow_clearing|leaf_clearing
  --on DATE --start HH:MM --end HH:MM --unit CODE --driver CODE
  [--reading REFERENCE] [--note TEXT]` — an available powered unit and
  a driver qualified for both ends, clear of formed services, rostered
  duties, approved possessions and weather closures.
- `weather treatment-authorise|treatment-cancel REFERENCE` —
  authorisation is a second person and re-checks every commitment.
- `weather treatment-complete REFERENCE --end HH:MM [--sand-kg N]
  [--note TEXT]` — sanding kinds record the sand laid.
- `weather treatments [--status planned|authorised|completed|cancelled]
  [--kind KIND] [--on DATE] [--unit CODE] [--driver CODE]
  [--section-from CODE --section-to CODE]`
- `weather adhesion-state FROM TO --on DATE [--at HH:MM]` — latest
  leaf-fall/ice risk less treatment completed in the previous twelve
  hours; exit 1 while residual risk is severe.
- `weather season-add CODE --kind leaf_fall|winter|heat|flood --name TEXT
  --valid-from DATE --valid-to DATE --trigger PHENOMENON
  [--trigger-severity LEVEL] [--adhesion-risk-at-least N]
  [--temp-at-least-tenths N] [--temp-at-most-tenths N]
  [--gust-at-least-kmh N] [--precip-at-least-tenths-mm N]
  [--speed-cap-kmh N] [--extra-minutes-per-leg N]
  [--treatment-interval-days N]` — thresholds the kind must state, and
  a response: cap, extra minutes, or a treatment interval.
- `weather season-approve|season-retire CODE` — approval is a second
  person; retiring is refused with a live activation.
- `weather seasons [--kind KIND] [--status draft|active|retired] [--on DATE]`
- `weather checklist-add CODE --title TEXT --owner NAME --due DATE` —
  due within 90 days before the season or during it.
- `weather checklist-done|checklist-waive REFERENCE --on DATE [--note TEXT]`
  — waiving is someone other than the owner, with a reason.
- `weather checklist [--plan CODE] [--status open|done|waived] [--on DATE]`
  — overdue judged as of `--on`.
- `weather season-activate CODE --on DATE --at HH:MM
  [--reading REFERENCE | --authorised-by NAME --reason TEXT]` — a
  qualifying reading meeting every threshold, or manual activation
  authorised by a second person. One live activation per kind.
- `weather season-end REFERENCE --on DATE --at HH:MM [--note TEXT]`
- `weather activations [--plan CODE] [--status active|ended]`
- `weather season-impact --on DATE` — the day's published services
  priced against running seasons: extra minutes per leg and worst
  slack; exit 1 on a conflict the allowance cannot absorb.
- `weather report --from DATE --to DATE` — readings, restrictions,
  closures, treatment and activations over the range, delay attributed;
  exit 1 with a critical active reading or open weather incident.
- `weather accuracy --from DATE --to DATE` — forecasts scored against
  observations: hits, severity exact/under/over, false alarms, misses
  and measured error; exit 1 on a miss or under-forecast.
- `weather delay-attribution --from DATE --to DATE` — weather delay
  against all incident delay, by severity and worst service.
- `weather adhesion --on DATE [--at HH:MM]` — adhesion risk by
  section, untreated high-risk sections named; exit 1 while any stand.
- `weather heat-watch --on DATE` — rail assets a hot day threatens,
  buckling risk scored from temperature, condition and overdue
  inspection; exit 1 while any asset should be inspected first.
- `weather readiness --on DATE` — plans approaching or in season
  against their checklists; exit 1 on overdue work or an unready
  season starting within 30 days.
- `weather pareto --from DATE --to DATE` — phenomena ranked by
  severity-weighted readings with cumulative share; exit 1 while a
  critical reading stands in the range.
- `weather monthly-trend --from DATE --to DATE` — readings,
  restrictions, closures, completed treatment and weather delay by
  month, worst delay month named.
- `weather place-summary --from DATE --to DATE` — readings,
  restrictions and closure minutes collected by section or station.
- `weather restriction-summary --from DATE --to DATE` — imposed,
  lifted and still-active restrictions, mean and longest duration,
  closure minutes; exit 1 on a closure still active.
- `weather treatment-summary --from DATE --to DATE` — treatment by
  kind, completion rate, mean minutes and sand laid; exit 1 while a
  run stands merely planned.
- `weather activation-summary --from DATE --to DATE` — seasonal
  activations by kind, triggered against manual, mean days run.
- `weather exceedances --from DATE --to DATE` — readings that
  warranted a limit of 60 km/h or closure; exit 1 when closure was
  warranted.
- `weather forecast-coverage --from DATE --to DATE` — forecasts
  against observations by phenomenon; exit 1 on unforecast
  observations.
- `weather coverage --on DATE` — sections and stations the day's
  active readings cover; exit 1 while a section stands uncovered.
- `weather seasonal-coverage --on DATE` — plans covering the day,
  kinds covered and missing, checklist readiness; exit 1 on an
  active plan not ready.
- `weather treatment-coverage --on DATE` — treatment completed in
  the last week and planned in the next, against untreated
  high-risk sections.
- `weather coverage-report --on DATE` — reading, seasonal and
  treatment coverage in one dated headline.
- `weather stress-test --on DATE --phenomenon KIND --severity LEVEL`
  with the phenomenon's measure flags — a hypothetical phenomenon
  priced against every section and published service that day;
  exit 1 on conflicting legs.
- `weather briefing --on DATE` — the morning briefing: active
  readings, restrictions and closures in force, untreated high-risk
  sections, inspect-first assets, activations and readiness.
- `weather recovery --on DATE [--at HH:MM]` — restrictions in force
  judged ready to lift, expiring within six hours, or holding.
- `weather treatment-gap --on DATE` — each section's last treatment
  against the running season's interval; exit 1 on a gap section.
- `weather seasonal-variant --on DATE` — published services re-timed
  leg by leg under the running seasons' caps and extra minutes,
  final delay per service.
- `weather treatment-proposal --on DATE` — proposed small-hours
  treatment runs for gap sections, with unit and qualified driver,
  or the reason none can be proposed.
- `weather alerts --on DATE` — passenger-facing alert lines for
  critical readings, closures and restrictions in force, worst
  first; exit 1 while a closure alert stands.
- `weather checklist-template CODE --owner NAME` — seed a plan's
  checklist from its kind's standard readiness template, skipping
  tasks already open.
- `weather station-digest --on DATE` — weather by station: active
  readings, restrictions touching the station, alerts naming it.
- `weather export-csv KIND` — the readings, restrictions,
  treatment or sand register as CSV text.
- `weather season-clone CODE NEW_CODE --valid-from DATE
  --valid-to DATE` — clone a seasonal plan into a new season,
  checklist copied with shifted due dates, landing as a draft.
- `weather reading-chain REFERENCE` — a forecast's supersede chain,
  oldest first, current last.
- `weather expiry --on DATE [--horizon-days N]` — restrictions
  expiring and activations ending inside the horizon.
- `weather diary --on DATE` — the day's weather as a written record:
  readings, restrictions imposed and lifted, treatment, activations
  and weather delay.
- `weather weekly --on DATE` — seven diaries rolled into totals,
  worst delay day named.
- `weather season-review CODE` — one plan's whole story:
  activations, checklist outcome, treatment and delay in season.
- `weather section-history FROM TO --from DATE --to DATE` — one
  section's readings, restrictions, closures and treatment.
- `weather station-history STATION --from DATE --to DATE` — one
  station's readings and touching restrictions.
- `weather sand-store STATION --capacity-kg N --reorder-kg N` —
  register a sand store at a station.
- `weather sand-deliver STATION --quantity-kg N --on DATE [--note T]`
  — record a delivery into the store.
- `weather sand-issue STATION --quantity-kg N --on DATE [--run REF]
  [--note T]` — draw sand, optionally reconciled against a completed
  treatment run that laid exactly that quantity.
- `weather sand-adjust STATION --quantity-kg N --on DATE --note T` —
  correct a counted balance; the note is required.
- `weather sand-stores` — every store with balance and reorder state.
- `weather sand-movements [--station CODE] [--kind KIND]` — the
  append-only sand ledger.
- `weather sand-report --on DATE` — balances, stores below reorder
  and days of cover from the last fourteen days of issues.
- `weather outlook --on DATE` — the coming seven days: forecasts by
  day, covering seasonal plans, planned treatment and sand state.
- `weather risk-register --on DATE` — every section ranked by worst
  forecast limit, closure forecasts and adhesion residual.
- `weather sand-cover --on DATE` — sand balance against forecast
  treatment demand at the recent average load.
- `weather restriction-effectiveness --from DATE --to DATE` —
  weather delay three days before and after each restriction.
- `weather treatment-effectiveness --from DATE --to DATE` — delay
  around completed treatment, by kind.
- `weather phenomenon-profile PHENOMENON --from DATE --to DATE` —
  one phenomenon: readings, places, restrictions and closures.
- `weather annual-review --year YYYY` — the weather year closed:
  dominant phenomenon, worst month, delay, seasons and sand.
- `weather treatment-rota --on DATE [--days N]` — proposed early
  treatment slots per section, unstaffed slots named.
- `weather restriction-calendar --on DATE [--days N]` — active
  restrictions laid over the coming days.
- `weather readiness-gate CODE --on DATE` — whether a plan may
  activate cleanly, every blocker named.
- `weather planning --on DATE` — rota, calendar and gates together.
- `weather audit-unanswered --from DATE --to DATE` — critical
  readings no restriction answered.
- `weather audit-untreated --from DATE --to DATE` — adhesion
  restrictions with no completed treatment that day.
- `weather audit-closures --from DATE --to DATE` — closures whose
  inspection possession is missing or unfinished.
- `weather audit-unjustified --from DATE --to DATE` — completed
  treatment with no reading behind it.
- `weather audit-sand --from DATE --to DATE` — sand laid against
  sand issued, runs without an issue named.
- `weather audit-withdrawn` — activations whose trigger reading
  was withdrawn afterwards.
- `weather audit --from DATE --to DATE` — every audit join counted.
- `weather notice-draft --headline T --body T --channel C
  --valid-from DATE --valid-to DATE [--station CODE] [--reading REF]
  [--restriction REF]` — draft passenger advice tied to its cause.
- `weather notice-publish REFERENCE --on DATE` — publish; closure
  notices need a second person.
- `weather notice-withdraw REFERENCE --reason T` — withdraw with
  the reason stated.
- `weather notices [--status S] [--channel C] [--station CODE]
  [--on DATE]` — the notice register.
- `weather notice-expire --on DATE` — expire published notices
  whose validity has passed.
- `weather notice-digest --on DATE` — what passengers are told
  today, by channel, drafts waiting named.
- `weather drill-schedule --title T --scenario S --kind K --lead NAME
  --on DATE` — schedule a tabletop or live playbook drill.
- `weather drill-complete REFERENCE --on DATE --participants N
  --findings T` — complete a drill, findings stated.
- `weather drill-cancel REFERENCE` — cancel a scheduled drill.
- `weather drills [--status S] [--scenario S]` — the drill register.
- `weather drill-coverage --on DATE` — scenarios rehearsed in the
  last year, unrehearsed named.
- `weather equipment-check UNIT --kind K --result R --on DATE
  [--valid-days N] [--defect T]` — check one powered unit's weather
  kit (sander, wiper, demister, heating, cooling, de-icer); a
  conditional or failed check states its defect.
- `weather equipment-list [--unit CODE] [--kind K] [--result R]` —
  the equipment check register, newest first.
- `weather fleet-readiness --on DATE` — powered units whose weather
  kit is ready, failed and stale kinds named per unit.
- `weather unit-readiness UNIT --on DATE` — one unit's kit judged
  kind by kind: pass, conditional, fail, expired or unchecked.
- `weather equipment-expiry --on DATE [--horizon-days N]` — standing
  checks expiring inside the horizon, soonest first.
- `weather calibration --from DATE --to DATE` — forecast severity
  against observed severity, critical reliability stated.
- `weather measure-bias --from DATE --to DATE` — signed forecast
  error by measure: temperature, gust, precipitation, snow,
  visibility.
- `weather phenomenon-skill --from DATE --to DATE` — phenomena
  ranked by forecast skill, worst first.
- `weather place-skill --from DATE --to DATE` — places ranked by
  forecast skill, worst first.
- `weather source-skill --from DATE --to DATE` — forecast sources
  ranked by skill, worst first.
- `weather verification --from DATE --to DATE` — calibration, bias
  and skill in one season-review answer.
- `weather degree-days --from DATE --to DATE` — heating and cooling
  degree-days, frost and heat days from observed temperatures.
- `weather precipitation --from DATE --to DATE` — rainfall,
  snowfall, wet and snow days, heaviest precipitation named.
- `weather monthly-climate --year YYYY` — degree-days, frost, heat,
  rainfall and snowfall by month.
- `weather climate-extremes --from DATE --to DATE` — strongest gust,
  coldest, hottest, deepest snow, lowest visibility, highest
  adhesion risk observed.
- `weather place-climate --from DATE --to DATE` — exposure by
  section and station, hardest-worked place first.
- `weather passenger-impact --on DATE` — services restrictions and
  closures catch, tickets, revenue and compensation exposure.
- `weather station-exposure --on DATE` — passengers booked by
  station, busy stations without a published notice named.
- `weather compensation-exposure --from DATE --to DATE` — weather
  delay compensation exposure by day, worst day named.
- `weather asset-watch --on DATE` — assets every live phenomenon
  threatens, inspect-first combined.
- `weather frost-watch --on DATE` — points, overhead equipment and
  rail a frost day threatens.
- `weather flood-watch --on DATE` — ballast, bridges and tunnels a
  flood day threatens.
- `weather wind-watch --on DATE` — overhead equipment and
  signalling a wind day threatens.
- `weather phenomenon-watch PHENOMENON --on DATE` — assets one
  phenomenon threatens, scored by severity, condition and overdue
  inspection.
- `weather consumption-variance --from DATE --to DATE` — traction
  consumption variance on weather days against quiet days.
- `weather degree-day-energy --from DATE --to DATE` — heating and
  cooling degree-days priced at the electric rate, carbon stated.
- `weather slip-energy --from DATE --to DATE` — excess consumption
  on leaf-fall, ice and snow days, priced.
- `weather preheat-plan --on DATE` — depot preheating minutes for
  the coldest forecast of the morning, per available powered unit.
- `weather crew-exposure --on DATE` — rostered crew exposed to
  today's weather, relief advised named.
- `weather relief-watch --on DATE` — duties needing heat or cold
  relief before they start.
- `weather season-exposure --from DATE --to DATE` — who carried the
  season's weather, most exposed named.
- `weather phenomenon-crew --from DATE --to DATE` — crew exposure
  by phenomenon.
- `weather patrol-plan --on DATE` — inspect-first assets grouped by
  section into a patrol order with time allowances: forty minutes
  to reach and walk a section, twenty-five to examine each asset
  on it, worst risk score first. The plan books no line block and
  lifts no restriction; it sequences the walk the asset watch
  calls for. Answers partial while any place needs patrolling.

## crossing

- `crossing add CODE --name TEXT --section-from CODE --section-to CODE
  --position-m N --installed DATE [--kind passive|active] [--barriers]
  [--lights] [--bells] [--road-name TEXT] [--road-speed-kmh N]
  [--sight-distance-m N] [--trains-per-day N] [--road-vehicles-per-day N]
  [--asset CODE] [--interval-days N]` — a passive crossing has signs
  and sighting only; an active one must warn with lights or bells.
  The answer derives protection, traffic moment (trains x road
  vehicles), required sight distance (nine seconds at line speed)
  and any shortfall. A linked level-crossing asset drives the
  inspection clock.
- `crossing list [--kind passive|active] [--status active|degraded|closed]
  [--section-from CODE --section-to CODE] [--on DATE]` — busiest
  exposure first, inspection overdue judged as of `--on`.
- `crossing show CODE` — the crossing with its events, assessments
  and proposals. `crossing inspect CODE --on DATE --inspector NAME
  [--condition GRADE] [--severity LEVEL] [--findings TEXT]` — through
  the linked asset where there is one.
- `crossing degrade CODE --reason TEXT` / `crossing restore CODE` /
  `crossing close CODE --reason TEXT` — degraded working for active
  crossings; restore refuses while kit failures are open, close
  refuses while any event is open.
- `crossing event-record CODE --kind misuse|near_miss|collision|
  barrier_failure|light_failure|bell_failure|obstruction
  --severity minor|major|critical --on DATE --at HH:MM
  --description TEXT [--incident ID] [--degraded-working TEXT]` —
  severity floors apply (a collision is critical, a near miss or
  barrier failure at least major); a kit failure must name kit the
  crossing has, state the degraded working covering the road, and
  degrades the crossing at once.
- `crossing event-clear REFERENCE --on DATE --at HH:MM [--note TEXT]`
  and `crossing events [--crossing CODE] [--kind KIND]
  [--status open|cleared] [--severity LEVEL]` — open and severe first.
- `crossing assess CODE --on DATE --assessor NAME
  [--sight-distance-m N] [--trains-per-day N] [--train-speed-kmh N]
  [--road-speed-kmh N] [--road-vehicles-per-day N]
  [--recommendation TEXT] [--next-review DATE]` — score 0-100 from
  exposure, sighting shortfall, speeds, protection credit and the
  prior year's misuse/near-miss/collision history; bands low,
  medium, high, intolerable set the review clock (365/180/90/30
  days), and high or worse must carry a recommendation. Measured
  inputs default from the register.
- `crossing assessments [--crossing CODE] [--band BAND]` and
  `crossing assess-preview CODE [--protection passive|lights|bells|
  lights_and_bells|barriers] [--sight-distance-m N]
  [--trains-per-day N] [--road-vehicles-per-day N]` — the what-if an
  upgrade case is built from, without writing an assessment.
- `crossing propose CODE --kind closure|upgrade|bridge|underpass|
  diversion --title TEXT --cost MONEY --annual-benefit MONEY --on DATE`
  — payback years and the ten-year benefit-cost ratio are derived
  from the two stated sums. `crossing proposal-decide REFERENCE
  --decision approved|rejected --on DATE [--note TEXT]` — a second
  person, never the proposer. `crossing proposal-complete REFERENCE
  [--barriers] [--lights] [--bells]` — completing a closure closes
  the crossing; completing an upgrade fits the stated kit.
  `crossing proposals [--crossing CODE] [--kind KIND] [--status STATUS]`
  — shortest payback first.
- `crossing lineside-inspect --section-from CODE --section-to CODE
  --kind fencing|boundary|vegetation --from-m N --to-m N
  --condition good|fair|poor|critical --on DATE --inspector NAME
  [--side up|down|both] [--defects TEXT] [--vegetation-height-cm N]
  [--crossing CODE] [--sighting-obstructed] [--remedial-due DATE]` —
  worse than good names its defects and carries remedial work due
  in 90/30/7 days by grade unless stated; obstructed sighting must
  name the crossing it blinds, inside the stretch walked.
- `crossing lineside-remedial-done REFERENCE --on DATE [--note TEXT]`
  and `crossing lineside-list [--kind KIND]
  [--remedial-status none|open|done] [--crossing CODE]
  [--section-from CODE --section-to CODE] [--on DATE]` — open
  remedial debt first, overdue judged as of `--on`.
- `crossing trespass-report --section-from CODE --section-to CODE
  --position-m N --kind trespass|vandalism|near_miss|gate_left_open|
  livestock|debris --on DATE --at HH:MM --description TEXT
  [--crossing CODE] [--incident ID]`,
  `crossing trespass-close REFERENCE --on DATE [--note TEXT]`,
  `crossing trespass-list [--kind KIND] [--status open|closed]
  [--crossing CODE] [--section-from CODE --section-to CODE]`, and
  `crossing trespass-hotspots --from DATE --to DATE [--bucket-m N]` —
  reports bucketed along each section, near misses weighted treble;
  a weighted score of five or more names a hotspot.
- `crossing report --from DATE --to DATE` — events by kind and
  crossing, cleared kit-failure minutes, trespass and remedial
  movement. `crossing inspection-plan --on DATE [--horizon-days N]`
  — inspections and remedial work due. `crossing risk-register
  --on DATE` — latest band per live crossing, unassessed and
  review-overdue named. `crossing lineside-summary --on DATE` —
  boundary condition by section and kind.
- `crossing export-csv KIND --path PATH` — one register (crossings,
  events, assessments, proposals, lineside, trespass) as
  formula-safe CSV. `crossing snapshot` — the whole domain as JSON.
- `crossing-analytics monthly-trend|misuse-profile|kit-reliability
  --from DATE --to DATE`, `crossing-analytics proposal-pipeline
  --on DATE`, `crossing-analytics band-movement`,
  `crossing-analytics remedial-ageing --on DATE` — trends, misuse
  shape, kit restoration, queue value, band movement, remedial age.
- `crossing-analytics audit --on DATE` — cross-register
  disagreements: degraded without an open kit failure, active with
  one, high risk without a live proposal, unassessed busy
  crossings, obstructed sighting past its remedial date, stale
  critical events and overdue reviews.
- `crossing-context weather-watch --on DATE` — crossings blinded by
  fog, snow or rain, effective sighting against required.
  `crossing-context weather-history CODE --from DATE --to DATE` —
  touched and blind days for one crossing.
  `crossing-context possession-impact --on DATE` — crossings on
  possessed sections, vehicles affected and diversion signing.
  `crossing-context possession-history CODE --from DATE --to DATE`.
- `crossing-reference protection-standard --traffic-moment N
  --line-speed-kmh N [--fitted PROTECTION]` — the protection the
  exposure expects, and the gap against what is fitted.
  `crossing-reference fencing-standard --land-use USE` — fence
  type, height, inspection interval, failure mode and remedial
  days for livestock, housing, school, industrial, open country
  or station approach. `crossing-reference vegetation-clearance
  --line-speed-kmh N` — the sighting triangle legs to keep clear
  and the tallest vegetation allowed inside it.
  `crossing-reference surface-standard --surface KIND` — panel
  kind, inspection interval, failure mode and renewal life.
  `crossing-reference signage-standard --protection PROTECTION`
  — signs, road markings and lighting for fitted protection.
  `crossing-reference pedestrian-standard --route-kind KIND` —
  decision point, gates and surface for footpath, cycleway,
  bridleway and station access. `crossing-reference standards`
  — every standard in one answer.
  `crossing-reference handbook [--topic TOPIC] [--search TEXT]` —
  the operator handbook: what to do, in what order, with the
  commands that do it, for failures, fog, misuse, high risk,
  trespass, vegetation, possessions, closure and the rest.
  `crossing-reference glossary [--term TERM] [--search TEXT]` —
  the register's terms defined once, searchable.
  `crossing-reference checklist [--kind KIND]` — inspection
  items by crossing or lineside kind, with the failure each
  item hunts and the grade a bad finding earns.
  `crossing-reference training [--role ROLE] [--exercise NAME]`
  — competence refresher intervals, supervised shifts, duties,
  lapse consequences and degraded-working exercises by role.
- `crossing-signals route-watch --on DATE` — interlocking routes
  set over live crossings that day, with the crossings whose kit
  failure or degraded state leaves the road unprotected named.
  `crossing-signals protecting-signals CODE` — active signals on
  the crossing's section, the nearest before it in each
  direction, and whether that signal's overlap reaches it.
  `crossing-signals degraded-cover --on DATE` — pilotman and
  single-line authorisations covering crossing sections, with
  crossings already degraded under them named.
- `crossing-finance portfolio [--discount-percent N]
  [--horizon-years N]` — live proposals ranked by net present
  value per cent spent, raw figures beside the rank.
  `crossing-finance proposal REFERENCE [--discount-percent N]
  [--horizon-years N]` — one proposal discounted, simple payback
  beside discounted payback, worth-funding stated.
  `crossing-finance closure-cost CODE --diversion-minutes N
  [--value-of-time-cents N] [--years N]` — the road side of a
  closure: vehicle-minutes a day priced at a stated value of
  time, annual and horizon cost derived.

### Crossing field reference

Register fields, as stated at `crossing add` and derived in
every answer:

| Field | Meaning |
|---|---|
| `code` | Stable crossing code, unique across live and closed crossings |
| `name` | Road or place name people actually use |
| `section` | Section label from its two station codes |
| `position_m` | Metres along the section from the from-station |
| `kind` | `passive` signs and sighting only, or `active` warned |
| `barriers` | Barrier machines fitted, active crossings only |
| `lights` | Twin red road signals fitted |
| `bells` | Audible warning fitted for foot and cycle users |
| `protection` | Derived: passive, lights, bells, lights_and_bells, barriers |
| `road_name` | Road carrying traffic across the line |
| `road_speed_kmh` | Stated road approach speed |
| `sight_distance_m` | Measured sighting from the decision point |
| `required_sight_distance_m` | Nine seconds at line speed, derived |
| `sight_shortfall_m` | Required minus measured, derived |
| `trains_per_day` | Stated train frequency over the crossing |
| `road_vehicles_per_day` | Stated road traffic count |
| `traffic_moment` | Trains multiplied by road vehicles, derived |
| `asset_code` | Linked level-crossing asset driving inspection clock |
| `installed_on` | Date the crossing or its kit was installed |
| `inspection_interval_days` | Stated interval, defaulting by kind |
| `last_inspected_on` | Own clock where no asset is linked |
| `next_inspection_due_on` | Anchor plus interval, derived |
| `inspection_overdue` | Judged against the stated `--on` date |
| `status` | `active`, `degraded` or `closed` |
| `open_events` | Open event count beside the crossing |
| `latest_risk_band` | Band of the newest assessment, if any |
| `latest_risk_score` | Score of the newest assessment, if any |

Event kinds and their floors:

| Kind | Floor | Notes |
|---|---|---|
| `misuse` | minor | Behaviour defeating the crossing |
| `near_miss` | major | Collision prevented by luck or braking |
| `collision` | critical | Always critical, incident linked |
| `barrier_failure` | major | Kit must be fitted, degraded working stated |
| `light_failure` | minor | Kit must be fitted, degraded working stated |
| `bell_failure` | minor | Kit must be fitted, degraded working stated |
| `obstruction` | minor | Vehicle, tree, ice or debris on the crossing |

Assessment components, each named in the answer:

| Component | Maximum | Basis |
|---|---:|---|
| exposure | 35 | Traffic moment on a log scale |
| sighting | 25 | Shortfall ratio against required sighting |
| train speed | 20 | Line or measured train speed |
| road speed | 10 | Stated road approach speed |
| history | 15 | Misuse, near miss and collision, prior year |
| protection credit | -15 | Barriers most, passive none |

Bands and review clocks:

| Band | Score | Review | Recommendation |
|---|---:|---:|---|
| low | under 25 | 365 days | optional |
| medium | under 50 | 180 days | expected |
| high | under 75 | 90 days | required |
| intolerable | 75 or more | 30 days | required |

Proposal kinds and completion effects:

| Kind | Completion effect |
|---|---|
| `closure` | Crossing closes, open events refuse completion |
| `upgrade` | Stated kit fitted, crossing becomes active |
| `bridge` | Crossing closes, road carried over the line |
| `underpass` | Crossing closes, road carried under the line |
| `diversion` | Crossing closes, road traffic diverted elsewhere |

Lineside inspection kinds:

| Kind | Hunts | Remedial basis |
|---|---|---|
| `fencing` | Posts, wire, mesh, gates, desire lines | Grade: fair 90, poor 30, critical 7 days |
| `boundary` | Markers, moved fences, informal access | Grade, with dated measured positions |
| `vegetation` | Sighting triangles, signal sighting, cess | Grade, obstructed crossing named |

Trespass report kinds:

| Kind | Weighting | Typical remedy |
|---|---|---|
| `trespass` | single | Fencing, signage, education |
| `vandalism` | single | Repair, lighting, enforcement |
| `near_miss` | treble | Fencing first, then assessment |
| `gate_left_open` | single | Gate repair, supervision, agreement |
| `livestock` | single | Stock netting, posts, remedial in days |
| `debris` | single | Clearance, obstruction event where relevant |

Analytics answers and their questions:

| Leaf | Question answered |
|---|---|
| `monthly-trend` | Are events and trespass rising, and which month was busiest? |
| `misuse-profile` | Where and at what hour does misuse happen? |
| `kit-reliability` | Which kit fails, how long until restored? |
| `proposal-pipeline` | What is waiting, worth what, for how long? |
| `band-movement` | Are assessed crossings improving or worsening? |
| `remedial-ageing` | How old is open remedial debt, by kind? |
| `audit` | Where do registers disagree with each other? |

Context answers and their questions:

| Leaf | Question answered |
|---|---|
| `weather-watch` | Which crossings are blinded today? |
| `weather-history` | How many touched and blind days has one crossing had? |
| `possession-impact` | Which crossings sit inside today's possessions? |
| `possession-history` | How many possession minutes has one crossing borne? |
| `route-watch` | Which set routes run over unprotected crossings? |
| `protecting-signals` | Does any signal overlap reach this crossing? |
| `degraded-cover` | Which degraded authorisations cover crossings? |

Finance answers and their questions:

| Leaf | Question answered |
|---|---|
| `portfolio` | Which live proposals return most per cent spent? |
| `proposal` | What is one proposal worth discounted? |
| `closure-cost` | What does closing cost the road, priced in time? |

Reference answers and their questions:

| Leaf | Question answered |
|---|---|
| `protection-standard` | What protection does this exposure expect? |
| `fencing-standard` | What fence does this land use need? |
| `vegetation-clearance` | What triangle stays clear at this speed? |
| `surface-standard` | How does this panel kind fail and renew? |
| `signage-standard` | What signs and markings fit this protection? |
| `pedestrian-standard` | What do people on foot need here? |
| `standards` | Every standard in one answer |
| `handbook` | What do I do, in what order, with which commands? |
| `glossary` | What does this term mean in this register? |
| `checklist` | What do I look at, hunting which failure? |
| `training` | Who may do this, refreshed how often? |

Health warnings contributed by the domain:

| Warning | Meaning |
|---|---|
| `open_crossing_events` | Events recorded and not yet cleared |
| `open_critical_crossing_events` | Critical events still open |
| `degraded_crossings` | Crossings working degraded |
| `overdue_crossing_inspections` | Inspection clocks past due |
| `overdue_lineside_remedial` | Remedial work past its date |
| `obstructed_crossing_sighting` | Vegetation blinding a crossing |
| `open_trespass_reports` | Trespass reports not yet closed |
| `unassessed_crossings` | Live crossings never assessed |
| `crossing_reviews_overdue` | Risk reviews past their clock |

Prometheus gauges contributed by the domain:

| Gauge | Labels |
|---|---|
| `railora_crossings_by_status` | active, degraded, closed |
| `railora_crossing_events_by_status` | open, cleared |
| `railora_crossing_proposals_by_status` | proposed, approved, rejected, completed |
| `railora_lineside_remedial_by_status` | none, open, done |
| `railora_trespass_reports_by_status` | open, closed |

CSV export kinds and their registers:

| Kind | Register exported |
|---|---|
| `crossings` | Level crossing register with derived fields |
| `events` | Crossing events with clearance state |
| `assessments` | Risk assessments with judged inputs |
| `proposals` | Proposals with derived payback |
| `lineside` | Lineside inspections with remedial state |
| `trespass` | Trespass reports with closure state |


### Crossing standards appendix

Protection ladder:

| Traffic moment ceiling | Line speed ceiling | Recommended |
|---:|---:|---|
| 500 | 60 | passive |
| 5000 | 80 | lights |
| 25000 | 100 | lights_and_bells |
| 100000 | 125 | barriers |
| 1000000000 | 400 | barriers |

Fencing standards:

#### Fencing: housing

- `land_use`: housing
- `fence`: close-boarded or welded mesh, anti-climb
- `height_m`: 1.8
- `inspection_interval_days`: 90
- `failure_mode`: panels kicked out for a shortcut to the shops
- `remedial_days`: 7

#### Fencing: industrial

- `land_use`: industrial
- `fence`: palisade steel
- `height_m`: 2.4
- `inspection_interval_days`: 180
- `failure_mode`: vehicle strike and cut panels for cable theft
- `remedial_days`: 14

#### Fencing: livestock

- `land_use`: livestock
- `fence`: post-and-wire with stock netting
- `height_m`: 1.3
- `inspection_interval_days`: 90
- `failure_mode`: stock pushes through slack wire or a rotted post
- `remedial_days`: 7

#### Fencing: open_country

- `land_use`: open_country
- `fence`: post-and-wire, three strands
- `height_m`: 1.2
- `inspection_interval_days`: 180
- `failure_mode`: deer and fallen trees taking spans down
- `remedial_days`: 30

#### Fencing: school

- `land_use`: school
- `fence`: welded mesh, anti-climb, no footholds
- `height_m`: 2.0
- `inspection_interval_days`: 30
- `failure_mode`: climbing and ball retrieval on the cess
- `remedial_days`: 3

#### Fencing: station_approach

- `land_use`: station_approach
- `fence`: welded mesh with gates at authorised access points
- `height_m`: 1.8
- `inspection_interval_days`: 30
- `failure_mode`: gate left open after staff access
- `remedial_days`: 3

Surface standards:

#### Surface: asphalt

- `surface_kind`: asphalt
- `surface`: asphalt carried across the rails, flangeway cut
- `check_interval_days`: 60
- `failure_mode`: flangeway closing as asphalt creeps in hot weather
- `renewal_years`: 8
- `note`: cheap to lay, dear to keep: the flangeway is the inspection

#### Surface: concrete

- `surface_kind`: concrete
- `surface`: precast concrete panels on a prepared formation
- `check_interval_days`: 180
- `failure_mode`: cracking at panel joints and rocking under heavy axles
- `renewal_years`: 25
- `note`: the default where road traffic is heavy or fast

#### Surface: rubber

- `surface_kind`: rubber
- `surface`: rubber panels bolted to sleepers, flangeway formed
- `check_interval_days`: 120
- `failure_mode`: fixings loosening and edges curling in summer heat
- `renewal_years`: 15
- `note`: quiet under road traffic and quick to lift for track work

#### Surface: timber

- `surface_kind`: timber
- `surface`: timber panels between and beside the rails
- `check_interval_days`: 90
- `failure_mode`: rot, splitting and panels lifting under road tyres
- `renewal_years`: 12
- `note`: honest on quiet farm crossings, noisy and short-lived under buses

Signage standards:

#### Signage: barriers

- `protection`: barriers
- `signs`: half or full barriers with skirts, signals and crossbuck
- `road_markings`: stop lines both approaches, exit kept clear
- `lighting`: boom lights, skirt reflectors and machine cabinet dry
- `check_interval_days`: 30

#### Signage: bells

- `protection`: bells
- `signs`: crossbuck with audible warning for foot and cycle users
- `road_markings`: stop line and pedestrian decision point marked
- `lighting`: bell audibility checked against road noise at peak
- `check_interval_days`: 30

#### Signage: lights

- `protection`: lights
- `signs`: twin red road signals with crossbuck above
- `road_markings`: stop line before the signals, box hatching beyond
- `lighting`: signal lenses checked for alignment and brightness
- `check_interval_days`: 30

#### Signage: lights_and_bells

- `protection`: lights_and_bells
- `signs`: twin red signals, crossbuck and bell together
- `road_markings`: stop line, hatching and pedestrian refuge marked
- `lighting`: lenses, bell and battery state in one inspection
- `check_interval_days`: 30

#### Signage: passive

- `protection`: passive
- `signs`: crossbuck, give-way marking and whistle board on approach
- `road_markings`: stop line and hatching clear of the fouling point
- `lighting`: reflectorised signs; no powered equipment to fail
- `check_interval_days`: 90

Pedestrian standards:

#### Pedestrian route: bridleway

- `route_kind`: bridleway
- `decision_point`: holding area for a horse clear of both fences
- `gates`: operable from horseback, latches a rider can reach
- `surface`: non-slip panels; horses shy at shiny wet timber
- `note`: a frightened horse needs room, not instructions

#### Pedestrian route: cycleway

- `route_kind`: cycleway
- `decision_point`: room to stop a bicycle clear of the fouling point
- `gates`: offset so a cyclist cannot ride straight onto the line
- `surface`: flangeway filler where wheels cross at a shallow angle
- `note`: thin tyres and wet rails are the combination to design out

#### Pedestrian route: footpath

- `route_kind`: footpath
- `decision_point`: clear of the line with sighting both ways
- `gates`: self-closing, opening away from the railway
- `surface`: level, drained and free of trip edges at the rails
- `note`: walkers judge train speed badly; sighting does the work

#### Pedestrian route: station_access

- `route_kind`: station_access
- `decision_point`: signed route with sighting protected from crowds
- `gates`: no gate that can trap passengers between fences
- `surface`: tactile paving at the decision point, lighting at night
- `note`: peak crowds follow the person in front; design for that

Vegetation clearance by line speed:

| Line speed | Rail leg | Road leg | Max height |
|---:|---:|---:|---:|
| 40 | 100 | 15 | 60 |
| 60 | 150 | 20 | 60 |
| 80 | 200 | 25 | 60 |
| 100 | 250 | 30 | 60 |
| 125 | 315 | 35 | 60 |
| 160 | 400 | 40 | 60 |
| 200 | 600 | 50 | 60 |

Handbook topics:

- `barrier_failure`: Barriers, lights or bells have failed
- `fog`: Fog, snow or driving rain on a passive crossing
- `misuse`: Road users zigzagging or ignoring the lights
- `high_risk`: An assessment lands high or intolerable
- `trespass`: Trespass clustering at one place
- `vegetation`: Vegetation taking the sighting triangle
- `possession`: Engineering possession over a crossing
- `closure`: Closing a crossing for good
- `inspection_due`: A crossing inspection falls due
- `sighting_shortfall`: Sighting shorter than line speed requires
- `livestock`: Livestock on or near the line
- `gate_left_open`: An access gate left open
- `obstruction`: Something obstructing the crossing
- `near_miss`: A near miss is reported
- `collision`: A collision at a crossing
- `upgrade_case`: Building the case to upgrade protection
- `road_traffic_growth`: Road traffic has grown past the register
- `attendant_duty`: Posting an attendant at a degraded crossing
- `boundary_dispute`: The boundary fence is disputed or moved
- `seasonal_growth`: Spring growth closing the sighting triangle
- `export_case`: Handing the crossing case to another system
- `audit_findings`: Working through audit findings
- `finance_review`: Reviewing the proposal portfolio
- `signal_protection`: Signals protecting a crossing
- `pedestrian_crossing`: Pedestrians and cyclists at a crossing
- `school_route`: A crossing on a school route
- `power_failure`: Power failure at an active crossing
- `barrier_skirt`: Barrier skirts, booms and road markings
- `emergency_access`: Emergency access across the line
- `snow_clearance`: Snow and ice on the crossing surface
- `road_works`: Road works diverting traffic over a crossing
- `new_housing`: New housing beside the line
- `farm_access`: Farm and accommodation crossings
- `signal_overlap`: When no signal overlap reaches the crossing
- `attendant_roster`: Rostering attendants for degraded crossings
- `kit_renewal`: Renewing life-expired crossing kit

Glossary terms:

- `accommodation_crossing`: accommodation crossing — see also gate left open, closure cost
- `active_crossing`: active crossing — see also passive crossing, protection
- `attendant`: crossing attendant — see also degraded working, blind crossing
- `audit_finding`: audit finding — see also cross-register audit, risk register
- `band_movement`: band movement — see also risk band, assessment history
- `barrier_skirt`: barrier skirt — see also barriers, misuse
- `blind_crossing`: blind crossing — see also weather watch, effective sighting
- `closure_cost`: closure cost — see also proposal, diversion minutes
- `condition_grade`: condition grade — see also remedial work, inspection
- `crossbuck`: crossbuck — see also signage standard, passive crossing
- `decision_point`: decision point — see also pedestrian standard, sighting triangle
- `degraded_working`: degraded working — see also kit failure, attendant
- `effective_sighting`: effective sighting — see also blind crossing, weather history
- `fencing_standard`: fencing standard — see also boundary, livestock
- `flangeway`: flangeway — see also surface, obstruction
- `hotspot`: trespass hotspot — see also trespass report, bucket
- `kit_failure`: kit failure — see also degraded working, kit reliability
- `kit_reliability`: kit reliability — see also kit failure, renewal
- `lineside`: lineside — see also remedial work, boundary
- `misuse`: misuse — see also misuse profile, near miss
- `near_miss`: near miss — see also collision, hotspot
- `net_present_value`: net present value — see also portfolio ranking, discounted payback
- `overlap`: signal overlap — see also protecting signals, route watch
- `passive_crossing`: passive crossing — see also sight distance, traffic moment
- `payback`: payback years — see also net present value, benefit-cost ratio
- `possession_impact`: possession impact — see also possession, diversion
- `proposal`: proposal — see also payback, portfolio
- `protection`: protection — see also protection standard, gap
- `remedial_work`: remedial work — see also remedial ageing, condition grade
- `required_sight_distance`: required sight distance — see also sight distance, shortfall
- `review_clock`: review clock — see also risk register, overdue review
- `risk_band`: risk band — see also risk assessment, review clock
- `route_watch`: route watch — see also overlap, degraded cover
- `shortfall`: sighting shortfall — see also vegetation, blind crossing
- `sight_distance`: sight distance — see also required sight distance, sighting triangle
- `sighting_triangle`: sighting triangle — see also vegetation clearance, lineside inspection
- `surface`: crossing surface — see also flangeway, renewal
- `traffic_moment`: traffic moment — see also risk assessment, protection standard
- `trespass`: trespass report — see also hotspot, fencing standard
- `whistle_board`: whistle board — see also passive crossing, signage standard

Checklist kinds:

- `active`: 10 items, critical: barrier machines dry, oil and fixings sound, battery state and charger healthy, track circuits and treadles proved
- `boundary`: 5 items, critical: 
- `fencing`: 6 items, critical: mesh anti-climb where housing or school adjoins
- `passive`: 8 items, critical: 
- `trespass_hotspot`: 5 items, critical: 
- `vegetation`: 6 items, critical: sighting triangles clear at every crossing, signal sighting unobstructed on approach

Training roles:

- `assessor`: refresher 24 months, supervised shifts 3
- `attendant`: refresher 12 months, supervised shifts 2
- `auditor`: refresher 24 months, supervised shifts 2
- `emergency_liaison`: refresher 12 months, supervised shifts 1
- `inspector`: refresher 24 months, supervised shifts 4
- `lineside_operative`: refresher 12 months, supervised shifts 2
- `proposal_author`: refresher 36 months, supervised shifts 1
- `signaller`: refresher 12 months, supervised shifts 2

Training exercises:

- `barrier_failure_night`: every 12 months — barrier machine fails at night in rain with road traffic queueing and a train approaching the section
- `fog_passive_crossing`: every 12 months — fog closes sighting at a passive crossing below half of required while school traffic crosses
- `livestock_on_line`: every 12 months — sheep enter through slack fencing beside a crossing during lambing
- `misuse_peak_hour`: every 24 months — drivers zigzag barriers at the evening peak and a cyclist ducks the skirt
- `near_miss_investigation`: every 24 months — a near miss is reported by a driver and the crossing history shows repeated misuse at the same hour
- `possession_road_closure`: every 24 months — possession isolates barriers on a busy road while emergency access must be maintained
- `power_failure`: every 12 months — mains power fails at an active crossing and batteries carry lights and bells for a limited time
- `vegetation_blinding`: every 12 months — spring growth closes the sighting triangle at a passive crossing between inspections


### Crossing command index

Every crossing command group and leaf, with its help text,
generated from the parser so the index cannot drift.

- `railora crossing` — 
- `railora crossing add` — 
- `railora crossing list` — 
- `railora crossing show` — 
- `railora crossing inspect` — 
- `railora crossing degrade` — 
- `railora crossing restore` — 
- `railora crossing close` — 
- `railora crossing event-record` — 
- `railora crossing event-clear` — 
- `railora crossing events` — 
- `railora crossing assess` — 
- `railora crossing assessments` — 
- `railora crossing assess-preview` — 
- `railora crossing propose` — 
- `railora crossing proposal-decide` — 
- `railora crossing proposal-complete` — 
- `railora crossing proposals` — 
- `railora crossing lineside-inspect` — 
- `railora crossing lineside-remedial-done` — 
- `railora crossing lineside-list` — 
- `railora crossing trespass-report` — 
- `railora crossing trespass-close` — 
- `railora crossing trespass-list` — 
- `railora crossing trespass-hotspots` — 
- `railora crossing report` — 
- `railora crossing inspection-plan` — 
- `railora crossing risk-register` — 
- `railora crossing lineside-summary` — 
- `railora crossing export-csv` — 
- `railora crossing snapshot` — 
- `railora crossing-analytics` — 
- `railora crossing-analytics monthly-trend` — 
- `railora crossing-analytics misuse-profile` — 
- `railora crossing-analytics kit-reliability` — 
- `railora crossing-analytics proposal-pipeline` — 
- `railora crossing-analytics band-movement` — 
- `railora crossing-analytics remedial-ageing` — 
- `railora crossing-analytics audit` — 
- `railora crossing-context` — 
- `railora crossing-context weather-watch` — 
- `railora crossing-context weather-history` — 
- `railora crossing-context possession-impact` — 
- `railora crossing-context possession-history` — 
- `railora crossing-reference` — 
- `railora crossing-reference protection-standard` — 
- `railora crossing-reference fencing-standard` — 
- `railora crossing-reference vegetation-clearance` — 
- `railora crossing-reference surface-standard` — 
- `railora crossing-reference signage-standard` — 
- `railora crossing-reference pedestrian-standard` — 
- `railora crossing-reference standards` — 
- `railora crossing-reference handbook` — 
- `railora crossing-reference glossary` — 
- `railora crossing-reference checklist` — 
- `railora crossing-reference training` — 
- `railora crossing-signals` — 
- `railora crossing-signals route-watch` — 
- `railora crossing-signals protecting-signals` — 
- `railora crossing-signals degraded-cover` — 
- `railora crossing-finance` — 
- `railora crossing-finance portfolio` — 
- `railora crossing-finance proposal` — 
- `railora crossing-finance closure-cost` — 


### Crossing handbook guidance index

#### barrier_failure: Barriers, lights or bells have failed

Treat the crossing as unprotected until an attendant is posted or temporary lights are working. Record the failure with the degraded working that covers the road; the crossing degrades itself in the register. Trains are cautioned over the crossing until the failure is cleared, and normal working is restored explicitly -- clearing the event alone does not restore it.

Commands:
- `crossing event-record CODE --kind barrier_failure`
- `crossing event-clear REFERENCE`
- `crossing restore CODE`

#### fog: Fog, snow or driving rain on a passive crossing

Effective sighting is the lesser of the register figure and the visibility of the day. Below half the required sighting the crossing is blind for practical purposes: post an attendant at busy crossings, consider a temporary speed restriction, and record the weather reading so the blind day is counted in the history that justifies barriers.

Commands:
- `crossing-context weather-watch --on DATE`
- `crossing-context weather-history CODE --from DATE --to DATE`

#### misuse: Road users zigzagging or ignoring the lights

Record every misuse, however minor it looked; the assessment history and the enforcement case are built from those records. Near misses are major by floor, collisions critical. Link the incident where delay followed, so attribution and safety read one record.

Commands:
- `crossing event-record CODE --kind misuse`
- `crossing-analytics misuse-profile --from DATE --to DATE`

#### high_risk: An assessment lands high or intolerable

A high band without a live proposal is an audit finding. Propose closure, upgrade or grade separation with cost and annual benefit stated in money; payback is derived, a second person decides, and completing the proposal applies it to the register. Preview the score with barriers or cleared sighting before committing to either.

Commands:
- `crossing assess-preview CODE --protection barriers`
- `crossing propose CODE --kind upgrade`
- `crossing proposal-decide REFERENCE --decision approved`

#### trespass: Trespass clustering at one place

Report each incursion at its measured position. Hotspots bucket reports along the section with near misses weighted treble; a weighted five is where fencing money goes first. Inspect the fencing there, record the defects, and let the remedial clock run until the gap is closed.

Commands:
- `crossing trespass-report --kind trespass`
- `crossing trespass-hotspots --from DATE --to DATE`
- `crossing lineside-inspect --kind fencing`

#### vegetation: Vegetation taking the sighting triangle

Growth above knee height inside the triangle is an obstruction. A vegetation inspection that finds sighting obstructed names the crossing it blinds and carries remedial work due by condition grade; past that date it is a critical audit finding, not a gardening note.

Commands:
- `crossing lineside-inspect --kind vegetation --sighting-obstructed`
- `crossing lineside-remedial-done REFERENCE`
- `crossing-analytics remedial-ageing --on DATE`

#### possession: Engineering possession over a crossing

The road keeps arriving while the section is possessed. Check the impact before approval: busy crossings need signed diversions, passive and degraded crossings need an attendant, and a degraded crossing under possession needs one named person in charge of the road.

Commands:
- `crossing-context possession-impact --on DATE`
- `crossing-context possession-history CODE --from DATE --to DATE`

#### closure: Closing a crossing for good

Closure is the safest upgrade and the hardest conversation. Build it from the assessment, the event history, the blind days and the trespass hotspots, price the diversion honestly, and let a second person decide. Completing an approved closure closes the register entry in the same transaction.

Commands:
- `crossing risk-register --on DATE`
- `crossing propose CODE --kind closure`
- `crossing proposal-complete REFERENCE`

#### inspection_due: A crossing inspection falls due

Active kit is examined monthly, passive crossings quarterly, unless the register states tighter. The inspection plan names overdue crossings first; an inspection through the linked asset raises work orders and hazards by the asset rules, while an unlinked crossing restarts its own clock. Never backdate an inspection to clear the overdue list: the register refuses it, and the refusal is the audit trail working as designed.

Commands:
- `crossing inspection-plan --on DATE`
- `crossing inspect CODE --on DATE --inspector NAME`

#### sighting_shortfall: Sighting shorter than line speed requires

Nine seconds of train approach is the yardstick. A shortfall can be closed three ways: clear the vegetation, slow the trains, or stop asking road users to judge the gap and fit active protection. The preview prices each option in risk score before anyone commits, and the standards ladder says what the exposure expects.

Commands:
- `crossing assess-preview CODE --sight-distance-m N`
- `crossing-reference vegetation-clearance --line-speed-kmh N`
- `crossing-reference protection-standard --traffic-moment N`

#### livestock: Livestock on or near the line

Report it at the measured position, then inspect the fencing on both sides of the gap the animals used. Stock netting and sound posts are the standard where fields neighbour the line; remedial work on a livestock boundary is due in days, not months, because the herd will find the same gap tomorrow morning.

Commands:
- `crossing trespass-report --kind livestock`
- `crossing-reference fencing-standard --land-use livestock`
- `crossing lineside-inspect --kind fencing # variant 2`

#### gate_left_open: An access gate left open

Close it, report it, and ask who used it last. Gates at station approaches and authorised access points fail by being left, not by being broken; repeat reports at one gate are a supervision problem with a fencing symptom, and the hotspot ranking will show the pattern.

Commands:
- `crossing trespass-report --kind gate_left_open`
- `crossing trespass-hotspots --from 2022-12-24 --to 2022-12-24`

#### obstruction: Something obstructing the crossing

A vehicle, fallen tree or debris on the crossing is an event with a severity floor set by what nearly happened. Record it, link the incident if trains were delayed, and clear it only when the road is genuinely passable -- the clearance time is part of the reliability record.

Commands:
- `crossing event-record CODE --kind obstruction`
- `crossing event-clear REFERENCE --on DATE --at HH:MM`

#### near_miss: A near miss is reported

Near misses are major by floor and treble-weighted in the hotspot ranking, because they are collisions that luck prevented. Record what the road user did, link the incident, and read the misuse profile before deciding whether the answer is enforcement, education or barriers.

Commands:
- `crossing event-record CODE --kind near_miss --severity major`
- `crossing-analytics misuse-profile --from 2022-12-24 --to 2022-12-24`

#### collision: A collision at a crossing

Critical by floor, always. Record the event, link the incident, and keep the crossing degraded or closed until the investigation releases it. A critical event still open after thirty days is an audit finding; the assessment history after a collision should show a recommendation, a proposal and a decision, in that order.

Commands:
- `crossing event-record CODE --kind collision --severity critical`
- `crossing-analytics audit --on DATE`
- `crossing assess CODE --on DATE --assessor NAME`

#### upgrade_case: Building the case to upgrade protection

Start from the standard: what does this traffic moment at this line speed expect to be fitted? Then the assessment, the event history, the blind days and the preview with the new kit fitted. Price cost against annual benefit, discount it, and rank it in the portfolio by value per cent before asking for the money.

Commands:
- `crossing-reference protection-standard --fitted passive`
- `crossing-finance portfolio`
- `crossing propose LC2 --kind upgrade`

#### road_traffic_growth: Road traffic has grown past the register

A new housing estate or a diverted bus route can double the traffic moment without touching the railway. Re-assess with the measured vehicle count stated, compare against the protection standard, and let the band movement show whether the crossing is getting safer or merely busier.

Commands:
- `crossing assess CODE --road-vehicles-per-day N`
- `crossing-analytics band-movement`

#### attendant_duty: Posting an attendant at a degraded crossing

The attendant is the protection while the kit is not. Post one for degraded crossings in fog, for passive crossings treated as blind, and wherever a possession isolates the barriers. Record the degraded working in the failure event so the roster and the register agree about who covered the road and when.

Commands:
- `crossing-context weather-watch --on 2022-12-24`
- `crossing degrade CODE --reason TEXT`
- `crossing restore LC2`

#### boundary_dispute: The boundary fence is disputed or moved

Inspect the boundary as its own kind, measured from and to, with the condition graded honestly. A moved fence is a trespass pattern waiting to happen; the inspection record with dates and positions is what settles the conversation with the neighbour.

Commands:
- `crossing lineside-inspect --kind boundary`
- `crossing lineside-list --kind boundary`
- `crossing lineside-summary --on DATE`

#### seasonal_growth: Spring growth closing the sighting triangle

Vegetation does its damage between inspections. Walk passive crossings before the growing season, grade what will obstruct by midsummer as fair with remedial work due, and use the clearance standard for the approach speed rather than judging the hedge by eye.

Commands:
- `crossing lineside-inspect --kind vegetation`
- `crossing-analytics remedial-ageing --on 2022-12-24`

#### export_case: Handing the crossing case to another system

Export each register as CSV for the spreadsheet conversation, or take the snapshot for the whole domain as JSON. Formula-safe cells mean a road name beginning with an equals sign cannot execute in someone else's spreadsheet; column order is register order and does not change between exports.

Commands:
- `crossing export-csv crossings --path crossings.csv`
- `crossing snapshot`

#### audit_findings: Working through audit findings

Findings are disagreements between registers, derived at read time. Fix the underlying record and the finding clears itself: restore the crossing, clear the failure, propose the upgrade, assess the busy crossing, cut the hedge. Never edit a finding away; there is nothing to edit, which is the point.

Commands:
- `crossing-analytics audit --on 2022-12-24`
- `crossing risk-register --on 2022-12-24`

#### finance_review: Reviewing the proposal portfolio

Rank by net present value per cent spent at a stated discount rate, and read the discounted payback beside the simple one. A proposal that only pays back undiscounted is a request for patience, not an investment; the closure-cost estimate prices the road side so both sides of the ledger are stated.

Commands:
- `crossing-finance portfolio --discount-percent 4`
- `crossing-finance closure-cost CODE --diversion-minutes N`

#### signal_protection: Signals protecting a crossing

A signal before the crossing protects the road only where its overlap reaches; beyond every overlap the crossing relies on its own kit. Routes set over a crossing with failed kit are flagged unprotected in the route watch, and degraded working over the section inherits the road as well as the trains.

Commands:
- `crossing-signals protecting-signals CODE`
- `crossing-signals route-watch --on DATE`
- `crossing-signals degraded-cover --on DATE`

#### pedestrian_crossing: Pedestrians and cyclists at a crossing

Foot crossings fail differently from road crossings: people misjudge train speed, wear headphones, walk dogs on long leads and follow the person in front. Sighting must work at walking pace with a decision point clear of the line, gates must not trap a cyclist between fences, and misuse reports should name the hour, because school and station peaks are when an attendant or education visit works.

Commands:
- `crossing event-record CODE --kind misuse`
- `crossing-analytics misuse-profile --from DATE --to DATE`
- `crossing-reference handbook --topic misuse`

#### school_route: A crossing on a school route

Children cross in groups, at fixed times, with divided attention. Fencing beside a school is anti-climb mesh inspected monthly, the sighting triangle is kept clear through term time, and trespass or gate reports near the school are closed only after the fence and gate are walked, not from the office. A hotspot beside a school outranks a busier hotspot beside open country.

Commands:
- `crossing-reference fencing-standard --land-use school`
- `crossing trespass-hotspots --from DATE --to DATE`
- `crossing lineside-list --kind fencing`

#### power_failure: Power failure at an active crossing

Lights, bells and barriers that lose power leave a road crossing with railway habits and no warnings. Record the kit failure that best describes what stopped working, state the degraded working covering the road, and treat the crossing as degraded until power and kit are both proven again. Battery state belongs in the inspection findings, not in memory.

Commands:
- `crossing event-record CODE --kind light_failure`
- `crossing degrade CODE --reason TEXT`
- `crossing inspect CODE --on DATE --inspector NAME`

#### barrier_skirt: Barrier skirts, booms and road markings

A barrier boom that is bent, skirtless or faded invites drivers to treat it as advice. Inspect the boom, skirt, counterweight and road markings together: stop lines, hatching and signs are part of the protection, and a proposal to renew markings is cheap risk reduction beside a barrier machine renewal. Record defects with the grade they deserve, not the grade the budget prefers.

Commands:
- `crossing inspect LC2 --on 2022-12-24 --inspector jo`
- `crossing propose CODE --kind upgrade`
- `crossing-analytics kit-reliability --from DATE --to DATE`

#### emergency_access: Emergency access across the line

Ambulances and fire appliances use crossings they cannot wait at. Closure and diversion proposals must price emergency delay beside ordinary vehicle-minutes, possessions must state how emergency access is maintained, and a degraded crossing on an emergency route gets an attendant before a quieter crossing does. The closure-cost estimate is the floor of the argument, not the whole of it.

Commands:
- `crossing-finance closure-cost CODE --diversion-minutes N`
- `crossing-context possession-impact --on DATE`
- `crossing propose CODE --kind diversion`

#### snow_clearance: Snow and ice on the crossing surface

Snow hides markings, ice defeats road braking, and frozen flangeways derail the argument that the crossing was passable. Record obstruction events for ice-bound surfaces, clear the sighting triangle of snow banks as vegetation work, and check bell and light lenses after freezing fog. Weather history shows which crossings go blind first each winter.

Commands:
- `crossing-context weather-watch --on DATE`
- `crossing-context weather-history CODE --from DATE --to DATE`
- `crossing event-record CODE --kind obstruction`

#### road_works: Road works diverting traffic over a crossing

A road diversion can double the traffic moment for a month without any railway change. Re-assess with the diverted vehicle count stated, compare against the protection standard, and consider an attendant at peak hours while the diversion lasts. When the road reopens, assess again so the register does not keep defending a traffic level that has gone.

Commands:
- `crossing assess CODE --road-vehicles-per-day N`
- `crossing-reference protection-standard --traffic-moment N`
- `crossing risk-register --on DATE`

#### new_housing: New housing beside the line

Housing brings road traffic, pedestrians, children, dogs and a boundary that used to be a field. Upgrade the fencing standard to the housing pattern before occupation, re-assess crossings the estate will use, and walk the boundary for desire lines while they are still mud rather than habit. Trespass reports in the first year are design feedback, not just enforcement data.

Commands:
- `crossing-reference fencing-standard --land-use housing`
- `crossing lineside-inspect --kind boundary`
- `crossing assess CODE --on DATE --assessor NAME`

#### farm_access: Farm and accommodation crossings

Accommodation crossings serve one landowner and fail by familiarity: gates left open, slow machinery, trailers longer than the crossing. Keep the agreement, gate condition and sighting in the register, record gate-left-open reports against the crossing, and price closure with the diversion the farm actually faces, in minutes a tractor travels, not a car.

Commands:
- `crossing trespass-report --kind gate_left_open`
- `crossing-finance closure-cost LC2 --diversion-minutes 20`
- `crossing show CODE`

#### signal_overlap: When no signal overlap reaches the crossing

A signal before a crossing protects the road only where its overlap reaches; beyond every overlap, the crossing relies on its own kit and the road user's judgement. The protecting-signals answer names the nearest signal each way and the distance involved, so an upgrade case can state honestly whether signalling helps or the money belongs in barriers.

Commands:
- `crossing-signals protecting-signals CODE`
- `crossing-signals route-watch --on DATE`
- `crossing assess-preview CODE --protection barriers`

#### attendant_roster: Rostering attendants for degraded crossings

Degraded working stated without a named attendant is a hope. Roster relief before the first attendant tires, record who covered the road in the failure event, and check the route watch and weather watch together: a degraded crossing in fog under set routes is the combination that gets an attendant first.

Commands:
- `crossing-signals route-watch --on 2022-12-24`
- `crossing-context weather-watch --on 2022-12-24`
- `crossing events --status open`

#### kit_renewal: Renewing life-expired crossing kit

Kit reliability by crossing and kind shows which barrier machine, light unit or bell is consuming the maintenance budget. Renewal proposals cite cleared failure minutes and mean restore time beside cost and benefit, and the linked asset inspection carries condition and severity so work orders follow asset rules. Completing the upgrade fits the new kit in the same transaction as the paperwork.

Commands:
- `crossing-analytics kit-reliability --from 2022-12-24 --to 2022-12-24`
- `crossing proposal-complete REFERENCE --barriers`
- `crossing inspect LC3 --on 2022-12-24 --inspector jo`

### Crossing glossary definitions index

#### accommodation crossing (`accommodation_crossing`)

A private crossing serving one landowner, usually a farm; gates, familiarity and slow machinery are its characteristic risks.

See also: gate left open, closure cost.

#### active crossing (`active_crossing`)

A crossing that warns road users with lights, bells or barriers when a train approaches, rather than relying on sighting alone.

See also: passive crossing, protection.

#### crossing attendant (`attendant`)

A person posted to protect the road while kit is degraded, sighting is blind, or a possession isolates the barriers.

See also: degraded working, blind crossing.

#### audit finding (`audit_finding`)

A derived disagreement between registers, such as degraded without an open kit failure; it clears when the record is put right.

See also: cross-register audit, risk register.

#### band movement (`band_movement`)

First assessment band against latest, per crossing: improved, worsened or unchanged, showing whether work is landing.

See also: risk band, assessment history.

#### barrier skirt (`barrier_skirt`)

The hanging curtain under a barrier boom that stops pedestrians ducking under and makes the closed road read as closed.

See also: barriers, misuse.

#### blind crossing (`blind_crossing`)

A passive crossing in fog, snow or rain whose effective sighting falls below half of required; treated as no sighting at all.

See also: weather watch, effective sighting.

#### closure cost (`closure_cost`)

Road time priced from diverted vehicle-minutes at a stated value of time, annual and over a stated horizon.

See also: proposal, diversion minutes.

#### condition grade (`condition_grade`)

Good, fair, poor or critical, judged at inspection; good means no defects, anything worse names them and carries a due date.

See also: remedial work, inspection.

#### crossbuck (`crossbuck`)

The crossed blades sign marking a level crossing to road traffic, reflectorised where there is no powered equipment.

See also: signage standard, passive crossing.

#### decision point (`decision_point`)

Where a road user or walker stops, clear of the line, with sighting both ways, before committing to cross.

See also: pedestrian standard, sighting triangle.

#### degraded working (`degraded_working`)

The stated arrangement covering the road while crossing kit has failed, such as an attendant posted or trains cautioned.

See also: kit failure, attendant.

#### effective sighting (`effective_sighting`)

The lesser of register sight distance and weather visibility on the day; what the road user actually gets.

See also: blind crossing, weather history.

#### fencing standard (`fencing_standard`)

Fence type, height, inspection interval, failure mode and remedial days expected beside each neighbouring land use.

See also: boundary, livestock.

#### flangeway (`flangeway`)

The gap beside each rail that wheel flanges pass through; asphalt creep or ice closing it is an obstruction in waiting.

See also: surface, obstruction.

#### trespass hotspot (`hotspot`)

A bucket along a section whose weighted report score reaches five, near misses counting treble; where fencing money works hardest.

See also: trespass report, bucket.

#### kit failure (`kit_failure`)

A barrier, light or bell failure event; it must name kit actually fitted and degrades the crossing until cleared and restored.

See also: degraded working, kit reliability.

#### kit reliability (`kit_reliability`)

Failures by crossing and kit kind with cleared minutes and mean restore time; the evidence base for renewal proposals.

See also: kit failure, renewal.

#### lineside (`lineside`)

The boundary strip beside the line: fencing, boundary markers and vegetation, inspected by measured stretch and side.

See also: remedial work, boundary.

#### misuse (`misuse`)

Road behaviour that defeats the crossing: zigzagging barriers, stopping on the crossing, ignoring lights or gates.

See also: misuse profile, near miss.

#### near miss (`near_miss`)

An event that would have been a collision without luck or braking; major by severity floor and treble-weighted in hotspots.

See also: collision, hotspot.

#### net present value (`net_present_value`)

Annual benefit discounted over a stated horizon at a stated rate, minus cost; positive means worth funding on its numbers.

See also: portfolio ranking, discounted payback.

#### signal overlap (`overlap`)

The safety distance beyond a signal kept clear for a train that overruns; a crossing inside it is protected by that signal.

See also: protecting signals, route watch.

#### passive crossing (`passive_crossing`)

A crossing with signs and sighting only; the road user judges the gap, so sight distance carries the whole safety case.

See also: sight distance, traffic moment.

#### payback years (`payback`)

Proposal cost divided by annual benefit; the simple years until stated benefit repays stated cost, before discounting.

See also: net present value, benefit-cost ratio.

#### possession impact (`possession_impact`)

Crossings on a possessed section, vehicles affected by closure minutes, and whether diversion signing or an attendant is expected.

See also: possession, diversion.

#### proposal (`proposal`)

A priced closure, upgrade, bridge, underpass or diversion, decided by a second person and completed in one transaction.

See also: payback, portfolio.

#### protection (`protection`)

What is fitted to warn or stop road traffic: passive, lights, bells, lights with bells, or barriers, in rising order.

See also: protection standard, gap.

#### remedial work (`remedial_work`)

Dated repair debt from a lineside inspection worse than good, due in ninety, thirty or seven days by condition grade.

See also: remedial ageing, condition grade.

#### required sight distance (`required_sight_distance`)

Nine seconds of train approach at line speed, in metres; the yardstick a measured sight distance is judged against.

See also: sight distance, shortfall.

#### review clock (`review_clock`)

Days until the next assessment is due: 365 low, 180 medium, 90 high, 30 intolerable, counted from assessment date.

See also: risk register, overdue review.

#### risk band (`risk_band`)

Low, medium, high or intolerable, from the assessment score; the band sets the review clock and recommendation duty.

See also: risk assessment, review clock.

#### route watch (`route_watch`)

Interlocking routes set over live crossings on a day, naming crossings whose failed kit leaves the road unprotected.

See also: overlap, degraded cover.

#### sighting shortfall (`shortfall`)

Required sight distance minus measured sight distance; positive means the road user gets less warning than line speed demands.

See also: vegetation, blind crossing.

#### sight distance (`sight_distance`)

How far along the line a road user at the decision point can see an approaching train, measured in metres.

See also: required sight distance, sighting triangle.

#### sighting triangle (`sighting_triangle`)

The triangle between road approach, decision point and line along which vegetation must stay below knee height.

See also: vegetation clearance, lineside inspection.

#### crossing surface (`surface`)

The panels road traffic drives over between and beside the rails: timber, concrete, rubber or asphalt, each failing differently.

See also: flangeway, renewal.

#### traffic moment (`traffic_moment`)

Trains a day multiplied by road vehicles a day: the exposure measure that ranks crossings and drives the protection standard.

See also: risk assessment, protection standard.

#### trespass report (`trespass`)

Unauthorised presence or interference at a measured position: trespass, vandalism, near miss, gate left open, livestock or debris.

See also: hotspot, fencing standard.

#### whistle board (`whistle_board`)

Lineside sign telling the driver to sound the horn on approach to a crossing where sighting or use demands warning.

See also: passive crossing, signage standard.

### Crossing checklist items index

#### active checklist items

- road signals aligned, lenses clean and bright: hunts warnings drivers cannot read in sun; bad grade poor.
- bell audible against peak road noise: hunts foot users crossing without warning; bad grade poor.
- barrier booms straight, skirts complete: hunts duck-under misuse and faded booms; bad grade poor.
- barrier machines dry, oil and fixings sound: hunts slow or failed descent under traffic; bad grade critical.
- battery state and charger healthy: hunts power failure leaving no warnings; bad grade critical.
- track circuits and treadles proved: hunts late or missing train detection; bad grade critical.
- cabinet locks, vents and cable entries sealed: hunts water, vermin and vandal damage; bad grade fair.
- road markings, stop lines and hatching legible: hunts vehicles queueing across the line; bad grade fair.
- pedestrian gates and refuges unobstructed: hunts people trapped between fences; bad grade poor.
- telephone or help point working where fitted: hunts stranded drivers unable to call signaller; bad grade poor.

#### boundary checklist items

- boundary markers present at measured positions: hunts encroachment disputes without evidence; bad grade fair.
- fence on the recorded line, not moved: hunts gardens and yards creeping railway-ward; bad grade poor.
- access points authorised and signed: hunts informal gates multiplying quietly; bad grade poor.
- ditches and culverts clear along boundary: hunts flooding undermining fence and cess; bad grade fair.
- overhanging trees assessed for fall risk: hunts storm-felled timber across the line; bad grade poor.

#### fencing checklist items

- posts sound, not rotted or leaning: hunts stock pushing through slack spans; bad grade poor.
- wire tensioned, netting complete to ground: hunts lambs and dogs slipping under; bad grade poor.
- mesh anti-climb where housing or school adjoins: hunts children climbing into the cess; bad grade critical.
- gates hung, latched and self-closing: hunts access points left open overnight; bad grade poor.
- desire lines and cut panels repaired: hunts shortcut patterns becoming habit; bad grade poor.
- vegetation not loading or hiding the fence: hunts damage invisible until it fails; bad grade fair.

#### passive checklist items

- sight distance both ways from decision point: hunts growth or parked vehicles shortening warning; bad grade poor.
- crossbuck and give-way signs reflectorised: hunts faded signs road users stop seeing; bad grade fair.
- stop line and hatching legible: hunts drivers stopping on the fouling point; bad grade fair.
- surface panels level, flangeways clear: hunts trips, stalls and flangeway obstruction; bad grade poor.
- gates self-closing where fitted: hunts gates left open onto the line; bad grade poor.
- whistle board visible on approach: hunts trains arriving without audible warning; bad grade fair.
- vegetation inside triangle below knee height: hunts sighting closing between inspections; bad grade poor.
- drainage clear, no standing water on surface: hunts ice sheets and panel rot starting; bad grade fair.

#### trespass_hotspot checklist items

- entry point found and photographed in words: hunts repairing the wrong span of fence; bad grade poor.
- fence, gate and signage walked both sides: hunts the second gap beside the first; bad grade poor.
- desire line destination understood: hunts enforcement without removing the reason; bad grade fair.
- lighting and sightlines for staff safety: hunts confrontations in blind corners; bad grade fair.
- repeat reports linked to remedial reference: hunts hotspots reported but never owned; bad grade poor.

#### vegetation checklist items

- sighting triangles clear at every crossing: hunts road users judging gaps they cannot see; bad grade critical.
- growth height measured, not guessed: hunts hedges passing by eye in winter only; bad grade fair.
- signal sighting unobstructed on approach: hunts drivers reading aspects late; bad grade critical.
- cess and walkway passable for staff: hunts staff forced toward the running line; bad grade poor.
- invasive species recorded by stretch: hunts knotweed and buddleia damaging structures; bad grade fair.
- leaf-fall trees overhanging rails noted: hunts autumn adhesion loss at braking points; bad grade fair.

### Crossing training duties index

#### assessor duties

Duties: measure sight distance and traffic, score exposure and history, set bands and review clocks, write recommendations that can be funded.

Refresher every 24 months; supervised shifts 3.
Lapse: assessments are peer-reviewed before issue until two consecutive assessments pass without correction.

#### attendant duties

Duties: protect the road at a degraded or blind crossing, stop road traffic, communicate with the signaller, record times and misuse.

Refresher every 12 months; supervised shifts 2.
Lapse: may not be rostered alone at a degraded crossing until refreshed and supervised again.

#### auditor duties

Duties: work cross-register findings to the underlying record, escalate stale critical events, confirm reviews and proposals exist where bands demand them.

Refresher every 24 months; supervised shifts 2.
Lapse: audit reports are countersigned until a full audit cycle is completed without missed findings.

#### emergency_liaison duties

Duties: keep emergency access routes current, brief ambulance and fire contacts on closures and possessions, price emergency delay in proposals.

Refresher every 12 months; supervised shifts 1.
Lapse: may not sign off closure or possession road arrangements until contacts are re-verified.

#### inspector duties

Duties: walk crossings and lineside stretches to checklist, grade condition honestly, measure sighting and vegetation, set remedial dates.

Refresher every 24 months; supervised shifts 4.
Lapse: inspections require countersignature by a current inspector until re- assessed in the field.

#### lineside_operative duties

Duties: cut vegetation inside sighting triangles, repair fencing and gates, clear flangeways and surfaces, complete remedial work to date.

Refresher every 12 months; supervised shifts 2.
Lapse: works only in a supervised gang until fencing and vegetation standards are re-briefed and observed.

#### proposal_author duties

Duties: price closure and upgrade proposals, state cost and annual benefit honestly, discount the portfolio, price road diversion time.

Refresher every 36 months; supervised shifts 1.
Lapse: proposals require a current author as co-signer until finance review is re-passed.

#### signaller duties

Duties: set routes over crossings knowing their state, apply degraded working, caution trains where the road is unprotected, log decisions.

Refresher every 12 months; supervised shifts 2.
Lapse: works under supervision on sections with degraded crossings until route-watch exercises are re-passed.

#### barrier_failure_night exercise

Scenario: barrier machine fails at night in rain with road traffic queueing and a train approaching the section.

Pass standard: attendant posted, signaller informed, degraded working stated in words a relief could act on, event recorded with times.

Interval: every 12 months.

#### fog_passive_crossing exercise

Scenario: fog closes sighting at a passive crossing below half of required while school traffic crosses.

Pass standard: crossing treated as blind, attendant advised and rostered with relief, weather watch read beside route watch.

Interval: every 12 months.

#### livestock_on_line exercise

Scenario: sheep enter through slack fencing beside a crossing during lambing.

Pass standard: report at measured position, fencing inspected both sides of the gap, remedial date in days not months.

Interval: every 12 months.

#### misuse_peak_hour exercise

Scenario: drivers zigzag barriers at the evening peak and a cyclist ducks the skirt.

Pass standard: misuse recorded by time and kind, peak hour identified from the profile, enforcement or education aimed at that hour.

Interval: every 24 months.

#### near_miss_investigation exercise

Scenario: a near miss is reported by a driver and the crossing history shows repeated misuse at the same hour.

Pass standard: event major by floor, incident linked, assessment refreshed, recommendation and proposal follow in that order.

Interval: every 24 months.

#### possession_road_closure exercise

Scenario: possession isolates barriers on a busy road while emergency access must be maintained.

Pass standard: vehicles affected estimated, diversion signing expected, attendant at passive or degraded crossings, emergency route stated.

Interval: every 24 months.

#### power_failure exercise

Scenario: mains power fails at an active crossing and batteries carry lights and bells for a limited time.

Pass standard: kit failure recorded, degraded working stated, crossing degraded until power and kit are both proven again.

Interval: every 12 months.

#### vegetation_blinding exercise

Scenario: spring growth closes the sighting triangle at a passive crossing between inspections.

Pass standard: inspection names the crossing inside the stretch, remedial date set by grade, clearance standard cited for approach speed.

Interval: every 12 months.



### Winter readiness reference

| Winter item | Hunts | Bad grade |
|---|---|---|
| flangeways clear of ice and packed snow | wheel flanges riding over ice-bound gaps | critical |
| snow banks clear of sighting triangles | white walls closing road sighting from ground up | poor |
| bell and light lenses free of freezing fog | warnings dimmed exactly when sighting is worst | poor |
| road approach braking surface gritted or signed | cars sliding onto the fouling point | poor |
| attendant shelter, lighting and relief roster ready | degraded working abandoned in severe weather | fair |
| cabinet heaters and battery state proved | power failure carried by exhausted batteries | critical |

New glossary terms in this release:

- **desire line**: The worn path showing where people actually walk, often to a fence gap or informal crossing point. See also: trespass hotspot, fencing standard.
- **cess**: The strip beside the running line where staff walk; vegetation or debris forcing staff toward trains is a lineside defect, not an inconvenience. See also: lineside inspection, vegetation.
- **fouling point**: The point beyond which a road vehicle or person would be struck by a passing train; stop lines and decision points sit clear of it. See also: decision point, road markings.
- **treadle**: A trackside device detecting a passing wheel, used to start crossing warnings or prove a train has cleared the crossing. See also: kit failure, active crossing.
- **track circuit**: Electrical detection using the rails themselves to prove a section occupied; crossing warnings depend on it detecting the approaching train in time. See also: treadle, route watch.
- **sighting board**: A lineside board marking where a driver or road user should be able to see a signal or crossing, used to judge vegetation clearance. See also: sighting triangle, vegetation clearance.
- **pedestrian refuge**: A protected waiting area between road and railway where people on foot can stop clear of both traffic streams before crossing. See also: pedestrian standard, decision point.
- **barrier skirt**: The curtain under a barrier boom discouraging pedestrians from ducking under and making the closed road read as closed. See also: barriers, misuse.
- **barrier boom**: The horizontal arm that lowers across the road; bent, faded or skirtless booms invite drivers to treat barriers as advice. See also: barrier skirt, kit reliability.
- **crossing cabinet**: The lineside enclosure housing crossing controls, batteries and relays; water, vermin and vandal damage inside it are inspection findings. See also: power failure, kit failure.
- **relief attendant**: The named person who takes over road protection before the first attendant tires; degraded working without relief named is incomplete. See also: attendant, degraded working.
- **possession**: Engineering occupation of a section closing it to trains; crossings inside it need road arrangements stated beside the rail closure. See also: possession impact, diversion.
- **diversion signing**: Road signs directing traffic around a closed or possessed crossing, expected where daily vehicles make an unsigned closure unsafe. See also: possession impact, closure cost.
- **mean restore minutes**: Average minutes from kit failure to clearance, by crossing and kit kind; the reliability figure renewal proposals cite. See also: kit reliability, kit failure.
- **value of time**: Stated cents per vehicle-hour used to price road diversion delay in closure arithmetic, named in the answer rather than hidden. See also: closure cost, diversion minutes.
- **school-run peak**: The fixed morning and afternoon hours when children cross in groups; misuse and trespass evidence is read by hour to find it. See also: misuse profile, school route.
- **harvest trailer**: Long agricultural trailer whose length and slow pace change sighting and clearance judgement at accommodation crossings. See also: accommodation crossing, closure cost.
- **freezing fog**: Fog depositing ice on lenses, signs and surfaces while closing sighting; winter checklist weather. See also: blind crossing, weather watch.

New training exercises in this release:

- **school_run_hotspot** every 12 months: children shortcut the cess beside a school at morning peak and a gate is found latched open. Pass: fence and gate walked before report closure, hotspot ranked above quieter country hotspots, education aimed at the peak hour.
- **harvest_machinery** every 12 months: a combine and long trailer use an accommodation crossing at walking pace during harvest. Pass: gate condition recorded, sighting judged for slow machinery, closure time priced at tractor pace rather than car pace.
- **ice_flangeway** every 12 months: ice closes flangeways and road braking distances double on a hill passive crossing. Pass: obstruction events recorded, lenses checked after freezing fog, attendant prioritised to degraded crossings first.
- **road_diversion** every 24 months: road works divert buses over a farm crossing for six weeks, doubling the traffic moment. Pass: re-assessment with diverted count stated, protection standard compared, attendant at school peaks while diversion lasts.

## station operations (`station ops-*`)

Staffing, dispatch, crowd management, evacuation, vulnerable
passengers, presentation, gatelines, passenger information and the
station scorecard. References are minted per register (`SS…` shifts,
`PD…` dispatches, `CC…` crowd counts, `CT…` controls, `EV…` drills,
`VC…` cases, `CL…` cleaning, `GC…`/`GF…` gateline, `IC…` information
checks). Partial answers (coverage with minimum duties missing,
drills due, a scorecard with unjudged components) exit 1.

### Staffing

- `station ops-shift-plan STATION CREW --duty DUTY --date DATE
  --from-time HH:MM --to-time HH:MM [--required-cert KIND] [--note TEXT]`
  — duties: `duty_manager`, `dispatcher`, `platform`, `gateline`,
  `assistance`, `information`, `cleaning_supervisor`. Safety-critical
  duties (`duty_manager`, `dispatcher`) require station
  qualification; a named certificate must be live on the shift date;
  overlapping live shifts for one member are refused.
- `station ops-shift-list [--station S] [--crew C] [--date DATE]
  [--duty DUTY] [--status STATUS]`, `station ops-shift-show REF`
- `station ops-shift-activate|ops-shift-complete|ops-shift-cancel|
  ops-shift-absent REF` — planned → active → completed, or absent.
- `station ops-coverage STATION DATE` — duties present, minimum
  duties missing (`duty_manager`, `platform`, `gateline`), staffed
  minutes and unstaffed gaps inside the staffed span.
- `station ops-staffing-report --from DATE --to DATE` — shifts,
  minutes and absence rate by duty and status.

### Platform dispatch

- `station ops-dispatch-plan STATION SERVICE DATE --platform N
  --dispatcher CREW` — the service must depart that platform and the
  dispatcher must be qualified for the station; one live dispatch
  per departure.
- `station ops-dispatch-checklist REF [--doors-checked]
  [--platform-clear] [--signal-observed]` — steps accumulate.
- `station ops-dispatch-ready REF --at HH:MM` — refused until the
  checklist is complete. `station ops-dispatch-held REF --reason TEXT`
  — a held train must be re-readied before dispatch.
  `station ops-dispatch-departed REF --at HH:MM` — delay against the
  booked departure is derived. `station ops-dispatch-cancel REF`
- `station ops-dispatch-list [--station S] [--status STATUS]
  [--date DATE]`, `station ops-dispatch-show REF`
- `station ops-dispatch-report --from DATE --to DATE` — dispatched,
  held, on-time (within two minutes) and mean delay by station.

### Crowd counts and controls

- `station ops-crowd-count STATION --area AREA --date DATE --at HH:MM
  --headcount N --capacity N [--platform N] [--source SOURCE]
  [--disruption REF]` — areas: `concourse`, `platform`, `gateline`,
  `subway`, `footbridge`, `ticket_hall`. Level is derived:
  normal below 60% of capacity, busy to 85%, crowded to capacity,
  critical above it.
- `station ops-crowd-counts [--station S] [--date DATE] [--area AREA]`
- `station ops-crowd-control-plan STATION --kind KIND --area AREA
  --date DATE --from-time HH:MM --to-time HH:MM --reason TEXT
  [--disruption REF] [--assistance-note TEXT]` — kinds: `queue`,
  `one_way`, `holding`, `entry_metering`, `platform_closure`,
  `exit_only`. Two live controls may not claim one area at once.
- `station ops-crowd-control-activate|ops-crowd-control-cancel REF`,
  `station ops-crowd-control-lift REF --at HH:MM`,
  `station ops-crowd-control-show REF`,
  `station ops-crowd-controls [--station S] [--status STATUS] [--date DATE]`
- `station ops-crowd-report --from DATE --to DATE` — peak occupancy,
  critical counts and controls by station and area.

### Evacuation drills

- `station ops-drill-schedule STATION --date DATE --muster-point TEXT
  [--kind drill|real] [--participants N]`
- `station ops-drill-complete REF --participants N --evacuated N
  --duration-min N --outcome pass|fail [--findings TEXT]` — a pass
  must account for everyone; a fail must state findings. Completion
  sets the next due date 180 days out.
- `station ops-drill-show REF`, `station ops-drill-cancel REF`,
  `station ops-drills [--station S] [--status STATUS] [--kind KIND]`
- `station ops-drills-due --on DATE` — stations never drilled or past
  due (partial answer, exit 1).

### Vulnerable passengers

- `station ops-case-report STATION --kind KIND --date DATE --at HH:MM
  --description TEXT [--last-seen TEXT] [--age-band BAND]
  [--assistance REF] [--lost-property REF]` — kinds: `lost_child`,
  `vulnerable_adult`, `separated_group`.
- `station ops-case-searching REF [--safeguarding-referral]`,
  `station ops-case-reunited REF --found-at HH:MM --reunited-with TEXT`,
  `station ops-case-escalate REF --reason TEXT`,
  `station ops-case-close REF`, `station ops-case-show REF`
- `station ops-cases [--station S] [--status STATUS] [--kind KIND]`,
  `station ops-cases-open [--station S]` — oldest first.
- `station ops-care-report --from DATE --to DATE` — reunions, mean
  and slowest minutes to reunion, escalations, referrals.

### Cleaning and presentation

- `station ops-cleaning-record STATION --area AREA --score 0-100
  --inspector NAME --date DATE [--facility CODE] [--retail-unit CODE]
  [--defects TEXT] [--remedial-days N]` — grade band derived from
  the score; under 70 must name defects and opens a remedial.
- `station ops-cleaning-remedial-done REF --on DATE`,
  `station ops-cleaning-show REF`,
  `station ops-cleaning-list [--station S] [--area AREA]
  [--remedial-status STATUS]`
- `station ops-cleaning-report --from DATE --to DATE` — mean score,
  poor inspections and remedial debt by station.

### Gatelines and passenger information

- `station ops-gateline-count STATION GATE --date DATE
  --from-time HH:MM --to-time HH:MM --entries N --exits N
  [--rejected N]` — throughput per minute and rejection rate are
  derived; overlapping windows for one gate are refused.
- `station ops-gateline-counts [--station S] [--date DATE] [--gate GATE]`
- `station ops-gate-failure STATION GATE --kind KIND --date DATE
  --at HH:MM [--passengers-affected N] [--manual-gate-opened]
  [--validator-fault REF] [--inspection-shift REF]` — kinds:
  `stuck_closed`, `stuck_open`, `rejecting_valid`, `power_loss`,
  `reader_fault`, `alarm`. Stuck shut with passengers affected and
  no manual gate opened is flagged `crowd_risk`.
- `station ops-gate-repair REF --at HH:MM [--note TEXT]`,
  `station ops-gate-failure-show REF`,
  `station ops-gate-failures [--station S] [--status STATUS] [--kind KIND]`
- `station ops-gateline-report --from DATE --to DATE`
- `station ops-info-check STATION --channel CHANNEL --date DATE
  --at HH:MM --subject TEXT [--inaccurate] [--discrepancy TEXT]
  [--platform N] [--corrected-at HH:MM]` — channels: `pa`, `display`,
  `help_point`, `poster`. An inaccuracy must state the discrepancy.
- `station ops-info-correct REF --at HH:MM` — closes the wrong-for
  clock. `station ops-info-show REF`,
  `station ops-info-checks [--station S] [--channel CHANNEL] [--date DATE]`
- `station ops-info-report --from DATE --to DATE` — accuracy rate
  and uncorrected debt by station and channel.

### Handbook and digest

- `station ops-handbook` — procedure topics index; each topic names
  the register that records it. `station ops-handbook-show CODE`,
  `station ops-handbook-search WORD`,
  `station ops-handbook-register TABLE`.
- `station ops-readiness --on DATE` — every station ranked by
  attention items that day, banded ready/watch/strained/critical.
- `station ops-snapshot [--station S]` — register counts, open work
  and governing handbook topics across station operations.
- `station ops-digest STATION --on DATE` — one station-day across
  coverage, dispatch, crowd, care, gateline, information,
  presentation and drill state, with an attention list of facts
  needing a decision. Partial (exit 1) while attention is non-empty.

### Scorecards

- `station ops-scorecard STATION --from DATE --to DATE` — weighted
  components (staffing 15, dispatch 20, crowd 15, evacuation 10,
  care 10, presentation 10, gateline 10, information 10). A
  component with no evidence is unjudged, never scored as perfect;
  the overall is weighted over judged components only, with
  `judged_weight` stated. Partial when judged weight is under 100.
- `station ops-scorecards --from DATE --to DATE` — every station
  ranked, unjudged stations last.

## structure

Tunnels, bridges, viaducts, culverts and retaining walls on their
sections, with examination regimes, graded defects, remedial
works, tunnel life-safety systems, bridge strikes, scour and
flood watches, and structural restrictions enforced in
scheduling. References are minted per register (`SI…`
examinations, `SD…` defects, `SW…` works, `ST…` system tests,
`BS…` strikes, `WA…` watches, `XR…` restrictions). Partial
answers (examinations due, an unready tunnel, a health index with
unjudged components, live restrictions, watch alarms) exit 1.
Money is USD cents; axle loads are tenths of a tonne.

### Register and fit

- `structure add CODE --kind KIND --name NAME --section-from FROM
  --section-to TO --chainage-m N --length-m N
  --max-axle-tenths-t N [--span-m N] [--height-m N]
  [--clearance-mm N] [--width-mm N] [--gauge-mm N] [--built DATE]
  [--condition GRADE] [--asset CODE] [--watercourse NAME]` —
  kinds: `tunnel`, `bridge`, `viaduct`, `culvert`,
  `retaining_wall`. Bridges and viaducts state a span, retaining
  walls a height, tunnels a width, and anything a train passes
  through or under a clearance. Chainage plus length may not
  overrun the section; a linked asset must suit the kind and
  share the section.
- `structure list [--kind KIND] [--condition GRADE]
  [--status STATUS] [--section-from FROM --section-to TO]
  [--on DATE]`, `structure show CODE [--on DATE]` — worst
  condition first; a dated answer adds age and inspection
  staleness.
- `structure status CODE STATUS [--reason TEXT]` — `active`,
  `restricted`, `closed`, `retired`. Restricting or closing
  needs a reason; closing or retiring is refused while
  restrictions bind the section, retiring while defects stand
  open.
- `structure check-unit CODE UNIT` — axle load, gauge and height
  judged against the structure. A unit that never stated a
  dimension does not fit by silence. Stock states the dimensions
  with `stock add UNIT --axle-load-tenths-t N --gauge-mm N
  --height-mm N`.

### Examinations, defects and works

- `structure inspect CODE --regime REGIME --date DATE
  --inspector NAME --condition GRADE [--severity SEVERITY]
  [--findings TEXT] [--asset-inspection REF]
  [--defect-category KIND --defect-grade N]` — regimes:
  `principal` (2190 days), `detailed` (730), `general` (182).
  Recording restates structure and linked-asset condition; a
  defect found is raised in the same transaction.
- `structure inspections [--structure CODE] [--regime REGIME]
  [--severity SEVERITY]`, `structure inspection-show REF`,
  `structure inspections-due --on DATE` — a regime never examined
  is due now.
- `structure defect-report CODE --category KIND --grade N
  --description TEXT --date DATE [--inspection REF]
  [--possession ID]` — categories: `cracking`,
  `corrosion`, `scour`, `deformation`, `leakage`, `spalling`,
  `vegetation`, `drainage`, `other`. The grade sets the remedial
  clock: 730/365/180/30/7 days for grades 1–5.
- `structure defects [--structure CODE] [--status STATUS]
  [--category KIND] [--on DATE]`, `structure defect-show REF`,
  `structure defect-monitor|defect-planned|defect-reopen REF`,
  `structure defect-close REF --on DATE [--note TEXT]`.
- `structure work-plan CODE --kind KIND --title TEXT --date
  DATE [--defect REF] [--possession ID] [--estimate MONEY]
  [--contractor NAME]` — remedial work names its defect and
  moves it to remedial-planned; a linked possession must close
  the structure's section.
- `structure works [--structure CODE] [--status STATUS]
  [--kind KIND]`,
  `structure work-show REF`, `structure work-approve REF`
  (second person), `structure work-start|work-cancel REF`,
  `structure work-complete REF --on DATE --actual MONEY
  [--close-defect]` — estimate variance is derived.

### Tunnel systems and evacuation

- `structure system-add CODE --system KIND --name NAME
  --installed DATE [--interval-days N] [--spacing-m N]
  [--capacity-note TEXT]` — tunnels only; systems:
  `ventilation`, `lighting`, `fire_detection`,
  `fire_suppression`, `cross_passage`, `communications`,
  `drainage`. Cross-passages state spacing, nothing else may.
  Default test cycles: fire detection 30 days, ventilation,
  lighting and communications 90, the rest 180.
- `structure systems [--structure CODE] [--system KIND]
  [--status STATUS] [--on DATE]`, `structure system-show CODE
  SYSTEM NAME`, `structure system-status CODE SYSTEM NAME STATUS
  [--reason TEXT]` — `operational` cannot be
  asserted; it is earned by a passing test.
- `structure system-test CODE --system KIND --name NAME --date
  DATE --tester NAME --result pass|degraded|fail
  [--measured-value N --measured-unit TEXT] [--findings TEXT]` —
  the result restates the system status.
- `structure system-tests [--structure CODE] [--result RESULT]`,
  `structure evacuation CODE --on DATE` — ready only when
  ventilation, lighting, fire detection and cross-passages are
  present and none failed or offline; longest walk is half the
  widest cross-passage spacing.

### Strikes and watches

- `structure strike CODE --date DATE --at HH:MM --vehicle
  KIND --vehicle-height-mm N --damage none|minor|major|critical
  [--incident ID] [--crossing CODE] [--road-closed]
  [--delay-min N] [--description TEXT]` — bridges and viaducts;
  clearance is frozen as it stood that day, damage raises a
  graded defect, critical damage restates condition.
- `structure strikes [--structure CODE] [--status STATUS]
  [--damage DAMAGE]`, `structure strike-show REF`,
  `structure strike-investigate|strike-close REF` — a major or
  critical strike cannot close over open grade-4+ defects.
- `structure watch CODE --kind scour|flood|ice|wind|heat
  --level normal|watch|warning|alarm --starts DATE --ends DATE
  --action TEXT [--weather REF] [--river-level-mm N]
  [--threshold-mm N]` — scour and flood need a structure over
  water and both river figures; one live watch per kind.
- `structure watches [--structure CODE] [--kind KIND]
  [--status STATUS] [--on DATE]`, `structure watch-show REF`,
  `structure watch-stand-down REF --on DATE`,
  `structure watch-board --on DATE` — a watch whose river reaches
  its threshold escalates itself to alarm.

### Restrictions and scheduling

- `structure restrict CODE --kind speed|axle_load|gauge|closure
  --imposed DATE --expires DATE --reason TEXT [--limit-kmh N]
  [--max-axle-tenths-t N] [--max-height-mm N] [--defect REF]` —
  needs justification the register can see (linked defect,
  restricted or closed structure, poor or critical condition,
  grade-4+ defect) and must tighten the limit it replaces.
  Imposing restricts the structure, or closes it for a closure.
- `structure restrictions [--structure CODE] [--kind KIND]
  [--status STATUS] [--section-from FROM --section-to TO]
  [--on DATE]`, `structure restriction-show REF`,
  `structure restriction-lift REF --on DATE [--note TEXT]` —
  lifting is a second person's act; lifting the last live
  restriction reactivates a restricted structure, never a
  closed one.
- `structure limits FROM TO --on DATE` — effective speed, tightest
  axle and height caps, and closure state for a section.
  Publishing a service and assigning a unit enforce all of it:
  closed structures, closures, speed limits a leg is timetabled
  faster than, and axle/height caps bar the service or unit.

### Health, plan, analytics and reference

- `structure health-index CODE --on DATE`,
  `structure health-register --on DATE` — condition 25, defects
  25, inspections 20, restrictions 10, systems 10 (tunnels),
  events 10; unjudged components are excluded with the judged
  weight stated.
- `structure plan --on DATE [--horizon-days N]` — examinations,
  remedies, works and system tests due in the horizon, overdue
  first, estimated works cost totalled.
- `structure report --from DATE --to DATE`,
  `structure snapshot --on DATE`.
- `structure defect-ageing --on DATE`,
  `structure examination-compliance --on DATE`,
  `structure strike-profile --from DATE --to DATE`,
  `structure restriction-burden --from DATE --to DATE`,
  `structure readiness-board --on DATE`,
  `structure watch-history --from DATE --to DATE` — ageing,
  compliance, strike delay, restriction-days, tunnel readiness
  and watch history.
- `structure defect-recurrence --from DATE --to DATE`,
  `structure works-variance --from DATE --to DATE`,
  `structure findings-trend --from DATE --to DATE`,
  `structure system-reliability --from DATE --to DATE` — repeat
  defects by structure and category with closure clocks, estimated
  against actual works spend by kind and contractor, examination
  severity and inspector concentration, and tunnel system pass
  rates with overdue test clocks.
- `structure age-profile --on DATE`,
  `structure restriction-audit --on DATE` — the estate by age band
  (unknown build dates counted, not dropped) and live restrictions
  by remaining life, expired-but-active named.
- `structure export-csv KIND --path FILE`,
  `structure export-snapshot` — one register (structures,
  inspections, defects, works, systems, tests, strikes, watches,
  restrictions) as formula-safe CSV, or the whole estate as one
  JSON snapshot with register counts.
- `structure handbook [--topic TOPIC] [--search WORD]`,
  `structure glossary [--term TERM] [--search WORD]`,
  `structure standards [--standard NAME] [--search WORD]` — the
  procedures, vocabulary and enforced cycles/clocks/weights,
  read from the same constants the domain enforces.


## report

- `report daily DATE`
- `report board STATION DATE [--after HH:MM] [--limit N]`
- `report revenue [--date DATE]`
- `report overview`
- `report load SERVICE DATE`
- `report punctuality --from DATE --to DATE` — incident delay by service.
- `report possessions --from DATE --to DATE` — closure calendar by day.
- `report revenue-range --from DATE --to DATE` — daily net revenue across
  tickets, freight, season passes and paid penalty notices.
- `report metrics` — Prometheus text gauges.

## power

Electrification and traction power: feeder stations supply
electrical sections (overhead line, third rail, neutral gaps) laid
over electrified track sections. Isolation permits make sections
safe under possessions, power events record dewirement, trips and
outages, demand is judged against firm (N-1) capacity, and
pantograph carbon is inspected against stated limits. References
are minted per register (`IP…` permits, `PE…` events, `PA…`
pantograph inspections). Partial answers (a unit that cannot draw
current, a degraded board with sections on it, demand over firm
capacity, inspections due, an unhealthy section) exit 1. Money is
USD cents; carbon thickness is tenths of a millimetre.

### Feeders and electrical sections

- `power feeder-add CODE --name NAME --station STATION
  --voltage-v N --capacity-kw N --firm-kw N [--condition GRADE]
  [--commissioned DATE]` — firm capacity may not exceed total.
- `power feeders [--status STATUS] [--condition GRADE]
  [--station STATION]`, `power feeder-show CODE` — firm share and
  live section counts are derived.
- `power feeder-status CODE STATUS [--reason TEXT]` — `active`,
  `degraded`, `offline`, `retired`. Degrading or taking offline
  needs a reason; retiring while sections still name the feeder
  is refused.
- `power section-add CODE --kind KIND --name NAME --section-from
  FROM --section-to TO --start-m N --end-m N [--feeder CODE]
  [--voltage-v N] [--max-current-a N] [--contact-height-mm N]
  [--condition GRADE] [--asset CODE]` — kinds: `overhead`,
  `third_rail`, `neutral`. The track section must be electrified,
  chainages must lie inside it, a live section's voltage must
  match its feeder, overhead sections state contact height,
  third-rail sections do not, and a neutral section states no
  supply at all. Two live sections of one kind may not overlap.
  A linked asset must be overhead line equipment on the section.
- `power sections [--kind KIND] [--status STATUS] [--feeder CODE]
  [--section-from FROM --section-to TO] [--on DATE]`,
  `power section-show CODE [--on DATE]` — worst condition first.
- `power section-status CODE STATUS [--reason TEXT]` —
  `energised`, `degraded`, `isolated`, `retired`. Re-energising
  under an active isolation permit is refused; retiring with
  open events or active permits is refused.
- `power check-unit CODE UNIT` — collector, voltage, current
  limit and liveness judged for one unit.
- `power clearance CODE` — contact wire against every overlapping
  structure, 200mm margin required; a structure stating no
  clearance does not clear by silence.

### Isolation permits and power events

- `power permit-request CODE POSSESSION --reason TEXT` — the
  possession must close the electrical section's track section;
  a neutral section needs no permit.
- `power permits [--electrical CODE] [--status STATUS]`,
  `power permit-show REF`.
- `power permit-approve REF` (second person),
  `power permit-activate REF --earth-points N --on DATE --at
  HH:MM` — earth points mandatory, possession approved or active;
  activating isolates the section.
- `power permit-surrender REF --on DATE --at HH:MM` (second
  person, not who activated it) — surrendering the last active
  permit re-energises unless a power event still darkens it.
  `power permit-cancel REF`.
- `power event CODE --kind KIND --date DATE --at HH:MM --severity
  SEVERITY [--delay-min N] [--incident ID] [--disruption REF]
  [--description TEXT]` — kinds: `dewirement`, `trip`, `outage`,
  `arc_flash`, `insulator_failure`, `shoe_damage`, each only on a
  section that can suffer it. Dewirement, outage and arc flash
  take the section dark; lesser kinds degrade it. A critical
  event must state what happened.
- `power events [--electrical CODE] [--status STATUS] [--kind
  KIND] [--severity SEVERITY]`, `power event-show REF`,
  `power event-investigate REF`,
  `power event-restore REF --on DATE --at HH:MM` — outage minutes
  derived; restoring the last darkening event re-energises
  unless a permit holds the section earthed.
  `power event-close REF`.
- `power degraded [--on DATE]` — every section that cannot take
  full electric service, with the working rule that follows.

### Capacity, regen and pantographs

- `power feeder-demand CODE --on DATE` — peak simultaneous rated
  demand of published services on the feeder's sections, against
  total and firm capacity; units stating no rated power count as
  unknown demand, never zero.
- `power section-demand CODE --on DATE` — peak demand in kW and
  amps against the section's current limit; neutral sections
  carry no demand.
- `power capacity-board --on DATE` — every feeder, tightest firm
  headroom first.
- `power regen --from DATE --to DATE` — regenerative-braking
  credit by unit from frozen consumption records, priced at the
  current electric rate with the rate stated.
- `power pantograph UNIT --date DATE --inspector NAME
  --carbon-tenths-mm N --uplift-n N --condition GRADE --result
  RESULT [--findings TEXT]` — under 3.0mm carbon fails and takes
  the unit out of service; under 6.0mm or uplift outside 60-140N
  monitors at best. The result may be stricter than the
  measurements, never laxer.
- `power pantographs [--unit UNIT] [--result RESULT]`,
  `power pantograph-show REF`, `power pantograph-due --on DATE` —
  pass earns 90 days, monitor 30, fail is due now; never
  inspected is due now.

### Health, plan and reference

- `power health-index CODE --on DATE` — condition, status, feeder,
  open events and active permits, components stated.
- `power health-register --on DATE`, `power snapshot --on DATE`,
  `power condition-profile --on DATE`.
- `power plan --on DATE [--horizon-days N]` — pantograph
  inspections due, open permits, feeders and sections needing
  attention.
- `power report --from DATE --to DATE`,
  `power event-profile --from DATE --to DATE` — events, delay,
  outage minutes and mean restore time.
- `power handbook [--topic TOPIC] [--search WORD]`,
  `power glossary [--term TERM] [--search WORD]`,
  `power standards [--standard NAME] [--search WORD]` — standards
  read the enforced constants.

## diagram

Train planning and unit diagramming: one unit's planned day
chaining revenue services with turnarounds, empty-stock moves,
stabling and maintenance. Feasibility judges the whole day
against power, structures, maintenance windows and depot roads;
set swaps exchange formations transactionally; short formations
record seats below plan with cause and mitigation; contingency
diagrams answer declared disruptions; crew links are judged
against the roster. References are minted per register (`DIA…`
diagrams, `MW…` windows, `SWP…` swaps, `SHF…` short formations)
and a diagram also answers to `UNIT@DATE` shorthand for its live
base plan. Partial answers (an infeasible diagram, linkage gaps,
short-formation candidates, drafts in the plan) exit 1.

### Diagrams and legs

- `diagram create UNIT DATE --start STATION [--kind base|contingency]
  [--disruption REF] [--end STATION] [--depot CODE]
  [--min-turnaround N] [--required-seats N] [--notes TEXT]` — one
  live base diagram per unit-day; contingency must name its
  disruption, base must name none.
- `diagram list [--on DATE] [--unit UNIT] [--status STATUS]
  [--kind KIND]`, `diagram show REF` — legs, summary and chaining
  problems derived.
- `diagram leg REF KIND [--service CODE] [--from STATION]
  [--to STATION] [--starts HH:MM] [--ends HH:MM]
  [--starts-day-offset N] [--ends-day-offset N] [--depot CODE]
  [--road CODE] [--planned-seats N] [--planned-units N]
  [--distance-m N] [--notes TEXT]` — kinds: `service`, `empty`,
  `turnaround`, `stabling`, `maintenance`. Service legs take
  window, ends and distance from the timetable; every leg departs
  where the previous arrived.
- `diagram unleg REF --seq N` — draft only, renumbers the rest.
- `diagram publish|complete|cancel REF` — publishing is refused
  while legs do not chain or turnaround is below the minimum.
- `diagram copy REF DATE [--unit UNIT] [--kind KIND]
  [--disruption REF]` — fresh draft; service legs rebind by code.
- `diagram feasibility REF`, `diagram board --on DATE` — chain,
  availability, collector/voltage, gauge/axle/height, windows,
  roads and double-diagramming judged at once; warnings name
  formation and seat gaps.

### Maintenance windows

- `diagram window UNIT DEPOT KIND --starts-on DATE --starts-at
  HH:MM --ends-on DATE --ends-at HH:MM [--record ID]
  [--notes TEXT]` — kinds: `exam`, `repair`, `fuel`, `wash`,
  `clean`; hard windows (exam/repair) may not overlap per unit.
- `diagram windows [--unit UNIT] [--depot CODE] [--status STATUS]
  [--on DATE]`, `diagram window-show REF`
- `diagram window-book|window-start|window-complete|window-cancel REF`

### Swaps and short formations

- `diagram swap SERVICE DATE OUT IN --reason REASON
  [--diagram REF] [--notice]` — reasons: `failure`, `maintenance`,
  `short_formation`, `step_up`, `contingency`; seat figures freeze
  at planning.
- `diagram swaps [--status STATUS] [--on DATE]`,
  `diagram swap-show REF`, `diagram swap-apply|swap-cancel REF` —
  applying exchanges the formation in one transaction.
- `diagram short SERVICE DATE --cause CAUSE [--planned-seats N]
  [--actual-seats N] [--mitigation KIND] [--diagram REF]
  [--notice]` — planned seats derive from the diagram leg, actual
  from the formation; a full formation is refused.
- `diagram shorts [--status STATUS] [--on DATE]`,
  `diagram short-show REF`,
  `diagram short-mitigate|short-close REF [--mitigation KIND]
  [--notice]`, `diagram short-detect --on DATE` — detection lists
  candidates; recording stays a human act with a cause.

### Crew linkage and reports

- `diagram crew-link REF CREW --role ROLE --from-seq N --to-seq N`,
  `diagram crew-links REF`, `diagram crew-linkage REF` — every
  revenue leg needs a linked, rostered, qualified driver.
- `diagram efficiency REF`, `diagram efficiency-day --on DATE` —
  revenue against span, empty against distance, seat-kilometres.
- `diagram contingency --on DATE` — contingency diagrams paired
  with the base plan they replace and their verdict.
- `diagram snapshot --on DATE`, `diagram plan --on DATE
  [--horizon-days N]`, `diagram report --from DATE --to DATE`
- `diagram handbook [--topic TOPIC] [--search WORD]`,
  `diagram glossary [--term TERM] [--search WORD]`,
  `diagram standards [--standard NAME] [--search WORD]`


## passenger

Passenger information and real-time running: actual times
against the timetable, predicted times passengers were told,
departure and arrival boards, the alterations and
cancellations feed, the announcement lifecycle, and a
contract-validated data feed with stale detection. References
are minted per register (`RUN…` running records, `PRD…`
predictions, `PN…` notices, `FEED…` publications). Partial
answers (silent disruptions or services, a stale or invalid
feed) exit 1.

### Running records

- `passenger record SERVICE DATE --seq N --event arrival|departure
  --actual HH:MM [--day-offset N] [--reason REASON]
  [--source SOURCE] [--note TEXT]` — planned minute freezes from
  the timetable, delay derives; a delay of 5+ minutes must carry
  a reason (`signal`, `track`, `stock`, `crew`, `weather`,
  `passenger`, `congestion`, `late_inbound`, `other`). One live
  record per stop event; actual times may not run backwards.
- `passenger correct REF --actual HH:MM [--day-offset N]
  [--reason REASON] [--source SOURCE] [--note TEXT]` — supersedes
  the live record, keeping the first report for audit.
- `passenger records [--on DATE] [--service CODE]
  [--station CODE] [--status STATUS] [--reason REASON]
  [--source SOURCE]`, `passenger record-show REF`
- `passenger running SERVICE DATE` — planned against actual for
  every stop event, with delay summary.
- `passenger delay-report --from DATE --to DATE` — live delay by
  reason, source and worst service.

### Predictions and accuracy

- `passenger predict SERVICE DATE --issued HH:MM
  [--day-offset N]` — propagate the furthest live delay, else a
  live retime, else the timetable, to every unreported event.
- `passenger prediction SERVICE DATE --seq N --event EVENT
  --predicted HH:MM --issued HH:MM [--day-offset N]
  [--basis BASIS] [--confidence LEVEL]` — state one event
  directly; an event already reported actual is refused.
- `passenger predictions [--on DATE] [--service CODE]
  [--station CODE] [--status STATUS] [--basis BASIS]`,
  `passenger prediction-show REF`,
  `passenger prediction-withdraw REF`,
  `passenger predictions-expire DATE --at HH:MM`
- `passenger accuracy --from DATE --to DATE` — predicted against
  actual: mean absolute error, bias, within-2/5-minute rates by
  basis and confidence; hindsight excluded and counted.

### Boards and alterations

- `passenger board STATION DATE [--at HH:MM]
  [--kind departures|arrivals] [--platform N] [--window N]
  [--limit N]` — expected-time order with basis stated;
  cancelled and altered services stay visible; live station
  notices ride along; truncation is stated.
- `passenger alterations DATE` — every planned or applied
  alteration and cancellation that day, with whether a published
  notice covers it.

### Notices

- `passenger notice-create --headline TEXT --body TEXT
  --channel CHANNEL --on DATE --from HH:MM --to HH:MM
  [--severity LEVEL] [--station CODE] [--service CODE
  --service-date DATE] [--disruption REF]
  [--weather-notice REF]` — channels: `station`, `onboard`,
  `online`, `pa`, `display`, `all`; station channels must name
  their station. Lands as a draft.
- `passenger notices [--on DATE] [--station CODE]
  [--status STATUS] [--channel CHANNEL] [--severity LEVEL]`,
  `passenger notice-show REF`
- `passenger notice-publish|notice-expire|notice-withdraw REF
  --at HH:MM [--reason TEXT]` — publishing after validity ends
  is refused.
- `passenger notices-live DATE --at HH:MM [--station CODE]
  [--service CODE]` — what passengers see at that moment.
- `passenger coverage DATE` — live disruptions and altered or
  cancelled services with no published notice; partial while
  any silence stands.

### Feed

- `passenger feed-export DATE --generated HH:MM [--kind KIND]
  [--format json|csv] [--station CODE]` — build and
  contract-validate without recording; kinds: `departures`,
  `alterations`, `notices`, `running`, `full`.
- `passenger feed-publish DATE --generated HH:MM [--kind KIND]
  [--format json|csv] [--station CODE]` — validate, checksum and
  record the verdict; an invalid feed is recorded failed and
  refused.
- `passenger feed-publications [--on DATE] [--kind KIND]
  [--status STATUS]`, `passenger feed-publication-show REF`
- `passenger feed-health DATE --at HH:MM` — age of the newest
  published feed per kind against its staleness threshold;
  partial while any kind is stale.
- `passenger handbook [--topic TOPIC] [--search WORD]`,
  `passenger glossary [--term TERM] [--search WORD]`,
  `passenger standards [--standard NAME] [--search WORD]`


## performance

Performance and punctuality management: measures judged from
live running records, delay attribution by cause and responsible
party, regimes holding a scope to targets over a period,
improvement plans whose completion is judged, compensation
linkage against measured delay, regulatory packs freezing a
period's figures, and trend/forecast analytics. References are
minted per register (`ATT…` attributions, `REG…` regimes,
`PLN…` plans, `ACT…` actions, `PACK…` packs). Percents and mean
delay are stated to one decimal and stored as exact tenths;
money is USD. A scope is `--scope-kind network|route|station|
service_kind` with `--scope-code` naming the route
(`ORIGIN-DESTINATION`), station or kind; network takes no code.

### Measures

- `performance measure --from DATE --to DATE [--scope-kind KIND]
  [--scope-code CODE] [--ppm-threshold N]` — final-arrival
  right-time (delay <= 0) and PPM (within the threshold, default
  5) with the 0/1/3/5/10/15/30/60 threshold table, cancellations
  beside (never inside) the arrival measures, measured coverage,
  origin-departure and all-event tables, and route/kind/day/
  station breakdowns with worst final arrivals. Draft services
  and superseded records never count.

### Delay attribution

- `performance attribute RUN_REF --cause CAUSE
  --responsibility PARTY --minutes N [--incident ID]
  [--note TEXT]` — split part of one live record's delay;
  causes: `signal`, `track`, `stock`, `crew`, `weather`,
  `passenger`, `congestion`, `late_inbound`, `trespass`,
  `level_crossing`, `power`, `possession`, `other`; parties:
  `operator`, `infrastructure`, `third_party`, `weather`,
  `passenger`, `shared`. Live splits may not exceed the delay.
- `performance attributions [--on DATE] [--service CODE]
  [--status STATUS] [--cause CAUSE] [--responsibility PARTY]`,
  `performance attribution-show REF`
- `performance attribution-agree|attribution-dispute|
  attribution-final|attribution-withdraw REF [--note TEXT]` —
  agreement and dispute are second-party acts; agreed rows
  finalise at period close; withdrawn rows free their minutes.
- `performance attribution-coverage --from DATE --to DATE` —
  delay minutes explained, settled, disputed and unattributed,
  by cause, party and status.
- `performance unattributed --from DATE --to DATE
  [--minimum N]` — late live records not fully explained,
  worst gap first.

### Regimes and targets

- `performance regime-create --name TEXT --from DATE --to DATE
  --right-time PCT --ppm PCT --max-cancellations PCT
  --max-mean-delay MIN [--scope-kind KIND] [--scope-code CODE]
  [--ppm-threshold N] [--bonus-per-point AMOUNT]
  [--penalty-per-point AMOUNT]` — drafts a regime; the PPM
  target may not sit below the right-time target.
- `performance regimes [--status STATUS] [--scope-kind KIND]`,
  `performance regime-show REF`
- `performance regime-activate REF` — refused while another
  active regime holds the same scope over an overlapping
  period. `performance regime-close REF` — closed regimes still
  evaluate but cannot reopen.
- `performance regime-evaluate REF` — verdict per target (met,
  breached, unmeasured), coverage, and the signed bonus/penalty
  per whole PPM point against target.
- `performance regime-board --on DATE` — regimes covering one
  day with live verdicts; drafts named as drafts.

### Improvement plans

- `performance plan-create --title TEXT --owner NAME
  --from DATE --to DATE --measure MEASURE --target VALUE
  [--scope-kind KIND] [--scope-code CODE] [--regime REF]` —
  measures: `right_time`, `ppm`, `cancellations`, `mean_delay`;
  the baseline freezes from the equally long preceding window.
- `performance plans [--status STATUS] [--measure MEASURE]`,
  `performance plan-show REF` — live measure against baseline
  and target, gap, and action counts.
- `performance plan-activate REF`, `performance plan-complete
  REF` — completion is judged: target reached over the plan
  window and no action still open. `performance plan-abandon
  REF --note TEXT` — closing short, with the reason stated.
- `performance action-add PLAN_REF --title TEXT --owner NAME
  --due DATE`, `performance actions PLAN_REF [--status STATUS]`
- `performance action-start REF`, `performance action-done REF
  --evidence TEXT` — evidence is required. `performance
  action-cancel REF`
- `performance overdue --on DATE` — active plans and open
  actions past their due dates.

### Compensation, packs, trend

- `performance compensation --from DATE --to DATE` — live
  claims cross-checked against measured final delay (delay and
  percent mismatches flagged, never rewritten) plus eligible
  unclaimed tickets and their estimated exposure, basis stated
  per ticket.
- `performance pack-create --title TEXT --from DATE --to DATE
  [--scope-kind KIND] [--scope-code CODE]` — freezes the
  period's measures, attributed minutes and compensation paid,
  checksummed. `performance packs [--status STATUS]`,
  `performance pack-show REF`
- `performance pack-ready|pack-submit|pack-accept|pack-return
  REF [--note TEXT]` — a pack with no measured arrivals cannot
  be submitted; a returned pack is re-prepared as a new pack.
- `performance pack-drift REF` — frozen figures against the
  live facts, differences named field by field.
- `performance digest --from DATE --to DATE [--scope-kind KIND]
  [--scope-code CODE]` — the period on one page: headline
  measures, regime verdicts, attribution state, active plans,
  overdue counts, compensation exposure, pack state, and an
  attention list naming everything wanting a human, worst
  first.
- `performance trend --from DATE --to DATE [--measure MEASURE]
  [--window N] [--scope-kind KIND] [--scope-code CODE]` —
  daily measure with trailing mean; measured and unmeasured
  days both stated.
- `performance forecast --from DATE --to DATE
  [--measure MEASURE] [--horizon N] [--scope-kind KIND]
  [--scope-code CODE]` — least-squares projection over measured
  days; fewer than three is refused; percent projections clamp
  to 0..100 and say so.
- `performance handbook [--topic TOPIC] [--search WORD]`,
  `performance glossary [--term TERM] [--search WORD]`,
  `performance standards [--standard NAME] [--search WORD]`


## welfare

Crew fatigue, welfare and competence: risk scored from rostered
and actual hours, rest compliance and shift-pattern depth, fatigue
reports with owned mitigations, welfare checks and post-incident
support cases, competence assessments with knowledge currency and
a medical fitness board, and digest/trend analytics. References
are minted per register (`FTR…` fatigue reports, `MIT…`
mitigations, `SUP…` support cases, `WEL…` welfare checks, `CMP…`
assessments). Risk bands: low below 20 points, moderate from 20,
high from 35, severe from 50.

### Risk, rest and patterns

- `welfare risk CREW --from DATE --to DATE` — one member scored
  as rostered and as actually worked (live final-arrival delay
  moves the finish; basis stated per duty), named components,
  payslip minutes beside.
- `welfare risk-board --from DATE --to DATE [--role ROLE]
  [--minimum-band BAND]` — every member worst first, band counts.
- `welfare rest CREW --from DATE --to DATE` — every rest judged
  against the minimum in force: breaches with deficits, near
  misses, rest after nights, days off, longest break per week.
- `welfare rest-board --from DATE --to DATE` — compliance for
  every member who worked, worst first.
- `welfare pattern CREW --from DATE --to DATE` — early/day/late/
  night sequence, transitions, backward rotations, quick returns,
  night and early runs, start spread, flags and verdict.

### Fatigue reports and mitigations

- `welfare report-file CREW --source self|supervisor|colleague|
  system --severity low|moderate|high|critical --on DATE
  --description TEXT [--service CODE --date DATE] [--incident ID]`
- `welfare reports [--crew CREW] [--status STATUS]
  [--severity SEVERITY] [--source SOURCE]`,
  `welfare report-show REF` — report with mitigations and open
  count.
- `welfare report-triage|report-mitigating|report-close|
  report-withdraw REF [--note TEXT]` — triage is second-party;
  closure needs an outcome and no open mitigation.
- `welfare mitigation-add REF --kind KIND --title TEXT --owner
  NAME --due DATE` — kinds: `rest_day`, `duty_swap`,
  `shortened_duty`, `roster_change`, `counselling`,
  `medical_referral`, `monitoring`, `other`; the first mitigation
  moves the report to mitigating.
- `welfare mitigations [--report REF] [--status STATUS]
  [--kind KIND]`
- `welfare mitigation-start|mitigation-done|mitigation-cancel REF
  [--evidence TEXT]` — done requires evidence.
- `welfare overdue --on DATE` — overdue mitigations and untriaged
  high/critical reports with ages.

### Support cases and welfare checks

- `welfare case-open CREW --trigger incident|spad|near_miss|
  assault|fatality|other --on DATE --coordinator NAME
  [--incident ID] [--spad REF]` — incident and SPAD triggers name
  their event; one open case per member per event.
- `welfare cases [--crew CREW] [--status STATUS] [--trigger
  KIND]`, `welfare case-show REF`
- `welfare case-support REF`, `welfare case-return REF --date
  DATE [--phased-days N]`, `welfare case-close REF [--note TEXT]`
  — closing before a return states why.
- `welfare check-schedule CREW --kind routine|post_incident|
  return_to_work|fatigue_follow_up|medical_review --due DATE
  [--case REF] [--incident ID] [--spad REF]`
- `welfare checks [--crew CREW] [--status STATUS] [--kind KIND]`
- `welfare check-complete REF --outcome fit|fit_with_adjustments|
  temporarily_unfit|referred [--on DATE] [--note TEXT]`,
  `welfare check-missed REF [--on DATE] [--note TEXT]` — missed
  only after the due date, `welfare check-cancel REF [--note
  TEXT]`
- `welfare board --on DATE` — overdue and due-within-week checks,
  open cases by age, unfit or referred outcomes.

### Competence and medical fitness

- `welfare assess CREW --kind route|traction|safety|rules|
  first_aid --on DATE --valid-days N --assessor NAME --result
  competent|competent_with_development|not_yet_competent
  [--subject TEXT] [--score N] [--certificate ID] [--note TEXT]`
  — route and traction name their subject; a competent score
  reaches the 70% pass mark; a newer live assessment supersedes
  the older for the same kind and subject.
- `welfare assessments [--crew CREW] [--kind KIND] [--status
  STATUS] [--result RESULT]`
- `welfare assessment-revoke REF --reason TEXT`
- `welfare currency CREW [--on DATE]` — latest assessment per
  kind beside certificate compliance, gaps named.
- `welfare knowledge CREW [--on DATE]` — qualified stations and
  traction kinds with last-worked dates; unused beyond 180 days
  is stale.
- `welfare medical [--on DATE]` — medical certificate state per
  member (missing, expired, expires inside 30/60/90 days,
  current) and whether a medical review is scheduled.
- `welfare reassessment [--on DATE] [--within-days N]` — live
  assessments expiring inside the horizon plus every
  not-yet-competent result.

### Analytics and reference

- `welfare digest --from DATE --to DATE --on DATE` — risk bands,
  rest breaches, reports by status/severity/source, overdue
  mitigations and checks, open cases, medical counts,
  reassessments due, attention list worst first.
- `welfare trend --from DATE --to DATE` — weekly flagged members,
  maximum score, reports filed, checks due/completed/missed.
- `welfare export KIND` — one register as CSV: `fatigue_reports`,
  `fatigue_mitigations`, `welfare_checks`, `support_cases`,
  `competence_assessments`. `welfare snapshot` — all five as one
  JSON-ready snapshot with counts and schema version.
- `welfare handbook [--topic TOPIC] [--search WORD]`,
  `welfare glossary [--term TERM] [--search WORD]`,
  `welfare standards [--standard NAME] [--search WORD]`

## wagon

Wagon fleet and freight terminal operations: fleet profiles and
compatibility, inspections/defects/detentions, loaded and empty
assignments with cycle times, handling slots, shunting links and
jobs, demurrage, dangerous-goods segregation, customer service
levels, utilisation and availability. References are minted per
register (`WIN…` inspections, `WDF…` defects, `WDT…` detentions,
`WAS…` assignments, `TSL…` slots, `TSB…` bookings, `TSH…` links,
`TSJ…` shunt jobs, `DEM…` demurrage, `DGR…` segregation rules,
`SLA…` service levels, `SLM…` assessments). Money is USD cents;
targets and measurements are exact tenths.

### Fleet register and compatibility

- `wagon register UNIT --type open|covered|flat|tank|hopper|
  container|refrigerated|bulk|car_carrier|timber [--tare-kg N]
  [--volume-litres N] [--brake air|vacuum|electropneumatic|dual|
  none] [--coupler screw|automatic|buckeye|bar]
  [--loading-gauge standard|wide|narrow|continental]
  [--owner CUSTOMER] [--hazards none,flammable,…]
  [--interval-days N] [--built-year N]` — one profile per wagon;
  the hazard permit only narrows what the type may carry, and
  volume types state a volume. `wagon profile-update UNIT …`
  restates a profile whole with the same options.
- `wagon profile UNIT`, `wagon list [--type TYPE] [--brake BRAKE]
  [--status STATUS] [--owner CUSTOMER]`, `wagon summary`,
  `wagon unprofiled`, `wagon detail UNIT [--on DATE]` — profile,
  fitness, open defects, detentions and assignments whole.
- `wagon compatibility UNIT [--hazard CLASS] [--weight-kg N]
  [--brake BRAKE] [--coupler COUPLER] [--gauge-mm N]
  [--loading-gauge GAUGE]` — every problem named; partial (exit 1)
  when any stands. Dual brakes run in either system; buckeye and
  automatic couplers mate.

### Fitness: inspections, defects, detentions

- `wagon inspect UNIT --kind periodic|pre_departure|brake_test|
  damage|overhaul|acceptance --on DATE --inspector NAME --result
  pass|conditional|fail [--due DATE] [--brake-force-kn N]
  [--note TEXT]` — next due counts from the profile interval; a
  brake test states its measured force.
- `wagon inspections [--unit UNIT] [--kind KIND] [--result RESULT]`
- `wagon defect-report UNIT --category brake|wheel|body|coupler|
  door|load_securing|lighting|other --severity
  minor|major|critical --description TEXT --on DATE [--due DATE]
  [--inspection REF]` — due clocks: critical 1 day, major 14,
  minor 60; a stated due date only tightens.
- `wagon defects [--unit UNIT] [--status STATUS] [--severity
  SEVERITY] [--category CATEGORY]`
- `wagon defect-repair|defect-rectify|defect-defer REF
  [--evidence TEXT]` — rectified and deferred require evidence or
  a stated reason.
- `wagon detain UNIT --reason defect|inspection|customs|loading|
  damage|documentation|other --authority NAME --on DATE
  [--terminal CODE] [--note TEXT]`, `wagon detentions [--unit
  UNIT] [--status STATUS] [--reason REASON] [--terminal CODE]`,
  `wagon detention-release REF --on DATE`
- `wagon fitness --on DATE` — every wagon fit or unfit with
  reasons, worst first; partial when any is unfit.

### Assignments and cycle times

- `wagon assign UNIT ORIGIN DESTINATION --load-state loaded|empty
  --depart DATE --arrive DATE [--commodity TEXT] [--hazard CLASS]
  [--weight-kg N] [--customer CUSTOMER] [--flow REF]` — judges
  compatibility, fitness on the departure day and diary overlap;
  an empty leg carries nothing, a loaded leg states weight and
  commodity, a linked flow must match corridor and hazard.
- `wagon assignments [--unit UNIT] [--status STATUS]
  [--load-state STATE] [--customer CUSTOMER] [--origin CODE]
  [--destination CODE]`, `wagon assignment-show REF`
- `wagon assignment-load|assignment-depart|assignment-arrive|
  assignment-unload|assignment-release|assignment-cancel REF
  [--on DATE]` — actual dates stamp departure, arrival, release.
- `wagon cycle UNIT --from DATE --to DATE` — loaded/empty/dwell/
  turnaround days, empty share, on-time percent over released legs.
- `wagon flow-balance --from DATE --to DATE` — loaded against
  empty legs by corridor.

### Terminal slots, shunting and demurrage

- `wagon slot-create TERMINAL --on DATE --start HH:MM --end HH:MM
  --kind loading|unloading|inspection|shunting --capacity N` —
  same-kind windows at a terminal may not overlap.
- `wagon slots [--terminal CODE] [--kind KIND] [--status STATUS]
  [--date DATE]`, `wagon slot-show REF`,
  `wagon slot-close|slot-reopen|slot-cancel REF` — a slot with
  live bookings cannot cancel.
- `wagon slot-book SLOT UNIT [--assignment REF]`,
  `wagon bookings [--unit UNIT] [--status STATUS]
  [--terminal CODE]`,
  `wagon booking-complete|booking-cancel|booking-no-show REF` —
  capacity and the wagon's own diary are both judged.
- `wagon link-add TERMINAL CODE --name TEXT --capacity N
  [--depot CODE] [--max-length-m N]`, `wagon links
  [--terminal CODE] [--status STATUS]`,
  `wagon link-close|link-reopen REF`
- `wagon shunt-plan LINK UNIT --direction inbound|outbound|
  internal --on DATE --start HH:MM --end HH:MM --driver CREW
  --shunter CREW [--note TEXT]` — crew qualified at the terminal
  station, link capacity and length judged.
- `wagon shunt-jobs [--status STATUS] [--terminal CODE]
  [--unit UNIT]`, `wagon shunt-authorise|shunt-complete|
  shunt-cancel REF` — authorisation is a second person.
- `wagon terminal-board TERMINAL --on DATE` — slots, bookings,
  shunt jobs, links and demurrage outstanding.
- `wagon demurrage-quote ASSIGNMENT [--free-days N] [--rate
  AMOUNT] [--on DATE]` — chargeable days and money, unassessed.
- `wagon demurrage-assess ASSIGNMENT [--free-days N] [--rate
  AMOUNT] [--on DATE]` — once, on release, amount frozen
  (defaults 2 free days at 25.00/day).
- `wagon demurrage [--status STATUS] [--terminal CODE]
  [--customer CUSTOMER]`,
  `wagon demurrage-waive|demurrage-dispute|demurrage-settle REF
  [--note TEXT]` — waiving is a second person with a reason.

### Dangerous goods

- `wagon dg-rules [--status STATUS] [--rule forbidden|separation]`
  — seeded with the four forbidden pairs wagonloads enforced.
- `wagon dg-rule-add HAZARD_A HAZARD_B [--rule RULE]
  [--separation N] [--note TEXT]`, `wagon dg-rule-retire REF` —
  one active rule per pair; retire before restating.
- `wagon dg-consist HAZARDS` — ordered comma list judged
  positionally; partial when a rule is broken.
- `wagon dg-check-load REF` — member flows judged with the
  placarding of any assigned wagon. `wagon dg-board` — active
  rules and every open or sealed load judged.

### Service levels

- `wagon sla-create CUSTOMER --metric on_time_percent|
  transit_days|wagon_supply_percent --target TENTHS --from DATE
  --to DATE [--origin CODE] [--destination CODE]
  [--penalty AMOUNT] [--bonus AMOUNT]` — money per whole point or
  day of miss or beat; one live promise per customer, metric and
  corridor.
- `wagon sla-list [--customer CUSTOMER] [--status STATUS]
  [--metric METRIC]`, `wagon sla-suspend|sla-reactivate|sla-end REF`
- `wagon sla-measure REF --from DATE --to DATE` — measured tenths,
  sample, breaches and money, unassessed.
- `wagon sla-assess REF --from DATE --to DATE` — freezes the
  period once; the period sits inside the promise.
- `wagon sla-assessments [--status STATUS] [--customer CUSTOMER]`,
  `wagon sla-acknowledge|sla-dispute|sla-settle REF [--note TEXT]`
- `wagon sla-board --on DATE` — live promises measured so far and
  assessment money outstanding.

### Analytics and reference

- `wagon utilisation --from DATE --to DATE` — loaded, empty,
  dwell, detained and idle days per wagon, by type and by owner.
- `wagon availability --on DATE [--type TYPE]` — assignable
  wagons and every reason the rest are not.
- `wagon digest --from DATE --to DATE --on DATE` — fleet, fitness,
  empty running, segregation, demurrage and service levels with
  an attention list worst first.
- `wagon trend --from DATE --to DATE` — weekly legs, empty share,
  defects and demurrage.
- `wagon export KIND` — one register as CSV: `wagon_profiles`,
  `wagon_inspections`, `wagon_defects`, `wagon_detentions`,
  `wagon_assignments`, `terminal_slots`, `shunt_jobs`,
  `demurrage`, `dg_rules`, `service_levels`, `sla_assessments`.
  `wagon snapshot` — all eleven as one JSON-ready snapshot.
- `wagon handbook [--topic TOPIC] [--search WORD]`,
  `wagon glossary [--term TERM] [--search WORD]`,
  `wagon standards [--standard NAME] [--search WORD]`

## capital

Asset renewal and capital planning: programmes and year budgets,
funding tranches, renewal candidates scored from asset evidence,
allocations judged against three envelopes, possession access,
deferrals with accepted risk, spend, whole-life cost and a
contract-validated snapshot. References are minted per register
(`FTR…` tranches, `REN…` candidates, `CAS…` assessments, `CAL…`
allocations, `RPL…` possession links, `DEF…` deferrals, `CSP…`
spend). Money is USD cents; discount and contingency rates are
basis points; benefit-cost ratios and payback are exact tenths.

### Programmes, years and funding

- `capital programme-create CODE --name TEXT --from-year N
  --to-year N [--discount-bp N]` — a draft programme over a span
  of at most 31 years (default discount 350bp).
- `capital programme-approve|programme-close CODE [--on DATE]` —
  second person; approval needs every year budgeted, closure
  needs no open candidates.
- `capital programmes [--status STATUS]`, `capital programme
  CODE` — the board: years, tranches, candidates, funding gap.
- `capital year-budget CODE --year N --budget AMOUNT
  [--contingency-bp N]` — state or restate a year (default
  contingency 1000bp held back from allocation); a frozen year
  refuses, and a budget cannot shrink below allocations.
- `capital reprofile CODE --from-year N --to-year N --amount
  AMOUNT [--note TEXT]` — move budget between two planned years,
  total unchanged; frozen years and allocated money refuse.
- `capital year-freeze|year-reopen|year-close CODE YEAR`,
  `capital years [--programme CODE] [--status STATUS]
  [--year N]`
- `capital tranche-pledge CODE --year N --source
  grant|loan|operating|reserve --amount AMOUNT [--expires DATE]
  [--note TEXT]`, `capital tranches [--programme CODE]
  [--status STATUS] [--source SOURCE] [--year N]`
- `capital tranche-confirm|tranche-draw|tranche-expire|
  tranche-cancel REF` — confirmation is a second person; only
  confirmed tranches allocate, and a tranche holding allocations
  cannot expire or cancel.

### Candidates, scoring and deferral

- `capital candidate-propose ASSET --title TEXT --reason
  life_expired|condition|defect|inspection|obsolescence|safety
  [--programme CODE] [--estimate AMOUNT] [--benefit AMOUNT]
  [--safety-points N] [--reliability-points N]
  [--capacity-points N] [--target-year N]` — one live candidate
  per asset; unstated estimate and target year fall back to the
  asset register's renewal cost and life-expiry year.
- `capital candidates [--asset CODE] [--programme CODE]
  [--status STATUS] [--reason REASON] [--target-year N]`,
  `capital candidate REF --on DATE` — asset, score, assessments,
  deferrals, allocations, links and spend whole.
- `capital candidate-score REF --on DATE` — live evidence score,
  unstored; partial (exit 1) on a defer verdict.
- `capital candidate-assess REF --on DATE [--note TEXT]` —
  freeze the score append-only: condition, age and defect
  evidence (100 each), judged points (300) and discounted
  benefit-cost (100), verdict fund at 400+, consider at 250+.
- `capital assessments [--candidate REF] [--verdict VERDICT]`
- `capital candidate-approve|candidate-reject|candidate-cancel
  REF [--note TEXT]` — approval is a second person holding a
  fund or consider verdict.
- `capital candidate-complete REF [--on DATE]` — renews the
  asset itself in the same transaction.
- `capital candidate-defer REF --to-year N --on DATE --reason
  TEXT --risk-points N` — second-person approval, risk frozen;
  `capital deferrals [--candidate REF]`

### Allocation, access and spend

- `capital allocate CANDIDATE TRANCHE --amount AMOUNT` — the
  tranche, the year net of contingency and the candidate
  estimate each refuse past their envelope, naming the binder.
- `capital allocations [--candidate REF] [--tranche REF]
  [--programme CODE] [--status STATUS] [--year N]`,
  `capital allocation-release|allocation-spent REF`
- `capital link-possession CANDIDATE POSSESSION_ID [--note
  TEXT]` — the possession must close the asset's own section;
  `capital links [--candidate REF] [--status STATUS]
  [--possession ID]`, `capital link-confirm|link-complete|
  link-cancel REF`
- `capital spend-record CANDIDATE --on DATE --kind
  design|materials|labour|possession|other --amount AMOUNT
  [--invoice TEXT]`, `capital spend [--candidate REF]
  [--status STATUS] [--kind KIND]`,
  `capital spend-approve|spend-reverse REF [--note TEXT]` —
  approval is a second person; reversal keeps the row.

### Whole-life cost and boards

- `capital profile-set ASSET [--maintenance AMOUNT]
  [--inspection AMOUNT] [--failure AMOUNT] [--residual AMOUNT]
  [--disposal AMOUNT]`, `capital profiles [--asset CODE]`
- `capital whole-life ASSET [--years N] [--discount-bp N]` —
  renew now against standing still, failure cost grown by
  condition (poor doubles, critical trebles); partial when no
  profile is stated. `capital sensitivity ASSET` — the verdict
  across discount rates, naming whether it flips.
  `capital whole-life-board [--discount-bp N]`
- `capital age-profile --on DATE` — assets by kind with life
  consumed, structures, power and signals beside them.
- `capital derived --on DATE [--horizon-years N]` — renewals the
  evidence asks for with no live candidate yet.
- `capital deferred-risk --on DATE`, `capital funding-board
  --on DATE`, `capital spend-report --from DATE --to DATE`
- `capital ranking --on DATE [--programme CODE]` — live
  candidates ranked by frozen score, unassessed below assessed,
  funding gap beside each name.
- `capital readiness --on DATE` — live candidates check by
  check: assessed, verdict, approved, fully allocated, access
  confirmed, with failed checks named.
- `capital funding-plan CODE --on DATE` — approved candidates
  in score order against each target year's remaining headroom,
  shortfalls named exactly.
- `capital bundles --on DATE` — live candidates sharing a
  section and target year, deliverable under one possession,
  with the shared-access saving stated at the published
  allowance.
- `capital concentration --on DATE` — live money by candidate,
  reason, target year and status in basis points, largest share
  and Herfindahl figure named.
- `capital access --on DATE` — possession access by target
  year: confirmed, planned-only and missing, beside approved
  money waiting for confirmed access.
- `capital scenario CODE --on DATE [--scale-bp N]` — the
  funding plan rerun with year headroom scaled (10000 is the
  plan itself), naming who scaled money defers; writes nothing.
- `capital wave --on DATE [--horizon-years N]` — the renewal
  wave: live assets bucketed by life-expiry year with each
  year's bill, the part a live candidate covers, and the peak
  year.

### Analytics, contract and reference

- `capital forecast CODE --on DATE` — straight-line year-end
  spend projection against the year's allocatable budget, with
  months of headroom left at the current burn rate.
- `capital digest --from DATE --to DATE --on DATE` — the
  period's whole capital story with an attention list.
- `capital trend --from DATE --to DATE` — monthly assessments,
  deferrals, risk accepted and spend.
- `capital export KIND` — one register as CSV: `programmes`,
  `programme_years`, `funding_tranches`, `renewal_candidates`,
  `candidate_assessments`, `capital_allocations`,
  `renewal_possession_links`, `renewal_deferrals`,
  `lifecycle_profiles`, `capital_spend`. `capital snapshot` —
  all ten as one JSON-ready snapshot, validated against the
  data contract before it leaves.
- `capital contract` — the snapshot contract as JSON Schema
  (also `schemas/railora-capital.schema.json`, guarded against
  drift by test). `capital contract-check` — the live snapshot
  judged against it, violations by register, row and field.
- `capital handbook [--topic TOPIC] [--search WORD]`,
  `capital glossary [--term TERM] [--search WORD]`,
  `capital standards [--standard NAME] [--search WORD]`


## revenue

Revenue management and fare products: catalogue entries over
fare products, refund policy ladders, dynamic pricing rules,
advance quotas, corporate accounts, operator allocation,
forecasts and evasion surveys. Money is integer USD cents,
shares and discounts integer basis points; activation and
approval take a second person where stated.

### Policies and catalogue

- `revenue policy-create CODE --name TEXT` — open a draft
  refund policy. `revenue tier-add CODE --min-hours N
  --refund-bp N [--exchange-fee AMOUNT]` — state one rung
  (draft only, one per hour). `revenue policy-activate|policy-retire
  CODE`, `revenue policies [--status STATUS]`,
  `revenue tiers [--policy CODE]`.
- `revenue refund-quote CODE --amount AMOUNT --hours N` — the
  governing rung, refund, retained amount and exchange fee.
- `revenue catalogue-create CODE --fare FARE --title TEXT
  --valid-from DATE --valid-to DATE [--channel CHANNEL]
  [--class any|standard|first] [--advance-min N]
  [--advance-max N] [--discount-bp N] [--policy CODE]` — draft
  an entry. `revenue catalogue-activate|catalogue-retire CODE
  [--on DATE]`, `revenue catalogue [--status STATUS]
  [--channel CHANNEL] [--class CLASS] [--fare FARE]`,
  `revenue entry CODE` — one entry whole with its policy ladder.

### Pricing and quotas

- `revenue quote CODE ORIGIN DESTINATION --travel DATE
  --purchase DATE [--class CLASS] [--channel CHANNEL]
  [--party N] [--loyalty] [--service CODE] [--load-bp N]
  [--departure-hour N]` — managed quote with every step stated;
  ineligible purchases refuse with every reason named.
- `revenue ladder CODE ORIGIN DESTINATION --travel DATE` —
  price as the train fills, with recommended adjustments.
- `revenue rule-create CODE --name TEXT --kind KIND
  --adjustment-bp N --priority N [--threshold-bp N]` — kinds:
  demand, advance, peak, offpeak, weekend, group, corporate,
  loyalty. `revenue rule-activate|rule-retire REFERENCE`,
  `revenue rules [--catalogue CODE] [--status STATUS]
  [--kind KIND]`.
- `revenue quota-create CODE SERVICE DATE --seats N
  [--class CLASS]`, `revenue quota-close|quota-reopen
  REFERENCE`, `revenue quotas [--catalogue CODE]
  [--service CODE] [--date DATE] [--class CLASS]
  [--status STATUS]`, `revenue quota-check CODE SERVICE DATE
  [--class CLASS] [--seats N]` — capped, sold, remaining and
  whether the sale is allowed.

### Corporate accounts

- `revenue account-create CODE --name TEXT --limit AMOUNT
  [--discount-bp N] [--terms N] [--customer CODE]`,
  `revenue account-activate|account-suspend|account-close CODE`,
  `revenue accounts [--status STATUS]`,
  `revenue statement CODE [--on DATE]` — exposure, headroom and
  pending-charge ageing against terms.
- `revenue charge-raise CODE [--amount AMOUNT] [--ticket REF]
  [--on DATE] [--note TEXT]` — priced from a ticket through the
  discount, or stated; must fit headroom.
  `revenue charge-invoice REFERENCE --invoice REF`,
  `revenue charge-pay|charge-void REFERENCE [--note TEXT]`,
  `revenue charges [--account CODE] [--status STATUS]`.

### Allocation, forecasts and evasion

- `revenue operator-create CODE --name TEXT`,
  `revenue operator-activate|operator-deactivate CODE`,
  `revenue operators [--status STATUS]`.
- `revenue agreement-create OPERATOR --share-bp N
  --valid-from DATE --valid-to DATE [--origin CODE]
  [--destination CODE]`, `revenue
  agreement-activate|agreement-expire|agreement-cancel
  REFERENCE`, `revenue agreements [--operator CODE]
  [--status STATUS]`.
- `revenue run-build --from DATE --to DATE` — freeze the
  period split (network-wide shares must sum to 10000bp).
  `revenue run-approve|run-settle|run-void REFERENCE
  [--on DATE]`, `revenue runs [--status STATUS]`,
  `revenue run REFERENCE` — one run whole with frozen lines.
- `revenue forecast-create --from DATE --to DATE --basis BASIS
  --tickets N --amount AMOUNT [--confidence-bp N]
  [--note TEXT]`, `revenue forecast-publish|forecast-supersede
  REFERENCE`, `revenue forecasts [--status STATUS]
  [--basis BASIS]`, `revenue forecast REFERENCE` — judged
  against retained actuals.
- `revenue survey-record --on DATE --checked N --invalid N
  --average-fare AMOUNT [--station CODE] [--note TEXT]`,
  `revenue survey-accept|survey-void REFERENCE`,
  `revenue surveys [--status STATUS] [--station CODE]`.

### Scenarios, links and comparisons

Scenarios read the live registers and write nothing; partial
means the stated change costs, spills, exceeds or disagrees.

- `revenue scenario-elasticity --price AMOUNT --tickets N
  --price-change-bp N --elasticity-bp N`,
  `revenue scenario-breakeven --price-change-bp N`,
  `revenue scenario-catalogue CODE ORIGIN DESTINATION
  --travel DATE --purchase DATE --capacity N`,
  `revenue scenario-refund CODE --amount AMOUNT --hours H,H,H`,
  `revenue scenario-discount CODE --fare AMOUNT
  --extra-discount-bp N --tickets N --elasticity-bp N`.
- `revenue scenario-quota REFERENCE --demand N --fare AMOUNT`,
  `revenue scenario-quota-sizing REFERENCE --demand N
  --target-utilisation-bp N`,
  `revenue scenario-corporate CODE --extra AMOUNT`,
  `revenue scenario-limit CODE --cover-days N`.
- `revenue scenario-allocation --total AMOUNT --shift-bp N
  --on DATE`, `revenue allocation-preview --from DATE --to DATE`,
  `revenue scenario-forecast REFERENCE --growth-bp N`,
  `revenue forecast-calibration`,
  `revenue scenario-evasion REFERENCE --uplift-bp N
  --recovery-bp N`,
  `revenue inspection-plan --from DATE --to DATE
  --target-rate-bp N`.
- `revenue fare-calendar CODE ORIGIN DESTINATION --travel DATE
  --notice D,D,D`,
  `revenue entry-compare CODE OTHER ORIGIN DESTINATION
  --travel DATE --purchase DATE`,
  `revenue policy-compare CODE OTHER --amount AMOUNT --hours N`,
  `revenue operator-history CODE`.
- `revenue member-quote MEMBER CODE ORIGIN DESTINATION
  --travel DATE --purchase DATE [--on DATE]`,
  `revenue pass-compare CODE ORIGIN DESTINATION --travel DATE
  --purchase DATE --duration-days N --trips-per-week N`,
  `revenue quota-inventory REFERENCE`,
  `revenue group-quote CODE ORIGIN DESTINATION --travel DATE
  --purchase DATE --party N [--service CODE]`,
  `revenue member-board [--on DATE]`,
  `revenue rule-board`, `revenue channel-board --on DATE`,
  `revenue concentration-board`.

- `revenue method`, `revenue method-entry NAME`,
  `revenue worked-examples`,
  `revenue audit-trail [--limit N]` — stated arithmetic
  methods with worked examples recomputed live, and recent
  revenue audit actions newest first.

### Boards, analytics, contract and reference

- `revenue catalogue-board --on DATE`,
  `revenue refund-exposure --on DATE`,
  `revenue quota-board --on DATE`,
  `revenue corporate-board --on DATE`,
  `revenue allocation-board --on DATE`,
  `revenue forecast-board --on DATE` — dated boards; partial
  when work is found.
- `revenue yield --from DATE --to DATE`,
  `revenue evasion --from DATE --to DATE`,
  `revenue mix --from DATE --to DATE`.
- `revenue digest --from DATE --to DATE --on DATE`,
  `revenue trend --from DATE --to DATE`.
- `revenue export KIND` — one register as CSV:
  `refund_policies`, `refund_policy_tiers`, `fare_catalogue`,
  `pricing_rules`, `advance_quotas`, `corporate_accounts`,
  `corporate_charges`, `revenue_operators`,
  `allocation_agreements`, `allocation_runs`,
  `allocation_lines`, `revenue_forecasts`, `evasion_surveys`.
  `revenue snapshot` — all thirteen as one JSON-ready
  snapshot, validated against the data contract.
- `revenue contract` — the snapshot contract as JSON Schema
  (also `schemas/railora-revenue.schema.json`, guarded against
  drift by test). `revenue contract-check` — the live snapshot
  judged against it.
- `revenue handbook [--topic TOPIC] [--search WORD]`,
  `revenue glossary [--term TERM] [--search WORD]`,
  `revenue standards [--standard NAME] [--search WORD]`

## capacity

Network capacity and timetable planning: capacity profiles,
section utilisation and headway analysis, path requests with
conflict depth, passenger/freight/engineering allocation,
timetable robustness, enhancement proposals and
engineering-access trade-offs. Shares are integer basis points;
activation, acceptance and approval take a second person where
stated. Utilisation, headway gaps, buffers and conflict depth
are derived live from the published timetable; path-request legs
and robustness assessments are frozen as judged.

### Profiles, utilisation and headway

- `capacity profile-create CODE --section-from FROM
  --section-to TO --period peak|shoulder|offpeak|night|weekend
  --valid-from DATE --valid-to DATE --window-start HH:MM
  --window-end HH:MM [--headway N] [--buffer N]
  [--max-utilisation-bp N]` — draft a planning standard.
  `capacity profile-activate|profile-retire CODE`,
  `capacity profiles [--status STATUS] [--period PERIOD]
  [--section-from FROM] [--section-to TO]`.
- `capacity utilisation FROM TO --date DATE [--period PERIOD]
  [--window-start HH:MM] [--window-end HH:MM]` — paths used and
  available, utilisation and occupation in basis points, judged
  against the profile ceiling; partial when over it.
- `capacity headway FROM TO --date DATE [--period PERIOD]` —
  successive-train gaps, tightest pairs named, gaps below the
  profile headway counted.

### Path requests

- `capacity path-submit ORIGIN DESTINATION --kind
  passenger|freight|empty|engineering --date DATE
  --earliest HH:MM --latest HH:MM --desired HH:MM
  [--priority N]` — submit; blocked at birth means conflicted.
- `capacity path-assess REFERENCE` — conflict depth, verdict
  (clear, tight or blocked) and the nearest clear departure in
  the stated window. `capacity path-retime REFERENCE
  --desired HH:MM` — retime an open request and re-judge it.
- `capacity path-accept|path-withdraw REFERENCE`,
  `capacity path-reject REFERENCE --note TEXT`,
  `capacity paths [--status STATUS] [--kind KIND] [--date DATE]`.

### Allocation, robustness, enhancements and access

- `capacity allocation-create FROM TO --date DATE
  --window-start HH:MM --window-end HH:MM [--passenger N]
  [--freight N] [--empty N] [--engineering N] [--reserve N]`,
  `capacity allocation-approve|allocation-supersede REFERENCE`,
  `capacity allocation REFERENCE` — shares, remainder and
  committed use judged. `capacity allocations [--status STATUS]
  [--date DATE] [--section-from FROM] [--section-to TO]`.
- `capacity robustness CODE DATE [--delay N]` — one service's
  buffer position and rating, or what a starting delay becomes
  after its buffers absorb it. `capacity robustness-assess CODE
  DATE [--on DATE] [--note TEXT]` — freeze the judgement.
  `capacity assessment-accept|assessment-void REFERENCE`,
  `capacity assessments [--status STATUS] [--rating RATING]
  [--service CODE]`.
- `capacity proposal-create CODE --title TEXT --kind
  headway|extra_track|passing_loop|signalling|platform|junction|timetable
  --added-paths N --cost AMOUNT [--benefit AMOUNT]
  [--section-from FROM] [--section-to TO] [--note TEXT]`,
  `capacity proposal-appraise|proposal-approve|proposal-reject|proposal-defer
  CODE`, `capacity proposals [--status STATUS] [--kind KIND]
  [--section-from FROM] [--section-to TO]`.
- `capacity access-plan FROM TO --date DATE --start HH:MM
  --end HH:MM --reason TEXT [--possession ID]` — displaced paths
  counted at plan time. `capacity access-approve|access-complete|access-cancel
  REFERENCE`, `capacity access [--status STATUS] [--date DATE]
  [--section-from FROM] [--section-to TO]`.

### Boards, export and contract

- `capacity bottlenecks --on DATE [--period PERIOD]`,
  `capacity request-board --on DATE`,
  `capacity robustness-board --on DATE`,
  `capacity allocation-board --on DATE`,
  `capacity access-board --on DATE`,
  `capacity digest --on DATE` — dated boards; partial when work
  is found. `capacity proposal-board` — ranked by benefit-cost.
- `capacity export KIND` — one register as CSV:
  `capacity_profiles`, `path_requests`, `path_request_legs`,
  `capacity_allocations`, `enhancement_proposals`,
  `engineering_access`, `robustness_assessments`.
  `capacity snapshot` — all seven as one JSON-ready snapshot,
  validated against the data contract.
- `capacity contract` — the snapshot contract as JSON Schema
  (also `schemas/railora-capacity.schema.json`, guarded against
  drift by test). `capacity contract-check` — the live snapshot
  judged against it.

## export / import / backup / restore

- `export PATH [--csv]` — JSON carries stations, sections, fares,
  weather readings, structures, feeder stations, electrical
  sections, unit diagrams with their legs, running records,
  passenger notices and seasonal plans.
- `import PATH` — partial imports exit 1 with per-row errors.
  Re-importing identical rows is idempotent: they are counted
  as skipped, not errors, so a retried import is a no-op; a
  reused code with different facts still conflicts.
- `validate-import PATH` — contract-check an import file without
  importing: unknown fields, wrong JSON types, missing required
  fields, duplicate codes or section pairs, and feeder/electrical
  rows that disagree are reported by array, row and field;
  partial (exit 1) when any problem stands. The contract is
  stated in `railora.interchange_contract` and the importer reads
  its field sets from the same module.
- `import-schema` — the same contract as JSON Schema, generated
  from the field table; `schemas/railora-export.schema.json` in
  the repository is this output, guarded against drift by test.
- `backup PATH` — refuses to overwrite an existing file.
- `restore PATH [--force]`

## actor

- `actor register NAME [--role admin|operator|viewer]` — the first actor
  registers themselves as admin; afterwards an admin manages the registry.
- `actor list`
- `actor strict on|off` — strict mode requires registered non-viewer actors
  for every mutation.

## audit

- `audit list [--entity NAME] [--limit N]` — newest first.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Answered successfully |
| 1 | Negative or partial answer: not found, conflict, illegal state |
| 2 | Unusable input or environment: bad values, missing actor, unreadable database |
