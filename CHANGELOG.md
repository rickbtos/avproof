# Changelog

All notable changes are documented here. Format: Keep a Changelog. Versioning: SemVer.

## [0.1.5] - unreleased

First public release. Versions 0.1.0 to 0.1.4 below were development
versions and were never published; they are kept for the record.

Documentation and packaging only: no change to avproof's behaviour, its
dependencies, or the steps of the CI workflow and the composite Action
(only their STATUS comments are updated). 0.1.4 passed 17 of 17 CI jobs
before publication (2026-12-17).

### Added
- Release documentation: issue forms, a pull request template, supported
  versions and private reporting in SECURITY.md, and a maturity and
  limitations section in the README.
- Package metadata: project URLs (source, issues, changelog) and the
  Python 3.10-3.13 classifiers.

### Changed
- The README installs from PyPI (`pip install avproof`), and its links point
  to the repository on GitHub so that they also work on PyPI.
- The receipt predicate type `https://avproof.dev/qc-result/v0.1` is
  documented as a provisional identifier in a domain the project does not
  control (README, GOVERNANCE.md). The predicate itself is unchanged.
- CONTRIBUTING.md: the sign-off rule applies from the first public
  release; commits made before publication carry no sign-off.
- Version 0.1.5. In the release workspace the 0.1.4 wheel and sdist move,
  unchanged, to `archive/releases/0.1.4/`.

## [0.1.4] - unreleased

Workflow-only correction after the first GitHub run of 0.1.3
(2026-12-17, before publication): `test` 12/12 and `package` 4/4 passed, the
`action` job failed. No change to the package code, its dependencies or
the composite Action. Tests: tests/test_corrective_0_1_4.py.

### Fixed
- **CI `action` job installs avproof before the demo.** The job ran
  `examples/demo/run_demo.py` on a bare Python, so every scenario stopped
  with `DEPENDENCY_MISSING` (PyYAML) and the composite Action was never
  reached. The job now runs `python -m pip install .` first.
- **Job count in docs/testing/private-ci.md**: a full run is 17 jobs
  (12 test, 4 package, 1 action), not 14.

### Changed
- Version 0.1.4. In the release workspace the 0.1.3 wheel and sdist move,
  unchanged, to `archive/releases/0.1.3/`.

## [0.1.3] - unreleased

Stabilisation before a first public release: five minor findings (NEW-01..NEW-05)
of the independent review of 0.1.2 (2026-12-17, approved with reservations),
and the build backend floor decision. No new features. Candidate for
publication; not published. Tests: tests/test_corrective_0_1_3.py and
tests/test_action.py.

### Fixed
- **Release folder holds only the current version** (NEW-01, release
  workspace). Older wheels and sdists moved to `archive/releases/`, so an
  upload of `release/*` cannot send an old version; the checkpoint fails if
  `release/` holds anything but this version's wheel and sdist.
- **Duplicate keys in waivers.yaml** (NEW-02) are reported as
  `WAIVERS_DUPLICATE_KEY`, like the JSON form, instead of
  `SPEC_DUPLICATE_KEY`.
- **Action keeps every JSON result** (NEW-03). With `json: "true"` each call
  writes its result to a new folder under `RUNNER_TEMP`
  (`avproof-result.XXXXXXXX/avproof-result.json`), so a second avproof step in
  the same job no longer overwrites the first step's `result-json`.
- **A required re-execution that cannot run fails closed** (NEW-04).
  `verify`/`gate --recheck` with `--require-checker NAME` stops with
  `RECHECK_REQUIRED_UNAVAILABLE` (exit 2) when that checker is not installed,
  or when its rows were imported and so cannot be re-executed. A checker not
  named by `--require-checker` keeps the 0.1.2 behaviour: a warning, and the
  authenticity line says it was not re-executed.
- **Text output alignment** (NEW-05): every finding label (`PASS`, `FAIL`,
  `WARN`, `ERROR`) is followed by the same two spaces; `ERROR` had one.

