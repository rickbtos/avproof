# SPDX-License-Identifier: Apache-2.0
"""Stand-in for `rendercheck check FILE --json`. Test data, not rendercheck."""
import json, os, sys
from pathlib import Path

if sys.argv[1:] == ["--version"]:
    print("rendercheck 0.4.1 (stub)"); sys.exit(0)
mode = os.environ.get("AVPROOF_STUB_MODE", "pass")
log = os.environ.get("AVPROOF_STUB_LOG")
if log:
    Path(log).write_text(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
                                     "cwd_entries": os.listdir(".")}), encoding="utf-8")
assert sys.argv[1] == "check" and "--json" in sys.argv, sys.argv
name = Path(sys.argv[2]).name if mode != "other-file" else "someone-else.mp4"
loud = "FAIL" if mode in ("fail", "fail-exit-0") else "PASS"
results = [{"status": loud, "check": "loudness", "detail": "stub"},
           {"status": "PASS", "check": "dead air", "detail": "stub"},
           {"status": "SKIP", "check": "pace", "detail": "no --script given"}]
if mode == "all-skip":
    results = [{"status": "SKIP", "check": "loudness", "detail": "stub"}]
print(json.dumps({"file": name, "results": results,
                  "failed": sum(r["status"] == "FAIL" for r in results),
                  "skipped": sum(r["status"] == "SKIP" for r in results)}))
# Real contract (rendercheck 0.4.x cli._verdict): 1 if any FAIL, if nothing passed, or
# --strict with any SKIP; else 0. "bad-exit" and "fail-exit-0" break it on purpose.
strict = "--strict" in sys.argv
code = 1 if (loud == "FAIL" or mode == "all-skip" or strict) else 0
sys.exit({"bad-exit": 2, "fail-exit-0": 0}.get(mode, code))
