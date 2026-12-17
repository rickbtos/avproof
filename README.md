# avproof

**A verification gate for rendered audio and video: check the file itself,
keep a receipt that proves which file passed, and refuse to deliver one
that did not.**

> Status: 0.1.5, alpha, first public release. The spec format, the receipt
> predicate and the command line may still change before 1.0.
> Documentation in Brazilian Portuguese: [docs/pt-BR](https://github.com/rickbtos/avproof/blob/main/docs/pt-BR/README.md).

Video tools made by and for AI agents can exit 0 and still produce a wrong
file: a frozen render, a black frame, missing or silent audio, the wrong
size. Good detectors exist. What a pipeline lacks is a neutral answer to
three different questions about the file it is about to deliver:

| Question | Property | What avproof does |
|---|---|---|
| Is this the exact file and spec that were checked? | **Integrity** | Binds the SHA-256 of the media and of the spec into the receipt; `verify` refuses any other file, spec or an edited receipt (exit 4) |
| Did it meet the spec? | **Conformity** | Built-in checks on FFmpeg, plus results from external checkers whose link to this file and this configuration is proven; any unknown or incomplete result is an error, never a pass |
| Can the result be trusted? | **Authenticity** | Not claimed by an unsigned receipt. Established by `verify --recheck` (re-measures the file) or by an external signature on the receipt |

## Quick start

Requirements: Python 3.10+, FFmpeg and ffprobe on `PATH`. One runtime
dependency: PyYAML (MIT).

```bash
pip install avproof
git clone https://github.com/rickbtos/avproof   # example specs and the demo
cd avproof
avproof check video.mp4 --spec examples/specs/web-1080p-landscape.yaml
avproof verify video.mp4 --spec examples/specs/web-1080p-landscape.yaml \
  --receipt video.mp4.avproof.json --recheck
```

See it all in one command, on synthetic clips:

```bash
python examples/demo/run_demo.py
```

## Commands and exit codes

| Command | What it does |
|---|---|
| `check MEDIA --spec S` | Measures the file, runs declared external checkers, writes `MEDIA.avproof.json` |
| `verify MEDIA --spec S --receipt R` | Checks the receipt belongs to this file and spec and is internally consistent; `--recheck` re-measures |
| `gate MEDIA --spec S --receipt R` | `verify` plus the acceptance policy; `--decision-out` records the decision |

| Exit | Meaning |
|---|---|
| 0 | pass (or, for `gate`, accepted) |
| 1 | fail |
| 2 | error: something could not be measured or the input is invalid |
| 3 | waived: failures accepted as exceptions, not accepted by the gate's policy |
| 4 | the receipt is invalid for this file and spec |

## What it checks (built in)

Container format; video codec, size, frame rate, constant frame rate and
timestamp jitter; duration; audio presence, codec, sample rate and channels;
integrated loudness and true peak (EBU R128); A/V duration difference;
decode errors; black frames, freezes and silence. Audio-only deliverables
(a WAV master, a podcast) are measured from their audio stream; a spec for
them simply declares no video.

**A missing measurement is never a pass.** A value FFmpeg did not report, a
value that is not a finite number, or a loudness at the measurement floor
(-70 LUFS, nothing above the gate) makes the check an error (exit 2), which
no waiver can cover.

**Intended moments are not defects.** A spec can declare time ranges where
black, silence or a freeze is intended (`allow`, each with a reason). A
detected segment fully inside a declared range passes and is reported as
allowlisted; one that crosses its edge still fails.

## External checkers

avproof does not reimplement other tools' detectors. It runs or imports
[qc-skill](https://github.com/kajisho5/qc-skill) and
[rendercheck](https://github.com/rogermsc/rendercheck) (both MIT, installed
separately) and records each finding under the checker that produced it.

A passing external result counts only when avproof can prove it is about
this file and this configuration: avproof runs the tool itself with the
spec's settings and hashes the file before and after. An imported report
can contribute failures, but its passes are recorded as errors. Warnings a
checker reports alongside a pass are listed under `warnings` in `--json`
output and printed in text mode.

## Exceptions are not passes

A **waiver** is a person's decision to accept a specific failure: it names
the check, a reason and who approved it. A waived failure stays a failure in
the receipt and the verdict becomes `waived` (exit 3). `gate` accepts it only
when given `--accept-waivers-from` with the owner's own waivers file, and
only if every waiver in the receipt matches it exactly.

## Receipts

Receipts are [in-toto Statement v1](https://github.com/in-toto/attestation)
documents with a `https://avproof.dev/qc-result/v0.1` predicate type, so
existing tools can sign and store them. The predicate type is a provisional
identifier, not a web address: avproof never fetches it, and the project
does not own or control the `avproof.dev` domain. It may change before
1.0; if it does, the change will be versioned and announced in the
CHANGELOG, never made silently (see [GOVERNANCE.md](https://github.com/rickbtos/avproof/blob/main/GOVERNANCE.md)).
avproof contains no cryptography. It refuses signed envelopes rather
than pretending to check them: verify the signature with your signing tool,
then run `avproof verify` on the statement.

Every spec, receipt and waivers file is validated against its schema at run
time, not only in tests.

## Maturity and limitations

avproof is alpha software, maintained on a best-effort basis. Use it to catch broken
renders before delivery, and keep a person in the loop for anything that
matters.

- An unsigned receipt can be forged consistently by someone who can
  recompute it. `verify` checks that every external finding agrees with the
  spec (severity, provenance, message form) and catches edits that break
  consistency; only `--recheck` or a signature catches a complete forgery,
  such as a failure rewritten as a well-formed pass.
- `--recheck` re-measures avproof's own checks and re-runs the external
  checkers that avproof ran itself; imported reports cannot be re-run. A
  checker missing on the verifying machine is a warning, unless the checker
  is named by `--require-checker`: then `--recheck` fails closed with
  `RECHECK_REQUIRED_UNAVAILABLE` (exit 2).
- One media file per receipt; no folder manifests yet.
- Detectors are FFmpeg's (`blackdetect`, `freezedetect`, `silencedetect`,
  `ebur128`) with your thresholds; they do not judge content.
- Tested on GitHub Actions on Linux, macOS and Windows with Python 3.10 to
  3.13, plus the composite Action on Linux, and locally on Windows with
  Python 3.12. All test media is synthetic: avproof has not yet been run
  on real productions. The tests against the real qc-skill and rendercheck
  run only locally, not in CI. See [docs/testing/test-report.md](https://github.com/rickbtos/avproof/blob/main/docs/testing/test-report.md).
- External checkers are other people's programs. avproof opens no network
  connections itself, but it cannot enforce that for third-party tools; see
  [SECURITY.md](https://github.com/rickbtos/avproof/blob/main/SECURITY.md).
- The predicate type URI is provisional, and the project does not control
  the `avproof.dev` domain (see Receipts above).

## Integrations

[Recipes](https://github.com/rickbtos/avproof/blob/main/docs/recipes/README.md) for FFmpeg pipelines, Remotion,
HyperFrames, GitHub Actions, and an [agent skill](https://github.com/rickbtos/avproof/blob/main/integrations/agent-skill/SKILL.md)
for coding agents such as Codex and Claude Code.

## Getting help and contributing

Questions, bug reports and failure cases from real renders are welcome as
[issues](https://github.com/rickbtos/avproof/issues). Please report
security problems privately, as described in [SECURITY.md](https://github.com/rickbtos/avproof/blob/main/SECURITY.md).
See [CONTRIBUTING.md](https://github.com/rickbtos/avproof/blob/main/CONTRIBUTING.md) before opening a pull request.

## Project

[Changelog](https://github.com/rickbtos/avproof/blob/main/CHANGELOG.md) ·
[Architecture decisions](https://github.com/rickbtos/avproof/tree/main/docs/architecture/adr/) ·
[Test plan](https://github.com/rickbtos/avproof/blob/main/docs/testing/test-plan.md) ·
[Contributing](https://github.com/rickbtos/avproof/blob/main/CONTRIBUTING.md) · [Code of conduct](https://github.com/rickbtos/avproof/blob/main/CODE_OF_CONDUCT.md) ·
[Security](https://github.com/rickbtos/avproof/blob/main/SECURITY.md) · [Governance](https://github.com/rickbtos/avproof/blob/main/GOVERNANCE.md)

Apache License 2.0. See [LICENSE](https://github.com/rickbtos/avproof/blob/main/LICENSE) and [NOTICE](https://github.com/rickbtos/avproof/blob/main/NOTICE).
