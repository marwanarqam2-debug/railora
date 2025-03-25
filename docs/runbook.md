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
