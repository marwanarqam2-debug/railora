# Railora guide

Railora runs a small railway from one SQLite file. This guide builds a
two-station network and queries it. Every command below is executed by the
test suite against a fresh database, so what you read is what runs.

## Create the database

```bash
railora --db network.db init
```

The file is created with owner-only permissions (`0600`). Re-running `init`
on an existing database applies any pending migrations and reports the schema
version; it never deletes data.

## Add stations and a section

Mutations need `--actor`: the audit trail records who changed what, and
Railora refuses anonymous changes rather than inventing a default name.

```bash
railora --db network.db --actor sam station add ALP "Alpine Central" --platforms 4 --zone 1 --step-free
railora --db network.db --actor sam station add BRK "Brookfield" --platforms 2 --zone 1
railora --db network.db --actor sam section add ALP BRK --length-m 18400 --tracks 2 --max-speed-kmh 120 --electrified
```

Station codes are 2-12 characters of letters, digits and hyphens. A section
is undirected: adding `BRK ALP` after `ALP BRK` is refused as a duplicate,
because it is the same piece of railway.

## Query the network

```bash
railora --db network.db station list
railora --db network.db station show ALP
railora --db network.db section list --station ALP
railora --db network.db route ALP BRK
```

`route` finds the shortest path by distance and reports the fastest possible
running time from each section's speed limit. An unreachable destination is
a negative answer (exit 1), not an error in your input.

## JSON output and exit codes

Add `--json` anywhere before the command for machine-readable output:

```bash
railora --db network.db --json station list
```

Exit codes are a contract: `0` answered, `1` negative or partial answer
(not found, conflict, illegal state), `2` unusable input or environment
(bad values, missing actor, unreadable database). Errors carry a stable
`error` code in JSON mode so scripts never parse message text.

## Audit trail

```bash
railora --db network.db audit list --entity station --limit 20
```

Every mutation writes its audit row in the same transaction as the change,
so the trail can never claim a change that rolled back, or miss one that
committed.

## Timetable a service

Services are built as drafts, stop by stop, then published. Publishing
checks platform occupancy, single-track section conflicts, same-direction
headways, approved engineering possessions closing a traversed section,
and that every leg is physically possible at the section speed limit.
`service validate` reports every problem at once instead of the first.

```bash
railora --db network.db --actor sam service create IC1 2022-12-24
railora --db network.db --actor sam service stop IC1 2022-12-24 ALP --dep 09:00 --platform 1
railora --db network.db --actor sam service stop IC1 2022-12-24 BRK --arr 09:15 --platform 2
railora --db network.db --actor sam service publish IC1 2022-12-24
railora --db network.db service show IC1 2022-12-24
railora --db network.db service list --date 2022-12-24 --status published
railora --db network.db service conflicts IC1 2022-12-24
railora --db network.db service validate IC1 2022-12-24
```

Overnight stops use `--day-offset 1` so `00:10` after a `23:50` departure is
unambiguous. A service then moves `published -> completed` or
`published -> cancelled`; stops can only change while it is a draft.

## Resolve a timetable conflict

When a draft collides with the published timetable, `conflict-diagnose`
measures every clash -- platform, section or possession, with shared
overlap minutes, severity and the crew, stock and tickets a change
would disturb -- and `conflict-proposals` prices the ways out without
applying any of them: retime either way, move to another platform,
hold at the crossing loop so the opposing train clears the
single-track section first, or cancel the lowest-priority service in
the clash. Each proposal is scored by the conflicts it would leave
and what it costs; `conflict-apply` re-derives the chosen proposal
from the timetable as it stands and revalidates after applying, so a
stale proposal id is refused rather than landed. `publish-check` is
the conflict-free publication gate on its own (`--strict` counts
drafts too), `conflict-day` diagnoses the whole day with peak
platform demand per station, and `conflict-recurring` groups a
service code's clashes across its dated instances.

```bash
railora --db network.db --actor sam service create IC2 2022-12-24
railora --db network.db --actor sam service stop IC2 2022-12-24 ALP --dep 09:01 --platform 1
railora --db network.db --actor sam service stop IC2 2022-12-24 BRK --arr 09:16 --platform 2
railora --db network.db service conflict-proposals IC2 2022-12-24
railora --db network.db --actor sam service conflict-apply IC2 2022-12-24 retime:+17
railora --db network.db service conflict-diagnose IC2 2022-12-24
railora --db network.db service publish-check IC2 2022-12-24 --strict
railora --db network.db service conflict-day 2022-12-24 --published-only
railora --db network.db service conflict-recurring IC2 --from 2022-12-24 --to 2022-12-24
```

## Stock and crew

A service is only operable with a powered unit in its formation and the
required crew rostered. Electric units are refused on non-electrified
sections, crew must be qualified for every station on the route, and
rostering enforces twelve hours of rest between duties.

```bash
railora --db network.db --actor sam stock add DMU1 --kind dmu --power diesel --home ALP --seats 120 --axle-load-tenths-t 180 --height-mm 3900
railora --db network.db --actor sam stock assign IC1 2022-12-24 DMU1
railora --db network.db --actor sam crew add DRV1 "Dana Driver" --role driver --home ALP
railora --db network.db --actor sam crew qualify DRV1 ALP
railora --db network.db --actor sam crew qualify DRV1 BRK
railora --db network.db --actor sam crew assign IC1 2022-12-24 DRV1
railora --db network.db crew readiness IC1 2022-12-24
```

Readiness is derived from the formation and roster, so it always reflects
the current assignments; here it still reports the missing conductor.

## Fares, tickets and freight

Fare products price by zones travelled: base plus per-zone, with a
first-class percentage. Tickets sell only on published passenger services
while formation seats remain; refunds follow a time-before-departure ladder
(90% over 48 hours, 75% over 24, 50% over 2, otherwise nothing), and large
refunds must be made by someone other than the seller.

```bash
railora --db network.db --actor sam fare add STD Standard --base 5.00 --per-zone 3.00
railora --db network.db fare quote STD ALP BRK
railora --db network.db --actor sam ticket sell IC1 2022-12-24 STD ALP BRK
railora --db network.db ticket list IC1 2022-12-24
```

Seat inventory controls how many seats each class may sell. Capacity
defaults to the formation's seats, with an overbook allowance of at
most a fifth on top. Fare buckets nest by rank: a lower bucket's
booking limit caps sales in that bucket and every bucket below it, so
cheap seats cannot eat seats protected for full-fare demand. Sales
name their bucket, refunds release the seat, and the yield report
states load factor, revenue per available seat and the bucket mix.
When an oversold service leaves a ticket holder behind, denied
boarding records the compensation (large amounts need a second
person, as with refunds).

```bash
railora --db network.db --actor sam inventory set IC1 2022-12-24 --overbook 12
railora --db network.db --actor sam inventory bucket-set IC1 2022-12-24 FULL --rank 1 --limit 132
railora --db network.db --actor sam inventory bucket-set IC1 2022-12-24 CHEAP --rank 2 --limit 40
railora --db network.db --actor sam ticket sell IC1 2022-12-24 STD ALP BRK --bucket CHEAP
railora --db network.db inventory show IC1 2022-12-24
railora --db network.db inventory yield-report --from 2022-12-24 --to 2022-12-24
```

A season pass covers unlimited travel between two stations, in either
direction, for 7, 30 or 90 days, priced at 8, 24 or 60 single fares.
Validation answers with the reasons a pass does not cover a journey:

```bash
railora --db network.db --actor sam pass sell STD ALP BRK --from 2022-12-24 --days 30
railora --db network.db pass list --valid-on 2022-12-24
```

Freight consignments book onto freight services up to the wagon capacity of
the formation, priced by weight:

```bash
railora --db network.db --actor sam service create FR1 2022-12-24 --kind freight
railora --db network.db --actor sam service stop FR1 2022-12-24 ALP --dep 20:00 --platform 3
railora --db network.db --actor sam service stop FR1 2022-12-24 BRK --arr 20:20 --platform 2
railora --db network.db --actor sam service publish FR1 2022-12-24
railora --db network.db --actor sam stock add WAG1 --kind wagon --power none --home ALP --capacity-kg 10000
railora --db network.db --actor sam stock assign FR1 2022-12-24 WAG1
railora --db network.db --actor sam freight book FR1 2022-12-24 ALP BRK --commodity timber --weight-kg 6000 --rate-per-kg 0.12
railora --db network.db freight list FR1 2022-12-24
```

Freight also moves at network level as flows between terminals. A terminal
caps the tonnage it handles per day and charges handling per tonne; a flow
is routed leg by leg over sections, avoiding sections closed by an approved
possession that day or out of daily freight capacity, and priced by
tonne-kilometres plus handling at every terminal it touches. Rerouting
replans a flow around a new closure and reprices it; hub arrivals and
departures record dwell, charged per tonne-day past the first free day.
Flows on one corridor and day consolidate into wagonload loads, with
dangerous-goods classes segregated inside a load, and a delivered flow
bills through the same freight invoices as a consignment:

```bash
railora --db network.db --actor sam freight terminal-add ALPT ALP "Alpine terminal" --capacity-kg 500000 --handling-fee 2.50 --dwell-fee 1.00
railora --db network.db --actor sam freight terminal-add BRKT BRK "Brookfield terminal" --capacity-kg 500000 --handling-fee 2.50
railora --db network.db --actor sam freight flow-plan ALPT BRKT --commodity timber --weight-kg 40000 --rate-per-tonne-km 0.05 --on 2022-12-24
railora --db network.db freight flow-list --on 2022-12-24
railora --db network.db --actor sam freight load-create ALPT BRKT --on 2022-12-24 --capacity-kg 100000
railora --db network.db freight load-list
railora --db network.db freight flow-report --from 2022-12-24 --to 2022-12-24
```

## Possessions and incidents

Engineering possessions close a section for planned work. They are proposed
by one person and approved by another, and approval is refused while a
published service would traverse the section during the window.

```bash
railora --db network.db --actor sam possession propose ALP BRK 2022-12-24 --start 22:00 --end 23:30 --reason "rail grinding"
railora --db network.db possession conflicts 1
railora --db network.db --actor pat possession approve 1
railora --db network.db possession list --date 2022-12-24
```

Incidents record what went wrong on a service and estimate how the delay
propagates, absorbing recovery slack leg by leg:

```bash
railora --db network.db --actor sam incident report IC1 2022-12-24 --category signal --severity major --delay-min 20 --description "signal failure" --at-station ALP
railora --db network.db incident propagation 1
railora --db network.db incident list --status open
```

## Safety management

The hazard register scores each hazard likelihood x severity (1-5 each)
before controls and as residual risk after them, scoped to a station, a
section or the whole network, with an owner and a review date; an open
hazard past its review date is flagged in the register. Safety actions
are the dated, owned work against a hazard, an incident or a root-cause
review, and overdue actions escalate by age -- supervisor, manager, then
executive. A risk assessment judges a possession or a service change
against named hazards: a second person decides it, extreme residual
risk cannot be approved at all, and a possession may not be approved
while a high-residual hazard on its section or either end station has
no approved assessment covering it. `safety report` rolls open hazards
by residual band, overdue actions, expired reviews and incidents per
100,000 service-kilometres into one dated answer.

```bash
railora --db network.db --actor sam safety hazard-add --title "Broken rail risk" --category infrastructure --scope section --section-from ALP --section-to BRK --likelihood 4 --severity 5 --controls "weekly inspection" --residual-likelihood 1 --residual-severity 5 --owner pat --review-due 2027-01-31
railora --db network.db safety hazard-list --on 2022-12-24
railora --db network.db safety overdue --on 2022-12-24
railora --db network.db safety report --from 2022-12-24 --to 2022-12-24 --on 2022-12-24
```

## Energy and fuel

Traction energy is priced from a rate per power kind: expected
consumption per service-kilometre, price per unit and a carbon factor
in grams per unit (seeded at 12.000 kWh/km, 18 cents and 420 g for
electric; 2.500 litres/km, 110 cents and 2680 g for diesel).
Quantities are exact milli-units -- milli-kWh and milli-litres -- so
a reading of 1450.500 kWh never rounds. Cumulative meters sit on an
electrified section or an electric unit and their readings only move
forward, regenerated energy included; usage between two dates is the
counter delta between the bracketing readings, net of regeneration.
Consumption is recorded per unit on a service it actually worked:
expected quantity comes from the route distance, variance is net
against expected, and cost and carbon price the net quantity, with a
regenerative credit accepted only from electric units fitted for it
(`stock add --regenerative`). Depot fuel stock is derived from its
movement ledger -- deliveries priced per litre, issues to diesel
units valued at weighted-average cost -- and may never go negative
or overflow the depot; `fuel-stock` flags depots at or below their
reorder level. `energy report` allocates cost and carbon by
service, by corridor and by power kind.

```bash
railora --db network.db energy rate-list
railora --db network.db --actor sam energy meter-add MTR1 --kind section --installed 2022-12-01 --section-from ALP --section-to BRK
railora --db network.db --actor sam energy reading-add MTR1 --on 2022-12-01 --kwh 1000
railora --db network.db --actor sam energy reading-add MTR1 --on 2022-12-24 --kwh 1450 --regenerated-kwh 50
railora --db network.db energy meter-usage MTR1 --from 2022-12-01 --to 2022-12-24
railora --db network.db --actor sam energy depot-add DEP1 --station ALP --name "Alpine fuel point" --capacity-litres 10000 --reorder-litres 1000
railora --db network.db --actor sam energy fuel-deliver DEP1 --litres 5000 --price-cents 110 --on 2022-12-24
railora --db network.db --actor sam energy fuel-issue DEP1 --unit DMU1 --litres 46 --on 2022-12-24
railora --db network.db --actor sam energy consumption-record IC1 2022-12-24 --unit DMU1 --quantity 46
railora --db network.db energy fuel-stock
railora --db network.db energy report --from 2022-12-24 --to 2022-12-24
```

## Disruption management

When something breaks, declare a disruption pinned to a station, a
section, or the whole network. It moves declared -> active -> resolved,
and while it is live operators attach service alterations (cancel,
short-turn, divert, retime) and passenger notices to the reference the
declaration returns. Alterations are validated against the published
timetable: a short-turn must name an intermediate stop, a diversion
must have a route, and a retime must not push a service into an
approved possession. Resolving withdraws alterations still only
planned, and the compensation ladder prices the exposure on cancelled
or retimed services.

```bash
railora --db network.db --actor sam disruption declare --cause signal_failure --severity major --title "Signal failure at Alpine Central" --on 2022-12-24 --at 08:30 --station ALP --expected-end 11:00
railora --db network.db disruption list --status declared
railora --db network.db disruption board ALP --on 2022-12-24
railora --db network.db disruption alterations --status planned
```

## Reports, export and backup

```bash
railora --db network.db report daily 2022-12-24
railora --db network.db report board ALP 2022-12-24
railora --db network.db report overview
railora --db network.db export network.json
railora --db network.db export stations.csv --csv
railora --db network.db backup network-backup.db
```

Import applies a network export row by row: good rows commit, bad rows are
reported by number, and a partial import exits with code 1 rather than
claiming success. Restore validates the backup's integrity before replacing
the database, and refuses to overwrite without `--force`.

```bash
railora --db copy.db --actor sam import network.json
railora --db restored.db restore network-backup.db
```

## Health, metrics and logging

```bash
railora --db network.db health
railora --db network.db healthcheck
railora --db network.db diagnostics
railora --db network.db report metrics
railora --db network.db --log-level info station list
```

Health verifies database integrity and reports operational warning
counts; healthcheck is the same judgement as a probe verdict for
schedulers and containers, exiting non-zero when the database is
degraded. Diagnostics is the bundle to paste into a bug report: health,
a row count for every table, the export payload's lineage fingerprint
with its per-array counts, and the logging and exit-status contracts
the running build implements -- counts and fingerprints only, never
row contents, so no passenger or money data leaves with it. Two
installs whose diagnostics show the same `payload_sha256` hold the
same exportable data.

`railora data-quality` asks the coherence question on its own:
blank codes and statuses, station and service references pointing
nowhere, foreign-key violations, and negative amounts in
never-negative money columns, checked across every register from
the live schema. Errors exit 1; warnings are stated for the owning
register to confirm. The diagnostics bundle carries the same
verdict plus storage shape -- page and freelist counts, schema
objects, largest and empty tables -- so one paste answers what
the data is, whether it is coherent, and how the file is doing.
The coherence catalogue also covers blank references,
role-spelled and register references pointing nowhere, stored
dates that are not real calendar dates, negative clock
minutes and share basis points outside their range; errors
fail the bundle checklist's coherence verdict, the report
names its worst tables first, and `--check` narrows the
findings to the family being repaired.
Inverted date windows and unreadable `*_at` stamps are errors
beside them; negative measures (counts, weights, speeds, seats),
percents below zero or whole-shares over 100, blank `name`/`title`
labels and implausible calendar years are warnings. The bundle's
storage section also states the index estate -- explicit indexes
told apart from UNIQUE autoindexes, and the most-indexed tables --
and its audit section the trail's first and last stamps and
distinct action count, still without actor names.
Shape families catch the quieter corruptions: a code padded
with spaces that no lookup will match, two rows sharing one
reference after a restore dropped its unique index, a
resolution stamped before its report, an actor column filled
in with blank text, a sequence number of zero, a punctuality
share larger than the whole service. Errors exit 1 like the
rest; warnings name the register that must confirm them. The
same catalogue judges a note or description recorded as blank
text, a kind or severity padded into a vocabulary of one, a
stop, metre, chainage or year span running backwards, an id
at or below zero naming no row that ever existed, and scaled
measures -- milli-kilowatt-hours, carbon grams, square metres,
snow centimetres -- below zero. Clock-minute windows are not
span-judged: a night window may run past midnight in next-day
minutes, and its order belongs to the owning register.
Narrow the findings to the register being repaired, or list
the catalogue itself to see every question the report asks
before deciding which one to answer first. The diagnostics
bundle also states how many families judged it and how the
registers are wired together, so two bundles can be compared
question by question, not just row by row.
Enum spellings beyond kind and severity -- a role, channel,
travel class, condition grade or outcome recorded as blank
text, or padded into a vocabulary of one -- are judged beside
them, as are negative tallies (gateline entries, crossing
barriers, path counts), a platform or fare-bucket rank at or
below zero, a contact recorded as blank text, and an email
address no mail system could deliver to. The diagnostics
coherence summary also names its worst warning family beside
the worst error family, so a bundle whose findings are all
warnings still says where to start.

Reading a coherence report takes a minute. The summary says
how many errors and warnings the whole database holds; the
`by_check` catalogue states every family, including the clean
ones, so absence never has to be interpreted; `worst_tables`
ranks the registers carrying the most incoherence, errors
first, which is where repairs start. Each finding names a
table, a column and a count -- never the rows themselves --
so the report can be shared before anyone decides who may
see the underlying data. Narrowing by family or by register
changes only the findings list, never the totals, so a
repair session can watch its own progress against the whole
database it is fixing. The catalogue listing answers the
prior question -- what is being judged, and which findings
can make the answer partial -- without scanning anything,
which is the right first step when a family name arrives in
a bug report from a different build. Together with the
diagnostics bundle, which states the family counts and the
foreign-key wiring beside the row counts, two installs can
be compared honestly: same questions, same wiring, then the
same or different answers.

Metrics are Prometheus text gauges. `--log-level info` writes one
structured JSON line per command to stderr, with stable fields
(`command`, `command_id`, `actor`, `exit_status`, `duration_ms`, and
on failure `error_code` and `error_type`). Domain events carry the
same `command_id`, so an event line and the command that caused it
join in one collected stream. Alert on `exit_status != 0` grouped by
`error_code`: a typed refusal names its stable code, and an unexpected
defect leaves as exit 2 with code `internal_error` and the
`command_id` printed beside the message -- never as a bare traceback.
Nothing is sent anywhere; collecting stderr is your choice.

Imports carry the same lineage discipline. `validate-import` checks a
file against the data contract without writing anything and reports
its `payload_sha256`; `import` reports the fingerprint of the payload
it actually imported, so the validated file is provably the imported
file and a retry is recognisable as the same payload. Re-importing is
idempotent either way: identical rows are skipped and counted, and a
row that reuses a code with different facts still conflicts by row
number while the good rows commit.

```bash
railora --db network.db --json diagnostics --on 2022-12-24
```

## Actors and strict mode

Register actors with roles and turn on strict mode to refuse unregistered
or viewer actors. The first actor registers themselves as admin.

```bash
railora --db network.db --actor sam actor register sam --role admin
railora --db network.db --actor sam actor register pat --role operator
railora --db network.db --actor sam actor strict on
railora --db network.db actor list
```

## Repeating services

Copy a service to another date, or repeat it across a range on chosen
weekdays (0 is Monday). Existing dates are skipped and reported, with a
partial exit status.

```bash
railora --db network.db --actor sam service copy IC1 2022-12-24 IC1 2022-12-25
railora --db network.db service list --date 2022-12-25
```

## Roster periods, templates and swaps

A roster period carries the duty-rule limits its dates are judged by
(duty span, rest, weekly and consecutive-day caps, night limits, and
optionally current certificates), moves draft -> published -> locked,
and once locked freezes every roster inside it. Weekly templates plan
a member's pattern (`D` day, `N` night, `O` off, `.` unplanned,
Monday first); adherence and fatigue are derived from the actual
roster. `roster-check` dry-runs every rule for a prospective duty and
reports all violations at once, and a duty swap is requested, then
approved by someone other than the requester after revalidation.

```bash
railora --db network.db --actor sam crew add DRV2 "Dev Driver" --role driver --home ALP
railora --db network.db --actor sam crew qualify DRV2 ALP
railora --db network.db --actor sam crew qualify DRV2 BRK
railora --db network.db --actor sam crew roster-period-create RP1 "Christmas week" --from 2022-12-21 --to 2022-12-27 --max-consecutive-days 5
railora --db network.db --actor sam crew roster-template-create WK1 Weekdays --role driver --pattern DDDD.OO
railora --db network.db --actor sam crew roster-template-assign RP1 WK1 DRV1
railora --db network.db --actor sam crew roster-period-publish RP1
railora --db network.db crew roster-check IC1 2022-12-24 DRV2
railora --db network.db --actor sam crew swap-request IC1 2022-12-24 DRV1 DRV2 --reason "family event"
railora --db network.db crew swap-list --status requested
railora --db network.db crew fatigue-report --from 2022-12-21 --to 2022-12-27
railora --db network.db --actor pat crew roster-period-lock RP1
```

## Station retail and leases

Lettable units at stations are let to tenants under leases with a
monthly rent, annual escalation, a deposit held against the lease and
an optional break date with a notice period. One lease may cover a
unit on any given day; overlapping terms are refused, as are leases
at a station that has not opened yet and new leases for a tenant in
rent arrears. Registering a tenant also registers its billing
customer, so monthly rent bills through the same invoice lifecycle as
freight: `station retail-rent-invoice REFERENCE --period YYYY-MM`
issues the month's escalated rent, paid and credited with the freight
invoice commands. Deposits are applied against rent invoices as
credit notes (never by the invoice creator) and returned once the
lease is over and its rent is settled.

```bash
railora --db network.db --actor sam station retail-unit-add ALP U1 cafe "Platform Cafe" --area-sqm 80
railora --db network.db --actor sam station retail-tenant-add ACME "Acme Retail"
railora --db network.db --actor sam station retail-lease-create ALP U1 ACME --from 2027-01-01 --to 2029-12-31 --rent 1200.00 --escalation-percent 5 --deposit 3600.00 --break-on 2028-12-31 --notice-days 90
railora --db network.db station retail-lease-list --station ALP
railora --db network.db station retail-occupancy --on 2027-06-01
railora --db network.db station retail-rent-roll --on 2027-06-01
```

Occupancy is area-weighted and derived from the leases covering the
day; the rent roll prices every live lease at its escalated rent and
names leases expiring inside the horizon. `retail-arrears` lists rent
invoices past due, oldest first, beside the deposit held against each
lease (a partial answer, exit 1, while any arrears stand).

## Accessibility services

