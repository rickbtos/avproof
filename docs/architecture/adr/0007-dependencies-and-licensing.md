# ADR-0007: Dependencies and licensing

Status: Accepted · Date: 2026-12-15 (approved by the maintainers for 0.1)

## License
Apache-2.0 for all project code and docs, with a NOTICE file. Contributions
under the DCO. Every dependency below is compatible with Apache-2.0.

## Dependencies (versions and licenses checked on PyPI, 2026-12-15)

| Package | Purpose | Kind | License | Pinned in development |
|---|---|---|---|---|
| PyYAML | read YAML specs and waivers | runtime | MIT | 6.0.5 |
| jsonschema | cross-check the shipped schemas in tests | test only | MIT | 4.26.0 |
| attrs, jsonschema-specifications, referencing, rpds-py | jsonschema's own dependencies | test only | MIT | 26.1.0, 2025.9.1, 0.37.0, 2026.9.1 |
| typing-extensions | needed by referencing on Python < 3.13 | test only | PSF-2.0 | 4.16.0 |

Run-time schema validation uses a small built-in validator (ADR-0008), so
jsonschema is not a runtime dependency. pytest was dropped: the suite uses
the standard library's unittest.

External programs, not distributed: FFmpeg/ffprobe (LGPL/GPL depending on
the build). Optional external checkers, installed by the user, not by
avproof: qc-skill (MIT), rendercheck (MIT).

Deferred: sigstore (signing stays an external tool step, ADR-0003),
c2pa-python.

## Installation rule
Nothing is installed globally. Development uses a project-local virtual
environment with hash-pinned requirements.
