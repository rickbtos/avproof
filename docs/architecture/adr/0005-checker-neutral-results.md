# ADR-0005: Checker-neutral results and adapters

Status: Accepted · Date: 2026-12-15

## Decision
- All results use one model (`avproof.model`): `CheckerIdentity`, `Finding`, `CheckResult`.
- The built-in reference checker is one producer among many, with no special
  status in receipts.
- External tools are supported through `ResultAdapter` implementations that
  read the tool's report file and emit a `CheckResult` with the tool's own name
  and version. First targets: rendercheck JSON (MIT), MediaConch policy reports
  (BSD-2-Clause), and a generic JSON adapter with a documented mapping.
- A receipt may combine results from several checkers; each finding names its checker.
- Adapters must map unknown or missing statuses to `error`, never to `pass`.

## Consequences
- avproof is useful to teams that already run other QC tools: it adds
  receipts, verification and policy on top instead of replacing them.
- The built-in checker can evolve or be swapped without changing the receipt format.
