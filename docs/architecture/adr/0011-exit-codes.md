# ADR-0011: Exit codes

Status: Accepted · Date: 2026-12-15

| Code | `check` | `verify` | `gate` |
|---|---|---|---|
| 0 | pass | receipt valid, verdict pass | accepted |
| 1 | fail | receipt valid, verdict fail | rejected: fail |
| 2 | error (could not measure, invalid input, missing tool) | same, or verdict error | same |
| 3 | waived | receipt valid, verdict waived | waived, not accepted by policy |
| 4 | not used | receipt invalid for this file and spec | same |

Rules for the verdict: no required finding is an error; any required error
is an error; any unknown verdict value is an error; a required failure
without a waiver fails; failures that are all waived give `waived`;
otherwise pass. Scripts can rely on "0 means deliverable".