### Changed
- **Build backend floor `setuptools>=84.1`** (decision left open in 0.1.2).
  84.1.0 is the first setuptools release with no known OSV advisory
  (77.0.3-84.0.x: CVE-2025-47273, CVE-2026-59890, GHSA-xmj3-9gf7-h52w; none
  reachable through the avproof build). It requires Python >=3.10, the same
  range avproof declares, so no supported Python is dropped. Builds without
  isolation now need setuptools 84.1 or later in the build environment.
  Release builds pin setuptools 84.1.0 and pip 26.2.2 by hash
  (requirements-build.txt, which also pins tomli for Python 3.10).
- CI packages on Python 3.10-3.13 with the floor backend and runs the Action
  twice with JSON output (still not executed on GitHub; see
  docs/testing/private-ci.md).

## [0.1.2] - unreleased

Corrective release for eight defects (DEF-01..DEF-08) found by an independent
review of 0.1.1 (2026-12-17). Candidate for a new independent review; not
published. Tests: tests/test_corrective_0_1_2.py and tests/test_action.py.

### Fixed
- **Audio-only deliverables** (DEF-01). A spec without video sections no
  longer requires a video stream; cover art (an attached picture) is not a
  video track; the container check matches any name in ffprobe's
  comma-separated list (`mov,mp4,m4a,...`), so `m4a` and `wav` work. A video
  spec still fails an audio-only file.
- **Inconclusive measurements are errors** (DEF-02). A missing, null or
  non-finite measurement, an integrated loudness at or below the -70 LUFS
  absolute gate (silence, audio shorter than 0.4 s), a single video
  timestamp or a malformed detector segment gives `error` ("inconclusive: "),
  exit 2. Errors are never waived. Digital silence has a defined true peak.
- **Receipt rows are validated semantically** (DEF-03). verify and gate
  re-evaluate every built-in row from its measurements and the spec
  (verdict, severity, expected values), check that each external row is one
  its adapter can write (message shape, severity from the spec and
  `--strict`, provenance), and reject missing or unexpected rows:
  `FINDING_INCONSISTENT`, `SEVERITY_INCONSISTENT`, `PROVENANCE_INCONSISTENT`,
  `REQUIRED_CHECK_MISSING`, `UNEXPECTED_CHECK`, `FINDING_MISSING`.
  `--recheck` now runs again the external checkers avproof executed and
  requires the same rows (`RECHECK_MISMATCH`); a checker not installed is a
  warning and the authenticity line says it was not re-executed. A complete
  forgery in an adapter's own words still needs `--recheck` or a signature.
