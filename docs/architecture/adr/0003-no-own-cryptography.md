# ADR-0003: Signing is delegated to external tools

Status: Accepted · Date: 2026-12-15

## Decision
avproof implements no signature scheme, key format or key storage. It:

1. Produces the unsigned Statement and, optionally, the DSSE pre-authentication
   payload expected by signers.
2. Integrates with existing tools for signing and verification: Sigstore
   (`sigstore-python` as an optional extra, or `cosign` on `PATH`) and
   in-toto tooling. Keys and identities stay entirely in those tools.
3. In `verify`, delegates signature checks to those tools and maps their
   result onto the authenticity property (ADR-0001).

Hashing uses Python's `hashlib` (SHA-256), which is a primitive, not a scheme.

## Consequences
- No secrets ever pass through avproof code or its config files.
- Signing is optional and requires an extra that must be approved (ADR-0007).
- Offline use remains possible for integrity and conformity; keyless Sigstore
  signing needs network access and is opt-in.
