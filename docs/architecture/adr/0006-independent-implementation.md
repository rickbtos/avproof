# ADR-0006: Independent implementation, portable runtime

Status: Accepted · Date: 2026-12-15

## Decision
- avproof is written from scratch from the functional requirements in
  `docs/requirements/`. No source code from earlier private projects is copied
  into this repository. Requirements describe behavior and parameters only.
- Runtime: CPython 3.10+, standard library first. FFmpeg and ffprobe are
  external programs found on `PATH` (or given with `--ffmpeg`), invoked with
  argument lists, never through a shell.
- Measurements are read from FFmpeg filter metadata output (blackdetect,
  freezedetect, silencedetect, ebur128) rather than by scraping free-form logs.
- No network access, no server, no GPU, no telemetry. Optional extras
  (signing, C2PA) are the only parts that may need more.

## Consequences
- Clean provenance for every line under the Apache-2.0 license.
- Works on Linux, macOS and Windows runners without containers.
