# ADR-0010: Waivers and declared intent are different things

Status: Accepted · Date: 2026-12-15

## Context
Films contain intended black, silence and held frames. Teams also need to
ship a file with a known, accepted defect. Neither may silently turn a
failure into a normal pass.

## Decision
- **Declared intent (`allow` in the spec)**: time ranges with a reason where
  black, freeze or silence is intended. A detected segment fully inside one
  passes and is listed as `allowlisted`; one that crosses an edge fails.
  Part of the spec, so covered by the spec digest.
- **Waivers (separate file)**: an exception granted after a check failed:
  `id`, `check`, `checker`, `reason` (10+ characters), `approved_by`,
  optional `expires`. Applied at `check` only to failing required findings;
  errors are never waivable; expired waivers are refused; unused ones are
  reported and not recorded.
- A waived failure keeps verdict `fail` with a `waiver` reference; the
  overall verdict becomes `waived` (exit 3), never `pass`.
- Acceptance is the gate owner's explicit policy:
  `gate --accept-waivers-from FILE` accepts only if every waiver in the
  receipt is identical to an entry in that file and not expired.

## Consequences
Waivers in an unsigned receipt can be edited, so the gate does not trust
them: it trusts the owner's file. `--decision-out` records the SHA-256 of
that file with the decision.
