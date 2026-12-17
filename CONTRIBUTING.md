# Contributing to avproof

Thanks for your interest. avproof is in alpha; bug reports, new failure
cases from real renders and adapter proposals are the most useful contributions.

## Issues

- **Bugs:** use the bug report form. Include the avproof version
  (`avproof --version`), your operating system, Python and FFmpeg versions,
  the command you ran, its exit code and the `--json` output. If you can,
  attach the spec and a small media file that reproduces it, or the FFmpeg
  command that generates one.
- **Wrong verdicts** (a broken file that passed, or a good file that
  failed) are the most valuable reports. Say what was wrong with the file
  and what you expected.
- **Features and new checks:** use the feature request form and describe
  the delivery problem first, then the check you have in mind.
- **Security problems:** do not open an issue; see [SECURITY.md](SECURITY.md).
- Please do not attach media you are not allowed to share, and remove
  personal data from paths and logs.

## Ground rules

- English is the primary language for code, issues and documentation.
  Brazilian Portuguese documentation lives in `docs/pt-BR/`.
- Every behavior change needs a test. Every new check needs a negative test
  (a fixture that must fail) as well as a positive one.
- Test fixtures are generated synthetically (for example with FFmpeg's `lavfi`
  sources). Do not commit third-party media.
- Do not add a runtime dependency without an accepted ADR that names it and its license.
- avproof does not implement cryptography. Signing and signature verification
  go through established external tools.
- Changes to the spec format, the receipt predicate or the exit codes need
  an ADR and a CHANGELOG entry (see [GOVERNANCE.md](GOVERNANCE.md)).

## Developer Certificate of Origin

Every commit in a pull request must be signed off (`git commit -s`),
certifying the [Developer Certificate of Origin 1.1](https://developercertificate.org/):
you wrote the change or have the right to submit it under the project license.

This rule applies from the first public release. The commits made before
the repository was published carry no `Signed-off-by` line; they were not
rewritten to add one.

## Development setup

Requirements: Python 3.10 or newer, FFmpeg and ffprobe on `PATH`.

    python -m venv .venv
    . .venv/bin/activate              # Windows: .venv\Scripts\activate
    python -m pip install -e ".[test]"

## Running the tests

    python -m unittest discover -s tests -t tests -v
    python examples/demo/run_demo.py

Some tests are skipped by design: the tests against the real qc-skill and
rendercheck (see `docs/testing/real-checkers.md`), tests that check the
maintainers' release workspace, and tests that need symbolic links or a
specific operating system. A skip always states its reason.

## Pull requests

- Keep a pull request to one change, with its tests and documentation.
- Describe what a user would see before and after the change.
- CI must pass on every platform in the matrix before a merge.
- By contributing you agree to follow the [code of conduct](CODE_OF_CONDUCT.md).
