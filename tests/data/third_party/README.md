# Third-party reference outputs

These files are copied verbatim from the published documentation of two
MIT-licensed tools, so the adapter tests run against the formats exactly as
their authors document them. avproof does not depend on, bundle or run
these tools; they are test data only.

| File | Source | License |
|---|---|---|
| `qc-skill/readme-response-example.json` | "What it returns" example in the README of https://github.com/kajisho5/qc-skill (fetched 2026-12-15) | MIT, Copyright (c) 2026 kajisho5, see `qc-skill/LICENSE` |
| `rendercheck/readme-json-example.json` | "`--json`" example in the README of https://github.com/rogermsc/rendercheck (fetched 2026-12-15) | MIT, Copyright (c) 2026 Roger Simões, see `rendercheck/LICENSE` |

The examples use placeholders (`"sha256:..."`, a file named `lesson.mp4`),
so the tests also show what avproof does with a report whose provenance
cannot be established.
