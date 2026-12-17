# Test plan (0.1.3)

## Principles
- Fixtures are synthetic: generated at test time with FFmpeg `lavfi` sources
  (`testsrc2`, `sine`) by `examples/demo/fixtures.py`. No media is committed.
- Every check has a positive and a negative fixture; every `verify` step has
  a tampering test.
- Tests that need FFmpeg are skipped with a stated reason when it is absent.
  Adapter, waiver-unit, schema and no-network tests run without FFmpeg.
- The suite uses the standard library's unittest. The schema cross-check
  uses jsonschema (test-only) and is skipped without it.
- "Executed" external-checker tests use stand-ins (`tests/data/stubs/`), not
  the real tools. The published example outputs of qc-skill and rendercheck
  are stored verbatim with their MIT licenses in `tests/data/third_party/`.

Run: `python -m unittest discover -s tests -t tests -v`.
Where it has actually been run is recorded in `test-report.md`.

## Built-in checker (tests/test_detectors.py)
| ID | Fixture | Expected |
|---|---|---|
| T-POS-01 | 320x180, 24 fps CFR, stereo AAC at -14 LUFS, 3 s | pass |
| T-NEG-01 | no audio stream | fail `audio.present` |
| T-NEG-02 | video 1 s shorter than audio | fail `sync.av_duration` |
| T-NEG-03 | one black frame at 1.5 s | fail `detect.black` |
| T-NEG-04 | 1.375 s frozen picture | fail `detect.freeze` |
| T-NEG-05 | 1 s silence | fail `detect.silence` |
| T-NEG-06 | true peak above -1 dBTP | fail `loudness.true_peak` |
| T-NEG-07 | variable frame rate timestamps | fail CFR / jitter |
| T-NEG-08 | truncated file | fail `decode.integrity` |
| T-ALW-01, 01b | black frame or opening fade inside a declared range | pass, reported as allowlisted |
| T-ALW-02 | detection crossing a declared range's edge | fail |
| T-ALW-03 | intended freeze and silence | pass |
| T-ERR-01 | FFmpeg not found | exit 2 |
| — | spec without audio requirement; receipt deterministic apart from timestamps | pass |

## Verification and tampering (tests/test_tamper.py, ADR-0004)
| ID | Tampering | Expected |
|---|---|---|
| T-TAM-01, 02, 02b | one byte changed; another file; earlier render with the same name | exit 4 |
| T-TAM-03, 04, 04b | spec edited; another valid spec; same spec reformatted | exit 4 |
| T-TAM-05, 05b | verdict changed; finding and verdict changed | exit 4 |
| T-TAM-06, 06b..e | finding deleted; allowlist invented; threshold copied; extra check; required made advisory | exit 4 |
| T-TAM-07, 07b | consistent forgery of measurements; digest rewritten for an altered file | passes without `--recheck` (documented limit); caught with `--recheck` |
| T-TAM-08..09c | wrong types; missing or extra fields; unknown verdict | exit 4 |
| T-TAM-10 | signed DSSE envelope | exit 2 (signatures are checked by external tools) |
| T-TAM-11 | extra subject | exit 4 |
| — | malformed JSON, NaN, duplicate keys, conflicting findings, duplicate checker, missing or oversized receipt, built-in provenance altered, required checker missing, old receipt version | exit 4 (missing receipt: 4) |

## External checkers (tests/test_adapters.py, ADR-0009)
| ID | Input | Expected |
|---|---|---|
| T-ADP-01 | qc-skill README example, verbatim | FAIL kept; PASS becomes error (placeholder fingerprint) |
| T-ADP-02 | rendercheck README example, verbatim | parsed; about another file: exit 2 `REPORT_MEDIA_MISMATCH` |
| T-ADP-03..06 | imported reports: real hash, failures, undeclared, other file, unknown checker, not JSON | pass never accepted; fail kept; advisory; exit 2 |
| T-ADP-07 | qc-skill statuses PASS/WARN/UNKNOWN/FAIL/other; inconsistent overall; wrong operation; duplicates; missing fingerprint | mapped safely; inconsistencies measure nothing |
| T-ADP-08 | rendercheck counts, all SKIP, unknown status, repeated names, Windows paths, other file | as above |
| T-ADP-09..12 | executed with stand-ins: rules and args from the spec, empty working dir, media changed by the tool, wrong file, missing tool, flag outside the allowlist | bound pass; exit 2 on each fault |
| T-ADP-13 | built-in plus both checkers in one receipt; receipt edits to provenance and severity; declared checker removed; `--recheck` with and without the tools installed | each finding names its checker; edits exit 4; re-executed / named as not re-executed with a warning |
| T-ADP-14 | **audit defect 01**: report and exit code disagree (qc PASS + exit 2, qc completed + exit 1, rendercheck PASS + exit 2, rendercheck FAIL + exit 0); qc `status: failed` + exit 2 | error, exit 2, no pass in the receipt |
| T-ADP-15 | exit-code contract functions for both tools, including signals and `--strict` | as documented in ADR-0009 |
| T-ADP-16 | qc-skill fingerprint as bare hex (1.x) and as `sha256:<hex>`; other forms; `reused` not false; `--no-cache` passed | bound; unbound; error; present |
| T-ADP-17 | rendercheck `--strict`: skips become required; `--rubric` (network) refused | exit 2; `SPEC_INVALID` |

