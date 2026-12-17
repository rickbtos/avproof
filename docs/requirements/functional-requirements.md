# Functional requirements (draft 0.1)

These requirements define behavior. They are the only input for the
implementation (ADR-0006). Each requirement has an ID used by the test plan.

## Specs
- **FR-SPEC-1** Specs are YAML or JSON documents validated against `spec.schema.json` before any measurement. Invalid specs exit `2`.
- **FR-SPEC-2** A section that is absent is not checked and is not reported as passed.
- **FR-SPEC-3** Allowlists exempt detections fully inside a declared time range. Each range needs a `reason`. A detection that only overlaps a range is still reported.

## Stream and format checks (ffprobe)
- **FR-FMT-1** Container format, video codec, width and height match the spec exactly.
- **FR-FMT-2** Frame rate is measured from the stream and compared with `fps.value ± tolerance`.
- **FR-FMT-3** When `constant_frame_rate` is true, presentation timestamps are read per frame; a frame interval deviating from the nominal interval by more than `max_pts_jitter_s` marks the file variable frame rate (fail).
- **FR-FMT-4** When `audio.required` is true, a missing audio stream fails. Codec, sample rate and channel count are compared when given.
- **FR-FMT-5** Duration is compared with `duration.value ± tolerance`.
- **FR-FMT-6** The difference between video and audio stream durations must not exceed `sync.max_av_duration_diff_s`.
- **FR-FMT-7** A decode error reported by FFmpeg during the full-file pass fails the deliverable (fail-closed).

## Content detectors (FFmpeg filters, one decoding pass where possible)
- **FR-DET-1** Black segments (blackdetect) longer than `black_frames.max_duration_s` fail, unless allowlisted.
- **FR-DET-2** Frozen segments (freezedetect) longer than `freeze.max_duration_s` fail, unless allowlisted.
- **FR-DET-3** Silent segments (silencedetect, threshold in dB) longer than `silence.max_duration_s` fail, unless allowlisted.
- **FR-DET-4** Integrated loudness (EBU R128, ebur128 filter) within `integrated_lufs.value ± tolerance`; true peak not above `true_peak_dbtp_max`.
- **FR-DET-5** Every detection is reported with its time range, measured value and threshold, whether it failed or was allowlisted.

## Results, receipts and verification
- **FR-RES-1** Results follow the checker-neutral model (ADR-0005). The verdict is derived from findings only.
- **FR-RES-2** A check that cannot run (missing tool, unreadable file, timeout) produces `error`, which is never treated as pass.
- **FR-REC-1** `check` writes an in-toto Statement v1 receipt (ADR-0002) with media digests, spec digest, checkers, findings, verdict and run times.
- **FR-REC-2** Writing a receipt never modifies the media or the spec.
- **FR-VER-1** `verify` performs every step of ADR-0004 and reports integrity, conformity and authenticity separately (ADR-0001).
- **FR-MAN-1** (deferred after 0.1) `manifest` writes a file list with sizes and SHA-256 digests; `verify-manifest` reports missing, extra and altered files.
- **FR-ADP-1** External checkers (qc-skill, rendercheck) are run by avproof or imported with `check --import NAME=REPORT`, with the tool's identity and provenance recorded (ADR-0009).
- **FR-WVR-1** Authorized exceptions come from a waivers file with reason and approver; a waived failure gives verdict `waived`, accepted only by an explicit gate policy (ADR-0010).
- **FR-GATE-1** `gate` applies `verify` plus the acceptance policy and can write a decision record.

## Reports and exit codes
- **FR-OUT-1** Output formats: human text and JSON (`--json`). JUnit XML and Markdown summaries are deferred.
- **FR-OUT-2** Exit codes: `0` pass, `1` fail, `2` error, `3` waived, `4` invalid receipt (ADR-0011).

## Non-functional
- **NFR-1** No network access, server, GPU or telemetry in the core.
- **NFR-2** Media files are streamed; memory use does not grow with file size for hashing.
- **NFR-3** FFmpeg is called with argument lists, never through a shell; file names are never interpolated into filter strings without escaping.
- **NFR-4** Linux, macOS and Windows supported with Python 3.10+.

## Later (not MVP)
DOM/HTML overlay checks for programmatic video (text overflow, collisions,
safe margins, contrast, minimum font size), subtitle checks, folder manifests, C2PA rule, ASC MHL export,
integrated signing, kinocut adapter, platform presets. (The GitHub Action shipped in 0.1, not yet run on GitHub.)