A station accessibility profile records the audited truth behind the
advertised step-free flag: the step-free route (full, partial or
none), tactile paving, hearing loops, accessible toilets and staffing
hours. Audits are scored, supersede the previous audit and expire.
An outage over a lift, ramp, escalator, hearing loop, accessible
toilet or help point closes that facility meanwhile; a planned outage
may not remove the last step-free access, and an unplanned one names
the live assistance bookings it strands. `access-journey` judges each
planned itinerary station by station -- blockers make it not feasible,
warnings (partial route, stale audit, unstaffed at the travel minute)
leave it feasible with warnings -- and `access-compliance` rolls a
station, or one service's stops, up to compliant, attention or
non-compliant with reasons named. Confirmed assistance the railway
fails to meet is marked missed with compensation at the full net
ticket price, paid or waived by a second person; `assist-sla` reports
lead time, fulfilment and that money.

```bash
railora --db network.db --actor sam station facility-add ALP LIFT1 --kind lift --name "Lift 1"
railora --db network.db --actor sam station access-profile-set ALP --route full --tactile-paving --hearing-loops --accessible-toilets --staffed-from 06:00 --staffed-to 22:00
railora --db network.db --actor sam station access-profile-set BRK --route partial --staffed-from 06:00 --staffed-to 22:00
railora --db network.db --actor sam station access-audit-record ALP --on 2022-12-01 --auditor Inspector --outcome pass --score 92
railora --db network.db station access-profile ALP --on 2022-12-24
railora --db network.db station access-journey ALP BRK 2022-12-24
railora --db network.db station access-compliance --on 2022-12-24 --station ALP
railora --db network.db station assist-sla --from 2022-12-24 --to 2022-12-24
```

## Complaints and service recovery

A complaint is taken in through a channel (station, phone, email, online, onboard, letter), about a
category from delay to safety, and linked to a ticket, a dated service, a station or an incident --
a ticket or incident link fixes the service, and a contradicting one is refused. Severity sets the
clocks at intake: critical complaints get a first response in 1 day and resolution in 3, high 1 and
7, standard 3 and 14, low 5 and 28. Triage assigns an owner and may raise severity (tightening both
clocks) but never lower it; investigation notes are append-only, and a response note stamps the
first response. Open complaints past a clock escalate one level a day to a cap of three (`complaint
escalate`, a partial answer while anyone escalated), and `complaint sla` boards every open complaint
against its clocks, worst breach first.

Resolution is one outcome. Apology and explanation carry no money. A refund is capped at what the
linked ticket actually paid, less complaint refunds already made against it. A voucher mints a
loyalty voucher for the linked member, spendable like any redeemed voucher. Compensation pays
exactly the delay-ladder amount for the linked incident and ticket, creating the approved claim the
incident claim commands then pay -- and is refused when a live claim already exists. Payouts over
50.00 need a resolver who is neither the filer nor the assignee. Safety complaints and critical ones
must carry a root-cause tag from the incident-review vocabulary, so they feed the same recurrence
picture. A complaint resolved without money may reopen within 28 days, restarting its resolution
clock; one resolved with a payout cannot reopen. `complaint report` gives volume by category,
station, channel and severity, SLA attainment for both clocks, payouts by outcome, repeat
complainants and root-cause counts over a range.

```bash
railora --db network.db --actor sam complaint file --channel station --category facilities --severity high --name "Jo Passenger" --contact jo@example.test --summary "lift out of order" --on 2022-12-24 --station ALP
railora --db network.db complaint list --status received
railora --db network.db complaint sla --on 2022-12-24
railora --db network.db --actor sam complaint escalate --on 2022-12-24
railora --db network.db complaint report --from 2022-12-24 --to 2022-12-24
```

## Revenue protection and inspections

An inspection shift is worked by a conductor whose medical, safety and first-aid certificates are
current on the shift date and who is qualified at the starting station. A shift is onboard one
published passenger service or at one station (gateline included), and checks are recorded only
while it is active. A valid check names the ticket or pass seen, which must cover the journey; an
invalid or missing ticket ends in a warning, a penalty fare issued through the penalty commands'
pricing in the same transaction, or a report for prosecution. Escalation follows the record: a
warning is refused once the passenger has two offences in 180 days, prosecution needs a prior
offence, and a penalty cancelled on appeal stops counting as an offence, so repeat-offender and
recovery figures feed back from appeal outcomes. Validator, gate and handheld faults are logged
against their station, one open fault per device. `inspection report` states services inspected
and coverage, the invalid rate, penalty recovery, repeat offenders and open faults.

```bash
railora --db network.db --actor sam crew add INS1 "Ivy Inspector" --role conductor --home ALP
railora --db network.db --actor sam crew qualify INS1 ALP
railora --db network.db --actor sam crew qualify INS1 BRK
railora --db network.db --actor sam crew cert-grant INS1 medical --issued-on 2022-01-01 --valid-days 730 --issuer Clinic
railora --db network.db --actor sam crew cert-grant INS1 safety --issued-on 2022-01-01 --valid-days 730 --issuer Clinic
railora --db network.db --actor sam crew cert-grant INS1 first_aid --issued-on 2022-01-01 --valid-days 730 --issuer Clinic
railora --db network.db --actor sam inspection shift-plan INS1 --start 09:00 --end 09:30 --service IC1 --date 2022-12-24
railora --db network.db inspection shift-list --on 2022-12-24
railora --db network.db --actor sam inspection fault-report ALP VAL1 --kind validator --fault "card reader dead" --on 2022-12-24
railora --db network.db inspection fault-list --status open
railora --db network.db inspection report --from 2022-12-24 --to 2022-12-24
```

## Depot operations and shunting

A depot sits at one station and holds roads of stated length; a stabled unit occupies its own
length (`stock add --length-m`, default 20 m) of one road, one live allocation per unit, and an
electric unit needs an electrified road. Stabling ties to the timetable at both ends: arrival
names the service that brought the unit in (destination the depot station, unit in its formation,
no earlier than it ends) and departure the service taking it out (origin the depot station, no
later than it starts). A unit booked on any other service inside the stabling window cannot be
stabled, and a whole formation can be stabled or departed together on one road. Shunt moves
between roads are planned for a clock window with a named driver and shunter, both qualified at
the depot station; a second person authorises, and completion is when the allocation changes
road. Conflicting live moves on either road, the unit or the crew are refused. `depot report`
states occupancy per road, stabled units with maintenance due inside the week, and a seven-day
capacity forecast from planned departures.

```bash
railora --db network.db --actor sam crew add SHU1 "Sue Shunter" --role shunter --home ALP
railora --db network.db --actor sam crew qualify SHU1 ALP
railora --db network.db --actor sam depot add ALPD --station ALP --name "Alpine Depot"
railora --db network.db --actor sam depot road-add ALPD RD1 --kind stabling --length-m 200
railora --db network.db --actor sam depot road-add ALPD RD2 --kind maintenance --length-m 120 --electrified
railora --db network.db --actor sam depot stable ALPD RD1 DMU1 --on 2022-12-25 --at 22:00 --planned-out-on 2022-12-27 --planned-out-at 06:00
railora --db network.db --actor sam depot shunt-plan ALPD DMU1 --from-road RD1 --to-road RD2 --on 2022-12-25 --start 23:00 --end 23:20 --driver DRV1 --shunter SHU1
railora --db network.db depot stabling-list --depot ALPD --status stabled
railora --db network.db depot report --depot ALPD --on 2022-12-25
```

## Infrastructure assets and track inspections

The asset register holds what the railway is made of -- rail, sleepers, ballast, signalling,
points, level crossings, bridges, tunnels and overhead line equipment -- each on exactly one
section or at one station, with a condition grade, an expected life from installation or last
renewal, a renewal cost estimate and an inspection interval that defaults by kind (signalling,
points and crossings monthly, structures yearly). Recording an inspection restates the condition
grade; a major or critical finding raises a work order in the same transaction, and a critical
finding also registers a safety hazard with a dated safety action, so possession approval gating
sees it at once. Work orders are planned into possessions on the asset's own section, and
completing one may renew the asset, restarting its life. Poor condition or a serious finding can
impose an expiring speed restriction below line speed, lifted early only by a second person;
`asset speed` states the effective limit on a section for a day. `asset inspection-plan` lists
overdue and upcoming inspections, and `asset renewal-plan` ranks assets past life or expiring
inside the horizon by derived risk with the estimated renewal cost by kind.

```bash
railora --db network.db --actor sam asset add RAIL1 --kind rail --name "Up line rail" --section-from ALP --section-to BRK --installed 2001-05-01 --condition poor --renewal-cost 850000
railora --db network.db --actor sam asset add SIG1 --kind signalling --name "Alpine interlocking" --station ALP --installed 2018-03-01
railora --db network.db --actor sam asset inspect RAIL1 --on 2022-12-24 --inspector ivy --condition poor --severity major --findings "head wear beyond limit" --restrict-kmh 60 --restrict-days 45
railora --db network.db asset list --on 2022-12-24
railora --db network.db asset speed ALP BRK --on 2022-12-24
railora --db network.db asset work-list --asset RAIL1
railora --db network.db asset inspection-plan --on 2022-12-24
railora --db network.db asset renewal-plan --on 2022-12-24
```

## Signalling and train protection

Signals -- colour-light, semaphore and cab-signalling zones -- sit on one section or at one
station, optionally linked to the signalling asset that is their physical kit, so asset
inspections drive the signal's inspection clock. Registration judges sighting distance (eight
seconds of reading time at line speed, floored by kind; a cab zone is read in the cab and needs
none, but demands protection level 2 or above) and the overlap beyond the signal, which must
fit inside the section. Failures are recorded by mode with a severity floor -- wrong-side is
always critical, a dark signal at least major -- and stay open until restored. Setting an
interlocking route between two signals locks their section for a dated window: another set
route, an approved possession, or an open failure on the section conflicts, unless degraded
working has been authorised over it. Degraded working is pilotman on single track or
single-line working where a second track exists, authorised by a second person (never the
requester, never the pilotman) against an open failure or a closing possession. Train
protection is a ladder -- none, AWS, TPWS, ETCS -- fitted per powered unit with a certification
expiry and checked against the highest level signals on a service's route demand, both when
stock is assigned and when the service is published. A SPAD is recorded against the signal,
the service and the incident it raised. `signal report` answers failures by place, degraded
minutes, SPAD count and protection coverage over a range, exiting 1 while a critical failure
is open or an inspection is overdue.

```bash
railora --db network.db --actor sam signal add UPS1 --kind colour_light --name "Up starter" --section-from ALP --section-to BRK --position-m 1000 --sighting-m 300 --protection-level 1 --installed 2020-01-01
railora --db network.db --actor sam signal add UPS2 --kind colour_light --name "Up home" --section-from ALP --section-to BRK --position-m 9000 --sighting-m 300 --installed 2020-01-01
railora --db network.db --actor sam signal inspect UPS1 --on 2022-12-24 --inspector ivy
railora --db network.db --actor sam signal inspect UPS2 --on 2022-12-24 --inspector ivy
railora --db network.db --actor sam signal route-set UPS1 UPS2 --on 2022-12-24 --start 20:00 --end 21:00
railora --db network.db --actor sam signal protection-fit DMU1 --system aws --fitted 2022-01-01 --expires 2027-01-01
railora --db network.db signal protection-check IC1 2022-12-24 --unit DMU1
railora --db network.db signal list --on 2022-12-24
railora --db network.db signal report --from 2022-12-01 --to 2022-12-24
```

Beyond the range report, reliability analytics rank the register by
weighted failure score, outage minutes and availability
(`signal reliability`), lay failure modes out as a Pareto with
cumulative share (`signal mode-pareto`), and collect failures,
degraded minutes and SPADs on one row per place
(`signal place-reliability`). Degraded working states planned
against actual minutes and who worked it
(`signal degraded-summary`); SPADs are summarised by signal, driver
and overshoot band (`signal spad-summary`); and
`signal monthly-trend` keeps quiet months as rows so the direction
of travel cannot be flattered by removing the gaps. Coverage
analytics answer the other half of the question: `signal inventory`
counts the register by kind, direction, place and protection level,
`signal inspection-forecast` buckets inspections by how soon they
fall due, `signal protection-coverage` names every powered unit
whose fitment or certification falls short of what the signals
demand, `signal expiry-forecast` spreads certifications across
buckets out to a year and beyond so a renewal cliff is visible
before it arrives, and `signal service-coverage` judges one day's
formations against their routes, naming unformed services rather
than counting them as covered. `signal route-utilisation` counts
the section minutes interlocking routes locked over a range, and
`signal coverage-report` headlines inventory, fleet coverage and
today's services in one dated answer. Analytics that find overdue
inspections, expired certifications, uncovered services or an open
critical failure exit 1, like the range report.

```bash
railora --db network.db signal reliability --from 2022-12-01 --to 2022-12-24
railora --db network.db signal mode-pareto --from 2022-12-01 --to 2022-12-24
railora --db network.db signal place-reliability --from 2022-12-01 --to 2022-12-24
railora --db network.db signal degraded-summary --from 2022-12-01 --to 2022-12-24
railora --db network.db signal spad-summary --from 2022-12-01 --to 2022-12-24
railora --db network.db signal monthly-trend --from 2022-10-01 --to 2022-12-24
railora --db network.db signal route-utilisation --from 2022-12-01 --to 2022-12-24
railora --db network.db signal inventory --on 2022-12-24
railora --db network.db signal inspection-forecast --on 2022-12-24 --horizon-days 90
railora --db network.db signal protection-coverage --on 2022-12-24
railora --db network.db signal expiry-forecast --on 2022-12-24
railora --db network.db signal service-coverage --on 2022-12-24
railora --db network.db signal coverage-report --on 2022-12-24
railora --db network.db signal severity-summary --from 2022-12-01 --to 2022-12-24
railora --db network.db signal restoration-summary --from 2022-12-01 --to 2022-12-24
railora --db network.db signal demand-map --on 2022-12-24
railora --db network.db signal level-matrix --on 2022-12-24
```

Reading the analytics together is where they earn their keep. A
signal at the top of `signal reliability` with repeat modes and a
weighted score driven by critical failures is a renewal candidate,
while one whose outage minutes are high but whose failures are
minor and restored inside the hour is a maintenance-response
question instead; `signal restoration-summary` separates those two
stories with its median and upper quartile. `signal mode-pareto`
states whether the estate's failures are concentrated enough for a
single programme -- lamp proving, power supplies, track circuits --
to move the total, and `signal severity-summary` weights the same
range so a handful of minor failures cannot outvote one wrong-side
failure. `signal place-reliability` is the section-level view for
possession planning: a place collecting failures, degraded minutes
and SPADs together wants engineering access, not three separate
conversations. On the coverage side, `signal demand-map` and
`signal level-matrix` should be read before stock is diagrammed:
the first names the sections and stations demanding each level,
the second whether certified units exist at or above that demand.
`signal expiry-forecast` and `signal inspection-forecast` are the
forward workload -- certifications and inspections bucketed by
time left -- and `signal service-coverage` is the daily check that
today's formations can legally work today's routes. None of the
analytics mutate anything; they are read-only answers over the
register, failures, authorisations, fitments, routes and SPADs the
operational commands maintain, and their partial exit status is
the same contract as the range report: something in the answer
needs attention before the railway can be called covered.

Two cautions belong with every analytics answer. First, ranges are
inclusive and open failures are counted to the end of the stated
range, so the same estate questioned over December and over
December-to-January will report different outage minutes for a
failure still open at New Year; that is deliberate, because the
alternative -- counting to whenever the question happened to be
asked -- would make last month's report impossible to reproduce.
Second, coverage is judged against the highest level any active
signal demands, which is a fleet-planning answer, not a diagramming
one: a unit below that level may still legally work every service
it is actually rostered to, and `signal service-coverage` together
with `signal protection-check` is the per-service judgement. The
fleet answer exists to show whether the stock could cover the
whole railway if diagrams changed tomorrow, and its shortfall list
names the units that would need fitting or recertification first.
Inspection and expiry forecasts carry the same forward-looking
contract: buckets are counted from the stated day, overdue and
expired entries sort worst first, and a bucket with many entries is
a workload to staff, not a surprise to discover on the due date.

## Weather, adhesion and seasonal operations

Weather enters Railora as readings: a forecast or an observation of one
phenomenon -- wind, rain, snow, ice, heat, fog, leaf-fall or flood -- at
one station or on one section for a dated window, carrying the
measurement that defines it. Leaf-fall carries an adhesion risk score,
fog a visibility, heat and ice a temperature in tenths of a degree,
wind a gust speed, rain and flood a precipitation depth. A reading
whose numbers contradict its phenomenon is refused, so the register
can be trusted downstream. A revised forecast supersedes the one it
replaces by reference; the replaced forecast stays as history, and a
reading recorded wrong is withdrawn by a second person, never while a
restriction still stands on it.

Every reading is assessed against stated thresholds: the speed the
weather warrants, a closure where running at any speed is unsafe, or
nothing where the weather is merely noted. Severity floors the
answer -- a critical reading never warrants more than 60 km/h, a major
one never more than 90 -- however mild its single measured number
looks. Imposing a restriction looser than the assessment is refused,
as is a mere restriction where the assessment warrants closure, and
a restriction where the assessment warrants nothing. Restrictions run
at most 72 hours; longer weather is a seasonal plan. A flood closure
can carry its paperwork with it: the weather disruption declared for
passengers and the possession proposed for the engineers who inspect
the line before it reopens. Lifting is a second person's act, and
lifting a closure can resolve its disruption in the same breath.

```bash
railora --db network.db --actor sam weather observe --phenomenon leaf_fall \
  --severity major --on 2022-12-24 --start 06:00 --end 18:00 \
  --section-from ALP --section-to BRK --adhesion-risk 80
railora --db network.db weather readings --on 2022-12-24
railora --db network.db weather pareto --from 2022-12-01 --to 2022-12-24
railora --db network.db weather effective ALP BRK --on 2022-12-24 --at 09:00
railora --db network.db weather impact ALP BRK --on 2022-12-24 \
  --start 08:00 --end 10:00 --limit-kmh 100
```

`weather effective` is the one speed question control asks: line
speed as slowed by asset restrictions in force that day, weather
restrictions in force that minute and any seasonal cap covering the
day, with closure stated plainly. `weather impact` prices a limit
against the published timetable before it is imposed -- the extra
minutes each leg needs at the restricted speed and whether the
scheduled leg still contains them -- so a restriction that cannot be
timetabled is a named conflict, not a surprise at the platform.

Adhesion treatment is a train, and is planned like one: a powered
unit and a driver qualified for both ends of the section, clear of
formed services, rostered duties, approved possessions and weather
closures, authorised by a second person who re-checks every
commitment, and completed with the sand actually laid. Treatment
decays over twelve hours, so `weather adhesion` judges every section
from its latest leaf-fall or ice reading less recent treatment, and
names the high-risk sections that are untreated rather than merely
hoped for.

Seasonal plans are the standing answer prepared before the season:
leaf-fall, winter, heat and flood plans state the measured thresholds
that trigger them, the timetable response while they run -- a speed
cap, extra minutes per leg, a treatment interval -- and the readiness
checklist that must be worked in the run-up. A plan is drafted,
approved by a second person, then activated by a qualifying reading
that meets every threshold or by hand with a second person's
authority and a stated reason. One live activation per kind keeps two
leaf-fall timetables from running at once. While an activation covers
a day its cap joins the effective speed everywhere and
`weather season-impact` prices its extra minutes into the day's
services leg by leg, naming the services whose worst leg the
allowance cannot absorb. Checklist work is done, or waived over its
owner's head with a reason -- waived counts toward readiness as
waived, never as done -- and `weather readiness` exits 1 while work
is overdue or a season starts within 30 days unready.

```bash
railora --db network.db --actor sam weather season-add LEAF26 \
  --kind leaf_fall --name "Leaf-fall 2022" --valid-from 2022-10-01 \
  --valid-to 2022-12-31 --trigger leaf_fall --adhesion-risk-at-least 70 \
  --speed-cap-kmh 65 --extra-minutes-per-leg 3 --treatment-interval-days 2
railora --db network.db --actor pat weather season-approve LEAF26
railora --db network.db weather seasons --on 2022-12-24
railora --db network.db weather season-impact --on 2022-12-24
```

Two reports keep the system honest after the fact. `weather accuracy`
scores every forecast against the observation that followed it at the
same place: hits, severity exact, under- and over-forecast, false
alarms and misses counted separately because a railway feels them
differently, plus measured error in temperature, gust and
precipitation. `weather delay-attribution` sets weather incident
delay against all incident delay over a range, by severity and worst
service, so a bad month cannot hide behind a good average; the range
report carries it alongside readings, restrictions, closure minutes,
treatment and activations. On a hot day `weather heat-watch` scores
the rail assets a heat reading touches -- temperature band plus
condition plus overdue inspection -- because hot, poor and unexamined
rail is the combination that buckles, and it sorts to the top for
inspection first. Health warnings count active weather restrictions
and closures, critical readings, the day's treatment runs, overdue
seasonal checklist work and live activations, and Prometheus gauges
carry each weather register by status.
Analytics over a range say where to spend attention: `weather pareto`
ranks phenomena by severity-weighted readings, `weather place-summary`
collects closure minutes by section, `weather monthly-trend` shows
whether the burden is growing, and the restriction, treatment and
activation summaries judge how long closures lasted, whether treatment
trains ran when planned and how often a season was switched on by a
reading rather than by hand. Coverage on a day says whether anyone is
looking: `weather coverage` names sections no active reading covers,
`weather exceedances` counts readings past the hard thresholds,
`weather seasonal-coverage` and `weather treatment-coverage` set plans
and treatment against the risk, and `weather coverage-report`
headlines them together.
Scenarios look forward: `weather stress-test` prices a hypothetical
flood, gust front or leaf-fall peak against a whole day's published
services before the reading is real, `weather briefing` gathers the
morning's sky, limits, adhesion risk, heat watch and readiness into
one answer, `weather recovery` judges which restrictions in force
are ready to lift and which still guard a live reading, and
`weather treatment-gap` sets each section's last treatment against
the interval its running season promises.
The seasonal variant re-times a day's published services under the
running seasons, stop by stop, so the timetable passengers see already
carries the leaf-fall allowance. Where the treatment gap names a
section, `weather treatment-proposal` crews a small-hours run on paper
-- first available powered unit, a driver qualified for both ends --
or says plainly why none can be proposed. `weather alerts` turns
critical readings, closures and restrictions into passenger-facing
lines, worst first.

### Thresholds in full

The assessment bands are stated once, in the weather module, and every
surface -- restriction imposition, exceedance counting, stress tests,
alerts -- reads the same answer. Wind is judged by gust: 60 km/h of
gust warrants 100 km/h on the line, 75 warrants 80, 90 warrants 60 and
110 warrants 40; a critical gust of 140 or more warrants closure. Fog
is judged by visibility: 1000 metres warrants 80, 500 warrants 65,
200 warrants 50 and 50 warrants 30. Snow depth bands run 1, 5, 15 and
30 centimetres against 80, 65, 50 and 40, with 40 centimetres at
critical severity closing the line. Ice is judged by temperature:
2.0 degrees warrants 80, freezing warrants 65 and minus five warrants
50. Heat runs the other way: 32 degrees warrants 85, 35 warrants 70,
40 warrants 55 and 45 warrants 40, because rail that is hot, poor and
unexamined is the rail that buckles. Leaf-fall adhesion risk bands at
25, 40, 55, 70 and 85 against 95, 80, 65, 55 and 45. Rain bands by
precipitation depth at 10, 25, 50 and 100 millimetres against 85, 70,
55 and 40. Flood is the blunt instrument: 50 at minor severity, 30 at
major, and closure at critical severity or 150 millimetres of rain,
whichever arrives first. Severity then floors every answer, major at
90 and critical at 60, so the word a forecaster chose can never be
argued away by one mild number.

### A leaf-fall season, end to end

In September the leaf-fall plan is drafted: validity October to
December, trigger leaf-fall at major severity, adhesion risk at least
70, a 65 km/h cap, three extra minutes per leg and treatment every
two days. The checklist is written while the weather is still kind --
sand stocked at the depots, railhead gel ordered, drivers briefed on
the low-adhesion driving technique, the worst sections walked. A
second person approves the plan; approval with an empty checklist is
allowed, but readiness reporting will say so every morning until the
work is done or waived by someone other than its owner.

When the first qualifying reading lands -- leaf-fall, major, risk 80
on the Alpine section -- the plan activates against that reading, and
the seasonal variant re-times the published day: three minutes a leg,
the cap priced into every leg that was scheduled faster, final delay
stated per service. Treatment proposals crew the small-hours runs for
the sections the gap names. Control watches the briefing each
morning: readings by phenomenon, restrictions in force, untreated
high-risk sections, inspect-first assets, readiness. When the leaves
are done, the activation ends, the checklist is reviewed against what
actually ran, and the activation summary -- triggered against manual,
mean days run -- becomes the evidence for next year's plan.

