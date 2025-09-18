# Runbook

Day-to-day operation of a Railora database.

## Daily checks

```bash
railora --db network.db health
railora --db network.db report daily "$(date +%F)"
railora --db network.db incident list --status open
railora --db network.db possession list --date "$(date +%F)" --status approved
```

Health must report `status=ok` and `integrity=ok`. Anything else: stop
writing, take a backup copy of the file as-is, and restore from the last
known-good backup.

## Backup and restore

```bash
railora --db network.db backup "network-$(date +%F).db"
railora --db network.db restore network-2026-12-23.db --force
```

Backups are owner-only files and refuse to overwrite. Restore validates
integrity before replacing the target. Keep backups off the same disk;
Railora cannot protect a file it cannot see.

## A service will not publish

Run `railora service conflicts CODE DATE`. The usual causes are a platform
clash (move a stop to another platform or retime by at least the 3-minute
buffer), a single-track section occupied in both directions, or a leg
scheduled faster than the section speed limit allows.

## A possession will not approve

Approval needs a second person and a clear window:
`railora possession conflicts ID` lists the published services or other
possessions in the way. Retime, cancel the conflicting service, or propose
a new window.

## Strict actors locked everyone out

Strict mode needs a registered admin. If the admin name was mistyped,
restore from backup or edit the `settings` table directly with sqlite3 —
that is exactly why database file access is the real security boundary
(see [security.md](security.md)).

## Upgrading

Back up first, then run any command: pending migrations apply automatically
and a database newer than the build is refused rather than guessed at.
`railora health` shows the schema version after upgrade.

## When something looks wrong: diagnostics first

Run `railora --json diagnostics --on YYYY-MM-DD` and keep the whole
answer with the report. It states, from one read of one database:
health and integrity, the schema version, a row count for every
table, and the export payload's `payload_sha256` fingerprint. That
fingerprint is the fastest way to answer "are we looking at the same
data": two installs with the same fingerprint hold the same
exportable rows, and a changed fingerprint with unchanged counts
means content changed, not size. The bundle contains counts and
fingerprints only -- no passenger, ticket or money rows -- so it is
safe to attach to a ticket or paste into a chat.

Read it in this order. `status` and `integrity` first: anything but
`ok` is a storage problem, and the backup/restore procedure below is
the next step, not more commands against the same file. Then the
health warnings, which are open operational work (overdue actions,
active possessions) rather than ill health. Then the table counts
against the last known-good bundle: a register that stopped growing,
or one that grew by a whole import twice, shows here before it shows
in any single report. Finally the fingerprint, compared with the
fingerprint `validate-import` reported for the file you meant to
load and the one `import` reported when it loaded: all three equal
means the validated file is the imported file, and a retry of the
same file is recognisable as a retry rather than a second load.

Two sections of the bundle answer the follow-up questions. The
`storage` section states page size and count, the freelist share a
VACUUM would reclaim, journal mode, encoding, how many tables,
indexes, views and triggers the schema holds, which tables carry
the most rows (with their share of all rows), and which registers
are still empty. A database that "feels slow" or a backup that
grew is usually explained here first: a high `free_percent` after
a bulk delete is reclaimable space, not corruption, and a register
that is suddenly empty on a mature install is the finding, where
on a fresh install most registers being empty is simply the answer
to "did the import land?".

