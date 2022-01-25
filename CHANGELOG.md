# Changelog

All notable changes to Railora are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2023-12-23

### Added

- Project scaffold: packaging, CI (lint, format, strict types, duplication
  gate, dependency audit, test matrix), contribution and security docs.
- Typed errors with stable codes and the 0/1/2 exit-status contract.
- Exact value parsing: integer-cent money, clock times with explicit day
  offsets, ISO dates, station codes.
- SQLite store with append-only migrations, write transactions with nested
  joining, savepoints, owner-only database files and an audit trail written
  in the same transaction as each change.
- Stations and track sections with cross-entity validation, undirected
  section uniqueness, and shortest-route finding with minimum running times.
- CLI with text and JSON output: `init`, `station`, `section`, `route`,
  `audit`.
