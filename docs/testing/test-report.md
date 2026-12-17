# Test report (0.1.3, unreleased)

What was actually run, where, and with what result. A platform or tool
appears under "Executed" only after it ran there. 0.1.3 is a release
candidate: nothing here is a publication or an approval.

Date: 2026-12-17. Suite: `python -m unittest discover -s tests -v`.
Demo: `python examples/demo/run_demo.py`.

## Executed (Windows 10 x86_64, CPython 3.12.10, FFmpeg 9.0.2)

### Stand-in suite (default)

| Ran | OK | Skipped | Failed | Demo |
|---|---|---|---|---|
| 251 | 243 | 8 | 0 | 13/13 |

0.1.2 had 236. The 15 new tests for 0.1.3 are in
`tests/test_corrective_0_1_3.py` (14) and `tests/test_action.py` (1).
Every skip depends on the machine:

- 6: the real-checker tests, which run separately (below).
- 2: symbolic-link tests (Windows without Developer Mode or administrator
  rights).

Five existing tests were updated because 0.1.3 changes their subject on
purpose: the package version (two tests), the build-backend floor (now
84.1), the CI workflow check (it now also builds without isolation) and the
Action test that expected the old fixed result path (NEW-03).

### Tests for the review findings NEW-01..NEW-05

`-k new01 ... -k new05` select them. All passed on 0.1.3. The same new tests
were also run against an unmodified copy of the 0.1.2 code: they report 12
failures there, counting sub-tests (NEW-02: 2, NEW-03: 2, NEW-04: 5,
NEW-05: 3), which
shows that they detect the findings; the two NEW-01 tests are skipped there
because they check the workspace layout, not the code.

- NEW-01: `release/` holds only the current wheel and sdist; earlier
  releases sit in `archive/releases/` with hashes unchanged.
- NEW-02: a duplicate key in a waivers file is `WAIVERS_DUPLICATE_KEY`
  (YAML and JSON, library and CLI); specs keep `SPEC_DUPLICATE_KEY`.
- NEW-03: two JSON calls of the Action in one job write two different
  files under `RUNNER_TEMP` and both are kept.
- NEW-04: `--recheck` with a checker named by `--require-checker` that
  cannot be run again (not installed, or imported report) fails with
  `RECHECK_REQUIRED_UNAVAILABLE` (exit 2; `gate` writes no decision);
  optional checkers still only warn.
- NEW-05: every finding row in text output has the same two-space gap after
  its label (PASS, FAIL, WARN, ERROR).

### Real external checkers

`AVPROOF_REAL_CHECKERS=1`, 6 tests (`tests/test_real_checkers.py`): 6 passed
with qc-skill 1.4.5 (bundled wheel, pinned by hash) and rendercheck 0.4.1.

### Build and installation

- One release build: `python -m build --no-isolation` with setuptools
  84.1.0 and build 1.3.0 (pinned by hash). The sdist is built first and
  the wheel from the sdist. No warnings.
- Wheel, fresh venv, PyYAML 6.0.5 pinned by hash, no index: `pip check`
  clean, `avproof --version` = 0.1.3, the package imported from the venv,
  check/verify --recheck/gate on video, audio-only WAV and silence, JSON
  error contract, a reserved output name and a duplicate key in a waivers
  file (NEW-02); media unchanged.
- sdist, fresh venv, pip build isolation from a local folder holding only
  setuptools 84.1.0 (the declared floor) and PyYAML: built and installed;
  the same smoke steps passed.
- Negative check: the same sdist with a local folder holding only
  setuptools 77.0.3 is refused ("No matching distribution found for
  setuptools>=84.1"); nothing is installed.

### Supported Python versions (static checks only)

Python 3.10, 3.11 and 3.13 are not installed on the test machine, so they
were checked without running the suite:

- Every pinned build and runtime dependency (pip 26.2.2, setuptools
  84.1.0, build 1.3.0, packaging 25.0, pyproject_hooks 1.2.0, colorama
  0.4.6, tomli 2.5.0 for 3.10, PyYAML 6.0.5) has a wheel for CPython
  3.10, 3.11, 3.12 and 3.13 (Windows x86_64), and none requires a Python
  newer than 3.10.
- All source and test files parse with the Python 3.10 grammar, and a
  search for standard-library APIs added in 3.11 or later found none.

These checks do not replace running the suite; the CI matrix covers that
once it runs.

### Dependency vulnerabilities

OSV.dev batch query, 2026-12-17, of every package in the three working
venvs and the qc-skill commit: no known advisory.

The build-backend floor was raised from `setuptools>=77` to
`setuptools>=84.1` (decided in 0.1.3, replacing the open decision recorded
in 0.1.2). OSV lists advisories for every setuptools release below 84.1.0
(77.0.3: 5; 78.1.1: 3; 83.0.0 and 84.0.0: 1) and none for 84.1.0 or 84.2.1.
setuptools 84.1.0 requires Python 3.10 or newer, the same as avproof, so no
supported Python is dropped. Effect: a build without isolation needs
setuptools 84.1 or newer in that environment; ordinary `pip install` with
build isolation fetches it automatically.

## Not executed

- GitHub Actions: the CI matrix (Linux, macOS, Windows; Python 3.10 to
  3.13), the package job and the composite Action `action.yml` have not run
  on GitHub. See `private-ci.md` for a first run in a private repository.
- Linux and macOS: not run for 0.1.3 (Linux last ran for 0.1.1).
- Running the suite on Python 3.10, 3.11 and 3.13 (see the static checks
  above).
- Symbolic-link collision tests on Windows (see above).
- Real productions: all media is synthetic.
- Network isolation of external checkers: not enforced (see SECURITY.md).
