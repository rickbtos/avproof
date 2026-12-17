# ADR-0001: Separate integrity, conformity and authenticity

Status: Accepted · Date: 2026-12-15

## Context
"QC passed" is often treated as one fact. It is really three claims with
different evidence, and conflating them leads users to trust more than a
receipt proves.

## Decision
avproof reports the three properties separately, in the receipt and in every
`verify` output:

- **Integrity**: the media and spec are byte-identical to what was checked.
  Evidence: SHA-256 digests in the receipt. Checkable by anyone.
- **Conformity**: the media met the spec. Evidence: findings from named
  checkers and a verdict derived from them. Trust depends on the checkers.
- **Authenticity**: a known party issued this receipt and it was not altered.
  Evidence: a signature over the statement, verified against a policy that
  names trusted identities. Absent for unsigned receipts.

`verify` prints each property with its own status (`ok`, `failed`, `not
established`). An unsigned receipt can never report authenticity `ok`.

## Consequences
- Wording in docs, CLI output and reports must never call an unsigned receipt "authentic" or "proof".
- Policies can require authenticity (`--require-signature`) for hand-offs between organizations.