The `data_quality` section, also available alone as
`railora data-quality`, judges coherence across registers: blank
codes and statuses, station/service references pointing at rows
that do not exist, foreign-key violations, and negative amounts
in money columns whose names declare a magnitude. Errors make the
bundle partial and the command exit 1; warnings (the negative
money family) are for the owning register to confirm, because a
signed correction and a corrupted restore look alike from counts
alone. Run it after every import, restore, or hand edit of the
database file, and alert on the
`railora_data_quality_issues{severity="error"}` gauge rather than
scraping the bundle: the gauge is stated at zero on a coherent
database, so a missing series means the scrape broke, not that
the data healed. The catalogue also covers blank references,
role-spelled and register references, invalid stored dates,
negative minutes and out-of-range basis points; errors fail
the bundle's `data_quality` checklist verdict as well as
making it partial. Start repairs from the report's
`worst_tables` roll-up, and narrow the findings to one family
with `--check FAMILY` while working through it; the totals
keep counting every family, so progress on one cannot hide
another. Narrow by register with `--table REGISTER` when one
team owns the repair, and read `--catalogue` before wiring an
alert: it states which families can make the answer partial.
Padded identifiers and duplicate keys are repaired by renaming
to the spelling every reference already uses, never by editing
the references to match the padding. A blank actor is repaired
from the audit trail or left as a stated redaction; do not
invent an actor to silence the warning. Inverted instant pairs
usually mean a clock or timezone fault at write time, so check
the neighbouring rows before swapping the stamps. The bundle's
foreign-key estate is the first comparison after a restore: if
the declaration count fell while row counts held, the restore
rebuilt tables without their references and the coherence
errors that follow are symptoms, not the fault.
Inverted validity/period windows and stamps no ISO parser can
read are errors in the same catalogue; negative measures,
impossible percents, blank labels and implausible years are
warnings for the owning register. A padded classification is
repaired like a padded status, by renaming to the spelling
every board already groups by. An inverted stop, metre or year
span and a non-positive id are errors: check whether the
restore dropped the CHECK and foreign-key declarations before
repairing rows one by one. Blank notes and negative scaled
measures (milli-kilowatt-hours, grams, square metres) are
warnings; the coherence summary's severity split and worst
error family say at a glance whether any finding can make the
bundle partial. When a register feels slow,
read the bundle storage section's index estate before adding
anything: explicit indexes are the build's choice, autoindexes
are SQLite maintaining UNIQUE constraints, and `most_indexed`
names where they concentrate. The audit section's `first_at`,
`last_at` and distinct `actions` tell a fresh install from a
restored one and an import-written trail from months of
operations, without naming any actor.

For a failure rather than a state question, collect the structured
log line instead: run the command again with `--log-level info`,
keep stderr, and quote the `command_id` and `error_code`. An
`internal_error` line is a defect report with its correlation id
already attached; a typed code is a refusal the domain can explain
from the code alone.

## Collecting structured logs

Run commands with `--log-level info` and collect stderr: one
JSON object per command, with `command`, `command_id`, `actor`,
`exit_status`, `duration_ms` and, on failure, the stable
`error_code`. Alert on `exit_status != 0` grouped by
`error_code`; `internal_error` means a defect, and its
`command_id` joins the printed message to the command and event
lines in the collected stream. The human-readable error line
stays on stderr beside the JSON line, and stdout keeps only the
command result, so pipelines are unaffected.

## Coherence repair playbook

Work errors before warnings, and one register at a time:
`--table REGISTER` keeps the whole-database totals in view
while the findings list shows only the register being
repaired, so progress is measured against the real total.
Blank keys, references and statuses mean the row cannot be
addressed or stated; restore the value from the audit trail
or the source system, never invent one to silence the check.
Orphan references mean the pointed-at row is missing or was
renamed; repair the target register first, then re-run,
because one restored station can clear findings in a dozen
registers at once. Duplicate keys and padded identifiers are
identity faults: pick the spelling every existing reference
uses, rename the twin or trim the padding, and only then
rebuild any unique index the restore dropped. Inverted date
windows and instant pairs are usually clock, timezone or
import-mapping faults; check neighbouring rows from the same
source before swapping a single pair, or the next import
recreates the fault. Invalid dates and timestamps should be
re-parsed from the source value where it survives; where it
does not, blanking the field is more honest than guessing,
because absence is a stated fact and a guessed date is not.

Warnings are confirmations, not repairs. Negative money,
measures, minutes, percents and tenths each have a signed
neighbour the catalogue deliberately does not flag, so a
warning means the owning register must say whether a signed
correction was intended; record that decision where the next
operator will find it, or the same warning is re-litigated
after every restore. Blank actors and classifications are
attribution gaps: fill them from the audit trail when it
names the actor, and leave them blank when the blank was a
redaction. Implausible years and non-positive sequences are
ordering faults in registers that sort or span by those
values; fix the value, not the sort.

After any repair, re-run the whole report, not only the
narrowed findings: totals that fell by exactly the repaired
count, with no family rising, is the evidence the repair
landed. Alert on the error gauge, dashboard the warning
gauge, and treat a missing series as a broken scrape.