### A winter night

Snow is forecast from midnight, depth building to 20 centimetres by
dawn. The forecast reading is recorded in the evening; the winter
plan, trigger snow at major severity with a temperature ceiling,
activates against the forecast inside its 48-hour reach. Snow
clearing runs are planned before the first passenger service, de-icing
for the points ends, sanding for the gradients. As observations
replace forecasts, forecast accuracy scores the night honestly: a
hit where severity matched, under-forecast where the sky was worse
than promised, a false alarm where the snow never came. Restrictions
imposed at 50 km/h are judged by recovery in the morning -- ready to
lift where the reading has ended, expiring soon inside six hours,
holding where snow still falls -- and lifting remains a second
person's act, because the person who imposed a restriction at 3 a.m.
is not the person who should quietly remove it at dawn.

### Heat, flood and the hard cases

Heat is slow and cumulative. The heat watch scores every rail,
sleeper, ballast and points asset a heat reading touches: temperature
band, condition grade and overdue inspection add up, and the assets
scoring seven or more are inspect-first. The point is not the score;
it is that hot, poor and unexamined is a combination no single
register shows. Flood is the opposite: fast and binary. A critical
flood reading warrants closure, a mere restriction is refused, and
the closure carries its disruption for passengers and its inspection
possession for engineers in the same act. Reopening is judged, not
assumed: the possession completes, the reading ends or is withdrawn,
a second person lifts, and the disruption resolves in the same
breath if control says so.

### Reading the analytics

The Pareto answers where money goes: phenomena ranked by
severity-weighted readings, cumulative share stated, so a railway
whose top two phenomena carry eighty percent of the weighted burden
knows what to fix first. Place summary answers where: closure
minutes by section, because a section that closes for ten hours a
year is a culvert, a cutting or a leaf trap with a name. Monthly
trend answers whether it is getting worse, with weather delay beside
readings so a quiet month with one catastrophic day is not averaged
into comfort. Restriction summary judges control itself: mean
duration, longest restriction, closures still active. Treatment
summary judges the treatment trains: completion rate, mean minutes,
sand laid. Activation summary judges the seasons: how often a
reading switched the plan on, how often a person had to, and how
long each activation ran. Coverage answers the prior question --
whether anyone was looking at all: sections no reading covers,
forecasts against observations, plans covering the day against their
checklists, treatment against the sections at risk.

### Alerts and the passenger

Alerts are deliberately blunt. A closure alert names the section and
the reason; a restriction alert names the limit; a critical reading
alert names the phenomenon and place. Minor weather with no
restriction never reaches the digest, because an alert channel that
cries wolf on drizzle will be ignored on the flood day. The digest
is sorted worst first so a passenger information system can publish
the head of the list verbatim and truncate the tail.

### Weather in interchange, health and metrics

Active readings and non-retired seasonal plans travel in the network
export, so a railway can be handed over with its weather picture
intact. Imported readings are judged coherent at the boundary like
any other; imported plans land as drafts, because approval is a
second person's act in the receiving railway, not something a file
grants. Health warnings count active restrictions and closures,
critical readings on the day, treatment runs, overdue checklist work
and live activations. Prometheus gauges carry every weather register
by status -- readings, restrictions, treatment runs, seasonal plans,
checklist items and activations -- so a dashboard can watch the
season arrive without querying the database.
Each season kind carries a standard readiness template -- sand and
gel for leaf-fall, point heaters for winter, expansion gaps for heat,
culverts for flood -- seeded onto a plan with
`weather checklist-template`, due dates counting back from the season
start and tasks already open skipped, so the checklist starts from
the railway's memory instead of a blank page.
Station staff get their own cut: `weather station-digest` collects
each station's readings, the restrictions touching it and the alerts
naming it, worst station first. And every weather register exports as
CSV -- readings, restrictions, treatment -- for the spreadsheet work
that still runs half the railway.
Seasons clone forward: last year's plan, thresholds, response and
checklist titles carry into the new validity, due dates shifted by
the season offset, landing as a draft for approval. Forecasts keep
their history: `weather reading-chain` walks a supersede chain from
the first forecast to the one that finally stood. And control plans
ahead with `weather expiry`, restrictions expiring and seasons
ending inside the horizon, soonest first.

### The daily cadence

Control's weather day starts with the briefing and ends with
recovery. In the morning: `weather briefing` for the sky, the limits
and the untreated sections; `weather coverage` for the sections
nobody is watching; `weather treatment-proposal` for the runs that
should have gone out in the small hours and the ones that must go
tomorrow. At midday, when observations have replaced the morning
forecast, `weather accuracy` scores what was promised against what
arrived, and `weather alerts` is refreshed for the evening peak. In
the evening: `weather recovery` for the restrictions ready to lift,
`weather expiry` for the week ahead, and `weather station-digest`
sent to the stations whose names appear in it. None of these answers
is long; together they are the whole weather picture, and each one
marks itself partial when it needs a person.

### The weekly cadence

Once a week the analytics replace the anecdotes. The Pareto says
which phenomenon carried the week; place summary says which section;
monthly trend says whether the month is drifting; restriction
summary judges how long control's own restrictions lasted; treatment
summary judges whether the treatment trains ran; activation summary
judges the seasons. A week where leaf-fall dominates the Pareto,
one section dominates closure minutes and treatment completion sits
under half is a week with a named problem and a named owner, which
is the point of counting.

### The seasonal cadence

Ninety days before a season, the plan is drafted or cloned and the
checklist template seeded. Sixty days out, readiness reporting
starts naming overdue work. Thirty days out, an unready plan marks
the readiness answer partial every morning until it is ready or
waived over its owner's head. During the season, activations,
variant timetables, treatment gaps and alerts carry the day. After
the season, the activation summary and forecast accuracy become the
review, the plan is retired, and the clone for next year is drafted
while the memory is fresh.

### Worked example: a flood closure

A critical flood reading on the Brookfield to Carden section, 160
millimetres of precipitation, warrants closure outright. Control
imposes the closure with the disruption declared and the inspection
possession proposed in the same act, so passengers hear one story
and engineers get their access without a second negotiation. The
alert digest leads with the closure line. Services that would have
traversed the section price as must-cancel-or-divert in the impact
answer, named one by one. When the water falls, the possession
completes, recovery judges the closure ready to lift once the
reading ends, a second person lifts it, and the disruption resolves
in the same breath. The place summary carries the closure minutes
against that section forever, which is how a culvert gets funded.

### Worked example: a heatwave week

Heat readings build day by day: 35 degrees Monday, 38 Wednesday, 41
Friday. The heat watch re-scores the rail assets each day as
temperature, condition and inspection age combine; by Friday the
poor-condition rail on the Alpine section is inspect-first and a
55 km/h restriction stands over it. The heat plan activates against
the Friday reading, the variant timetable carries the allowance, and
the briefing names the inspect-first assets every morning until the
temperature breaks. Forecast accuracy afterwards shows whether the
heatwave was called early enough to plan around or only endured.

### Worked example: leaf-fall treatment

Adhesion risk climbs through October: 55, then 70, then 85 on the
Alpine section. The leaf-fall plan activates at 70. Treatment
proposals crew railhead runs in the small hours; completed runs
decay over twelve hours, so the adhesion report at noon still shows
the morning's treatment working and the evening report shows it
gone. Sand laid is counted per run and summed in the treatment
summary, because sand is a consumable with a budget and a stockpile,
and a season that lays twice the sand for the same risk is a season
whose timetable allowance is too thin.

### What partial means

Every weather answer that needs a person marks itself partial and
exits 1: a closure in force, a critical reading standing, an
untreated high-risk section, an unready season starting soon, a
restriction ready to lift, a gap with no treatment proposed. Partial
is not an error; it is the product refusing to present an unfinished
picture as a finished one. Scripts can branch on it, dashboards can
count it, and control can clear it by doing the work it names.
The diary is the written record behind the counts: `weather diary`
files one day whole, `weather weekly` rolls seven diaries into
totals with the worst day named, `weather season-review` closes a
plan's story, and section and station histories give one place its
whole weather past -- the evidence base for the culvert, the leaf
trap and the heat restriction that keeps coming back.
Sand is stock, not hope: register a store per station with
`weather sand-store`, record deliveries as they arrive, and issue
against the completed treatment run so material reconciles with
work laid. `weather sand-report` names stores below reorder level
and their days of cover at the recent issue rate -- the order to
place before the hopper runs dry mid-season.
Plan the week from `weather outlook`: forecasts by day, the plans
covering them, treatment already planned and sand below reorder.
`weather risk-register` ranks sections so the morning meeting
starts with the one most likely to fail, and `weather sand-cover`
prices forecast adhesion demand against the balance in store.
Review closes the loop: restriction and treatment effectiveness
judge delay before and after the response, phenomenon profiles
show where each kind of weather actually bites, and the annual
review is the evidence the next season plan is written from --
not memory of the worst night.

## Weather operations handbook

The sections below are the worked practice behind the weather
commands: what control actually does with each phenomenon, in the
order a shift meets it. They are guidance, not new rules -- every
limit, refusal and partial flag they mention is enforced by the
domain, and the handbook exists so a new controller can see why.

### Wind

Wind is judged on gusts, not sustained speed, because the gust is
what moves a pantograph, a lineside cabinet door or a tree. A
forecast gusting to 75 km/h already earns a restriction; at
110 km/h the limit falls to 40 km/h and single-track sections with
exposed embankments should be inspected before the first train,
not after the first report. Record the forecast when it arrives,
supersede it when the met office revises it, and let the chain
show which forecast each restriction was imposed from. When the
observed gust comes in under the forecast, accuracy reporting
credits the forecast only if an observation actually matched it;
an unmatched major forecast is a false alarm in the review, which
is the honest price of acting early.

### Rain and flood

Rain restricts by accumulation; flood closes by consequence. A
critical flood reading, or precipitation at the closure threshold,
warrants closure and the domain refuses a mere restriction in its
place: running slowly through washout water is not caution, it is
exposure. Close with the disruption declared and an inspection
possession proposed in the same act, so passenger information and
the inspection gang are never waiting on a second decision. After
the water falls, the restriction is lifted by a second person and
the linked disruption resolved in the same motion; the diary then
shows closure, inspection and reopening as one story.

### Snow and ice

Snow depth bands set the limit, but ice is judged on temperature
because a clear, freezing railhead fails adhesion before it fails
visibility. De-icing and snow-clearing runs are planned against
the reading that called for them and authorised by a second
person; a run planned into a closure or an approved possession
is refused, because a treatment train is still a train. Winter
plans trigger on snow or ice readings at or below the stated
temperature threshold, and the checklist -- points heaters tested,
sand stocked, cab heaters checked -- is due before the season,
with waivers named and reasoned rather than silently skipped.

### Heat

Heat is an asset problem wearing a weather costume. The limit
bands protect the track, and the heat watch ranks rail, sleeper,
ballast and points assets by temperature, condition and overdue
inspection, so the buckling inspection starts where failure is
likeliest. A heat plan triggers at or above its temperature
threshold and caps speed for the afternoon peak; the seasonal
variant re-times services under the cap so connections are judged
before passengers are. When the evening cools, lift restrictions
promptly: a heat restriction held into a cold night is delay
bought for nothing, and effectiveness review will say so.

### Fog

Fog limits follow visibility bands, and the honest sequence is
forecast, restriction, observation, lift. Because fog burns off
unevenly, station readings matter: a section reading covers the
section, a station reading must name the touching section it
restricts, and the station digest shows which platforms are
actually in the murk. Forecast accuracy is where fog practice
improves -- repeated under-forecasts on one section argue for a
lower local threshold next season, argued from the profile, not
from anecdote.

### Leaf-fall

Leaf-fall is the adhesion season: risk scores drive limits from
95 km/h down to 45 km/h, railhead treatment earns the largest
residual reduction, and completed treatment decays after twelve
hours. The daily rhythm is adhesion state at dawn, treatment
proposed for gap sections before the morning peak, sand issued
against completed runs so stock reconciles, and the risk register
re-ranked as forecasts land. A leaf-fall plan with a speed cap
and a treatment interval turns individual decisions into a season
posture; activation by trigger reading keeps the posture honest,
and manual activation needs a reason and a second person.

### Seasonal posture

Four plan kinds -- leaf-fall, winter, heat and flood -- each with
coherent triggers: adhesion threshold, maximum temperature,
minimum temperature at or above 30 degrees, precipitation
threshold. Templates seed the standard checklist six tasks deep,
due from forty-five days before the season; cloning last year's
plan shifts the work into the new validity as a draft, because
approval is a fresh act each year. Readiness reporting names
overdue work and unready plans starting within thirty days as
partial: the season does not wait for the checklist.

### The control day

Morning: briefing, risk register, adhesion state, sand cover.
Midday: restrictions in force against services priced for impact,
treatment gaps proposed, heat watch if the afternoon threatens.
Evening: recovery judging for restrictions ready to lift, expiry
digest for the week ahead, diary filed. Weekly: outlook, forecast
accuracy, delay attribution, stock report. Seasonally: readiness,
activation summary, season review. Annually: the annual review
closes the year and the next plan is written from it.

### Partial answers

Every partial flag in this handbook names work: a closure to
inspect, a critical reading to answer, an untreated section to
treat, a store to reorder, a checklist to finish. Clearing the
flag means doing the work, never editing the answer. That is the
whole design in one sentence, and it is why the weather register
can be trusted at 03:00 by someone who was not on shift at 15:00.
Planning turns outlook into staffing: the treatment rota proposes
early slots with unit and driver named, the restriction calendar
shows weather already committed against the coming fortnight, and
the readiness gate names every blocker between a plan and clean
activation -- checklist, validity, live activation, sand.
Audit joins the registers against each other: critical readings
nobody answered, adhesion restrictions with no treatment behind
them, closures whose inspection never completed, treatment with
no reading to justify it, activations standing on withdrawn
triggers, and sand laid that no store issued. Each finding names
its reference, because an audit that cannot be chased is a mood.
Passenger notices are the published face of the weather register:
drafted against the reading or restriction that caused them,
published by a second person when they announce a closure,
withdrawn with a reason, and expired rather than deleted so what
passengers were told can always be reconstructed.

## A week in weather operations

Monday opens with the outlook. The forecast register holds a
leaf-fall reading for Wednesday and fog for Thursday; the risk
register ranks the leaf-fall section first, sand cover says the
store at the junction holds nine days at the recent issue rate,
and the treatment rota proposes early slots with unit and driver
named. Control authorises Wednesday's run before the peak and
drafts the passenger notice while the words are still calm.

Tuesday is quiet, which is also information. The diary files a
day with no critical readings, the weekly summary rolls it into
the totals, and forecast accuracy credits Monday's fog forecast
because an observation matched it. Quiet days are when checklist
work gets done: the readiness gate for the winter plan names two
overdue items, and both are settled before the season argues.

Wednesday arrives as forecast. The adhesion state at dawn shows
residual risk in the high band on the leaf-fall section; the
restriction is imposed at the assessed limit, services are priced
for impact, and the two conflicting legs are retimed under the
seasonal variant rather than discovered at the platform. The
treatment run completes before the peak, sand is issued against
it from the junction store, and the notice drafted on Monday is
published by the duty manager -- a second person, because it
announces reduced speeds on a named section.

Thursday's fog is thinner than forecast. The observation comes
in at twice the forecast visibility, the restriction is lifted by
the controller who did not impose it, and the diary records both.
Accuracy reporting will call the forecast an overstatement; that
is the honest price of acting on the forecast you had, and the
phenomenon profile for fog gains one more data point arguing
about local thresholds with evidence instead of memory.

Friday brings rain the forecast understated. Precipitation
crosses the flood plan threshold by midday, the plan activates
on its trigger reading, and a closure is imposed on the low
section with the disruption declared and the inspection
possession proposed in the same act. The closure notice is
published by a second person. Audit will later ask whether the
inspection possession completed; tonight the answer is already
in the register, because the closure and its inspection were
never separate decisions.

Saturday is recovery. The recovery judging names the closure
ready to lift once inspection completes, expiry digest shows the
flood activation ending with the plan validity on Sunday, and
the sand report flags the junction store below reorder after a
week of treatment. The order is placed from the report, not from
an empty hopper on Monday.

Sunday closes the week. The weekly summary names Wednesday the
worst delay day, restriction effectiveness shows delay falling
after Wednesday's limit and rising before Friday's closure --
the restriction worked, the flood was weather -- and the season
review for leaf-fall records activations, checklist outcome,
sand laid and delay share in one place. Next Monday's outlook
starts from that record. That is the whole system: forecast,
act, publish, treat, lift, audit, review, and let each step
leave the evidence the next step needs.

### What good looks like

A good weather week is not a week without weather. It is a week
where every critical reading was answered, every restriction had
treatment or a reason it did not, every closure had an
inspection, every notice matched the register, sand laid
reconciled with sand issued, and the diary can prove all of it
to someone who was not there. The partial flags are the
difference between that week and a hopeful one: they name the
work while it can still be done.

### Escalation

Escalate when the register says so: a closure forecast, a
critical reading unanswered, an untreated high-risk section with
no proposable treatment, sand below reorder with demand ahead,
a season starting unready. Each is a partial answer with a name
attached. Escalation is not a louder voice; it is the same
register, read by the person who can clear the flag.

### Handover

Hand over the diary, the outlook and the audit digest. The diary
says what happened, the outlook says what is coming, the audit
says where practice drifted. A handover that needs the outgoing
controller's memory to complete is a register with holes in it,
and the holes are where the next incident is already forming.

## Seasonal playbooks

### Leaf-fall playbook

Six weeks before the season, clone last year's plan and settle
the checklist template: sand stocked, gel ordered, drivers
briefed, worst sections walked, treatment trains proved, variant
timetable published. Approve the plan, register sand stores at
every treatment origin, and set the reorder level from last
year's issue rate in the annual review -- not from the capacity
of the hopper. During the season, activate on the trigger
reading, run the rota before the morning peak, issue sand
against completed runs, and read the risk register at the
morning meeting. After the season, the season review records
activations, sand laid and delay share; clone from evidence,
not from the plan you wish you had run.

### Winter playbook

Winter readiness is equipment proved before it is needed: snow
clearing, points heaters, de-icing stock, cab heating, and a
driver roster that survives the first absence. The winter plan
triggers on snow or ice at or below its temperature threshold;
treatment runs answer the reading that called for them and are
refused into closures and possessions, because a de-icing train
in a closed section is an incident looking for a report. Heat
the points, clear the snow, restrict for ice, and let the diary
show which came first.

### Heat playbook

Heat planning starts with the asset register. The heat watch
ranks rail, sleeper, ballast and points by temperature,
condition and overdue inspection; inspect in that order, cap
speed under the heat plan for the afternoon, and re-time
services under the seasonal variant so connections are judged
before passengers are. Lift restrictions as the evening cools.
A heat restriction held into a cold night buys delay for
nothing, and effectiveness review will name it.

### Flood playbook

Flood is the closure playbook. Critical flood readings warrant
closure and refuse a mere restriction; close with the disruption
declared, the inspection possession proposed, and the passenger
notice published by a second person, all in the same act. After
the water falls, inspection completes, the closure lifts, the
disruption resolves, and audit confirms the inspection happened.
The culvert that floods twice gets a phenomenon profile, a
section history and a capital argument, in that order.

### Fog playbook

Fog is the accuracy playbook. Forecast, restrict by visibility
band, observe, lift promptly as it burns off. Station readings
name the touching section they restrict; the station digest
shows which platforms are in the murk. Repeated under-forecasts
on one section argue for a lower local threshold next season,
argued from the profile with numbers attached.

### Wind playbook

Wind is judged on gusts. Record the forecast, supersede it when
revised, restrict at the assessed band, and inspect exposed
sections before the first train after a critical gust -- not
after the first report of a tree. The reading chain shows which
forecast each restriction was imposed from when the inquiry
asks, and it will ask.
Drills rehearse the playbooks before the weather does: tabletop
for the decisions, live for the hands. Coverage names scenarios
not rehearsed in the last year, because a plan nobody has
practised is a hypothesis with a checklist attached.

## Weather command cookbook

Every weather leaf, what it is for, and the habit that makes it
useful. The reference states the flags; this cookbook states
the practice.

### forecast and observe

Record what the sky is expected to do and what it did, each with its defining measurement, place and window; supersede forecasts rather than editing them, withdraw with a note and a second person.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### readings and reading-show

List the register by kind, phenomenon, severity, status, day, station or section, and open one reading with the restrictions and treatment it triggered.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### assess

Ask what limit a reading warrants before imposing anything; closure recommended means a restriction alone will be refused.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### restrict and lift

Impose at or below the assessed limit, declare the disruption and propose the inspection possession for closures, and lift with a second person, resolving the disruption in the same act.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### restrictions

See what is in force by status, kind, phenomenon, section or moment, the register control actually runs from.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### effective and impact

Combine line speed, asset restrictions, weather restrictions and seasonal caps into one effective limit, and price published services leg by leg against it.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### treatment-plan, authorise, complete and cancel

Plan sanding and railhead runs with unit and driver conflict-checked, authorise with a second person, complete with material actually laid.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### adhesion-state

Judge a section from its latest leaf-fall or ice reading less treatment completed in the last twelve hours.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### season-add, approve and retire

Draft plans with coherent triggers, approve with a second person, retire only when no activation is live.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### checklist-add, done, waive and template

Seed standard readiness work from templates, settle items done, waive only with a reason and someone other than the owner.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### season-activate and season-end

Activate on a trigger reading that meets every threshold, or manually with reason and authoriser; end after the start, never before.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### season-impact and seasonal-variant

Price the season allowance across published services and re-time stops leg by leg under cap and extra minutes.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### report, accuracy and delay-attribution

Count the period, score forecasts against observations, and attribute delay to weather against all delay.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### adhesion, heat-watch and readiness

Rank untreated adhesion risk, heat-threatened assets and unready seasons starting soon.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### pareto, monthly-trend and place-summary

Rank phenomena by weighted severity, months by delay, and places by closures.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### restriction, treatment and activation summaries

Close each register over a range with durations, sand, completion rates and manual share.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### coverage family

Name uncovered sections, unready plans, untreated sections and unforecast observations before they name themselves.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### stress-test, briefing and recovery

Price a hypothetical phenomenon across the day, brief the morning in one answer, judge restrictions ready to lift.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### treatment-gap and treatment-proposal

Find sections past their treatment interval and propose staffed early runs for them.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### alerts and station-digest

Publish passenger-facing alert lines worst first, and see weather station by station.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### diary, weekly and season-review

File the day whole, roll seven diaries into totals, close a plan's story at season end.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### section-history and station-history

Give one place its whole weather past, the evidence for the culvert and the leaf trap.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### sand-store, deliver, issue, adjust and report

Hold treatment material in station stores, issue against completed runs, adjust counted balances with reasons, report days of cover.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### outlook, risk-register and sand-cover

Plan the coming week from forecasts, rank sections by risk, price sand demand against balance.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### effectiveness, profile and annual-review

Judge delay before and after the response, profile one phenomenon, close the weather year.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### rota, calendar, gate and planning

Propose treatment slots, calendar committed restrictions, name readiness blockers, answer planning in one digest.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### audit family

Join registers against each other and name every gap with its reference.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### notice family

Draft, publish, withdraw and expire passenger advice tied to its cause.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### drill family

Schedule, complete and cover playbook rehearsals so plans are practised, not hypothesised.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### export-csv, season-clone, reading-chain and expiry

Export registers, clone plans forward as drafts, walk forecast chains, and see what expires inside the horizon.

Use it at the moment the decision is made, not at the end
of the shift from memory: the register is only as honest
as the time it was written, and every later answer --
diary, audit, accuracy, review -- inherits that honesty
or its absence. Where the answer is partial, the flag
names the work; clear the work, never the flag.

### Weather equipment and fleet readiness

Seasonal plans assume the fleet can answer the weather. Before a
leaf-fall or winter season, check each powered unit's sanders,
wipers, demisters, heating, cooling and de-icing kit and record the
result with `weather equipment-check`. A conditional or failed check
states its defect in words; a pass carries none. Checks expire --
ninety days by default, a year at most -- because kit that was sound
last winter is not evidence about this one.

