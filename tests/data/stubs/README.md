# Test stand-ins

`qc_stub.py` and `rendercheck_stub.py` are small stand-ins written for the
avproof test suite. They speak the documented output formats of qc-skill and
rendercheck so that "executed" mode can be tested without installing either
tool. They are not those tools and measure nothing. The mode is chosen with
the environment variable `AVPROOF_STUB_MODE`; `AVPROOF_STUB_LOG` makes them
record their argv, working directory and stdin.
