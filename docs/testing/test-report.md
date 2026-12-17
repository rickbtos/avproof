# Test report (0.1.5)

What was actually run, where, and with what result. A platform or tool
appears under "Executed" only after it ran there.

0.1.5 changes only documentation and package metadata. The results below
are those of 0.1.4; the 0.1.5 build was checked locally (version,
metadata and the contents of the wheel and the sdist). See the CHANGELOG.

Date: 2026-12-17. Suite: `python -m unittest discover -s tests -t tests -v`.
Demo: `python examples/demo/run_demo.py`.

## Executed

### GitHub Actions (`.github/workflows/ci.yml`)

Commit `2c222a1` (0.1.4), run on 2026-12-17: 17 of 17 jobs passed, no job
re-run.

| Job | Platforms | Result |
|---|---|---|
| `test` | Linux, macOS, Windows x Python 3.10, 3.11, 3.12, 3.13 (12 jobs) | 256 tests each; 15 skipped on Linux and macOS, 13 on Windows; demo as documented |
| `package` | Linux x Python 3.10-3.13 (4 jobs) | isolated build, build without isolation on `setuptools==84.1.0`, `avproof --version` from a clean venv |
| `action` | Linux, Python 3.12 | install, demo, composite Action `check`, then `gate --recheck` with `json: "true"`; both JSON results kept |

Expected skips in CI: the 6 tests against the real external checkers
(they run only with `AVPROOF_REAL_CHECKERS=1`, below), 7 tests that check
the maintainers' release workspace (absent from a clone of the repository),
and 2 Windows-only tests on Linux and macOS.

The previous version, 0.1.3, ran once before (`test` 12/12 and `package`
4/4 passed; `action` failed because the job ran the demo before installing
avproof). 0.1.4 fixes that job; see the CHANGELOG.

### Local (Windows 10 x86_64, CPython 3.12.10, FFmpeg 9.0.2)

| Ran | OK | Skipped | Failed |
|---|---|---|---|
| 256 | 248 | 8 | 0 |

The 8 skips: the 6 real-checker tests, which run separately (below), and 2
symbolic-link tests that need Developer Mode or administrator rights on
Windows. 0.1.3 had 251 tests; the 5 new ones are in
`tests/test_corrective_0_1_4.py`.

### Real external checkers

`AVPROOF_REAL_CHECKERS=1`, 6 tests (`tests/test_real_checkers.py`): 6 passed
locally with qc-skill 1.4.5 and rendercheck 0.4.1. See `real-checkers.md`.

### Build and installation

- Release build: `python -m build --no-isolation` with setuptools 84.1.0
  and build 1.3.0, pinned by hash. The sdist is built first and the wheel
  from the sdist.
- In CI, the `package` job built and installed 0.1.4 on Python 3.10-3.13
  (above).
- The fuller installation checks ran locally on 0.1.3: the wheel and the
  sdist in fresh virtual environments with PyYAML pinned by hash, `pip
  check` clean, and check, verify --recheck and gate on video, an
  audio-only WAV and silence; the same sdist with only setuptools 77.0.3
  available was refused, as declared by the build-backend floor. The 0.1.4
  wheel differs from 0.1.3 only in the version string and the metadata.

### Dependency vulnerabilities

OSV.dev query, 2026-12-17, of every package in the development, build and
external-checker environments: no known advisory. The build-backend floor
is `setuptools>=84.1`, the first release with no OSV advisory.

## Not executed

- The real qc-skill and rendercheck in CI (local only, above).
- The composite Action on macOS and Windows runners (Linux only).
- Symbolic-link collision tests on Windows without Developer Mode.
- Real productions: all media is synthetic.
- Network isolation of external checkers: not enforced (see SECURITY.md).
- Long or very large media beyond the Full HD benchmark in `examples/bench`.
