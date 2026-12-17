# Contributing to avproof

Thanks for your interest. avproof is in alpha; bug reports, new failure
cases from real renders and adapter proposals are the most useful contributions.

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

## Developer Certificate of Origin

All commits must be signed off (`git commit -s`), certifying the
[Developer Certificate of Origin 1.1](https://developercertificate.org/):
you wrote the change or have the right to submit it under the project license.

## Running the tests

    python -m unittest discover -s tests -t tests -v
    python examples/demo/run_demo.py