`weather fleet-readiness --on DATE` judges every powered unit kind
by kind and names the unready units first, with failed, conditional
and stale kinds separated so control can tell a broken sander from a
check nobody has renewed. `weather unit-readiness UNIT --on DATE`
gives the same judgement for one unit at the depot gate, and
`weather equipment-expiry --on DATE` lists standing checks expiring
inside the horizon so re-checks are booked before the kit goes stale
rather than after. Health counts standing failed checks, and the
Prometheus gauges break equipment checks down by result.

### Forecast verification

Accuracy counts hits; verification asks whether a forecast deserves
its authority. `weather calibration --from DATE --to DATE` sets
forecast severity against observed severity cell by cell, so a source
that cries critical and delivers major is visible in the matrix, and
critical reliability states how often a critical forecast was a
critical day. `weather measure-bias` shows the signed error by
measure -- forecasts running hot, gusty or wet against what arrived
-- where unsigned accuracy hid the direction. Phenomenon, place and
source skill rank where verification fails worst, under-forecasts
named, because a missed critical on one exposed section matters more
than a tidy network average. `weather verification` gathers the
three into the answer a season review writes its next thresholds
from: which phenomena to distrust, which places to watch, and which
source has earned the right to trigger an activation.

### Weather climate

Readings judge days; climate accumulates them. `weather degree-days`
turns observed temperatures into heating and cooling degree-days
against railway base temperatures, with frost and heat day counts --
the exposure energy, comfort and infrastructure actually carried.
`weather precipitation` totals rainfall and snowfall and counts wet
and snow days against what drainage and the snow plan were sized
for. `weather monthly-climate --year YYYY` lays the year out month
by month so the coldest and wettest months argue from evidence, and
`weather climate-extremes` names the single worst gust, coldest
night, hottest day, deepest snow and lowest visibility with their
references. `weather place-climate` ranks sections and stations by
exposure, because the section the weather worked hardest is where
next season's thresholds, sand order and equipment validity should
be argued first.

### Weather passenger impact

Restrictions price services in minutes; passengers experience them
in missed connections and compensation owed. `weather
passenger-impact --on DATE` joins the restrictions in force to the
ticket register: services caught, tickets sold on them, revenue
standing behind the delay, and compensation exposure at the stated
tiers -- a quarter of the fare past half an hour, half past an hour,
the whole fare past two. `weather station-exposure --on DATE` shows
passengers booked from each station and names busy stations carrying
a crowd with no published notice, so the notice desk works where the
passengers are. `weather compensation-exposure` accumulates weather
delay compensation across a range by day, the figure the season
review sets against the cost of the treatment and readiness that
would have prevented it.

### Weather asset watch

Heat watch scores rail for buckling; the other phenomena have their
own victims. `weather frost-watch` ranks points, overhead equipment
and rail on an ice day, `weather flood-watch` ballast, bridges and
tunnels, `weather wind-watch` overhead equipment and signalling --
each scored by reading severity, asset condition, overdue inspection
and open work orders, so hot, poor and unexamined sorts first in
every weather. `weather phenomenon-watch PHENOMENON --on DATE` asks
the same question for any phenomenon, and `weather asset-watch`
combines every live phenomenon into one inspect-first list for the
patrol order. Assets outside the touched sections and stations are
not listed: the watch is about where the weather actually is.

### Weather energy

Cold mornings mean preheating saloons and points heaters running;
heatwaves mean cooling at full load; leaf-fall and ice mean slipping
wheels burning energy for no distance. `weather
consumption-variance` sets traction consumption variance on weather
days against quiet days, so the weather's share of the energy bill is
measured rather than asserted. `weather degree-day-energy` prices
heating and cooling degree-days at the electric rate with carbon
stated, and `weather slip-energy` isolates the excess consumption
adhesion days caused. `weather preheat-plan --on DATE` turns the
coldest forecast into depot preheating minutes per available powered
unit, booked before the first departure rather than discovered at
it.

### Weather crew exposure

Restrictions price trains; crews work them. `weather crew-exposure
--on DATE` joins rostered duties to the day's readings and weights
exposure by severity, naming relief advised before fatigue does.
`weather relief-watch` flags duties starting into heat or cold past
the stated thresholds, with the advice stated. Across a season,
`weather season-exposure` shows who carried the weather duty by
duty -- the same driver through every critical day is a roster risk,
not a coincidence -- and `weather phenomenon-crew` ranks which
weather the crews actually worked hardest.

### Weather patrol plan

The asset watch ranks individual assets; a patrol walks sections.
`weather patrol-plan --on DATE` groups the inspect-first list by
section, worst section first, with a stated time allowance per
section and per asset, so a supervisor can staff and sequence the
walk before the first train meets the weather. A quiet day plans no
patrols and answers whole; a day with inspect-first assets answers
partial until the patrol has walked.

A worked patrol morning: frost is forecast critical on the
ALP–BRK section and the points there are poor with an inspection
long overdue, while ballast on the same section is critical. The
asset watch marks both inspect-first. The patrol plan answers one
place to patrol, ALP–BRK, two assets to inspect, phenomena ice and
flood if flood water is also standing, and ninety estimated
minutes: forty to reach and walk the section, twenty-five to
examine each asset. The supervisor staffs one patrol of two,
sequences it before the first passenger service, and re-runs the
plan after the walk: assets examined and cleared drop out of the
inspect-first list only when their condition or inspection record
genuinely changes, never because the plan was printed. Where two
sections compete, the patrol order puts the worse risk score
first, so a critical flood section is walked before a merely
frosty one even when the frosty one is nearer the depot. The plan
is advice, not a possession: it books no line block, authorises no
work, and lifts no restriction. Those remain the possession,
work-order and restriction workflows, which the patrol findings
feed with evidence gathered on the ground.

Staffing the patrol follows the estimate, not optimism. Ninety
minutes of walking and examining is one patrol of two for a
morning, allowing for access, radio checks and the walk back;
two places at sixty-five minutes each is either two patrols in
parallel or one patrol accepting that the second section is
examined after the first trains have passed, which the partial
answer keeps visible rather than hiding. Findings feed three
workflows. A defect found on the walk becomes a work order
against the asset, with the patrol date as its evidence. A
condition grade that no longer matches the ground is corrected
through the asset register, which changes future watches
honestly. And where the patrol finds the weather itself worse
than the reading claimed, a fresh observation supersedes the
forecast, so restrictions are judged on measured ground truth.
The patrol never edits the watch directly: the watch is derived
from readings, condition and inspection dates, and every input
has its own audited workflow. That separation is what makes the
morning plan trustworthy enough to staff from.

## Level crossings and lineside safety

A crossing is where the road meets the railway at grade, and the
register keeps the exposure beside the kit: trains a day against
road vehicles a day, and the sight distance a road user gets against
the nine seconds of train approach they need. Mill Lane is active,
with lights and bells, but its 150 metres of sighting is half what
120 km/h traffic requires, so the register says so plainly.

```bash
railora --db network.db --actor sam crossing add LC1 --name "Mill Lane" --section-from ALP --section-to BRK --position-m 3000 --installed 2020-01-01 --kind active --lights --bells --road-name "Mill Lane" --road-speed-kmh 50 --sight-distance-m 150 --trains-per-day 40 --road-vehicles-per-day 2000
railora --db network.db crossing list --on 2022-12-24
```

What happens at the crossing is recorded against it. Misuse and near
misses build the history the risk assessment reads; a kit failure
must state the degraded working covering the road meanwhile and
degrades the crossing until it is cleared and restored.

```bash
railora --db network.db --actor sam crossing event-record LC1 --kind misuse --severity minor --on 2022-12-24 --at 08:00 --description "car zigzagged around the lights"
railora --db network.db crossing events --crossing LC1 --status open
```

The assessment scores exposure, sighting shortfall, speeds,
protection and that history into a band with a review clock. A high
band must carry a recommendation, and the preview shows what
barriers and cleared sighting would do to the score before anyone
commits to building them.

```bash
railora --db network.db --actor sam crossing assess LC1 --on 2022-12-24 --assessor jo --recommendation "fit barriers and clear the hedge"
railora --db network.db crossing assess-preview LC1 --protection barriers --sight-distance-m 400
railora --db network.db crossing risk-register --on 2022-12-24
```

The remedy is a proposal priced in money: cost against annual
benefit, payback derived, decided by a second person. Completing an
approved upgrade fits the kit in the same transaction that closes
the proposal, so the register never disagrees with the paperwork.

```bash
railora --db network.db --actor sam crossing propose LC1 --kind upgrade --title "Fit barriers at Mill Lane" --cost 500000.00 --annual-benefit 80000.00 --on 2022-12-24
railora --db network.db crossing proposals --crossing LC1
```

Lineside inspections walk the boundary itself. Vegetation that
blinds a crossing names the crossing, and anything worse than good
carries remedial work with a due date, so the hedge is a dated debt
rather than a note. Trespass reports cluster into hotspots, which
is where fencing money earns its keep.

```bash
railora --db network.db --actor sam crossing lineside-inspect --section-from ALP --section-to BRK --kind vegetation --from-m 2800 --to-m 3400 --condition poor --on 2022-12-24 --inspector jo --defects "hedge over the sighting triangle" --vegetation-height-cm 240 --crossing LC1 --sighting-obstructed
railora --db network.db --actor sam crossing trespass-report --section-from ALP --section-to BRK --position-m 3100 --kind near_miss --on 2022-12-24 --at 07:45 --description "shortcut across the cess" --crossing LC1
railora --db network.db crossing trespass-hotspots --from 2022-12-01 --to 2022-12-31
railora --db network.db crossing inspection-plan --on 2022-12-24 --horizon-days 30
railora --db network.db crossing report --from 2022-12-01 --to 2022-12-31
```

Signals and money complete the picture. A route set over a section
crosses every crossing on it, so the route watch names crossings
whose failed kit leaves that route running over an unprotected
road, and the protecting-signals answer says whether any signal
overlap actually reaches the crossing. Proposals are ranked by
discounted value per cent, and closing a crossing is priced from
the road side as well as the railway side.

```bash
railora --db network.db crossing-signals route-watch --on 2022-12-24
railora --db network.db crossing-signals protecting-signals LC1
railora --db network.db crossing-signals degraded-cover --on 2022-12-24
railora --db network.db crossing-finance portfolio --discount-percent 4 --horizon-years 30
railora --db network.db crossing-finance closure-cost LC1 --diversion-minutes 6
```

Standards and the handbook state what good looks like before an
assessment argues about it: the protection an exposure expects,
the fence a neighbouring land use needs, the sighting triangle to
keep clear at a given line speed, and the operator sequence for
each situation the register can present.

```bash
railora --db network.db crossing-reference protection-standard --traffic-moment 80000 --line-speed-kmh 120 --fitted lights_and_bells
railora --db network.db crossing-reference fencing-standard --land-use livestock
railora --db network.db crossing-reference vegetation-clearance --line-speed-kmh 120
railora --db network.db crossing-reference surface-standard --surface concrete
railora --db network.db crossing-reference signage-standard --protection barriers
railora --db network.db crossing-reference pedestrian-standard --route-kind footpath
railora --db network.db crossing-reference standards
railora --db network.db crossing-reference handbook --topic barrier_failure
railora --db network.db crossing-reference handbook --search fog
railora --db network.db crossing-reference glossary --term traffic_moment
railora --db network.db crossing-reference glossary --search sighting
railora --db network.db crossing-reference checklist --kind active
railora --db network.db crossing-reference checklist
railora --db network.db crossing-reference training --role attendant
railora --db network.db crossing-reference training --exercise fog_passive_crossing
railora --db network.db crossing-reference training
```

### Crossing operator playbook

The daily habit is short. Read the health warnings for open
crossing events, degraded crossings, overdue inspections,
overdue lineside remedial work, obstructed sighting, open
trespass reports, unassessed crossings and overdue risk reviews.
Work the inspection plan before the timetable work, because a
crossing inspection that slips a week is invisible until the
audit names it. Check the route watch on any day a crossing is
degraded, and the weather watch on any day fog, snow or rain is
recorded, because those are the days a passive crossing stops
being a judgement the road user can make.

Kit failures follow one sequence every time. Record the failure
against the crossing with the degraded working stated in words a
relief attendant could act on. The crossing degrades itself in
the register at that moment; trains and road traffic are then
managed under the stated working, not under habit. Clear the
event only when the kit is genuinely restored, with the time it
happened, because cleared minutes are the reliability record the
kit-reliability report reads. Restore the crossing afterwards;
the register refuses restore while a kit failure is still open,
which is the paperwork insisting the road is protected again
before it says so.

Misuse is evidence, not anecdote. Record each zigzag, each
vehicle stopped on the crossing, each gate left open, with the
time it happened. The misuse profile groups that evidence by
crossing and by hour, and the peak hour is where enforcement,
education or an attendant earns the most. A near miss is major
by floor and weighted treble in the hotspot ranking, because it
is a collision that luck prevented; a collision is critical,
links its incident, and should be followed by an assessment
with a recommendation, a proposal, and a second person's
decision, in that order.

Risk assessments are judged inputs, not impressions. Measure the
sight distance, count the road vehicles, state the speeds, and
let the score fall where the arithmetic puts it. Exposure,
sighting shortfall, train and road speed, protection credit and
the prior year's history each contribute named points, so a
disagreement about the band can be traced to the input that
drives it. High and intolerable bands must carry a
recommendation and return for review in ninety and thirty days;
the risk register names every live crossing whose review is
overdue and every busy crossing never assessed at all.

Vegetation is a dated debt. Walk the stretch, grade the
condition honestly, name the defects, and where growth blinds a
crossing, name that crossing inside the stretch walked. Fair,
poor and critical grades carry remedial work due in ninety,
thirty and seven days unless a tighter date is stated, and the
remedial-ageing report buckets what is overdue so spring growth
cannot hide in an average. Completing remedial work records
when and what was done; the sighting triangle standard for the
approach speed is the yardstick the next inspection judges.

Fencing and boundaries fail by land use. Livestock pushes
through slack wire, housing climbs, schools shortcut, industry
cuts. Inspect by kind and measured stretch, keep the boundary
record dated and positioned, and let trespass hotspots show
where the pattern repeats. A hotspot is a weighted score of
five or more in a bucket along the section; fencing money spent
at a hotspot buys more safety than the same money spread evenly
along a quiet boundary.

Proposals turn findings into funded work. State cost and annual
benefit in money, let payback and the ten-year benefit-cost
ratio derive, then discount the portfolio before ranking it:
value per cent spent is what a fixed budget asks, and a
proposal that only pays back undiscounted is a request for
patience. Closure proposals price the road side too, in
vehicle-minutes diverted at a stated value of time, so the
community cost is in the same ledger as the railway saving.
Decisions belong to a second person, never the proposer, and
completing an upgrade fits the kit in the same transaction that
closes the proposal.

Weather and possessions change what a crossing is on the day.
Fog, snow and rain shorten effective sighting to the lesser of
the register figure and the visibility; a passive crossing
whose shortfall exceeds half its required sighting is treated
as blind, and an attendant is advised there and at degraded
crossings in the murk. A possession over the section isolates
barriers and diverts road traffic; the impact answer estimates
vehicles affected and expects diversion signing at busy roads
and an attendant at passive or degraded crossings.

The audit is the register arguing with itself, productively.
Degraded without an open kit failure, active with one, high
risk without a live proposal, a busy crossing unassessed,
obstructed sighting past its remedial date, a critical event
open beyond thirty days, a review overdue: each finding clears
itself when the underlying record is put right, because
findings are derived at read time and there is nothing to edit
away. Export each register as formula-safe CSV for the
spreadsheet conversation, or take the snapshot for the whole
domain, and the numbers another system reads are the numbers
this register stated.

### Crossing scenarios through a year

January brings ice. The surface that was merely wet in December
freezes across the flangeways, road braking distances double,
and a passive crossing on a hill becomes a place where a car
that stops cannot restart. The operator records obstruction
events for ice-bound surfaces rather than treating them as
weather small talk, checks bell and light lenses after freezing
fog, and reads the weather history to see which crossings went
blind first in previous winters. Snow banks are vegetation by
another name: they close the sighting triangle from the ground
up, and clearing them is remedial work with a date, not a
favour from the highways team. Attendants go to degraded
crossings before quiet ones, and the route watch is read beside
the weather watch on every morning both apply.

February is audit month in this telling. The cross-register
audit is worked finding by finding: a degraded crossing with no
open kit failure is either restored or its failure recorded
honestly; an active crossing with an open failure is degraded
in the register to match the road; high risk without a live
proposal gets a proposal or a recorded reason; a busy crossing
never assessed is assessed before anything else that week.
Obstructed sighting past its remedial date is cut or
re-inspected with a tighter date and a named owner. Critical
events open beyond thirty days are escalated by name. Reviews
overdue are booked with assessors, not merely noted. The audit
clears itself as records are put right, which is how the
operator knows the work landed rather than the report softened.

March is when the growing season is still preventable. Every
passive crossing is walked before buds open, sighting triangles
measured rather than judged by eye, and growth that will
obstruct by midsummer graded fair with remedial work due while
cutting is still cheap. Fencing beside livestock fields is
checked before lambing, because a ewe with lambs tests every
slack span the winter loosened. Boundary markers are confirmed
while neighbouring farmers are preparing fields and before
encroachment becomes a crop. The inspection plan for the
quarter is read whole, horizon widened, so March work is chosen
by due date and risk band together rather than by whichever
crossing someone happened to drive over.

April brings road works. A diversion sends buses over a farm
crossing for six weeks, and the traffic moment the register
states stops describing the road. The operator re-assesses with
the diverted vehicle count, compares the result against the
protection standard, and posts an attendant at school-run peaks
while the diversion lasts. Misuse reports are recorded with
times, because a diversion queue teaches drivers to zigzag and
the pattern must be visible before it becomes habit. When the
road reopens, the crossing is assessed again, so the register
does not keep defending a traffic level that has gone, and the
band movement shows the excursion honestly.

May is proposal season. The portfolio is ranked by discounted
value per cent, simple payback read beside discounted payback,
and closure proposals priced from the road side in diverted
vehicle-minutes. A cheap fence at a trespass hotspot outranks a
bridge at a quiet crossing, and the ranking says why in
numbers a budget holder can recompute. Decisions are taken by
second people who did not propose the work, with notes that
state the reason rather than the outcome alone. Approved
upgrades are scheduled with possessions so barrier machines
arrive when the section is already closed, and completing each
upgrade fits the kit in the same transaction as the paperwork.

June is school-route month. Children cross in groups at fixed
times with divided attention, and the fencing standard beside
the school is anti-climb mesh inspected monthly through term.
Gates are walked, not assumed; desire lines across the cess are
treated as design feedback about where children actually walk.
Trespass and gate reports near the school are closed only after
the fence is inspected, and a hotspot beside the school
outranks a busier hotspot beside open country when fencing
money is allocated. The handbook topic for school routes is
read with the misuse profile, peak hour first, because that is
where an attendant or an education visit earns its keep.

July is heat. Asphalt creeps into flangeways, rubber panels
curl at the edges, barrier machines run hot in sealed cabinets,
and vegetation grows faster than inspection intervals assume.
Surface standards state which failure mode each panel kind
hunts, and the checklist for active crossings puts battery
state, machine dryness and lens alignment in walk order so two
inspectors produce comparable records. Sight distance is
re-measured where hedges have closed, not estimated from the
spring figure. Road traffic peaks with holiday routes, so
traffic moments are checked against counts rather than memory,
and assessments that relied on winter vehicle numbers are
refreshed before the band becomes fiction.

August is harvest. Combines and trailers longer than the
crossing use accommodation crossings at walking pace, gates are
left open by familiarity, and slow machinery needs sighting
that assumes it cannot hurry. Farm crossings are visited, gate
condition recorded, and closure arithmetic, where it is argued,
priced in minutes a tractor travels rather than a car. Livestock
moves between fields across the line, so fencing and gates on
those stretches are inspected before the move, not after the
near miss. Debris from harvest trailers on the surface is an
obstruction event, cleared and timed, because the next train
does not know it was only straw.

September returns the commuters. Road queues form across
crossings at peaks that summer hid, and vehicles stopping on
the fouling point become the misuse pattern to record by hour.
The misuse profile groups evidence by crossing and peak, and
enforcement or education is aimed where the peak actually is.
Signalling routes set over degraded crossings are watched
daily while kit renewal waits for its possession, and degraded
cover authorisations are read for crossings already degraded
under them, the pairing that leaves nobody clearly owning the
road. Assessments due in autumn are booked before leaf fall
makes sighting measurement an argument about foliage.

October is leaf fall and early darkness. Trees overhanging
rails are noted in vegetation inspections because adhesion loss
at braking points and sighting loss at crossings arrive
together. Reflectorised signs, boom lights and skirt
reflectors earn their inspection items as evenings close in,
and pedestrian decision points are checked for lighting where
station access crosses the line. Fog returns; the weather watch
names passive crossings treated as blind, and attendants are
rostered with relief before the first attendant tires. Weather
history by crossing shows which sites go blind first, so
rostering follows evidence rather than postcode.

November is budget defence. The year of events, assessments,
proposals, remedial completions and hotspot repairs is read as
one story: kit reliability by crossing and kind, band movement
first against latest, remedial ageing buckets, proposal
pipeline value and waiting time. Renewal proposals cite cleared
failure minutes and mean restore time beside cost and benefit.
Exports go to the road authority as formula-safe CSV, the
snapshot to whoever maintains the wider asset model, and the
numbers another system reads are the numbers this register
stated. Work that cannot be funded is ranked, not forgotten,
with discounted value per cent stating what waiting costs.

December closes the loop. Inspections due over the holiday are
brought forward, attendants rostered for degraded crossings
before leave thins the roster, and emergency access routes are
checked against possessions planned for the quiet week.
Closure and diversion proposals that affect ambulance routes
price emergency delay beside ordinary vehicle-minutes. The
risk register is read whole: every live crossing assessed,
every review in date or booked, every high band carrying a
recommendation and a live proposal or a recorded reason. The
year ends with the register arguing with itself less than it
did in February, and the audit findings that remain have names,
dates and owners rather than adjectives.

### Competence, exercises and supervision

Crossing safety is carried by named roles, and each role lapses
quietly between incidents unless refresher intervals are stated
and checked. Attendants protect the road at degraded or blind
crossings and refresh yearly, with supervised shifts before
they are rostered alone again after a lapse. Inspectors walk
crossings and lineside stretches to checklist, grade condition
honestly, measure sighting rather than estimating it, and set
remedial dates by grade; their refresher runs every two years
and a lapse means countersigned inspections until field
re-assessment. Assessors measure sight distance and traffic,
score exposure and history, and write recommendations that can
be funded; peer review follows a lapse until consecutive
assessments pass without correction.

Signallers set routes over crossings knowing their state, apply
degraded working, caution trains where the road is unprotected
and log decisions; route-watch exercises keep that judgement
current. Lineside operatives cut vegetation inside sighting
triangles, repair fencing and gates, clear flangeways and
complete remedial work to date, working in supervised gangs
after any lapse. Proposal authors price closure and upgrade
work honestly, discount the portfolio and price road diversion
time, with a current co-signer required after a lapse.
Auditors work findings to the underlying record and escalate
stale critical events. Emergency liaison keeps ambulance and
fire access routes current and prices emergency delay beside
ordinary vehicle-minutes in every closure argument.

Exercises keep degraded working familiar before it is real. A
barrier machine failing at night in rain, fog closing sighting
at a passive crossing during the school run, drivers zigzagging
at the evening peak, sheep through slack fencing at lambing, a
possession isolating barriers on a busy road, a near miss with
repeated misuse at the same hour, spring growth blinding a
crossing between inspections, and mains power failure carried
by batteries: each scenario states a pass standard in actions,
not attendance. Attendant posted, signaller informed, degraded
working stated in words a relief could act on, event recorded
with times, assessment refreshed, recommendation and proposal
following in order. An exercise passed on paper and failed on
the road is recorded as failed.

Supervision after absence matters as much as refresher dates.
A returning attendant works supervised shifts before a night
alone at a degraded crossing. A returning inspector walks with
a current inspector until grading agrees on the same stretch.
A returning assessor has early assessments peer-reviewed. A
signaller returning to sections with degraded crossings works
supervised until route-watch judgement is re-proved. None of
this is punishment; it is the register's honesty applied to
people, the same honesty that refuses a backdated inspection
or a restore while kit failures remain open. Competence stated
by role, interval and pass standard lets rostering check a
name against a standard instead of against memory, and lets a
new starter see the whole shape of the work before carrying
any part of it alone.

