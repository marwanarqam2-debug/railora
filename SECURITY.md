# Security

Railora's security policy and trust model live in
[docs/security.md](docs/security.md): the database file is created
owner-only, actors are attribution rather than authentication, no
secrets are stored, input is validated loudly, and the audit trail is
append-only through the CLI.

Report security problems to the maintainer listed in `pyproject.toml`.
