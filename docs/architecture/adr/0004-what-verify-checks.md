# ADR-0004: What `verify` checks

Status: Accepted (revised for 0.1, amended 0.1.2) · Date: 2026-12-15 · Amended: 2026-12-17

## Context
Matching the video hash alone is not enough: a receipt for the right file
can still refer to a weaker spec, carry an edited verdict or edited
findings, omit a check, or be a hand-made JSON file.

## Decision
`avproof verify MEDIA --spec SPEC --receipt RECEIPT [--recheck] [--require-checker NAME]...`
reads one explicit receipt (no discovery) and exits 4 with every reason
found unless all of the following hold:

1. It is at most 10 MB, valid JSON with no duplicate keys and no NaN, and an
   in-toto Statement v1 with the `qc-result/v0.1` predicate type. A DSSE
   envelope is refused (exit 2): avproof does not verify signatures.
2. The statement and predicate validate against their schemas at run time.
3. The single subject digest equals the media's SHA-256 (a different file
   name is only a warning).
4. The spec file hashes to `predicate.spec.digest`.
5. Checkers are unique, each finding names a recorded checker, and no
   finding is duplicated.
6. Built-in findings: the expected set of checks is recomputed from the spec
   and the recorded stream presence; every verdict, severity, allowlisted
   range and expected value is re-evaluated from the recorded measurement
   and the spec.
7. External checkers: every checker the spec declares is present with at
   least one required finding; severities follow the spec; no `pass` without
   established provenance (ADR-0009); imported reports cannot claim a bound
   configuration.
8. Waivers: each recorded waiver covers exactly one failing required
   finding it names (ADR-0010).
9. The verdict equals the verdict recomputed from the findings.
10. `--require-checker` names are present.

With `--recheck`, avproof re-measures the media and requires the built-in
findings to match (`RECHECK_MISMATCH` otherwise). That is the only way
`verify` reports authenticity; otherwise it reports "not established".

### Amendment 0.1.2 (2026-12-17)
- Step 6 re-evaluates each built-in row from its recorded measurement: a
  missing, non-finite or inconclusive measurement can only be an `error`,
  and the expected set of checks follows the spec's sections (an audio-only
  spec expects no `video.*` check). Edited verdicts, severities or
  measurements are `FINDING_INCONSISTENT`; a dropped check is
  `REQUIRED_CHECK_MISSING` (review defects DEF-01, DEF-02, DEF-03).
- Step 7 checks each external row against what its adapter can write and
  what the spec asks, severity included (ADR-0009, amendment 0.1.2).
- `--recheck` re-measures the built-in checks and re-executes the external
  checkers avproof executed; a checker missing on this machine is a warning
  and is named as not re-executed.
- `verify` and `gate` report the warnings external checkers gave alongside a
  pass, as `check` does (DEF-05).
- The same steps run inside `gate`, so a receipt `verify` refuses is refused
  by `gate` with the same reasons.

## Consequences
Each step has a negative test (`tests/test_tamper.py`,
`tests/test_adapters.py`, `tests/test_waivers_gate.py`,
`tests/test_corrective_0_1_2.py`). A receipt forged consistently
(measurements and verdict changed together) passes steps 1 to 10; only
`--recheck` or a signature detects it. This is stated in the README.