- **Errors keep the exit-code and JSON contract** (DEF-04). Any I/O error is
  `IO_ERROR`, any other exception `INTERNAL_ERROR` (exit 2, one JSON document
  with `--json`; `AVPROOF_DEBUG=1` shows the traceback). Output names with a
  NUL, Windows device names (`CON`, `NUL.json`, `COM1`... on every system),
  alternate data streams, `\\?\`/`\\.\` paths and trailing dots or spaces
  are refused (`OUTPUT_PATH_INVALID`); read-only or non-regular files are not
  overwritten (`OUTPUT_NOT_WRITABLE`); a failed write is
  `OUTPUT_WRITE_FAILED` and leaves no temporary file. Specs and waivers with
  NaN/Infinity (`*_INVALID`), non-text keys, anchors, impossible dates or
  more than 32 levels of nesting (`*_UNREADABLE`) are refused cleanly. The
  gate decision record is written before any output.
- **Checker warnings are shown** (DEF-05): `warnings` in `check`, `verify`
  and `gate` JSON, and `WARN` / `warning:` lines in text mode.
- **One version everywhere** (DEF-06): package, CLI, READMEs, changelog and
  wheel metadata say 0.1.2.
- **Portable checkpoint** (DEF-07): checkpoints/verify_0_1_2.py takes every
  location as an argument and reports PASS, FAIL or INCOMPLETE; the
  originals baseline names a root label and relative paths.
- **Packaging, CI and Action** (DEF-08): build backend floor `setuptools>=77`
  (the first that reads the PEP 639 license fields), so
  `--no-build-isolation` works with older backends; release builds pinned by
  hash (requirements-build.txt); the qc-skill 1.4.5 wheel (MIT) is bundled
  in third_party/ and pinned by hash; the Action gained `import`,
  `require-checker`, `decision-out`, `json` and the `decision` and
  `result-json` outputs; CI builds without isolation and runs the Action.
  CI and the Action have not run on GitHub yet. Open decision: setuptools
  releases below 84.1.0 carry OSV advisories in features the avproof build
  does not use; the floor stays at the functional minimum (see
  docs/testing/test-report.md). Decided in 0.1.3: the floor is now 84.1.

## [0.1.1] - unreleased

Fixes for two defects found by an independent audit of 0.1.0 (2026-12-15),
and changes found by running the real qc-skill 1.4.5 and rendercheck 0.4.1.

### Fixed
- **External checker exit codes are enforced** (audit defect 01). A checker
  whose exit code contradicts its report (for example a PASS report with
  exit 2) is now an error (exit 2), never a pass. Contracts: qc-skill 1.x
  exits 0 for every completed response, FAIL included; rendercheck 0.4.x
  exits 1 for failures, for runs where nothing passed and, with `--strict`,
  for skips. ADR-0009 amended.
- **Outputs can no longer overwrite inputs** (audit defect 02). `check
  --receipt` and `gate --decision-out` are refused with `OUTPUT_COLLIDES`
  when they name the media, the spec, the waivers file, an imported report,
  the receipt or the accepted-waivers file, including through `..`,
  symbolic links, hard links and (Windows) letter case. Checked before
  anything is measured. ADR-0012.
- qc-skill 1.x writes the input fingerprint as bare hex; 0.1.0 accepted only
  `sha256:<hex>`, so every real qc-skill pass was refused as unbound.
- With rendercheck `--strict`, skipped checks are required errors (0.1.0
  ignored `--strict`).

### Changed
- Receipts and gate decisions are written atomically (temporary file, then
  `os.replace`); a symbolic link at the destination is replaced, not
  written through.
- Specs, waivers, receipts and imported reports are read with a bounded
  read; tool output goes through temporary files with caps (10 MiB for
  checkers, 64 MiB for FFmpeg), so memory no longer grows with output.
- `AVPROOF_TIMEOUT_S` sets the limit for one tool run (default 3600 s).
- qc-skill is run with `--no-cache`; a response marked as reused is not
  accepted as measured.
- The example spec uses qc-skill 1.x rule sections.
- Build backend floor raised to `setuptools>=84.1`: OSV lists advisories
  for setuptools 80.9.0 (GHSA-h35f-9h28-mq5c, GHSA-xmj3-9gf7-h52w). No
  runtime change.
- Optional integration tests against the real tools
  (`tests/test_real_checkers.py`, `AVPROOF_REAL_CHECKERS=1`).

## [0.1.0] - unreleased

### Added
- `check`, `verify` and `gate` commands with exit codes 0 pass, 1 fail,
  2 error, 3 waived, 4 invalid receipt.
- Built-in checks on FFmpeg/ffprobe: container, video codec/size/frame
  rate/CFR/timestamp jitter, duration, audio presence/codec/sample
  rate/channels, loudness and true peak, A/V duration, decode errors, black
  frames, freezes, silence.
- Declared intent ranges (`allow`) for black, freeze and silence.
- Receipts as in-toto Statement v1 with the `qc-result/v0.1` predicate.
- `verify` re-evaluates built-in findings from their measurements and the
  spec, recomputes the expected checks and the verdict; `--recheck`
  re-measures the file.
- Adapters for qc-skill (`qc/response@1`) and rendercheck (`--json`), run by
  avproof or imported, with provenance rules for passes.
- Waivers with reason, approver and expiry; gate acceptance policy
  `--accept-waivers-from`; gate decision records.
- Run-time schema validation for specs, receipts and waivers; size limits on
  every input and no YAML anchors or aliases.
- Synthetic fixtures, reproducible demo, composite GitHub Action and CI
  workflow (prepared, not yet run on GitHub), agent skill, recipes.

### Changed
- Stage 1 skeleton (`0.0.0.dev0`) replaced by the working implementation.