### Reading the crossing registers together

No single register tells the crossing story. The crossing
register states exposure and kit; events state what happened;
assessments state judged risk and review clocks; proposals
state priced remedies and second-person decisions; lineside
inspections state boundary condition and remedial debt;
trespass reports state where people actually cross. Analytics
read across them: monthly trend, misuse profile by crossing
and hour, kit reliability by kind with mean restore minutes,
proposal pipeline value and waiting time, band movement first
against latest, remedial ageing buckets. Context reads beside
them: weather watch and history, possession impact and
history, route watch, protecting signals, degraded cover.
Finance reads proposals discounted, closure priced from the
road. Standards and handbook state what good looks like.
Glossary keeps the words meaning one thing. Checklists keep
inspections comparable. Training keeps people current.

The daily reading is health warnings, inspection plan, open
events and degraded crossings. The weekly reading adds risk
register, remedial ageing, trespass hotspots and proposal
pipeline. The monthly reading adds trend, misuse profile, kit
reliability, band movement, weather and possession history,
and the audit worked finding by finding. The annual reading
adds portfolio ranking at a stated discount rate, closure
costs for the crossings the road has outgrown, standards
against fitted protection, fencing by land use as neighbours
change, surface renewal ages, competence refreshers due, and
exercises completed against pass standards. Each reading ends
in dated work owned by a named person, or it was only reading.

Exports close the loop with everyone outside the railway. The
road authority receives crossings, events and proposals as
formula-safe CSV whose column order does not change between
exports. The asset model receives the snapshot. The budget
holder receives portfolio ranking with raw figures beside value
per cent. The community receives closure cost in diverted
vehicle-minutes at a stated value of time, emergency delay
stated beside it. The signaller receives route watch and
degraded cover. The attendant receives handbook topic,
checklist and degraded working in words. Every audience reads
numbers this register stated, derived the same way, so
disagreement can be traced to an input rather than to a
spreadsheet nobody can recompute.

### Crossing cookbook: questions and where they are answered

Which crossing should worry us most today? Start with health
warnings, then the risk register for bands and overdue reviews,
then open events by severity. A degraded crossing with a
critical event open outranks a high band with a live proposal,
because the first is happening now and the second is being
managed. The audit orders disagreements worst first for the
same reason. If the answer is still unclear, the route watch
and weather watch say which crossings trains and fog will
actually meet today, which is the worry that cannot wait for
the monthly reading.

Which crossing should worry us most this year? Read band
movement, misuse profile, kit reliability and trespass
hotspots together. A crossing whose band worsened, whose
misuse peaks at school-run hour, whose barrier machine fails
monthly and whose fence is cut at the same bucket is one story
told four ways, and the proposal that answers it should cite
all four. A crossing with a high band but improving movement,
falling misuse and reliable kit is a story already turning.
Annual worry is allocated by trajectory as well as level,
because money spent where risk is rising buys more than money
spent where risk is already falling.

What would barriers actually buy here? Preview the assessment
with barriers fitted and sighting cleared, compare score and
band, then read the protection standard for the traffic moment
and line speed to see whether barriers are expected or merely
wanted. Price the proposal, discount it, rank it in the
portfolio by value per cent, and read kit reliability for what
the existing kit costs in failures and restore minutes. If the
preview barely moves the band because exposure dominates,
closure, bridge or diversion may be the honest proposal, and
closure cost prices the road side so the argument is complete.

What would closing cost the community? Closure cost states
diverted vehicle-minutes at a stated value of time, annual and
over a horizon. Add emergency access delay in words beside the
number, farm machinery time at tractor pace where accommodation
crossings are concerned, school-route walking time where
children would divert, and bus timetable effects where the
diversion breaks a connection. The number is the floor of the
argument, not the whole of it, and stating the rest beside it
is what makes a closure decision defensible when challenged.

Where does fencing money earn most? Trespass hotspots bucket
reports along each section with near misses weighted treble.
Read hotspots beside lineside inspections for the same
stretches, fencing standard for the neighbouring land use, and
remedial ageing for debt already owed there. A hotspot beside
a school or livestock field outranks a busier hotspot beside
open country. Repair the entry point people actually use,
walk both sides for the second gap, understand the desire
line destination, and link repeat reports to the remedial
reference so the hotspot is owned until it stops recurring.

When is vegetation urgent rather than seasonal? When it blinds
a crossing, closes signal sighting, or blocks the cess so
staff walk toward the running line. Obstructed sighting named
against a crossing is critical in the audit once remedial work
is overdue, because the road user is judging gaps they cannot
see. Spring growth graded fair with a date is seasonal work
planned well. Summer growth measured against the clearance
standard for approach speed is evidence. Winter die-back is
not a remedy; the hedge that blinds in June was visible in
March to anyone who walked it before buds opened.

Who covers the road tonight? Degraded crossings, weather watch,
route watch and degraded cover together answer it. A degraded
crossing in fog under set routes gets an attendant first, with
relief rostered before the first attendant tires. Pilotman
working over a section inherits its crossings, and crossings
already degraded under that authorisation are named as the
pairing nobody should leave ambiguous. Degraded working stated
in the failure event, in words a relief could act on, is the
roster and the register agreeing about who owned the road.

What do we tell the road authority? Crossings, events,
assessments and proposals as formula-safe CSV, column order
stable, numbers derived the same way as every other answer.
Traffic moments and sighting shortfalls state exposure without
adjectives. Misuse by hour states behaviour without blame.
Proposal portfolio states value per cent with raw figures
beside the rank. Closure cost states road time priced openly.
Standards state what protection the exposure expects. The
authority may dispute an input, and that is progress, because
inputs can be measured again together on the road.

What do we tell a new starter? Read the glossary until the
words mean one thing, the handbook until sequences are
familiar, the checklists until inspections are comparable,
and the training standards until roles, refreshers and pass
standards are clear. Walk a passive crossing and judge the
gap, then read its assessment and see what nine seconds means.
Stand at a degraded crossing with an attendant and learn what
degraded working words must contain. Work an audit finding to
its underlying record. The register is the curriculum, because
every term, sequence and standard in it points at a place on
the line where somebody's judgement keeps road and rail apart.

### Crossing handbook appendix

Every handbook topic, with guidance and commands, for
printing beside the register terminal.

#### Barriers, lights or bells have failed (`barrier_failure`)

Treat the crossing as unprotected until an attendant is posted or temporary lights are working. Record the failure with the degraded working that covers the road; the crossing degrades itself in the register. Trains are cautioned over the crossing until the failure is cleared, and normal working is restored explicitly -- clearing the event alone does not restore it.

- `crossing event-record CODE --kind barrier_failure`
- `crossing event-clear REFERENCE`
- `crossing restore CODE`

#### Fog, snow or driving rain on a passive crossing (`fog`)

Effective sighting is the lesser of the register figure and the visibility of the day. Below half the required sighting the crossing is blind for practical purposes: post an attendant at busy crossings, consider a temporary speed restriction, and record the weather reading so the blind day is counted in the history that justifies barriers.

- `crossing-context weather-watch --on DATE`
- `crossing-context weather-history CODE --from DATE --to DATE`

#### Road users zigzagging or ignoring the lights (`misuse`)

Record every misuse, however minor it looked; the assessment history and the enforcement case are built from those records. Near misses are major by floor, collisions critical. Link the incident where delay followed, so attribution and safety read one record.

- `crossing event-record CODE --kind misuse`
- `crossing-analytics misuse-profile --from DATE --to DATE`

#### An assessment lands high or intolerable (`high_risk`)

A high band without a live proposal is an audit finding. Propose closure, upgrade or grade separation with cost and annual benefit stated in money; payback is derived, a second person decides, and completing the proposal applies it to the register. Preview the score with barriers or cleared sighting before committing to either.

- `crossing assess-preview CODE --protection barriers`
- `crossing propose CODE --kind upgrade`
- `crossing proposal-decide REFERENCE --decision approved`

#### Trespass clustering at one place (`trespass`)

Report each incursion at its measured position. Hotspots bucket reports along the section with near misses weighted treble; a weighted five is where fencing money goes first. Inspect the fencing there, record the defects, and let the remedial clock run until the gap is closed.

- `crossing trespass-report --kind trespass`
- `crossing trespass-hotspots --from DATE --to DATE`
- `crossing lineside-inspect --kind fencing`

#### Vegetation taking the sighting triangle (`vegetation`)

Growth above knee height inside the triangle is an obstruction. A vegetation inspection that finds sighting obstructed names the crossing it blinds and carries remedial work due by condition grade; past that date it is a critical audit finding, not a gardening note.

- `crossing lineside-inspect --kind vegetation --sighting-obstructed`
- `crossing lineside-remedial-done REFERENCE`
- `crossing-analytics remedial-ageing --on DATE`

#### Engineering possession over a crossing (`possession`)

The road keeps arriving while the section is possessed. Check the impact before approval: busy crossings need signed diversions, passive and degraded crossings need an attendant, and a degraded crossing under possession needs one named person in charge of the road.

- `crossing-context possession-impact --on DATE`
- `crossing-context possession-history CODE --from DATE --to DATE`

#### Closing a crossing for good (`closure`)

Closure is the safest upgrade and the hardest conversation. Build it from the assessment, the event history, the blind days and the trespass hotspots, price the diversion honestly, and let a second person decide. Completing an approved closure closes the register entry in the same transaction.

- `crossing risk-register --on DATE`
- `crossing propose CODE --kind closure`
- `crossing proposal-complete REFERENCE`

#### A crossing inspection falls due (`inspection_due`)

Active kit is examined monthly, passive crossings quarterly, unless the register states tighter. The inspection plan names overdue crossings first; an inspection through the linked asset raises work orders and hazards by the asset rules, while an unlinked crossing restarts its own clock. Never backdate an inspection to clear the overdue list: the register refuses it, and the refusal is the audit trail working as designed.

- `crossing inspection-plan --on DATE`
- `crossing inspect CODE --on DATE --inspector NAME`

#### Sighting shorter than line speed requires (`sighting_shortfall`)

Nine seconds of train approach is the yardstick. A shortfall can be closed three ways: clear the vegetation, slow the trains, or stop asking road users to judge the gap and fit active protection. The preview prices each option in risk score before anyone commits, and the standards ladder says what the exposure expects.

- `crossing assess-preview CODE --sight-distance-m N`
- `crossing-reference vegetation-clearance --line-speed-kmh N`
- `crossing-reference protection-standard --traffic-moment N`

#### Livestock on or near the line (`livestock`)

Report it at the measured position, then inspect the fencing on both sides of the gap the animals used. Stock netting and sound posts are the standard where fields neighbour the line; remedial work on a livestock boundary is due in days, not months, because the herd will find the same gap tomorrow morning.

- `crossing trespass-report --kind livestock`
- `crossing-reference fencing-standard --land-use livestock`
- `crossing lineside-inspect --kind fencing # variant 2`

#### An access gate left open (`gate_left_open`)

Close it, report it, and ask who used it last. Gates at station approaches and authorised access points fail by being left, not by being broken; repeat reports at one gate are a supervision problem with a fencing symptom, and the hotspot ranking will show the pattern.

- `crossing trespass-report --kind gate_left_open`
- `crossing trespass-hotspots --from 2022-12-24 --to 2022-12-24`

#### Something obstructing the crossing (`obstruction`)

A vehicle, fallen tree or debris on the crossing is an event with a severity floor set by what nearly happened. Record it, link the incident if trains were delayed, and clear it only when the road is genuinely passable -- the clearance time is part of the reliability record.

- `crossing event-record CODE --kind obstruction`
- `crossing event-clear REFERENCE --on DATE --at HH:MM`

#### A near miss is reported (`near_miss`)

Near misses are major by floor and treble-weighted in the hotspot ranking, because they are collisions that luck prevented. Record what the road user did, link the incident, and read the misuse profile before deciding whether the answer is enforcement, education or barriers.

- `crossing event-record CODE --kind near_miss --severity major`
- `crossing-analytics misuse-profile --from 2022-12-24 --to 2022-12-24`

#### A collision at a crossing (`collision`)

Critical by floor, always. Record the event, link the incident, and keep the crossing degraded or closed until the investigation releases it. A critical event still open after thirty days is an audit finding; the assessment history after a collision should show a recommendation, a proposal and a decision, in that order.

- `crossing event-record CODE --kind collision --severity critical`
- `crossing-analytics audit --on DATE`
- `crossing assess CODE --on DATE --assessor NAME`

#### Building the case to upgrade protection (`upgrade_case`)

Start from the standard: what does this traffic moment at this line speed expect to be fitted? Then the assessment, the event history, the blind days and the preview with the new kit fitted. Price cost against annual benefit, discount it, and rank it in the portfolio by value per cent before asking for the money.

- `crossing-reference protection-standard --fitted passive`
- `crossing-finance portfolio`
- `crossing propose LC2 --kind upgrade`

#### Road traffic has grown past the register (`road_traffic_growth`)

A new housing estate or a diverted bus route can double the traffic moment without touching the railway. Re-assess with the measured vehicle count stated, compare against the protection standard, and let the band movement show whether the crossing is getting safer or merely busier.

- `crossing assess CODE --road-vehicles-per-day N`
- `crossing-analytics band-movement`

#### Posting an attendant at a degraded crossing (`attendant_duty`)

The attendant is the protection while the kit is not. Post one for degraded crossings in fog, for passive crossings treated as blind, and wherever a possession isolates the barriers. Record the degraded working in the failure event so the roster and the register agree about who covered the road and when.

- `crossing-context weather-watch --on 2022-12-24`
- `crossing degrade CODE --reason TEXT`
- `crossing restore LC2`

#### The boundary fence is disputed or moved (`boundary_dispute`)

Inspect the boundary as its own kind, measured from and to, with the condition graded honestly. A moved fence is a trespass pattern waiting to happen; the inspection record with dates and positions is what settles the conversation with the neighbour.

- `crossing lineside-inspect --kind boundary`
- `crossing lineside-list --kind boundary`
- `crossing lineside-summary --on DATE`

#### Spring growth closing the sighting triangle (`seasonal_growth`)

Vegetation does its damage between inspections. Walk passive crossings before the growing season, grade what will obstruct by midsummer as fair with remedial work due, and use the clearance standard for the approach speed rather than judging the hedge by eye.

- `crossing lineside-inspect --kind vegetation`
- `crossing-analytics remedial-ageing --on 2022-12-24`

#### Handing the crossing case to another system (`export_case`)

Export each register as CSV for the spreadsheet conversation, or take the snapshot for the whole domain as JSON. Formula-safe cells mean a road name beginning with an equals sign cannot execute in someone else's spreadsheet; column order is register order and does not change between exports.

- `crossing export-csv crossings --path crossings.csv`
- `crossing snapshot`

#### Working through audit findings (`audit_findings`)

Findings are disagreements between registers, derived at read time. Fix the underlying record and the finding clears itself: restore the crossing, clear the failure, propose the upgrade, assess the busy crossing, cut the hedge. Never edit a finding away; there is nothing to edit, which is the point.

- `crossing-analytics audit --on 2022-12-24`
- `crossing risk-register --on 2022-12-24`

#### Reviewing the proposal portfolio (`finance_review`)

Rank by net present value per cent spent at a stated discount rate, and read the discounted payback beside the simple one. A proposal that only pays back undiscounted is a request for patience, not an investment; the closure-cost estimate prices the road side so both sides of the ledger are stated.

- `crossing-finance portfolio --discount-percent 4`
- `crossing-finance closure-cost CODE --diversion-minutes N`

#### Signals protecting a crossing (`signal_protection`)

A signal before the crossing protects the road only where its overlap reaches; beyond every overlap the crossing relies on its own kit. Routes set over a crossing with failed kit are flagged unprotected in the route watch, and degraded working over the section inherits the road as well as the trains.

- `crossing-signals protecting-signals CODE`
- `crossing-signals route-watch --on DATE`
- `crossing-signals degraded-cover --on DATE`

#### Pedestrians and cyclists at a crossing (`pedestrian_crossing`)

Foot crossings fail differently from road crossings: people misjudge train speed, wear headphones, walk dogs on long leads and follow the person in front. Sighting must work at walking pace with a decision point clear of the line, gates must not trap a cyclist between fences, and misuse reports should name the hour, because school and station peaks are when an attendant or education visit works.

- `crossing event-record CODE --kind misuse`
- `crossing-analytics misuse-profile --from DATE --to DATE`
- `crossing-reference handbook --topic misuse`

#### A crossing on a school route (`school_route`)

Children cross in groups, at fixed times, with divided attention. Fencing beside a school is anti-climb mesh inspected monthly, the sighting triangle is kept clear through term time, and trespass or gate reports near the school are closed only after the fence and gate are walked, not from the office. A hotspot beside a school outranks a busier hotspot beside open country.

- `crossing-reference fencing-standard --land-use school`
- `crossing trespass-hotspots --from DATE --to DATE`
- `crossing lineside-list --kind fencing`

#### Power failure at an active crossing (`power_failure`)

Lights, bells and barriers that lose power leave a road crossing with railway habits and no warnings. Record the kit failure that best describes what stopped working, state the degraded working covering the road, and treat the crossing as degraded until power and kit are both proven again. Battery state belongs in the inspection findings, not in memory.

- `crossing event-record CODE --kind light_failure`
- `crossing degrade CODE --reason TEXT`
- `crossing inspect CODE --on DATE --inspector NAME`

#### Barrier skirts, booms and road markings (`barrier_skirt`)

A barrier boom that is bent, skirtless or faded invites drivers to treat it as advice. Inspect the boom, skirt, counterweight and road markings together: stop lines, hatching and signs are part of the protection, and a proposal to renew markings is cheap risk reduction beside a barrier machine renewal. Record defects with the grade they deserve, not the grade the budget prefers.

- `crossing inspect LC2 --on 2022-12-24 --inspector jo`
- `crossing propose CODE --kind upgrade`
- `crossing-analytics kit-reliability --from DATE --to DATE`

#### Emergency access across the line (`emergency_access`)

Ambulances and fire appliances use crossings they cannot wait at. Closure and diversion proposals must price emergency delay beside ordinary vehicle-minutes, possessions must state how emergency access is maintained, and a degraded crossing on an emergency route gets an attendant before a quieter crossing does. The closure-cost estimate is the floor of the argument, not the whole of it.

- `crossing-finance closure-cost CODE --diversion-minutes N`
- `crossing-context possession-impact --on DATE`
- `crossing propose CODE --kind diversion`

#### Snow and ice on the crossing surface (`snow_clearance`)

Snow hides markings, ice defeats road braking, and frozen flangeways derail the argument that the crossing was passable. Record obstruction events for ice-bound surfaces, clear the sighting triangle of snow banks as vegetation work, and check bell and light lenses after freezing fog. Weather history shows which crossings go blind first each winter.

- `crossing-context weather-watch --on DATE`
- `crossing-context weather-history CODE --from DATE --to DATE`
- `crossing event-record CODE --kind obstruction`

#### Road works diverting traffic over a crossing (`road_works`)

A road diversion can double the traffic moment for a month without any railway change. Re-assess with the diverted vehicle count stated, compare against the protection standard, and consider an attendant at peak hours while the diversion lasts. When the road reopens, assess again so the register does not keep defending a traffic level that has gone.

- `crossing assess CODE --road-vehicles-per-day N`
- `crossing-reference protection-standard --traffic-moment N`
- `crossing risk-register --on DATE`

#### New housing beside the line (`new_housing`)

Housing brings road traffic, pedestrians, children, dogs and a boundary that used to be a field. Upgrade the fencing standard to the housing pattern before occupation, re-assess crossings the estate will use, and walk the boundary for desire lines while they are still mud rather than habit. Trespass reports in the first year are design feedback, not just enforcement data.

- `crossing-reference fencing-standard --land-use housing`
- `crossing lineside-inspect --kind boundary`
- `crossing assess CODE --on DATE --assessor NAME`

#### Farm and accommodation crossings (`farm_access`)

Accommodation crossings serve one landowner and fail by familiarity: gates left open, slow machinery, trailers longer than the crossing. Keep the agreement, gate condition and sighting in the register, record gate-left-open reports against the crossing, and price closure with the diversion the farm actually faces, in minutes a tractor travels, not a car.

- `crossing trespass-report --kind gate_left_open`
- `crossing-finance closure-cost LC2 --diversion-minutes 20`
- `crossing show CODE`

#### When no signal overlap reaches the crossing (`signal_overlap`)

A signal before a crossing protects the road only where its overlap reaches; beyond every overlap, the crossing relies on its own kit and the road user's judgement. The protecting-signals answer names the nearest signal each way and the distance involved, so an upgrade case can state honestly whether signalling helps or the money belongs in barriers.

- `crossing-signals protecting-signals CODE`
- `crossing-signals route-watch --on DATE`
- `crossing assess-preview CODE --protection barriers`

#### Rostering attendants for degraded crossings (`attendant_roster`)

Degraded working stated without a named attendant is a hope. Roster relief before the first attendant tires, record who covered the road in the failure event, and check the route watch and weather watch together: a degraded crossing in fog under set routes is the combination that gets an attendant first.

- `crossing-signals route-watch --on 2022-12-24`
- `crossing-context weather-watch --on 2022-12-24`
- `crossing events --status open`

#### Renewing life-expired crossing kit (`kit_renewal`)

Kit reliability by crossing and kind shows which barrier machine, light unit or bell is consuming the maintenance budget. Renewal proposals cite cleared failure minutes and mean restore time beside cost and benefit, and the linked asset inspection carries condition and severity so work orders follow asset rules. Completing the upgrade fits the new kit in the same transaction as the paperwork.

- `crossing-analytics kit-reliability --from 2022-12-24 --to 2022-12-24`
- `crossing proposal-complete REFERENCE --barriers`
- `crossing inspect LC3 --on 2022-12-24 --inspector jo`

### Crossing glossary appendix

