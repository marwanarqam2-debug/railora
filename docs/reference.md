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
  [--regenerative] [--length-m N]` — regenerative braking is electric-only;
  length (default 20 m) is what depot road capacity charges.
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

## export / import / backup / restore

- `export PATH [--csv]`
- `import PATH` — partial imports exit 1 with per-row errors.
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
