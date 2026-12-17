# Security policy

avproof makes claims about files, so a bug that lets `verify` accept a
tampered file, spec or receipt is a security issue.

## Supported versions

avproof is alpha. Only the latest release receives security fixes.

| Version | Supported |
|---|---|
| 0.1.5 | yes |
| older 0.1.x | no (never published) |

## Reporting

Please do not open a public issue. Report privately through GitHub's
private vulnerability reporting:
[Report a vulnerability](https://github.com/rickbtos/avproof/security/advisories/new).

Include the avproof version, the command, the inputs needed to reproduce
(spec, receipt, a small media file or the command that generates it) and
what you expected. avproof is maintained on a best-effort basis: we aim to
acknowledge a report within 7 days and will tell you what we plan to do.
Please give us a reasonable time to release a fix before disclosing it.

## Scope

In scope: acceptance of altered media, specs, manifests or receipts; verdicts
that do not follow from findings; path traversal or command injection through
specs, manifests or file names passed to FFmpeg.

Out of scope: vulnerabilities in FFmpeg itself or in external signing tools.

In scope as well: an external checker's pass accepted without established
provenance (ADR-0009), a waiver accepted by `gate` without the owner's file
(ADR-0010), and any network access during `check`, `verify` or `gate`.

## Threat model summary

An unsigned receipt binds digests together and is checked for internal
consistency; someone who can recompute it can forge it consistently.
`verify --recheck` re-measures the media; a signature made and checked by
an external tool establishes who vouches for the receipt. See ADR-0001,
ADR-0003 and ADR-0004. A checker named by `--require-checker` that
`--recheck` cannot run again (not installed, or its rows came from an
imported report) is an error (`RECHECK_REQUIRED_UNAVAILABLE`, exit 2),
not a warning; other checkers that cannot be run again are reported as
"not re-executed" (ADR-0009).

Inputs are bounded: specs and waivers over 1 MiB, YAML anchors and aliases,
receipts over 10 MiB and checker reports over 10 MiB are refused or treated
as measuring nothing.

Outputs never overwrite inputs: a receipt or decision record that would
land on the media, the spec, a waivers file, a report or the receipt is
refused before anything is measured, and outputs are written atomically
(ADR-0012). Tool output is read through temporary files with size caps, and
every tool run has a time limit (`AVPROOF_TIMEOUT_S`, default 3600 s).

### Network

avproof's own code opens no network connections: FFmpeg and ffprobe are
called with `-protocol_whitelist file`, URLs are refused as media, and no
shell is used to start any process. A static test (T-SEC-01) fails if
avproof imports a networking module, and a run-time test (T-SEC-04) runs
`check`, `verify` and `gate` with the socket layer disabled.

External checkers are other people's programs, and avproof cannot promise
what they do. What it does: it lets a spec pass rendercheck only flags that
need no network (`--rubric`, which sends frames to a remote vision API, is
refused), and it records each checker's name and version in the receipt.
Reading their source (qc-skill 1.4.5, rendercheck 0.4.1, December 2026):
neither imports a network library for the checks avproof runs; rendercheck's
optional vision check is the only part that calls a remote API. To enforce
"no network" for third-party tools, run the check in a sandbox without
network access (for example a container started with networking disabled).

### GitHub Action

The composite Action installs avproof from the Action's own files into a
fresh virtual environment on the runner, fetching PyYAML and the build
backend from PyPI, and passes inputs through the
environment, never into the script text. Pin the Action to a release tag or
a full commit SHA.
