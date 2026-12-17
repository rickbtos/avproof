# ADR-0002: QC receipts are in-toto Statement v1 attestations

Status: Accepted · Date: 2026-12-15

## Context
A receipt format of our own would need its own tooling for storage,
signing and policy. The in-toto Attestation Framework already defines a
Statement (subjects with digests, a typed predicate) consumed by Sigstore,
SLSA tooling and others.

## Decision
- A receipt is an in-toto Statement v1 (`_type: https://in-toto.io/Statement/v1`).
- `subject`: each media file checked, with `digest.sha256`.
- `predicateType`: a URI owned by the project. The draft value
  `https://avproof.dev/qc-result/v0.1` is a **placeholder** until the hosting
  location and domain are settled; it must be replaced before the first release.
- `predicate`: defined by `schemas/qc-result-predicate.schema.json`: spec name
  and digest, checker identities, findings, verdict and run metadata.
- Unsigned receipts are stored as the bare Statement JSON. Signed receipts use
  a DSSE envelope with `payloadType: application/vnd.in-toto+json` (ADR-0003).

## Consequences
- Receipts are readable by generic in-toto tooling, which can verify subjects and signatures without knowing avproof.
- Predicate changes follow versioned `$id`s and are documented in the changelog.