- **accommodation crossing** (`accommodation_crossing`): A private crossing serving one landowner, usually a farm; gates, familiarity and slow machinery are its characteristic risks. See also: gate left open, closure cost.
- **active crossing** (`active_crossing`): A crossing that warns road users with lights, bells or barriers when a train approaches, rather than relying on sighting alone. See also: passive crossing, protection.
- **crossing attendant** (`attendant`): A person posted to protect the road while kit is degraded, sighting is blind, or a possession isolates the barriers. See also: degraded working, blind crossing.
- **audit finding** (`audit_finding`): A derived disagreement between registers, such as degraded without an open kit failure; it clears when the record is put right. See also: cross-register audit, risk register.
- **band movement** (`band_movement`): First assessment band against latest, per crossing: improved, worsened or unchanged, showing whether work is landing. See also: risk band, assessment history.
- **barrier skirt** (`barrier_skirt`): The hanging curtain under a barrier boom that stops pedestrians ducking under and makes the closed road read as closed. See also: barriers, misuse.
- **blind crossing** (`blind_crossing`): A passive crossing in fog, snow or rain whose effective sighting falls below half of required; treated as no sighting at all. See also: weather watch, effective sighting.
- **closure cost** (`closure_cost`): Road time priced from diverted vehicle-minutes at a stated value of time, annual and over a stated horizon. See also: proposal, diversion minutes.
- **condition grade** (`condition_grade`): Good, fair, poor or critical, judged at inspection; good means no defects, anything worse names them and carries a due date. See also: remedial work, inspection.
- **crossbuck** (`crossbuck`): The crossed blades sign marking a level crossing to road traffic, reflectorised where there is no powered equipment. See also: signage standard, passive crossing.
- **decision point** (`decision_point`): Where a road user or walker stops, clear of the line, with sighting both ways, before committing to cross. See also: pedestrian standard, sighting triangle.
- **degraded working** (`degraded_working`): The stated arrangement covering the road while crossing kit has failed, such as an attendant posted or trains cautioned. See also: kit failure, attendant.
- **effective sighting** (`effective_sighting`): The lesser of register sight distance and weather visibility on the day; what the road user actually gets. See also: blind crossing, weather history.
- **fencing standard** (`fencing_standard`): Fence type, height, inspection interval, failure mode and remedial days expected beside each neighbouring land use. See also: boundary, livestock.
- **flangeway** (`flangeway`): The gap beside each rail that wheel flanges pass through; asphalt creep or ice closing it is an obstruction in waiting. See also: surface, obstruction.
- **trespass hotspot** (`hotspot`): A bucket along a section whose weighted report score reaches five, near misses counting treble; where fencing money works hardest. See also: trespass report, bucket.
- **kit failure** (`kit_failure`): A barrier, light or bell failure event; it must name kit actually fitted and degrades the crossing until cleared and restored. See also: degraded working, kit reliability.
- **kit reliability** (`kit_reliability`): Failures by crossing and kit kind with cleared minutes and mean restore time; the evidence base for renewal proposals. See also: kit failure, renewal.
- **lineside** (`lineside`): The boundary strip beside the line: fencing, boundary markers and vegetation, inspected by measured stretch and side. See also: remedial work, boundary.
- **misuse** (`misuse`): Road behaviour that defeats the crossing: zigzagging barriers, stopping on the crossing, ignoring lights or gates. See also: misuse profile, near miss.
- **near miss** (`near_miss`): An event that would have been a collision without luck or braking; major by severity floor and treble-weighted in hotspots. See also: collision, hotspot.
- **net present value** (`net_present_value`): Annual benefit discounted over a stated horizon at a stated rate, minus cost; positive means worth funding on its numbers. See also: portfolio ranking, discounted payback.
- **signal overlap** (`overlap`): The safety distance beyond a signal kept clear for a train that overruns; a crossing inside it is protected by that signal. See also: protecting signals, route watch.
- **passive crossing** (`passive_crossing`): A crossing with signs and sighting only; the road user judges the gap, so sight distance carries the whole safety case. See also: sight distance, traffic moment.
- **payback years** (`payback`): Proposal cost divided by annual benefit; the simple years until stated benefit repays stated cost, before discounting. See also: net present value, benefit-cost ratio.
- **possession impact** (`possession_impact`): Crossings on a possessed section, vehicles affected by closure minutes, and whether diversion signing or an attendant is expected. See also: possession, diversion.
- **proposal** (`proposal`): A priced closure, upgrade, bridge, underpass or diversion, decided by a second person and completed in one transaction. See also: payback, portfolio.
- **protection** (`protection`): What is fitted to warn or stop road traffic: passive, lights, bells, lights with bells, or barriers, in rising order. See also: protection standard, gap.
- **remedial work** (`remedial_work`): Dated repair debt from a lineside inspection worse than good, due in ninety, thirty or seven days by condition grade. See also: remedial ageing, condition grade.
- **required sight distance** (`required_sight_distance`): Nine seconds of train approach at line speed, in metres; the yardstick a measured sight distance is judged against. See also: sight distance, shortfall.
- **review clock** (`review_clock`): Days until the next assessment is due: 365 low, 180 medium, 90 high, 30 intolerable, counted from assessment date. See also: risk register, overdue review.
- **risk band** (`risk_band`): Low, medium, high or intolerable, from the assessment score; the band sets the review clock and recommendation duty. See also: risk assessment, review clock.
- **route watch** (`route_watch`): Interlocking routes set over live crossings on a day, naming crossings whose failed kit leaves the road unprotected. See also: overlap, degraded cover.
- **sighting shortfall** (`shortfall`): Required sight distance minus measured sight distance; positive means the road user gets less warning than line speed demands. See also: vegetation, blind crossing.
- **sight distance** (`sight_distance`): How far along the line a road user at the decision point can see an approaching train, measured in metres. See also: required sight distance, sighting triangle.
- **sighting triangle** (`sighting_triangle`): The triangle between road approach, decision point and line along which vegetation must stay below knee height. See also: vegetation clearance, lineside inspection.
- **crossing surface** (`surface`): The panels road traffic drives over between and beside the rails: timber, concrete, rubber or asphalt, each failing differently. See also: flangeway, renewal.
- **traffic moment** (`traffic_moment`): Trains a day multiplied by road vehicles a day: the exposure measure that ranks crossings and drives the protection standard. See also: risk assessment, protection standard.
- **trespass report** (`trespass`): Unauthorised presence or interference at a measured position: trespass, vandalism, near miss, gate left open, livestock or debris. See also: hotspot, fencing standard.
- **whistle board** (`whistle_board`): Lineside sign telling the driver to sound the horn on approach to a crossing where sighting or use demands warning. See also: passive crossing, signage standard.

### Crossing checklist appendix

#### Checklist: active

| Item | Hunts | Bad grade |
|---|---|---|
| road signals aligned, lenses clean and bright | warnings drivers cannot read in sun | poor |
| bell audible against peak road noise | foot users crossing without warning | poor |
| barrier booms straight, skirts complete | duck-under misuse and faded booms | poor |
| barrier machines dry, oil and fixings sound | slow or failed descent under traffic | critical |
| battery state and charger healthy | power failure leaving no warnings | critical |
| track circuits and treadles proved | late or missing train detection | critical |
| cabinet locks, vents and cable entries sealed | water, vermin and vandal damage | fair |
| road markings, stop lines and hatching legible | vehicles queueing across the line | fair |
| pedestrian gates and refuges unobstructed | people trapped between fences | poor |
| telephone or help point working where fitted | stranded drivers unable to call signaller | poor |

#### Checklist: boundary

| Item | Hunts | Bad grade |
|---|---|---|
| boundary markers present at measured positions | encroachment disputes without evidence | fair |
| fence on the recorded line, not moved | gardens and yards creeping railway-ward | poor |
| access points authorised and signed | informal gates multiplying quietly | poor |
| ditches and culverts clear along boundary | flooding undermining fence and cess | fair |
| overhanging trees assessed for fall risk | storm-felled timber across the line | poor |

#### Checklist: fencing

| Item | Hunts | Bad grade |
|---|---|---|
| posts sound, not rotted or leaning | stock pushing through slack spans | poor |
| wire tensioned, netting complete to ground | lambs and dogs slipping under | poor |
| mesh anti-climb where housing or school adjoins | children climbing into the cess | critical |
| gates hung, latched and self-closing | access points left open overnight | poor |
| desire lines and cut panels repaired | shortcut patterns becoming habit | poor |
| vegetation not loading or hiding the fence | damage invisible until it fails | fair |

#### Checklist: passive

| Item | Hunts | Bad grade |
|---|---|---|
| sight distance both ways from decision point | growth or parked vehicles shortening warning | poor |
| crossbuck and give-way signs reflectorised | faded signs road users stop seeing | fair |
| stop line and hatching legible | drivers stopping on the fouling point | fair |
| surface panels level, flangeways clear | trips, stalls and flangeway obstruction | poor |
| gates self-closing where fitted | gates left open onto the line | poor |
| whistle board visible on approach | trains arriving without audible warning | fair |
| vegetation inside triangle below knee height | sighting closing between inspections | poor |
| drainage clear, no standing water on surface | ice sheets and panel rot starting | fair |

#### Checklist: trespass_hotspot

| Item | Hunts | Bad grade |
|---|---|---|
| entry point found and photographed in words | repairing the wrong span of fence | poor |
| fence, gate and signage walked both sides | the second gap beside the first | poor |
| desire line destination understood | enforcement without removing the reason | fair |
| lighting and sightlines for staff safety | confrontations in blind corners | fair |
| repeat reports linked to remedial reference | hotspots reported but never owned | poor |

#### Checklist: vegetation

| Item | Hunts | Bad grade |
|---|---|---|
| sighting triangles clear at every crossing | road users judging gaps they cannot see | critical |
| growth height measured, not guessed | hedges passing by eye in winter only | fair |
| signal sighting unobstructed on approach | drivers reading aspects late | critical |
| cess and walkway passable for staff | staff forced toward the running line | poor |
| invasive species recorded by stretch | knotweed and buddleia damaging structures | fair |
| leaf-fall trees overhanging rails noted | autumn adhesion loss at braking points | fair |

### Crossing training appendix

#### Role: assessor

- Refresher: every 24 months
- Supervised shifts after lapse: 3
- Duties: measure sight distance and traffic, score exposure and history, set bands and review clocks, write recommendations that can be funded
- Lapse consequence: assessments are peer-reviewed before issue until two consecutive assessments pass without correction

#### Role: attendant

- Refresher: every 12 months
- Supervised shifts after lapse: 2
- Duties: protect the road at a degraded or blind crossing, stop road traffic, communicate with the signaller, record times and misuse
- Lapse consequence: may not be rostered alone at a degraded crossing until refreshed and supervised again

#### Role: auditor

- Refresher: every 24 months
- Supervised shifts after lapse: 2
- Duties: work cross-register findings to the underlying record, escalate stale critical events, confirm reviews and proposals exist where bands demand them
- Lapse consequence: audit reports are countersigned until a full audit cycle is completed without missed findings

#### Role: emergency_liaison

- Refresher: every 12 months
- Supervised shifts after lapse: 1
- Duties: keep emergency access routes current, brief ambulance and fire contacts on closures and possessions, price emergency delay in proposals
- Lapse consequence: may not sign off closure or possession road arrangements until contacts are re-verified

#### Role: inspector

- Refresher: every 24 months
- Supervised shifts after lapse: 4
- Duties: walk crossings and lineside stretches to checklist, grade condition honestly, measure sighting and vegetation, set remedial dates
- Lapse consequence: inspections require countersignature by a current inspector until re- assessed in the field

#### Role: lineside_operative

- Refresher: every 12 months
- Supervised shifts after lapse: 2
- Duties: cut vegetation inside sighting triangles, repair fencing and gates, clear flangeways and surfaces, complete remedial work to date
- Lapse consequence: works only in a supervised gang until fencing and vegetation standards are re-briefed and observed

#### Role: proposal_author

- Refresher: every 36 months
- Supervised shifts after lapse: 1
- Duties: price closure and upgrade proposals, state cost and annual benefit honestly, discount the portfolio, price road diversion time
- Lapse consequence: proposals require a current author as co-signer until finance review is re-passed

#### Role: signaller

- Refresher: every 12 months
- Supervised shifts after lapse: 2
- Duties: set routes over crossings knowing their state, apply degraded working, caution trains where the road is unprotected, log decisions
- Lapse consequence: works under supervision on sections with degraded crossings until route-watch exercises are re-passed

#### Exercise: barrier_failure_night

- Interval: every 12 months
- Scenario: barrier machine fails at night in rain with road traffic queueing and a train approaching the section
- Pass standard: attendant posted, signaller informed, degraded working stated in words a relief could act on, event recorded with times

#### Exercise: fog_passive_crossing

- Interval: every 12 months
- Scenario: fog closes sighting at a passive crossing below half of required while school traffic crosses
- Pass standard: crossing treated as blind, attendant advised and rostered with relief, weather watch read beside route watch

#### Exercise: livestock_on_line

- Interval: every 12 months
- Scenario: sheep enter through slack fencing beside a crossing during lambing
- Pass standard: report at measured position, fencing inspected both sides of the gap, remedial date in days not months

#### Exercise: misuse_peak_hour

- Interval: every 24 months
- Scenario: drivers zigzag barriers at the evening peak and a cyclist ducks the skirt
- Pass standard: misuse recorded by time and kind, peak hour identified from the profile, enforcement or education aimed at that hour

#### Exercise: near_miss_investigation

- Interval: every 24 months
- Scenario: a near miss is reported by a driver and the crossing history shows repeated misuse at the same hour
- Pass standard: event major by floor, incident linked, assessment refreshed, recommendation and proposal follow in that order

#### Exercise: possession_road_closure

- Interval: every 24 months
- Scenario: possession isolates barriers on a busy road while emergency access must be maintained
- Pass standard: vehicles affected estimated, diversion signing expected, attendant at passive or degraded crossings, emergency route stated

#### Exercise: power_failure

- Interval: every 12 months
- Scenario: mains power fails at an active crossing and batteries carry lights and bells for a limited time
- Pass standard: kit failure recorded, degraded working stated, crossing degraded until power and kit are both proven again

#### Exercise: vegetation_blinding

- Interval: every 12 months
- Scenario: spring growth closes the sighting triangle at a passive crossing between inspections
- Pass standard: inspection names the crossing inside the stretch, remedial date set by grade, clearance standard cited for approach speed


Winter readiness is its own checklist because ice changes the
failure modes: flangeways close, snow banks blind sighting,
freezing fog dims lenses, road braking lengthens, cabinets and
batteries carry the crossing through power failure, and
attendants need shelter, lighting and relief before degraded
working is rostered in severe weather. The winter checklist
names those items in walk order with the failure each hunts,
so January inspections compare like with like across years.

### Winter, harvest, school and diversion readiness

Four exercises were added because the year kept presenting
them. School-run hotspots teach that fencing beside a school
outranks quieter country hotspots and that education aimed at
the peak hour beats enforcement spread across the day. Harvest
machinery teaches sighting judged for slow, long vehicles and
closure time priced at tractor pace. Ice flangeways teach
obstruction recording, lens checks after freezing fog and
attendant priority to degraded crossings first. Road diversion
teaches re-assessment with the diverted count stated, standard
comparison, and attendant cover at school peaks while the
diversion lasts. Each exercise states a pass standard in
actions a supervisor can observe, not attendance a roster can
claim.

Glossary growth follows the same rule: a term is added when
operators, assessors and road authorities were using it to mean
different things. Desire line, cess, fouling point, treadle,
track circuit, sighting board, refuge, skirt, boom, cabinet,
relief attendant, possession, diversion signing, mean restore
minutes, value of time, school-run peak, harvest trailer and
freezing fog now mean one thing in this register, with see-also
pointers to the handbook topics and standards that use them.
New starters read glossary, handbook, checklists and training
together; experienced staff check the one term an argument
turns on, in the same words the assessment used.

### Fixing the register when it disagrees with the road

Every domain eventually produces a day where the register and
the road disagree: a crossing degraded in fact but active on
paper, a failure cleared in the yard but open in the system, a
hedge cut in March still blinding in the record, a proposal
completed on site while its paperwork waits. The audit exists
to surface those disagreements while they are still clerical.
Working a finding means fixing the underlying record in the
order events happened, with dates and times as they were, not
as the report would prefer. Backdating an inspection, clearing
a failure before it was restored, or restoring a crossing
while kit failures remain open are refused by the register
because each would make the paper safer than the road.

The same discipline applies to derived answers. Weather watch
entries name the crossing, section, protection, reading,
visibility, register sighting, effective sighting, required
sighting and shortfall, so a blind-crossing argument can be
traced to the input that drives it. Possession impact entries
name possession, section, minutes, crossing, vehicles affected
and whether diversion signing or an attendant is expected.
Inspection plan entries name crossing, band context, due date
and overdue days. Risk register entries name crossing, latest
band, traffic moment and sighting shortfall beside unassessed
and review-overdue lists. When an answer looks wrong, the
entry fields show which register record to inspect first.

Kit reliability deserves the same care with arithmetic.
Cleared minutes are derived from occurred and cleared dates
and minutes, mean restore time divides by cleared failures,
and still-open failures are named beside the mean so a good
average cannot hide a failure nobody has restored. A crossing
with one failure cleared in two hours and another open for a
month is not reliable; the by-crossing rows, still-open count
and audit stale-critical finding together say so. Renewal
proposals cite failures, cleared minutes, mean restore time
and still-open count beside cost and benefit, because a
budget holder should see the maintenance burden being bought
out, not only the benefit being bought in.

Signage, surface and pedestrian standards are checked against
fitted reality at inspection, not at proposal time alone. A
barrier crossing whose signs are faded, markings illegible or
skirts missing is graded for what road users see. A concrete
surface cracking at panel joints, rubber curling in heat,
timber rotting under buses and asphalt creeping into
flangeways each hunt a different failure at a different
interval. Footpath, cycleway, bridleway and station-access
routes each need decision points, gates and surfaces designed
for the people and animals actually using them. Standards
state what good looks like; checklists state what to look at;
inspections state what was found; remedial dates state when
it will be put right. The chain is only as strong as its
dated links.

### What good looks like at a crossing, in one walk

Arrive as a road user. Signs are reflectorised and legible,
stop line and hatching sit clear of the fouling point, the
decision point gives sighting both ways, and vegetation inside
the triangle is below knee height in the growing season, not
only in winter. Lights are aligned and bright in sun, bells
audible against peak road noise, barrier booms straight with
skirts complete, machines dry, batteries healthy, cabinet
locked and sealed. Surface panels are level, flangeways clear,
drainage carries water away, gates self-close, pedestrian
refuges are unobstructed, and the help point works where one
is fitted. Nothing about the crossing asks the road user to
guess.

Arrive as an inspector. The checklist for the kind is in walk
order, each item hunting a named failure, each bad finding
earning a stated grade. Sight distance is measured, vegetation
height measured, condition graded honestly, defects named
where grade is worse than good, remedial work dated by grade,
obstructed sighting naming the crossing inside the stretch
walked. The linked asset inspection carries findings, work
orders and hazards by asset rules; the unlinked crossing
restarts its own clock without backdating. Two inspectors
walking the same stretch produce records that can be compared,
which is the point of stating items instead of trusting memory.

Arrive as an assessor. Exposure, sighting shortfall, train and
road speed, protection credit and prior-year history each
contribute named points. Measured inputs are stated, defaults
from the register are visible, band and review clock follow
arithmetic, high bands carry recommendations, and preview
shows what barriers or cleared sighting would buy before money
is committed. Arrive as a budget holder. Proposals state cost
and annual benefit, payback and benefit-cost ratio derive,
portfolio ranks by discounted value per cent, closure prices
road time openly, decisions belong to second people, and
completion fits kit or closes the crossing in the same
transaction as the paperwork.

Arrive as a signaller on a foggy night with a degraded
crossing under set routes. Route watch names the unprotected
crossing, weather watch names the blind passive crossing,
degraded cover names authorisations over crossing sections,
and the attendant roster names relief before the first
attendant tires. Degraded working is stated in words a relief
could act on. Events are recorded with times, cleared only
when kit is genuinely restored, and restore refuses while kit
failures remain open. The register, the roster and the road
agree about who owns the crossing tonight. That agreement,
maintained daily and audited monthly, is the whole domain in
one sentence.

### Keeping the domain honest after release

A domain is finished when its registers, analytics, context,
finance, standards, handbook, glossary, checklists, training,
health warnings, metrics, exports and documentation all tell
the same story from the same records. After release, the work
is keeping that story honest as traffic grows, housing arrives,
road diversions reroute buses, vegetation closes sighting,
kit ages, staff rotate and weather tests every assumption.
Assessments refresh with measured counts, proposals rank at a
stated discount rate, remedial debt ages in buckets nobody can
average away, hotspots move fencing money to the gap people
actually use, and competence refreshers keep attendants,
inspectors, assessors and signallers current by role.

The measure of the domain is not lines, commits or commands.
It is whether a road user at a passive crossing in fog, a
child on a school route, a farmer with a long trailer, an
ambulance on a diversion, a signaller setting a route over
failed kit, and an attendant alone at night each meet a
crossing whose register knew their situation before they
arrived. Exposure stated, sighting measured, kit maintained,
history recorded, risk assessed, remedies priced and decided
by second people, boundaries walked, trespass clustered,
weather and possessions read beside the road, signals and
degraded working named, standards cited, handbook followed,
terms defined, checklists walked, training current: that is
level crossings and lineside safety as an operating habit,
not as a feature list.

Release notes for operators should state schema version, new
command groups, health warnings, metrics, standards, handbook
topics, glossary terms, checklists and training roles beside
the feature summary, because each is a surface another team
may depend on. Migration from the previous schema is tested
by upgrading a populated database and confirming new tables,
indexes and reference minting arrive without disturbing
existing registers. Export column order, snapshot shape,
formula-safe cells and money in cents are stated where
integrators read them. A release that only lists features
leaves operators to discover warnings, metrics and standards
by accident; a release that lists surfaces lets each audience
check the part they own before the first train meets the new
register.

Operators upgrading should run health and metrics first,
confirm crossing warnings and gauges appear, walk one known
crossing through register, events, assessment, proposal,
lineside, trespass, analytics, context, finance, standards,
handbook, glossary, checklist and training leaves, export one
register as CSV, take one snapshot, and confirm money, dates,
times and references read as stated. Any disagreement found
in that walk is fixed in the underlying record, in event
order, before the domain is trusted for daily readings. The
walk takes an hour and saves the month of small surprises
that follow releases nobody exercised end to end.

Documentation is part of the safety case where operators act
from it. Guide commands run in order against a fresh database
in tests, reference flags are checked against the parser, and
handbook commands name the leaves that do the work. When a
leaf, flag, standard, topic, term, checklist or role changes,
guide, reference, handbook, glossary, checklist and training
answers change in the same commit, so no audience reads a
stale instruction beside a current register. That discipline
is slower than changing code alone and cheaper than an
operator following last release's sequence at a degraded
crossing tonight.

The final check before release is reading the domain as its
audiences will: operator at the terminal, assessor on the
road, signaller setting routes, attendant at night, budget
holder ranking proposals, road authority receiving exports,
new starter learning terms and sequences. Each reading should
find exposure, sighting, kit, history, risk, remedy, boundary,
trespass, weather, possession, signals, finance, standards,
handbook, glossary, checklist and training agreeing with each
other and with the road outside. Where they disagree, the
record is fixed in event order and the reading repeated.
Release follows agreement, not the calendar.

Agreement is checked, not assumed: health warnings read,
metrics scraped, guide commands executed, reference flags
parsed, duplication measured, coverage combined, estimator
and collect recorded after tagging. Numbers reported upward
are numbers measured on the tagged tree, with attempts,
failures and owed grades stated plainly beside them. A
release report that hides a failed grade, a red gate or an
unmet target teaches the next round to hide the next one.
Plain reporting is part of the operating habit this domain
was built to support.
Plain numbers, checked on the tagged tree, are the release.

Command examples in this guide are executed in order against a
fresh database by the documentation tests, so a leaf renamed,
a flag moved between groups, or an example copied from the
wrong group fails the gate rather than reaching an operator.
Checklist examples use `--kind`, training examples use
`--role` or `--exercise`, glossary examples use `--term` or
`--search`, handbook examples use `--topic` or `--search`, and
standards examples state the exposure, land use, speed,
surface, protection or route kind they judge. Keeping those
flags straight in documentation is the same discipline as
keeping register fields straight in code: the name states
what is being judged, and the parser refuses anything else.

Reference documentation is checked the other way: every flag
named there must exist in the parser, so a renamed option
cannot linger in prose after code moves on. Together the two
checks keep guide and reference honest in both directions --
commands that run, flags that exist, groups that match the
dispatch table, and examples whose order builds the database
they then query. Operators copy examples under pressure;
documentation that fails in tests is documentation that would
have failed at a degraded crossing, in fog, with a queue
forming and a train approaching. The gate treats that as a
defect of the same order as a wrong score or a missing audit
finding, because the consequence arrives through a person
following instructions exactly as written.

That is why documentation fixes travel with the code fixes
they describe, in the same commit, under the same deletion
and duplication checks, rather than as afterthoughts once a
release is tagged. The guide, reference, handbook, glossary,
checklists and training answers are operator surfaces; their
accuracy is measured by tests, not by intention.
Accuracy measured, not intended, is the documentation rule.
Measured accuracy keeps operators, code and road in agreement.
Agreement checked daily is safety maintained daily.
Daily agreement, daily safety.

Degraded working over a crossing section needs its justification
stated in the register: an open signal failure on the section,
named by reference, or a possession closing it in the window.
Pilotman working belongs to single track, single-line working
to a second track, authorisation belongs to a second person
who is neither requester nor pilotman, and overlapping
authorisations refuse. Those rules are not bureaucracy around
the crossing; they are how the signaller, pilotman, attendant
and road user each know who owns the line and the road while
normal protection is unavailable. A degraded-cover answer that
names crossings under an authorisation is only trustworthy
because the authorisation itself was justified, second-person
checked and non-overlapping when it was granted.

Crossing inspection through a linked asset follows the same
discipline in the other direction: examined date, examiner,
grade, finding severity and notes are stated once, recorded as
an asset inspection where an asset is linked, and reflected in
the crossing due date from that same record. Unlinked
crossings restart their own clock, backdating refuses, and
inspection before installation refuses. The vocabulary differs
between asset and crossing registers because the questions
differ; the record underneath is one inspection, dated once,
owned by one examiner, visible from both registers without
either copy drifting from the other.

