# Governance

- Maintainers review and merge changes, and cut releases.
- Design changes are recorded as ADRs in `docs/architecture/adr/`. An ADR is
  proposed in a pull request and accepted by maintainer consensus.
- Spec format and receipt predicate are versioned. Breaking changes bump the
  version in their `$id` and are announced in `CHANGELOG.md`.
- The receipt predicate type and the schema `$id` values use the provisional
  `https://avproof.dev/` namespace. The project does not own or control that
  domain, and avproof never fetches these URIs. Moving them to another
  namespace is a breaking change, made like any other: a new version, an
  ADR and a CHANGELOG entry.
- Decisions favor interoperability with existing standards (in-toto, Sigstore,
  C2PA, ASC MHL) over project-specific formats.