## Real external checkers (tests/test_real_checkers.py, optional)
Run only with `AVPROOF_REAL_CHECKERS=1` and the real tools on `AVPROOF_QC` and
`AVPROOF_RENDERCHECK` (see `real-checkers.md`); otherwise reported as skipped,
which proves nothing about the real tools.
| ID | Case | Expected |
|---|---|---|
| T-INT-01 | qc-skill on a 6 s 1080p25 clip, rules that hold | exit 0, executed, media and config bound; `verify` exit 0 |
| T-INT-02 | qc-skill with rules that do not hold (tool exits 0 with FAIL) | exit 1 |
| T-INT-03 | qc-skill with an unknown rule section (tool exits 2, `status: failed`) | exit 2 |
| T-INT-04..05 | rendercheck with thresholds that hold / do not hold | exit 0 and `verify` 0 / exit 1 |
| T-INT-06 | rendercheck `--strict` with a check it skips | exit 2 |

## Outputs and limits (tests/test_output_safety.py, ADR-0012)
| ID | Case | Expected |
|---|---|---|
| T-OUT-01 | **audit defect 02**: `--receipt` is the media | exit 2 `OUTPUT_COLLIDES`, media bytes unchanged |
| T-OUT-02..05 | same file through `..`, a symbolic link, a hard link, other letter case (Windows) | exit 2, media unchanged (link tests skip where links are unavailable) |
| T-OUT-06 | `--receipt` on the spec, the waivers file, an imported report | exit 2, file unchanged |
| T-OUT-07 | `--receipt` is a folder / in a missing folder | `OUTPUT_IS_DIRECTORY` / `OUTPUT_FOLDER_MISSING` |
| T-OUT-08 | `gate --decision-out` on the media, spec or receipt; normal decision record | exit 2 and unchanged; exit 0 and record written |
| T-OUT-09..11 | atomic write replaces, leaves no temporary file, keeps the old file when the move fails, replaces a symbolic link instead of writing through it | as stated |
| T-LIM-01..04 | bounded read; tool output over the cap; tool over the time limit; `AVPROOF_TIMEOUT_S` parsing | `*_UNREADABLE`; `TOOL_OUTPUT_TOO_LARGE`; `TOOL_TIMEOUT`; `USAGE` for bad values |

## Waivers and gate (tests/test_waivers_gate.py, ADR-0010)
| ID | Case | Expected |
|---|---|---|
| T-WVR-01..02 | waiver on a failing check / none | exit 3 waived / exit 1 |
| T-WVR-03..05 | expired; short reason or no approver; waiver for a passing check | exit 2; exit 2; not recorded |
| T-WVR-06 | waiver on an error | not applied |
| T-WVR-07..08 | waiver invented in the receipt; waived relabelled pass | exit 4 |
| T-GATE-01..05 | no policy; owner file matches; reason differs; approver forged; expired since check | 3; 0 with decision record; 3; 3; 3 |
| T-GATE-06..07 | missing receipt; other media; plain fail and pass | 4; 4; 1 and 0 |

## Schemas and security
| ID | Case | Expected |
|---|---|---|
| T-SCH-01..03 | schemas valid 2020-12; both validators agree on valid and invalid specs and waivers; generated receipts validate | pass (needs jsonschema) |
| T-SEC-01..02 | no networking imports; every FFmpeg/ffprobe call restricted to `file` protocol; no shell | pass |
| T-SEC-03 | spec or waivers file over 1 MiB; YAML anchors or aliases; checker report over 10 MiB | exit 2 / nothing measured |
| T-SEC-04 | `check`, `verify`, `gate` in one process with `socket.socket`, `create_connection` and `getaddrinfo` disabled | exit 0, no socket use |
| — | URL media refused; unknown schema keyword refused; bool is not an integer | exit 2 / error |