Justification, second-person authorisation and non-overlap are
the three checks that make degraded working a controlled state
rather than an improvisation. The failure reference ties the
authorisation to the signal that actually failed, on the
section actually possessed, still open when work begins. The
second person ties the decision to someone who did not request
it and will not pilot it. Non-overlap ties the section to one
authority at a time. Crossings under that authority inherit
all three protections for the road: attendant expected where
passive or degraded, diversion signing where road traffic is
busy, route watch naming unprotected crossings, and degraded
cover naming both-degraded pairings. Remove any one check and
the crossing answer becomes a list of places where nobody can
prove who was in charge.

Asset-linked inspection carries the same three-part honesty:
one record, one examiner, one date. Findings raise work orders
and hazards by asset rules, condition and severity follow
asset vocabulary, and the crossing due date derives from the
asset inspection rather than a second clock someone must
remember to restart. Where no asset is linked, the crossing
clock is explicit and backdating refuses, so overdue lists
cannot be cleared by paperwork. Either way, inspection plan,
health warnings and risk register read the same due date the
inspector created, and an operator asking why a crossing is
overdue can trace the answer to the last examination, its
grade and its findings without reconciling two registers.

Controlled states and single records are the pattern everywhere
in this domain: proposals decided by second people and
completed in one transaction, kit failures degrading crossings
until cleared and restored in order, remedial work dated by
grade and completed with a date, trespass closed after the
fence is walked, assessments judged from measured inputs with
review clocks by band. Each state transition refuses the
shortcut that would make paper safer than the road. That
refusal is not friction to route around; it is the register
keeping faith with the next operator, assessor, signaller,
attendant and road user who will trust it under pressure.

Trust under pressure is earned in ordinary transactions:
dates in order, second people deciding, failures cleared
before restore, remedial work completed after inspection,
reviews booked before they lapse, proposals priced before
they are ranked. The gate, audit and health warnings exist
to catch the day ordinary discipline slips, while the slip
is still clerical and the road is still protected by habit
and kit together.
Ordinary discipline, checked daily, is the safety case.
Checked daily, trusted under pressure, corrected in order.
In order, on the record, beside the road it describes,
with dates, names, grades, bands, prices and references
that another operator can recompute without asking the
author what was meant on the day it happened.
Recomputable records are trusted records.

## Running the station itself

Stations are operated, not just stopped at. Staffing rosters name
who works which duty; safety-critical duties need station
qualification, a named certificate must cover the shift date, and
nobody can be double-booked. Coverage answers name the minimum
duties still missing rather than hiding behind a headcount.

```bash
railora --db network.db --actor sam station ops-shift-plan ALP DRV1 --duty duty_manager --date 2022-12-24 --from-time 06:00 --to-time 14:00
railora --db network.db station ops-shift-list --station ALP --date 2022-12-24
railora --db network.db station ops-staffing-report --from 2022-12-01 --to 2022-12-31
```

Crowds are counted against stated area capacity and judged
normal, busy, crowded or critical by fixed thresholds; controls
such as queues and one-way flows answer a critical count, and two
live controls may not claim the same area with contradictory
instructions. Evacuation drills must account for everyone at the
muster point to pass, and a station past its drill due date is
named, not assumed ready.

```bash
railora --db network.db --actor sam station ops-crowd-count ALP --area concourse --date 2022-12-24 --at 08:30 --headcount 260 --capacity 200
railora --db network.db --actor sam station ops-crowd-control-plan ALP --kind queue --area concourse --date 2022-12-24 --from-time 08:30 --to-time 11:00 --reason "critical concourse count"
railora --db network.db station ops-crowd-report --from 2022-12-01 --to 2022-12-31
railora --db network.db station ops-drills --station ALP
```

Presentation, gatelines and passenger information close the
passenger-facing loop: a cleaning score under 70 names its defects
and opens a remedial, gate throughput and rejection rates are
derived from counted windows, a stuck-closed gate with no manual
gate opened is flagged as a crowd risk, and an inaccurate display
carries a wrong-for clock until corrected. The scorecard joins
all of it per station, with unjudged components stated rather than
scored as perfect.

```bash
railora --db network.db --actor sam station ops-cleaning-record ALP --area concourse --score 88 --inspector Pat --date 2022-12-24
railora --db network.db --actor sam station ops-gateline-count ALP GATE1 --date 2022-12-24 --from-time 08:00 --to-time 09:00 --entries 400 --exits 200 --rejected 12
railora --db network.db --actor sam station ops-info-check ALP --channel display --date 2022-12-24 --at 08:50 --subject "departure board" --platform 1
railora --db network.db station ops-gateline-report --from 2022-12-01 --to 2022-12-31
railora --db network.db station ops-info-report --from 2022-12-01 --to 2022-12-31
railora --db network.db station ops-cleaning-report --from 2022-12-01 --to 2022-12-31
```

## Tunnels, bridges and the structures between

Structures are where the timetable meets the physical railway: a
bridge carries an axle load, a tunnel carries a clearance, and a
unit that never stated its height does not fit by silence.
Register each structure on its section at a measured chainage,
link the matching asset where one exists, and check stock against
the register before diagramming it over a route built for lighter
traffic.

```bash
railora --db network.db --actor sam structure add BRG1 --kind bridge --name "River Bridge" --section-from ALP --section-to BRK --chainage-m 3000 --length-m 120 --span-m 90 --clearance-mm 4800 --max-axle-tenths-t 225 --watercourse "River Test"
railora --db network.db --actor sam structure add TUN1 --kind tunnel --name "Hill Tunnel" --section-from ALP --section-to BRK --chainage-m 8000 --length-m 800 --clearance-mm 5200 --width-mm 6000 --max-axle-tenths-t 225
railora --db network.db structure check-unit BRG1 DMU1
railora --db network.db structure limits ALP BRK --on 2022-12-24
```

Three examination regimes run on separate clocks — principal
every six years, detailed every two, general twice a year — and a
regime never examined is due now. Examinations restate condition
and raise graded defects in the same transaction; the grade sets
the remedial clock, from a week at grade five to two years at
grade one. Remedial works name their defect, link the possession
that closes the section, need a second person's approval, and
complete with actual cost so variance is derived.

```bash
railora --db network.db --actor sam structure inspect BRG1 --regime principal --date 2024-06-01 --inspector "Ivy Engineer" --condition good
railora --db network.db --actor sam structure inspect BRG1 --regime general --date 2022-11-01 --inspector "Ivy Engineer" --condition fair
railora --db network.db --actor sam structure inspect TUN1 --regime principal --date 2024-06-01 --inspector "Ivy Engineer" --condition good
railora --db network.db --actor sam structure inspect TUN1 --regime detailed --date 2022-06-01 --inspector "Ivy Engineer" --condition good
railora --db network.db --actor sam structure inspect TUN1 --regime general --date 2022-11-01 --inspector "Ivy Engineer" --condition good
railora --db network.db --actor sam structure inspect BRG1 --regime detailed --date 2022-12-01 --inspector "Ivy Engineer" --condition poor --severity major --findings "Bearing corrosion" --defect-category corrosion --defect-grade 4
railora --db network.db structure inspections-due --on 2022-12-24
railora --db network.db structure defect-ageing --on 2022-12-24
railora --db network.db structure examination-compliance --on 2022-12-24
```

Tunnel life-safety systems each carry a test clock, and a
system's status is earned by its last test, never asserted.
Evacuation readiness needs ventilation, lighting, fire detection
and cross-passages present and unfailed, with the longest walk
derived from cross-passage spacing. Bridge strikes freeze the
clearance as it stood that day and raise graded defects by
damage; scour and flood watches state the river level and the
threshold that escalates them to alarm.

```bash
railora --db network.db --actor sam structure system-add TUN1 --system ventilation --name "Main fans" --installed 2020-01-01
railora --db network.db --actor sam structure system-add TUN1 --system lighting --name "Walkway lights" --installed 2020-01-01
railora --db network.db --actor sam structure system-add TUN1 --system fire_detection --name "Heat detectors" --installed 2020-01-01
railora --db network.db --actor sam structure system-add TUN1 --system cross_passage --name "Passage A" --installed 2020-01-01 --spacing-m 500
railora --db network.db --actor sam structure system-test TUN1 --system ventilation --name "Main fans" --date 2022-12-20 --tester Pat --result pass --measured-value 42 --measured-unit m3s
railora --db network.db --actor sam structure system-test TUN1 --system lighting --name "Walkway lights" --date 2022-12-20 --tester Pat --result pass
railora --db network.db --actor sam structure system-test TUN1 --system fire_detection --name "Heat detectors" --date 2022-12-20 --tester Pat --result pass
railora --db network.db --actor sam structure system-test TUN1 --system cross_passage --name "Passage A" --date 2022-12-20 --tester Pat --result pass
railora --db network.db structure evacuation TUN1 --on 2022-12-24
railora --db network.db structure readiness-board --on 2022-12-24
railora --db network.db structure watch-board --on 2022-12-24
```

A restriction is the enforceable consequence of a finding: speed,
axle-load, gauge or closure on the section for a stated window,
justified by evidence in the register and tightening the limit it
replaces. Scheduling enforces it — publishing a service or
assigning a unit is barred by closed structures, closures, speed
limits a leg is timetabled faster than, and axle or height caps.
Lifting early is a second person's act, and lifting the last
restriction never reopens a closed structure by accident.

```bash
railora --db network.db --actor sam structure restrict BRG1 --kind speed --limit-kmh 40 --imposed 2022-12-20 --expires 2027-01-20 --reason "Bearing corrosion"
railora --db network.db structure health-index TUN1 --on 2022-12-24
railora --db network.db structure plan --on 2022-12-24 --horizon-days 365
railora --db network.db structure handbook --topic bridge_strike
railora --db network.db structure standards --standard defects
```

The health index ranks the estate worst-first with unjudged
components stated, the forward plan gathers examinations,
remedies, works and system tests due in the horizon with overdue
items first, and analytics price the trend: defect ageing,
examination compliance, strike delay, restriction-days bound,
tunnel readiness and watch history.

## Electrification and traction power

A feeder station is the grid connection: register it at its
station with supply voltage, total capacity and firm (N-1)
capacity, then lay electrical sections over electrified track
sections between measured chainages. Overhead sections state
contact height, third-rail sections do not, and a neutral section
states no supply at all because it is dead by construction. A live
section's voltage must match its feeder, and two live sections of
one kind may not overlap.

```bash
railora --db network.db --actor sam power feeder-add FDR1 --name "Alpine feeder" --station ALP --voltage-v 25000 --capacity-kw 20000 --firm-kw 12000 --commissioned 2020-01-01
railora --db network.db --actor sam power section-add OLE1 --kind overhead --name "Alpine OLE" --section-from ALP --section-to BRK --start-m 0 --end-m 9000 --feeder FDR1 --voltage-v 25000 --max-current-a 2000 --contact-height-mm 4500
railora --db network.db --actor sam power section-add NEU1 --kind neutral --name "Neutral gap" --section-from ALP --section-to BRK --start-m 9000 --end-m 9200
railora --db network.db power sections --kind overhead --on 2022-12-24
railora --db network.db power clearance OLE1
```

Stock states how it collects current, and compatibility is judged
once: collector, voltage, current limit and whether the section
is live. An unstated figure never fits by silence. Demand is the
published timetable's rated power summed simultaneously, judged
against firm capacity first; regenerative credit is accounted
from frozen consumption records at the current electric rate.

```bash
railora --db network.db --actor sam stock add EMU1 --kind emu --power electric --home ALP --seats 200 --collector pantograph --supply-voltage-v 25000 --max-current-a 800 --rated-power-kw 3000 --height-mm 3900 --regenerative
railora --db network.db power check-unit OLE1 EMU1
railora --db network.db power feeder-demand FDR1 --on 2022-12-24
railora --db network.db power section-demand OLE1 --on 2022-12-24
railora --db network.db power capacity-board --on 2022-12-24
railora --db network.db power regen --from 2022-12-01 --to 2022-12-24
```

Isolation permits make a section safe under a possession:
requested against the section and the possession closing its
track, approved by a second person, activated only with earth
points applied, and surrendered by someone other than who
activated it. Dewirement, trips and outages are power events
linked to the incident or disruption they caused; the degraded
board states the working rule for every section that cannot take
full electric service. Pantograph carbon under 3.0mm fails and
takes the unit out of service in the same transaction.

```bash
railora --db network.db --actor sam power pantograph EMU1 --date 2022-12-24 --inspector "Ivy Engineer" --carbon-tenths-mm 85 --uplift-n 90 --condition good --result pass
railora --db network.db power pantograph-due --on 2022-12-24
railora --db network.db power degraded --on 2022-12-24
railora --db network.db power health-index OLE1 --on 2022-12-24
railora --db network.db power snapshot --on 2022-12-24
railora --db network.db power plan --on 2022-12-24 --horizon-days 90
railora --db network.db power handbook --topic isolation_permits
railora --db network.db power standards --standard pantograph_carbon
```

Import files can be contract-checked before anything is written:
unknown fields, wrong JSON types, duplicate codes and
feeder/electrical rows that disagree are reported by array, row
and field in one pass.

## Train planning and unit diagramming

A unit diagram is one unit's planned day: revenue services
chained with the turnarounds, empty-stock moves, stabling and
maintenance that join them. Each leg departs where the previous
leg arrived, service legs take their window and distance from
the timetable, and publishing is refused while the legs do not
chain or the turnaround is below the diagram's minimum. A
diagram answers to its minted reference or to `UNIT@DATE`
shorthand for the unit's live base plan.

```bash
railora --db network.db --actor sam diagram create DMU1 2022-12-24 --start ALP --depot ALPD --required-seats 100
railora --db network.db --actor sam diagram leg DMU1@2026-12-24 service --service IC1 --planned-seats 100
railora --db network.db --actor sam diagram leg DMU1@2026-12-24 turnaround --from BRK --starts 09:15 --ends 09:35
railora --db network.db diagram show DMU1@2026-12-24
railora --db network.db --actor sam diagram publish DMU1@2026-12-24
railora --db network.db diagram feasibility DMU1@2026-12-24
railora --db network.db diagram efficiency DMU1@2026-12-24
```

Feasibility judges the whole day at once: collector and voltage
against every electrical section on the route, gauge, axle load
and height against every structure, maintenance windows the day
would work through, and depot roads too short or unelectrified
for the unit. Set swaps plan one unit stepping up for another
with seat figures frozen, then apply to the formation in one
transaction. A service fielding fewer seats than its diagram
leg planned is a short formation, recorded with cause,
mitigation and whether passengers were told; detection lists
candidates from published diagrams. Contingency diagrams are
declared against a disruption and paired with the base plan
they replace, and crew links tie crew to a span of legs judged
against the roster and station qualifications.

```bash
railora --db network.db diagram list --on 2022-12-24
railora --db network.db diagram board --on 2022-12-24
railora --db network.db diagram efficiency-day --on 2022-12-24
railora --db network.db diagram snapshot --on 2022-12-24
railora --db network.db diagram handbook --topic building_a_diagram
railora --db network.db diagram standards --standard turnaround
railora --db network.db healthcheck --on 2022-12-24
railora --db network.db import-schema
```

## Passenger information and real-time running

The timetable is the plan; running records state the fact.
Record an actual departure with its delay reason, propagate
predictions for the stops still to come, and read the board
passengers see. Announcements are drafted, published inside
their validity window and expired or withdrawn with
attribution; coverage names disruptions and altered services
nobody told passengers about. The feed export is
contract-validated before publishing, and feed health ages
each published kind against its staleness threshold.

```bash
railora --db network.db --actor sam passenger record IC1 2022-12-24 --seq 1 --event departure --actual 09:07 --reason crew
railora --db network.db --actor sam passenger predict IC1 2022-12-24 --issued 09:08
railora --db network.db passenger board BRK 2022-12-24 --at 09:00 --kind arrivals
railora --db network.db passenger running IC1 2022-12-24
railora --db network.db passenger alterations 2022-12-24
railora --db network.db --actor sam passenger feed-publish 2022-12-24 --generated 09:10 --kind full
railora --db network.db passenger feed-health 2022-12-24 --at 09:15
railora --db network.db passenger delay-report --from 2022-12-24 --to 2022-12-24
railora --db network.db passenger accuracy --from 2022-12-24 --to 2022-12-24
railora --db network.db passenger handbook --topic boards
railora --db network.db passenger standards --standard feed_staleness
```

## Performance and punctuality management

Running records state when trains actually called; the
performance group judges them. The headline measure follows the
public performance measure shape: right-time means the final
arrival was no later than planned, PPM means within the regime
threshold of plan, cancellations count beside the arrival
measures rather than inside them, and coverage states how many
trains that ran were measured at all. Delay minutes are then
argued over properly: attribution splits one recorded delay by
cause and responsible party, the other party agrees or disputes,
and agreed rows finalise when the period closes. A regime holds
one scope -- network, route, station or service kind -- to
targets over a period, one active yardstick per scope, with
bonus and penalty cents per whole PPM point. A breach opens an
improvement plan whose baseline froze from the preceding window
and whose completion is judged against the live measure, not
declared. Compensation claims are cross-checked against the
measured delay without rewriting money already promised, and
eligible unclaimed tickets state the exposure. Finally a
regulatory pack freezes one period's figures under a checksum
for submission; drift later quantifies any correction instead
of absorbing it silently.

```bash
railora --db network.db performance measure --from 2022-12-01 --to 2022-12-31
railora --db network.db performance attribution-coverage --from 2022-12-01 --to 2022-12-31
railora --db network.db performance unattributed --from 2022-12-01 --to 2022-12-31
railora --db network.db --actor sam performance regime-create --name December --from 2022-12-01 --to 2022-12-31 --right-time 50.0 --ppm 90.0 --max-cancellations 5.0 --max-mean-delay 3.0 --bonus-per-point 100.00 --penalty-per-point 150.00
railora --db network.db performance regimes
railora --db network.db performance regime-board --on 2022-12-24
railora --db network.db --actor sam performance plan-create --title 'Recover punctuality' --owner pat --from 2022-12-24 --to 2022-12-31 --measure ppm --target 90.0
railora --db network.db performance plans
railora --db network.db performance compensation --from 2022-12-01 --to 2022-12-31
railora --db network.db --actor sam performance pack-create --title 'December return' --from 2022-12-01 --to 2022-12-31
railora --db network.db performance packs
railora --db network.db performance digest --from 2022-12-01 --to 2022-12-31
railora --db network.db performance trend --from 2022-12-01 --to 2022-12-31 --measure ppm
railora --db network.db performance handbook --topic holding_a_regime
```

## Crew fatigue, welfare and competence

The roster says when a duty was meant to end; the running records
say when it actually did, and fatigue lives in the second number.
The welfare group scores each member twice over the same duties --
as rostered and as actually worked -- with every point a named
component: hours, nights, earlies, late finishes, long duties,
consecutive days, weekly excess, short and near-miss rests, quick
returns after nights, backward rotations and overrun. Rest
compliance judges every gap from actual finish to next start
against the minimum in force, and shift-pattern reading flags the
sequence shape a single legal rostering cannot show. A member who
is not fit says so in a fatigue report: triage is a second pair of
eyes, mitigations are owned and dated and close only with
evidence, and the report closes only when none stand open and the
outcome is stated. After an incident or a SPAD a support case
tracks the human response -- coordinator, welfare checks with
stated outcomes, phased return -- separately from the
investigation. Competence assessments record that someone watched
the member work a route, a traction type or a safety duty, scored
against the pass mark and valid until a stated date; currency
reads assessment, certificate and last-worked date together, and
the medical board states whose fitness expires inside thirty,
sixty and ninety days before sign-on discovers it. The digest
puts the period on one page with an attention list worst first.

```bash
railora --db network.db welfare risk DRV1 --from 2022-12-21 --to 2022-12-27
railora --db network.db welfare risk-board --from 2022-12-21 --to 2022-12-27
railora --db network.db welfare rest DRV1 --from 2022-12-21 --to 2022-12-27
railora --db network.db welfare pattern DRV1 --from 2022-12-21 --to 2022-12-27
railora --db network.db --actor sam welfare report-file DRV1 --source self --severity moderate --on 2022-12-24 --description 'Tired after a run of earlies'
railora --db network.db welfare reports --crew DRV1
railora --db network.db --actor pat welfare check-schedule DRV1 --kind fatigue_follow_up --due 2022-12-27
railora --db network.db welfare checks --crew DRV1
railora --db network.db --actor sam welfare case-open DRV1 --trigger assault --on 2022-12-24 --coordinator pat
railora --db network.db welfare cases --crew DRV1
railora --db network.db --actor sam welfare assess DRV1 --kind route --subject ALP-BRK --on 2022-12-01 --valid-days 365 --assessor pat --result competent --score 88
railora --db network.db welfare assessments --crew DRV1
railora --db network.db welfare knowledge DRV1 --on 2022-12-24
railora --db network.db welfare trend --from 2022-12-21 --to 2022-12-27
railora --db network.db welfare export fatigue_reports
railora --db network.db welfare snapshot
railora --db network.db welfare handbook --topic scoring_fatigue_risk
```

## Wagon fleet and freight terminal operations

A wagon used to be only a stock unit with a capacity. The wagon
group gives it a fleet profile -- type, tare, volume, brake system
and coupler, loading gauge, owner, the dangerous-goods classes it
is permitted to carry and how often it must be inspected -- and
judges compatibility whole: status, capacity, hazard suitability
and permit, brake and coupler mating, gauge, every problem named
at once. Fitness is three registers read together: the latest
inspection and its next-due date, defects on severity clocks
(critical a day, major a fortnight, minor sixty days) closed only
with evidence, and detentions by a named authority that bar
assignment until a dated release. An assignment is one wagon
between two terminals, loaded for a customer or empty on
repositioning; planning judges compatibility, fitness and the
wagon's diary, and the lifecycle stamps actual departure, arrival
and release, from which cycle times, dwell, turnaround and the
empty-running share are read. Terminals gain a diary of handling
slots whose capacity bookings consume, shunting links to the depot
with second-person-authorised jobs under qualified crew, and a
demurrage clock: free days after arrival, then a daily rate,
assessed once on release and waived only by a second person.
Segregation rules are data -- forbidden pairs and barrier-wagon
separations -- judged over ordered consists and wagonloads alike,
with placarding beside them. Service levels promise a customer
on-time percent, transit days or wagon supply against a target in
tenths, measured from the assignments themselves with penalty and
bonus money frozen at assessment. Utilisation counts loaded,
empty, dwell, detained and idle days per wagon, type and owner;
availability answers today with every reason a wagon may not be
assigned; the digest gathers the period into one attention list.

```bash
railora --db network.db --actor sam freight customer-add WAGCO "Wagon Chemicals" --credit-limit 100000.00
railora --db network.db --actor sam wagon register WAG1 --type tank --tare-kg 24000 --volume-litres 60000 --hazards none,flammable --owner WAGCO
railora --db network.db wagon list --type tank
railora --db network.db wagon compatibility WAG1 --hazard flammable --weight-kg 8000 --brake air --gauge-mm 1435
railora --db network.db --actor sam wagon inspect WAG1 --kind periodic --on 2022-12-01 --inspector pat --result pass
railora --db network.db wagon fitness --on 2022-12-24
railora --db network.db --actor sam wagon assign WAG1 ALPT BRKT --load-state loaded --commodity diesel --hazard flammable --weight-kg 8000 --depart 2022-12-24 --arrive 2022-12-25 --customer WAGCO
railora --db network.db wagon assignments --unit WAG1
railora --db network.db wagon cycle WAG1 --from 2022-12-01 --to 2022-12-31
railora --db network.db wagon flow-balance --from 2022-12-01 --to 2022-12-31
railora --db network.db --actor sam wagon slot-create ALPT --on 2022-12-24 --start 08:00 --end 12:00 --kind loading --capacity 6
railora --db network.db wagon terminal-board ALPT --on 2022-12-24
railora --db network.db wagon demurrage --status assessed
railora --db network.db wagon dg-consist flammable,none,toxic
railora --db network.db wagon dg-board
railora --db network.db --actor sam wagon sla-create WAGCO --metric on_time_percent --target 95.0 --from 2022-12-01 --to 2022-12-31 --penalty 50.00 --bonus 10.00
railora --db network.db wagon sla-board --on 2022-12-31
railora --db network.db wagon utilisation --from 2022-12-01 --to 2022-12-31
railora --db network.db wagon availability --on 2022-12-20
railora --db network.db wagon digest --from 2022-12-01 --to 2022-12-31 --on 2022-12-31
railora --db network.db wagon export wagon_assignments
railora --db network.db wagon snapshot
railora --db network.db wagon handbook --topic charging_demurrage
```

