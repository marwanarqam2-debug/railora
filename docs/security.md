# Security

Railora is a local, single-file tool. Its security posture is stated plainly
so nobody mistakes attribution for authentication.

- **The database file is created `0600`** (owner read/write only), as are
  backups. Protect the file and you protect the data; there is no server to
  breach and no network surface at runtime.
- **Actors are attribution, not authentication.** `--actor` names who made a
  change for the audit trail. Railora cannot verify that name; anyone with
  write access to the database file can claim any actor. Registering actors
  with roles and enabling strict mode (`actor strict on`) refuses
  unregistered and viewer actors, and registry changes then need an admin;
  that hardens attribution against accidents and casual misuse. Where a
  workflow needs two people (approving a possession, a large refund), the
  second person must differ from the first. Actor names are canonicalised
  (whitespace collapsed, case folded) before they reach the audit trail,
  the registry or a segregation check, so `Sam`, `sam` and ` sam ` are one
  identity and a spelling variant cannot approve its own work. None of
  this stops a determined insider with file access.
- **No secrets are stored.** Railora holds no passwords, tokens or keys, and
  reads none from the environment. If you wrap it in automation, keep
  credentials in your automation, not in the database.
- **Input is validated loudly.** Codes, money, times, dates and ranges are
  checked at the boundary; SQL values are bound parameters; export formats
  escape spreadsheet formula injection.
- **The audit trail is append-only through the CLI** and written in the same
  transaction as each change. It is evidence for operational review, not a
  tamper-proof ledger: direct file access can rewrite it.

Report security problems to the maintainer listed in `pyproject.toml`.