## Corrective revision 0.1.2 (tests/test_corrective_0_1_2.py, tests/test_action.py)
One class per defect of the independent review of 0.1.1; every test name
starts with `test_defNN_`, so `-k def03` runs one defect.
| Defect | Cases | Expected |
|---|---|---|
| DEF-01 audio-only | WAV master, M4A podcast, M4A with cover art; cover art against a spec that asks for video; video spec on an audio file; `verify`/`gate --recheck` of an audio receipt | pass with no `video.*` check; cover art is not a video track; exit 1 where video is required; 0 on recheck |
| DEF-02 inconclusive | silent WAV; waiver on the inconclusive loudness; missing, `None`, NaN and ±inf measurements for every evaluator; decode without counts; unknown presence; loudness at -70 LUFS; one timestamp only; unusable detector segments; garbage values | `error` (exit 2), never pass, never waived |
| DEF-03 receipts | external rows: strict skip made advisory, qc FAIL relabelled, severity changed, provenance method changed, rows removed, forged PASS with and without `--recheck`, honest receipt, recheck without the tool; built-in rows: failure made advisory, measurement removed, fail rewritten as pass, check dropped | exit 4 in `verify` and `gate` with the reason code; the consistent forged PASS needs `--recheck` (documented); missing tool is a warning |
| DEF-04 inputs and outputs | NUL, reserved device names on every system, ADS, trailing dot or space, `\\.\` paths, read-only destination, failing move; JSON NaN/Infinity, YAML `.inf`/`.nan`, non-text keys, invalid YAML, anchors, impossible dates, nesting 40 and 100000 levels; unexpected exception, `OSError`, `AVPROOF_DEBUG=1`, failing decision record | `OUTPUT_PATH_INVALID`, `OUTPUT_NOT_WRITABLE`, `OUTPUT_WRITE_FAILED`, `SPEC_INVALID`, `SPEC_UNREADABLE`; one JSON document with `INTERNAL_ERROR`/`IO_ERROR`; no file changed |
| DEF-05 warnings | checker WARN alongside a pass in `check`, `verify`, `gate`, JSON and text | listed under `warnings` and printed; empty list without one |
| DEF-06 versions | pyproject, `__version__`, both READMEs, CHANGELOG, `--version` | one version everywhere |
| DEF-07 portability | checkpoint script and originals baseline | no drive-letter paths; relative paths with root labels; runs from another folder |
| DEF-08 packaging | build-backend floor, licence, pinned build and checker requirements (hash of the bundled wheel), Action inputs/outputs, CI jobs; the Action's `run` step executed with bash and a stand-in `avproof` | every input passes through `IN_*` variables; invalid combinations exit 2 without running avproof |

The Action test needs bash (Git Bash on Windows) and is skipped without it.
It runs the Action's own script locally; it is not a GitHub Actions run.

## Release candidate 0.1.3 (tests/test_corrective_0_1_3.py, tests/test_action.py)
One class per finding of the independent review of 0.1.2; every test name
starts with `test_newNN_`, so `-k new04` runs one finding.
| Finding | Cases | Expected |
|---|---|---|
| NEW-01 release folder | `release/` contents; the 0.1.1 and 0.1.2 files under `archive/releases/` against the hashes in their manifests | only the current wheel and sdist in `release/`; older files kept, byte-identical (skipped outside the workspace) |
| NEW-02 waivers keys | duplicate key in a YAML and a JSON waivers file, through the library and `check --waivers`; duplicate key in a spec | `WAIVERS_DUPLICATE_KEY` (exit 2); specs keep `SPEC_DUPLICATE_KEY` |
| NEW-03 Action results | the `run` script's result path; two JSON calls in one job with bash and a stand-in `avproof` | a fresh `mktemp -d` folder per call under `RUNNER_TEMP`; both files kept; mktemp failure exits 2 |
| NEW-04 required recheck | `verify`/`gate --recheck` with a required checker missing, with a required checker whose rows were imported, with an optional checker missing, with the required checker installed, and without `--recheck` | `RECHECK_REQUIRED_UNAVAILABLE` (exit 2, no decision record) for the first two; a warning for the optional one; accepted when it runs; no change without `--recheck` |
| NEW-05 text layout | `check --verbose`, `verify`, `gate` text output in pass, fail and warn runs | every finding row: label, at least two spaces, checker in the same column |

## Demo
`python examples/demo/run_demo.py`: scenarios with expected exit codes.
