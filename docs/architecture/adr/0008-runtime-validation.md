# ADR-0008: Schemas are enforced at run time

Status: Accepted · Date: 2026-12-15

## Context
A schema that is checked only in tests does not protect a user who feeds
avproof a hand-edited spec, receipt or waivers file. Pulling in jsonschema
at run time adds four transitive packages, one of them compiled.

## Decision
avproof ships a small JSON Schema 2020-12 subset validator
(`avproof.validate`) and runs it on every spec, waivers file, statement and
predicate it reads. It supports exactly the keywords the shipped schemas
use; a schema with any other keyword raises `SCHEMA_UNSUPPORTED` instead of
being silently ignored. Booleans are not integers. YAML and JSON documents
with duplicate keys are rejected, and receipts with NaN or over 10 MB are
refused.

Semantic rules that a schema cannot express (allow ranges in order, one
entry per external checker, rendercheck flags on an allowlist) run after
the schema.

## Consequences
`tests/test_schema_crosscheck.py` checks the shipped schemas with the
reference implementation and requires both validators to accept the same
valid corpus and reject the same invalid one.
