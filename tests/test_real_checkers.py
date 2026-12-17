# SPDX-License-Identifier: Apache-2.0
"""Integration with the REAL qc-skill and rendercheck (T-INT-*).

Skipped unless AVPROOF_REAL_CHECKERS=1 and AVPROOF_QC / AVPROOF_RENDERCHECK
point at installed tools (see docs/testing/real-checkers.md). These tests are
reported separately from the stand-in tests: a skipped run proves nothing
about the real tools.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

from _support import HAVE_FFMPEG, NEED_FFMPEG, load, run_json, tmpdir, write_spec

ENABLED = os.environ.get("AVPROOF_REAL_CHECKERS") == "1"
WHY = "set AVPROOF_REAL_CHECKERS=1 with AVPROOF_QC and AVPROOF_RENDERCHECK to run"
QC_RULES = {"video": {"expected_width": 1920, "expected_height": 1080, "max_single_black_sec": 2.0}}
RC_ARGS = ["--target-lufs", "-16", "--loudness-tol", "2", "--max-black", "0.5", "--max-freeze", "1.0"]


def make_clip(d: Path) -> Path:
    """6 s 1080p25 test pattern with a -16 LUFS tone that fades out (passes both tools)."""
    out = d / "real.mp4"
    ffmpeg = os.environ.get("AVPROOF_FFMPEG") or shutil.which("ffmpeg")
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=25:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
                    "-filter:a", "volume=6.4dB,afade=t=out:st=5:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ac", "2", str(out)], check=True)
    return out


@unittest.skipUnless(ENABLED, WHY)
@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class RealCheckers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tmpdir()
        cls.media = make_clip(cls.d)

    def check(self, *entries, name="r.json"):
        spec = write_spec(self.d, {"avproof_spec": "0.1", "name": "real", "external": list(entries)},
                          name="spec-" + name)
        rc = self.d / name
        code, res = run_json("check", self.media, "--spec", spec, "--receipt", rc)
        return code, res, spec, rc

    def test_real_qc_skill_pass_is_bound(self):
        code, res, spec, rc = self.check({"checker": "qc-skill", "kind": "video", "rules": QC_RULES})
        self.assertEqual(code, 0, res)
        c = next(x for x in load(rc)["predicate"]["checkers"] if x["name"] == "qc-skill")
        self.assertEqual((c["provenance"]["method"], c["provenance"]["media"], c["provenance"]["config"]),
                         ("executed", "bound", "bound"))
        self.assertRegex(c["version"], r"^1\.")
        self.assertEqual(run_json("verify", self.media, "--spec", spec, "--receipt", rc,
                                  "--require-checker", "qc-skill")[0], 0)

    def test_real_qc_skill_fail_exits_0_and_avproof_fails(self):
        rules = {"video": {"expected_width": 1280, "expected_height": 720}}
        code, res, *_ = self.check({"checker": "qc-skill", "kind": "video", "rules": rules}, name="f.json")
        self.assertEqual((code, res["verdict"]), (1, "fail"), res)

    def test_real_qc_skill_invalid_rules_is_error(self):
        code, res, *_ = self.check({"checker": "qc-skill", "kind": "video", "rules": {"nonsense": {}}},
                                   name="e.json")
        self.assertEqual((code, res["verdict"]), (2, "error"), res)

    def test_real_rendercheck_pass(self):
        code, res, spec, rc = self.check({"checker": "rendercheck", "args": RC_ARGS}, name="rc.json")
        self.assertEqual(code, 0, res)
        c = next(x for x in load(rc)["predicate"]["checkers"] if x["name"] == "rendercheck")
        self.assertRegex(c["version"], r"^0\.4\.")
        self.assertEqual(run_json("verify", self.media, "--spec", spec, "--receipt", rc)[0], 0)

    def test_real_rendercheck_fail(self):
        args = ["--target-lufs", "-30", "--loudness-tol", "1"]
        code, res, *_ = self.check({"checker": "rendercheck", "args": args}, name="rcf.json")
        self.assertEqual((code, res["verdict"]), (1, "fail"), res)

    def test_real_rendercheck_strict_counts_the_skip(self):
        code, res, *_ = self.check({"checker": "rendercheck", "args": [*RC_ARGS, "--strict"]}, name="rcs.json")
        self.assertEqual(code, 2, res)  # pace needs --script, which avproof does not pass


if __name__ == "__main__":
    unittest.main()
