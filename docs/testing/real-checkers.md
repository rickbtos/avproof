# Running the integration tests with the real checkers

The default test suite uses stand-ins for qc-skill and rendercheck. The
integration tests in `tests/test_real_checkers.py` run the real tools and
are skipped unless you ask for them.

1. Create a separate virtual environment for the tools (they are not
   avproof dependencies):

   ```
   python -m venv .venv-ext
   .venv-ext/bin/pip install rendercheck==0.4.1
   git clone https://github.com/kajisho5/qc-skill && git -C qc-skill checkout v1.4.5
   .venv-ext/bin/pip install ./qc-skill
   ```

   On Windows use `.venv-ext\Scripts\` instead of `.venv-ext/bin/`.
   qc-skill has no PyPI release; pin the tag (v1.4.5 is commit
   `ae132e29f93c88d016108bad896019330190adf4`). Both tools are MIT licensed
   and have no runtime Python dependencies; both need FFmpeg on PATH.

2. Run:

   ```
   AVPROOF_REAL_CHECKERS=1 AVPROOF_QC=.venv-ext/bin/qc \
   AVPROOF_RENDERCHECK=.venv-ext/bin/rendercheck \
   python -m unittest discover -s tests -t tests -p "test_real_checkers.py" -v
   ```

The versions these tests were last run with, and where, are recorded in
`test-report.md`.