## Asset renewal and capital planning

The asset register always knew condition, expected life and a
renewal estimate; the capital group holds the decision that
follows. A programme is a named span of years appraised at one
discount rate, each year budgeted with a contingency held back
from allocation, funded by tranches pledged from grants, loans,
operating surplus or reserve and confirmed by a second person
before they may fund anything. A renewal candidate is one
proposed renewal of one asset -- one live candidate per asset --
scored from evidence rather than opinion: condition, life
consumed and open work orders read from the asset registers,
set beside safety, reliability and capacity points and a
benefit-cost ratio discounted at the programme rate, frozen
append-only with a fund, consider or defer verdict. Approval
takes a second person and a verdict that is not defer.
Allocation judges three envelopes at once -- tranche, year net
of contingency, candidate estimate -- and names the one that
binds. Possession links give an approved renewal its access,
judged against the asset's own section. Deferring moves the
target year only with the risk points accepted stated and
approved, and the deferred-risk report sums what slipped
renewals accepted. Spend charges actual money by kind, approved
by a second person and reversible without erasing the row;
completion renews the asset itself in the same transaction.
Whole-life profiles state what keeping an asset costs each year
so renewing is judged against standing still, where failure
cost doubles in poor condition and trebles in critical. The
age profile reads the whole estate at once, derived candidates
name the renewals the evidence already asks for, and the
snapshot leaves only after validation against its data
contract, published as JSON Schema for consumers. The renewal
wave buckets the estate by life-expiry year so the peak year
and its uncovered money are visible before they arrive;
ranking orders live candidates for a funding round by frozen
score with the funding gap beside each name, and the funding
plan walks approved candidates against each target year's
remaining headroom, naming shortfalls exactly. When a renewal
slips, reprofiling moves budget between planned years without
changing the programme total, and the forecast projects
year-end spend from the straight-line burn rate against the
year's allocatable budget.

```bash
railora --db network.db --actor sam capital programme-create CP27 --name "Renewals 2027-2028" --from-year 2027 --to-year 2028
railora --db network.db --actor sam capital year-budget CP27 --year 2027 --budget 500000.00
railora --db network.db --actor sam capital year-budget CP27 --year 2028 --budget 500000.00
railora --db network.db --actor pat capital programme-approve CP27
railora --db network.db --actor sam capital tranche-pledge CP27 --year 2027 --source grant --amount 400000.00 --expires 2027-12-31
railora --db network.db capital age-profile --on 2022-12-24
railora --db network.db --actor sam capital candidate-propose RAIL1 --programme CP27 --title "Renew up line rail" --reason life_expired --benefit 20000.00 --safety-points 80 --target-year 2027
railora --db network.db capital candidates --programme CP27
railora --db network.db capital funding-board --on 2022-12-24
railora --db network.db capital deferred-risk --on 2022-12-24
railora --db network.db --actor sam capital profile-set RAIL1 --maintenance 5000.00 --failure 8000.00
railora --db network.db capital whole-life RAIL1
railora --db network.db capital contract-check
railora --db network.db capital snapshot
railora --db network.db capital handbook --topic scoring_a_candidate
railora --db network.db capital funding-plan CP27 --on 2022-12-24
railora --db network.db --actor sam capital reprofile CP27 --from-year 2027 --to-year 2028 --amount 50000.00 --note "renewal slipped"
```

### A worked capital round

Start from the estate, not from a wish list. The age profile
shows which kinds carry past-life assets and what renewing
them costs; the wave buckets the same estate by expiry year,
so a peak year with uncovered money is visible a decade out
rather than discovered in the budget meeting. Derived
candidates name the renewals the evidence already asks for --
past life, poor or critical condition, overdue inspection,
open critical work -- each with the reason the evidence states.
Nothing is proposed automatically: a planner reads the
evidence, proposes the candidate against a programme and a
target year, and the score freezes the argument append-only.

Scoring is deliberately boring. Condition points come from
the asset register, age points from life consumed, defect
points from open work orders weighted by severity with an
overdue-inspection uplift, and the judged safety, reliability
and capacity points sit beside a benefit-cost ratio whose
benefit stream is discounted at the programme rate over the
asset's expected life. The verdict bands -- fund, consider,
defer -- are standards read back from the code, so the
handbook, the CLI and the refusal messages cannot drift
apart. Approval takes a second person and refuses a defer
verdict outright; an unassessed candidate cannot be approved
at all, however obvious the renewal looks from the lineside.

Money is judged in three envelopes at once. A tranche must
be confirmed by someone other than its pledger before it
allocates, the programme year allocates only against its
budget net of contingency, and a candidate cannot be
allocated past its estimate. The allocation refusal names the
envelope that binds, so the planner knows whether to find
another tranche, reprofile budget from a neighbouring year,
or restate the estimate with evidence. Reprofiling moves
budget between planned years without changing the programme
total and refuses to strand money already allocated; frozen
years refuse entirely, because other people planned against
them.

Access is part of the plan, not an afterthought. A renewal
possession link ties an approved candidate to a possession
on the asset's own section, and a cancelled possession or a
section mismatch refuses at link time rather than on the
night. Spend then charges actual money by kind -- design,
materials, labour, possession, other -- approved by a second
person, reversible without erasing the row, and allowed to
pass the estimate because overruns are facts the spend
report must show. Completion renews the asset in the same
transaction: life restarts, condition resets, and the
register and the programme cannot disagree about whether
the renewal happened.

Deferral is a decision with a price tag. Moving a target
year states the risk points accepted and takes a second
person's approval; the deferred-risk report sums years
slipped, deferral count and risk across the programme, so
slipping renewals to balance one year shows up as accepted
risk rather than vanishing. The funding plan walks approved
candidates in score order against each target year's
remaining headroom and names shortfalls exactly instead of
quietly reordering the round, and the forecast projects
year-end spend from the straight-line burn rate, labelled
as the naive early-warning line it is.

Whole-life cost keeps the renew-or-stand-still argument
honest. A lifecycle profile states maintenance, inspection
and expected failure cost per year beside residual and
disposal figures; standing still grows the failure line by
condition, doubling in poor condition and trebling in
critical, because an asset kept past its condition does not
fail at the polite rate. Sensitivity reruns the judgement
across discount rates and names whether the verdict flips,
so a marginal renewal is argued as marginal. When the
snapshot leaves the building it leaves as a contract:
every register declares its fields and JSON types, the
snapshot validates before export, and the same contract
renders as JSON Schema for consumers validating on their
side.

### The portfolio as a whole

Ranking and the funding plan judge candidates one by one; the
portfolio boards judge how the live renewals behave together.
Bundling groups candidates sharing a section and a target year,
where one possession can give several jobs access and the
access slice of every estimate after the largest need not be
spent twice -- the saving is stated at a published allowance
and stays advice until a planner links the possessions.
Concentration states how much live money one candidate, reason
or year carries, with a Herfindahl figure over candidate
shares, so a dominant renewal is recognised as a portfolio
risk before it slips. A scenario reruns the funding plan with
year budgets scaled -- nine thousand basis points for a ten
percent cut -- and names exactly who the smaller money defers,
writing nothing to the register. The access board closes the
loop by target year: confirmed, planned-only and missing
possession links beside the approved money still waiting for
confirmed access.

```bash
railora --db network.db capital scenario CP27 --on 2022-12-24 --scale-bp 9000
railora --db network.db capital access --on 2022-12-24
```

### Judging a capital round in the room

A funding round is argued from four boards in a fixed order,
because each answers the question the previous one raises.
Ranking states who deserves money first, by frozen assessment
total, with unassessed candidates sinking below assessed ones
so nobody wins a round they have not been scored for. The
funding plan then walks that order against each target year's
remaining headroom and names shortfalls exactly; a candidate
the year cannot cover queues in place rather than being
quietly reordered behind cheaper work. Readiness asks whether
the funded work can actually be delivered -- assessed, verdict
not defer, approved, fully allocated, access confirmed -- and
names the failed check per candidate, so the next action is
read off the board. The access board closes the loop at scale:
approved money waiting for a confirmed possession is a plan
spending money the railway has not yet made room to spend.

When the money changes, the scenario board reruns the same
walk at scaled budgets. A ten percent cut is nine thousand
basis points, and the answer is not a smaller total but a list:
who the scaled money still funds, who it defers, and the
shortfall each deferred candidate carries. Because scaling
writes nothing, the question can be asked live, at several
scales, without moving a budget or restating a year. If the
round answers by slipping work instead, deferral states the
risk points accepted and takes a second person's approval,
and the deferred-risk board sums what every slipped renewal
accepted -- points, years and money -- so balancing one year
by slipping renewals shows up as accepted risk in the next.

Bundling and concentration judge the shape of the portfolio
rather than its order. Candidates sharing a section and a
target year can share the possession that gives them the line,
and the bundle board states the shared-access saving at the
published allowance beside the combined estimate; the saving
stays advice until a planner links the possessions, never
money allocated by a report. Concentration states how much
live money one candidate, one reason or one year carries, in
basis points beside a Herfindahl figure over candidate
shares. A portfolio whose largest job is half its value fails
differently from a spread one: that job slipping is a
portfolio event, and the board answers partial in those
words until the shape changes.

Whole-life judgement keeps the renew-or-stand-still argument
honest at asset level. The lifecycle profile states
maintenance, inspection and expected failure cost per year
beside residual and disposal figures; standing still grows
the failure line by condition, doubling in poor condition and
trebling in critical, because an asset kept past its
condition does not fail at the polite rate. Sensitivity
reruns the judgement across discount rates and names whether
the verdict flips, so a marginal renewal is argued as
marginal rather than presented as settled. The forecast is
the same honesty applied to spend: a straight-line burn rate
projected to year end, labelled as the naive early-warning
line it is, with months of headroom left at the current rate.

None of these boards writes anything. Proposing, assessing,
approving, allocating, linking, spending, deferring and
completing are the acts, each audited with its actor in the
same transaction as the change; boards, plans, scenarios and
forecasts only read the registers those acts leave behind.
That separation is what makes the numbers safe to argue from:
asking a harder question never moves money, and every figure
on every board can be traced back to a candidate, a tranche,
an allocation or a possession link that somebody stated.

### Reading the boards together

No single capital board is the answer; each is a lens on the
same registers, and the lenses disagree in instructive ways.
The age profile can look calm while the wave shows a peak
year nobody has proposed work for. Ranking can put a
candidate first while readiness names the access it still
lacks. The funding plan can fund every approved candidate
while concentration warns that one job is half the money.
The digest gathers the period into one attention list --
unassessed candidates, approved renewals without funding,
target years already passed -- precisely so those
disagreements surface in one place rather than in separate
meetings. Trend chunks the window into months, so a quarter
of deferrals reads as a pattern instead of three decisions.

The snapshot is where the boards stop and the contract
starts. Every register declares its fields and JSON types,
the snapshot validates before it leaves, and the same
contract renders as JSON Schema for consumers validating on
their side. Export one register as CSV for a spreadsheet, or
the whole snapshot for another system; either way the shape
is the contract's, not whatever the code happened to emit
that week. Handbook, glossary and standards are served from
the same constants the domain enforces, so the words a
planner reads in guidance are the words a refusal uses when
a rule binds.

Closing a programme is the mirror of opening one. Closure
refuses while live candidates remain, because their funding
history would strand; complete, cancel or reject them first,
release allocations that will never spend, and let expired
tranches expire. The closed programme stays readable -- years,
tranches, allocations, spend -- as the record of what the
money did, and refuses new candidates and reprofiling alike.
Expiry is the same discipline at tranche level: money that
will not arrive expires or cancels before a funding round
counts it, live allocations must release first, and confirmed
money expiring inside ninety days is a health warning while
there is still time to draw, reprofile or replace it.

### What the health warnings mean

Capital health warnings are counts with names, each pointing
at a board that explains it. Unassessed renewal candidates
are proposals nobody has scored; deferred renewals are risk
accepted and waiting for their new year; approved renewals
without funding are decisions the money has not caught up
with; target years already passed are candidates the calendar
overtook. Pledged tranches expiring inside ninety days and
unapproved capital spend are money in motion that needs a
second person or a decision. Assets past life is the estate
itself asking the question the whole domain exists to answer.
A warning clearing is not the goal -- a warning understood,
owned and shrinking for a stated reason is.

### From evidence to a funded renewal

The shortest honest path from a worn asset to a funded
renewal runs through every register once. Derived candidates
name the asset from evidence -- past life, poor condition,
critical work, overdue inspection. A planner proposes the
candidate against a programme and target year, stating the
benefit and judged points the evidence cannot state. Scoring
freezes condition, age, defect and benefit-cost into one
total with a verdict; approval takes a second person and
refuses a defer verdict. Allocation ties confirmed tranche
money to the approved candidate inside three envelopes at
once. A possession link gives it the line, on its own
section. Spend charges actual money by kind, approved by a
second person, overruns shown rather than refused.
Completion renews the asset in the same transaction. Every
step is audited, every refusal names its rule, and every
board along the way -- ranking, readiness, funding plan,
access, concentration -- reads the same registers the acts
write, so the argument in the room and the record afterwards
are the same numbers.

Tranche source and candidate reason look like labels and
behave like arguments. Grant money expires, loan money must
be repaid, operating surplus competes with its year, reserve
money is patience; a funding round treats them differently
because they are different. A safety candidate with no safety
points argues against itself at scoring. Stating both at the
start, in closed vocabularies the standards publish, keeps
later boards honest about what kind of money and what kind
of renewal they are judging.

### A note on partial answers

Capital boards answer partial when the picture needs action,
not when the code is unsure. A wave with uncovered money, a
ranking with unassessed candidates, a funding plan with a
shortfall, readiness with a failed check, concentration with
a dominant candidate, access with approved money waiting,
a forecast with no spend yet -- each is a complete answer
about an incomplete plan, and the exit status says so.
Scripts should treat partial as information, not failure:
the payload names exactly what is missing, and the next act
-- assess, allocate, link, defer with risk stated -- is the
one the board was built to prompt.

## Revenue management and fare products

The railway could always price a leg, nest fare buckets inside
seat inventory, refund by a fixed ladder and inspect tickets for
penalty fares. The revenue group holds the managed layer above
those registers. A catalogue entry wraps one fare product for
one channel and class scope, inside a validity window, bought a
stated number of days ahead, at a stated discount; it is drafted,
activated by a second person and retired rather than deleted, so
every quota, rule and sale can name the offer it came from.
Refunds stop being a ladder buried in code: a refund policy is a
named set of hour tiers -- at least this many hours before
departure, refund this share, charge this exchange fee -- stated
while draft, frozen once active, and pointed at by the entries
that sell against it. The bare fare product keeps the published
code ladder; a policy is how a managed product refunds
differently, on purpose and on the record.

Dynamic pricing rules adjust an entry's price when their
condition holds, in priority order, compounding after the
catalogue discount and held between a floor and a ceiling share
of the undiscounted leg price. The threshold means what the kind
measures: load factor in basis points for demand, peak and
offpeak, notice days in hundredths for advance, party size in
hundredths for group, and the calendar, channel or member flag
for weekend, corporate and loyalty. Load is judged live from
tickets over stated inventory capacity or formation seats, and a
quote states every step -- leg price, discount, each rule that
fired with the running price, any bound that applied -- because
a dynamic price nobody can reproduce is a complaint waiting to
happen. The ladder quotes the same entry as the train fills,
beside the yield desk's recommended adjustment at each load, so
the curve can be checked for monotonicity before passengers
meet it.

Advance-purchase quotas cap how many seats on one service and
class sell under one entry, however much inventory remains: how
an advance fare stays an advance fare instead of quietly
becoming the fare everyone paid. Sold is derived from live
tickets on the entry's fare, so a refund hands the quota seat
back in the same instant it frees the inventory seat. Corporate
accounts let a company's travellers charge the house at a stated
discount, inside a credit limit, on stated terms; charges are
priced from tickets or stated outright, must fit the headroom,
and ride the freight invoicing register through the account's
linked customer instead of a second billing engine. A charge is
paid when its invoice is, suspension stops new charges without
touching money owed, and closure refuses while exposure remains.

Through revenue is shared under dated allocation agreements --
each operator's share, network-wide or on one leg, one live
share per operator and scope. An allocation run freezes one
period's retained ticket revenue split line by line, exact to
the cent with the rounding remainder given to the largest
share, approved by a second person and settled dated. Retained
revenue counts what refunds kept, not gross sales, so no
operator is paid from money handed back. Forecasts state what a
period should earn on a named basis with a claimed confidence,
and retained actuals judge them. Evasion surveys price the
leakage: tickets checked, tickets invalid, the average fare
evaded, accepted surveys quotable, set on the evasion board
beside observed inspection counts and penalty recovery so the
case for more inspection shifts is argued from all three
figures.

```bash
railora --db network.db --actor sam revenue policy-create FLEX --name "Flexible advance"
railora --db network.db --actor sam revenue tier-add FLEX --min-hours 48 --refund-bp 9000
railora --db network.db --actor sam revenue tier-add FLEX --min-hours 0 --refund-bp 0 --exchange-fee 5.00
railora --db network.db --actor pat revenue policy-activate FLEX
railora --db network.db --actor sam revenue catalogue-create ADV21 --fare STD --title "Advance 21" --valid-from 2027-01-01 --valid-to 2027-12-31 --channel online --advance-min 21 --discount-bp 3000 --policy FLEX
railora --db network.db --actor pat revenue catalogue-activate ADV21
railora --db network.db revenue quote ADV21 ALP BRK --travel 2027-02-01 --purchase 2027-01-01 --load-bp 5000
railora --db network.db revenue ladder ADV21 ALP BRK --travel 2027-02-01
railora --db network.db --actor sam service create IC1 2027-02-01
railora --db network.db --actor sam service stop IC1 2027-02-01 ALP --dep 09:00 --platform 1
railora --db network.db --actor sam service stop IC1 2027-02-01 BRK --arr 09:15 --platform 2
railora --db network.db --actor sam service publish IC1 2027-02-01
railora --db network.db --actor sam revenue quota-create ADV21 IC1 2027-02-01 --seats 40
railora --db network.db revenue quota-check ADV21 IC1 2027-02-01
railora --db network.db --actor sam revenue account-create ACME --name "Acme Ltd" --limit 5000.00 --discount-bp 1000
railora --db network.db revenue statement ACME --on 2027-02-15
railora --db network.db revenue catalogue-board --on 2027-02-01
railora --db network.db revenue yield --from 2022-12-01 --to 2022-12-31
railora --db network.db revenue contract-check
railora --db network.db revenue snapshot
railora --db network.db revenue handbook --topic capping_advance_seats
```

### A worked revenue round

Start from the offer, not from the price. State the refund
policy first and have a second person activate it, because the
catalogue entry will sell against that promise and activation
refuses a draft policy. Draft the entry with its channel,
validity and advance window, activate it, then state pricing
rules one priority at a time and read the ladder: the curve as
the train fills should never price a fuller train cheaper than
an emptier one, and the recommended adjustment beside each rung
is advice for stating rules, never applied silently. Cap the
advance seats with a quota on the services where cheap seats
would otherwise eat the train, and check the quota board for
exhausted and nearly-full quotas before the next timetable
change rather than after the complaints.

Money follows the same discipline. Corporate charges age on
the statement against the account's terms, so billing work is
named before month end. Allocation shares covering today must
sum to the whole on the allocation board before a run is built;
the run then freezes the split other operators are paid from,
and settlement is dated so the payment can be traced. Forecasts
are published before the period, not fitted after it, and the
forecast board measures accuracy against retained actuals.
Evasion surveys are accepted before they are quoted, and the
digest gathers the whole period -- expiring entries, exhausted
quotas, ageing charges, incomplete shares, missed confidence,
leakage above recovery -- into one attention list. Partial
answers name the work; they are information, not failure.

### Scenarios before decisions

Boards state what the registers hold; scenarios state what a
decision would do, writing nothing. A fare rise is argued at a
stated elasticity -- demand movement per fare movement -- with
the break-even elasticity naming where the argument actually
turns. The catalogue scenario prices expected revenue as the
train fills and names the peak load; the fare calendar prices
one entry by notice and states the cost of waiting. Quota spill
and quota sizing argue caps from demand; corporate scenarios
check headroom and size limits from charge history; allocation
preview and share shift show counterparties their deltas before
approval; forecast calibration sets claimed confidence beside
landed accuracy. Links put the managed fare beside the
passenger's other options: a member quote with tier discount
and points earned, a season pass against catalogue singles with
break-even trips, a group priced together with its quota judged
whole, and a quota reconciled against inventory buckets.

```bash
railora --db network.db revenue scenario-breakeven --price-change-bp 1000
railora --db network.db revenue fare-calendar ADV21 ALP BRK --travel 2027-03-01 --notice 56,42,28,21
railora --db network.db revenue forecast-calibration
railora --db network.db revenue rule-board
railora --db network.db revenue concentration-board
```

## Network capacity and timetable planning

A timetable that does not clash can still be full. The capacity
group states the planning standard first: a capacity profile per
section and period kind naming the headway paths are spaced by,
the buffer held between them and the utilisation ceiling beyond
which the timetable is judged fragile. Activation takes a second
person, and a second active standard over the same section,
period and overlapping window is refused -- two ceilings judging
one window would let a planner quote whichever answer suits the
meeting. Where no active profile covers a section, the default
standard (6-minute headway, 2-minute buffer, 85% ceiling)
applies and the answer says it is a default, not a stated
standard.

Utilisation counts paths used against paths available in a
window -- directions times window minutes divided by headway,
one direction on single track where both ways share the road --
and occupation counts traversal minutes inside the window, so a
long freight crossing the boundary is neither invisible nor
double-counted. Headway analysis measures the gaps successive
trains actually keep and names the tightest pairs.

An operator who wants a train the timetable does not yet hold
submits a path request: kind, route, date, an earliest/latest
window and a desired departure. Submission freezes the legs the
shortest route implies and judges conflict depth against the
published timetable, approved possessions and paths already
accepted. A blocked request is marked conflicted at birth, the
assessment names the nearest departure in the window that would
run clear, and retiming inside the window re-freezes and
re-judges. Acceptance takes a second person and refuses a
blocked path outright; there is no force flag, because a path
through a possession is not a decision, it is an incident.

Allocation divides one window's paths between passenger,
freight, empty-stock and engineering use with a reserve held
back, judged against both the window's capacity and the trains
already holding paths. Robustness measures where a service's
buffers sit -- leg slack beyond fastest running, dwell beyond
the minimum -- rates the position, and answers what a starting
delay becomes after those buffers absorb what they can, leg by
leg. Enhancement proposals price added paths per hour against
annual benefit with derived payback; engineering-access plans
count the paths a closure displaces at plan time, so the
trade-off is stated before approval, not discovered on the day.
The digest gathers one date's open work into one attention list,
and the snapshot export is validated against a published data
contract (`schemas/railora-capacity.schema.json`) before it
leaves.

```bash
railora --db network.db --actor sam station add CRD "Cinderford" --platforms 2 --zone 2
railora --db network.db --actor sam section add BRK CRD --length-m 12000 --tracks 1 --max-speed-kmh 100
railora --db network.db --actor sam capacity profile-create PEAK1 --section-from ALP --section-to BRK --period peak --valid-from 2022-01-01 --valid-to 2027-12-31 --window-start 07:00 --window-end 10:00 --headway 10
railora --db network.db --actor pat capacity profile-activate PEAK1
railora --db network.db capacity utilisation ALP BRK --date 2022-12-24 --period peak
railora --db network.db capacity headway BRK CRD --date 2022-12-24
railora --db network.db --actor sam capacity path-submit ALP CRD --kind freight --date 2022-12-24 --earliest 08:00 --latest 12:00 --desired 11:00
railora --db network.db capacity paths --status submitted
railora --db network.db --actor sam capacity allocation-create ALP BRK --date 2022-12-24 --window-start 07:00 --window-end 10:00 --passenger 10 --freight 4 --reserve 2
railora --db network.db capacity robustness IC1 2022-12-24
railora --db network.db capacity robustness IC1 2022-12-24 --delay 3
railora --db network.db --actor sam capacity proposal-create LOOP1 --title "Passing loop" --kind passing_loop --added-paths 2 --cost 500000.00 --benefit 80000.00 --section-from BRK --section-to CRD
railora --db network.db capacity proposals --status proposed
railora --db network.db capacity allocations --date 2022-12-24
railora --db network.db capacity contract-check
```
