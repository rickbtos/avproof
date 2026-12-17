# SPDX-License-Identifier: Apache-2.0
"""Stand-in for `qc run - --json` (qc/response@1). Test data, not qc-skill."""
import hashlib, json, os, sys
from pathlib import Path

mode = os.environ.get("AVPROOF_STUB_MODE", "pass")
req = json.loads(sys.stdin.read())
log = os.environ.get("AVPROOF_STUB_LOG")
if log:
    Path(log).write_text(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
                                     "cwd_entries": os.listdir("."), "request": req}), encoding="utf-8")
media = Path(req["input"])
sha = hashlib.sha256(media.read_bytes()).hexdigest()
if mode == "other-file":
    sha = "0" * 64
if mode == "mutate":
    with media.open("ab") as fh:
        fh.write(b"\0")
if mode == "garbage":
    print("not json"); sys.exit(1)
if mode == "failed-envelope":  # qc-skill's own error path: status failed, non-zero exit
    print(json.dumps({"schema": "qc/response@1", "status": "failed", "skill": {"id": "qc", "version": "0.1.0"},
                      "error": {"code": "INVALID_REQUEST", "message": "stub", "details": {}, "retryable": False}}))
    sys.exit(2)
# qc-skill 1.x writes the fingerprint as bare hex; its README example shows "sha256:<hex>".
fingerprint = ("sha256:" + sha) if mode == "prefixed" else sha
status = {"pass": "PASS", "fail": "FAIL", "other-file": "PASS", "mutate": "PASS", "warn": "WARN",
          "fail-exit-1": "FAIL"}.get(mode, "PASS")
print(json.dumps({
    "schema": "qc/response@1", "status": "completed", "skill": {"id": "qc", "version": "0.1.0"},
    "reused": False, "cache": {"status": "miss", "policy": "use", "key": "stub"},
    "provenance": {"skill": "qc", "skill_version": "0.1.0", "operation": "check",
                   "engine": {"ffmpeg_version": "stub", "ffprobe_version": "stub"},
                   "input": {"fingerprint": fingerprint, "size_bytes": media.stat().st_size},
                   "identity": "stub", "observed_at": "2026-12-15T00:00:00Z", "measurement_source": "OBSERVED"},
    "report": {"id": "qcreport_stub", "version": "1", "operation": "check", "kind": req.get("kind", "video"),
               "overall_status": status,
               "checks": [{"check_id": "video.resolution_matches_expected", "category": "video", "status": "PASS",
                           "measurement_ids": [], "finding_codes": [], "evidence": {}},
                          {"check_id": "video.black_frames_within_tolerance", "category": "video", "status": status,
                           "measurement_ids": [], "finding_codes": [] if status != "FAIL" else ["VIDEO_BLACK_FRAMES_EXCEEDED"],
                           "evidence": {}}],
               "measurements": [], "findings": []},
}))
# Real contract (qc-skill 1.x cli.cmd_run): exit 0 for every completed response, FAIL included.
# "bad-exit" and "fail-exit-1" break it on purpose (audit defect 01 regression tests).
sys.exit({"bad-exit": 2, "fail-exit-1": 1}.get(mode, 0))
