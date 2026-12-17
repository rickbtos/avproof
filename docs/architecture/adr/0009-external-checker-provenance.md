# ADR-0009: Provenance of external checker results

Status: Accepted · Date: 2026-12-15 · Amended: 2026-12-15 (0.1.1), 2026-12-17 (0.1.2, 0.1.3)

## Context
A report from another tool is easy to reuse for the wrong file, produced
with lax thresholds, or written by hand. A pass whose origin cannot be
established must not become a pass in avproof.

## Decision
Each external result records `provenance`: `method` (`executed` or
`imported`), `media` (`bound`/`unbound`), `config` (`bound`/`unbound`), the
SHA-256 of the raw report and notes.

- **media bound**: qc-skill's `provenance.input.fingerprint` equals the
  media SHA-256 (a different hash stops the run with `REPORT_MEDIA_MISMATCH`);
  rendercheck's JSON has no hash, so it is bound only when avproof runs it.
- **config bound**: only when avproof runs the tool with the configuration
  from the spec (`rules` for qc-skill, allowlisted `args` for rendercheck).
  Imported reports are always config unbound.
- When avproof runs a tool it uses no shell, an empty temporary working
  directory, and hashes the media before and after (`MEDIA_CHANGED`).
- A `pass` counts only with media and config bound; otherwise it is
  recorded as `error` with the reason. Failures are kept as failures.
- Unknown statuses, inconsistent totals, duplicated checks, wrong
  operations and reports where nothing was measured become `error`.
  rendercheck `SKIP` is an advisory error ("not measured").
- Checkers declared in the spec are required; imported reports for
  undeclared checkers are advisory.

### Amendment 0.1.1 (2026-12-15, after the independent audit)
- **The exit code is part of the result.** Each adapter states its tool's
  exit-code contract, read from the tool's own source:
  - qc-skill 1.x `qc run --json`: exit 0 with `status: completed` (a QC
    FAIL included), non-zero with `status: failed`.
  - rendercheck 0.4.x `check --json`: 1 when a check failed, when nothing
    passed, or with `--strict` when a check was skipped; 0 otherwise; 2 is a
    usage error with no report.
  A run whose exit code contradicts its report is recorded as one required
  error ("exit code N contradicts the report"), so the verdict is `error`
  (exit 2), never `pass`. Audit defect 01 was a PASS report with exit 2
  accepted as a pass.
- qc-skill is run with `--no-cache`, and an executed response that says it
  was reused (`reused` not `false`) measured nothing in this run: `error`.
- qc-skill 1.x writes `input.fingerprint` as 64 bare hex digits (its
  README example shows `sha256:<hex>`); both forms bind.
- With rendercheck `--strict` in the spec's `args`, a skipped check is a
  required error, as the spec asked for every check to be measured.
- Tool output is read through temporary files and capped at 10 MiB per
  stream; a larger report is an error (ADR-0012).

### Amendment 0.1.2 (2026-12-17, after the independent review of 0.1.1)
Review defect DEF-03: a receipt whose external rows were edited (a strict
rendercheck skip turned advisory, a qc-skill FAIL relabelled "not measured")
still verified. `verify`, `verify --recheck` and `gate` now check every
external row against what its adapter can write and what the spec asks:
- **Severity follows from the spec alone.** A checker the spec declares is
  `required`; an undeclared (imported) one is `advisory`; a rendercheck skip
  is advisory only when `--strict` is absent from the spec's `args`. Any
  other severity is `SEVERITY_INCONSISTENT` (exit 4).
- **Rows must be ones the adapter writes.** qc-skill PASS/FAIL rows carry
  the tool's status line; errors are UNKNOWN or an unknown status; only
  `report.measured`, as an error, says that nothing was measured; a refused
  PASS is an error and only without established provenance. Anything else
  is `FINDING_INCONSISTENT`.
- **Provenance must be coherent**: no `builtin` method on an external
  checker, imported reports have an unbound config, executed runs have a
  bound config, rendercheck media binding matches the method, and the
  report digest is present (`PROVENANCE_INCONSISTENT`).
- A declared checker with no required row, or a listed checker with no
  rows, is `REQUIRED_CHECK_MISSING` / `FINDING_MISSING`.
- **`--recheck` re-executes the external checkers avproof executed** with the
  spec's configuration and requires the same verdicts (`RECHECK_MISMATCH`).
  A checker that is not installed where `verify` runs is reported as a
  warning and named in the authenticity line ("not re-executed"); it never
  counts as reproduced. Imported reports cannot be re-executed.

Limit that remains: without `--recheck` or a signature, a forged PASS that is
consistent with every rule above (a FAIL rewritten as a well-formed PASS with
bound provenance) still verifies, because integrity and conformity are read
from the receipt itself. This is stated in the README and in ADR-0004.

## Consequences
`verify` enforces the same rules on the receipt (ADR-0004, step 7). Since
0.1.2, `--recheck` re-executes the external checkers that avproof executed.

### Amendment 0.1.3 (2026-12-17, review finding NEW-04)
A checker named by `--require-checker` is one the verifier's policy depends
on, so its re-execution under `--recheck` is mandatory. When it cannot run
where `verify` or `gate` runs (not installed, or its rows came from an
imported report), avproof fails closed: `RECHECK_REQUIRED_UNAVAILABLE`,
exit 2, and `gate` accepts nothing. A checker that is not required keeps
the 0.1.2 behaviour (a warning, named in the authenticity line).
