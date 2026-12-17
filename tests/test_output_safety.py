# SPDX-License-Identifier: Apache-2.0
"""Outputs never overwrite inputs; writes are atomic; reads and tool output are bounded.

Covers T-OUT-* and T-LIM-* in docs/testing/test-plan.md, including the
regression test for audit defect 02 (2026-12-15): ``--receipt`` pointing at
the media replaced the video with JSON and still reported a pass. No FFmpeg
is needed: the specs use the external-checker stand-ins only.
"""

from __future__ import annotations

import hashlib
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from _support import DATA, load, run_json, tmpdir, write_spec

from avproof import safeio
from avproof.errors import AvproofError
from avproof.media import run_bounded, timeout_s

QC_STUB = str(DATA / "stubs" / "qc_stub.py")
SPEC = {"avproof_spec": "0.1", "name": "external-only",
        "external": [{"checker": "qc-skill", "kind": "video",
                      "rules": {"video": {"expected_width": 320, "expected_height": 180}}}]}


def digest(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class Collisions(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.media = self.d / "clip.mp4"
        self.media.write_bytes(b"pretend this is a video\n")
        self.before = digest(self.media)
        self.spec = write_spec(self.d, SPEC)
        env = mock.patch.dict(os.environ, {"AVPROOF_QC": QC_STUB, "AVPROOF_STUB_MODE": "pass"})
        env.start()
        self.addCleanup(env.stop)

    def refused(self, *argv, code="OUTPUT_COLLIDES"):
        rc, res = run_json(*argv)
        self.assertEqual((rc, res["error"]["code"]), (2, code), argv)
        self.assertEqual(digest(self.media), self.before, "the media must be untouched")

    def test_audit02_receipt_on_the_media_is_refused_and_media_kept(self):
        self.refused("check", self.media, "--spec", self.spec, "--receipt", self.media)

    def test_equivalent_path_is_refused(self):
        sub = self.d / "sub"
        sub.mkdir()
        self.refused("check", self.media, "--spec", self.spec, "--receipt", sub / ".." / "clip.mp4")

    def test_symlink_to_the_media_is_refused(self):
        link = self.d / "link.json"
        try:
            link.symlink_to(self.media)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links are not available here")
        self.refused("check", self.media, "--spec", self.spec, "--receipt", link)

    def test_hard_link_to_the_media_is_refused(self):
        link = self.d / "hard.json"
        try:
            os.link(self.media, link)
        except (OSError, AttributeError):
            self.skipTest("hard links are not available here")
        self.refused("check", self.media, "--spec", self.spec, "--receipt", link)

    @unittest.skipUnless(os.name == "nt", "case-insensitive paths: Windows only")
    def test_other_letter_case_is_refused_on_windows(self):
        self.refused("check", self.media, "--spec", self.spec, "--receipt", self.d / "CLIP.MP4")

    def test_receipt_on_spec_waivers_or_import_is_refused(self):
        spec_before = digest(self.spec)
        self.refused("check", self.media, "--spec", self.spec, "--receipt", self.spec)
        self.assertEqual(digest(self.spec), spec_before)
        waivers = self.d / "w.yaml"
        waivers.write_text('avproof_waivers: "0.1"\nwaivers:\n  - id: W-1\n    check: detect.black\n'
                           '    reason: "approved by the director"\n    approved_by: "lead"\n', encoding="utf-8")
        self.refused("check", self.media, "--spec", self.spec, "--waivers", waivers, "--receipt", waivers)
        report = self.d / "qc.json"
        report.write_text("{}", encoding="utf-8")
        self.refused("check", self.media, "--spec", self.spec, "--import", f"qc-skill={report}",
                     "--receipt", report)

    def test_receipt_that_is_a_folder_or_in_a_missing_folder(self):
        self.refused("check", self.media, "--spec", self.spec, "--receipt", self.d, code="OUTPUT_IS_DIRECTORY")
        self.refused("check", self.media, "--spec", self.spec, "--receipt", self.d / "nope" / "r.json",
                     code="OUTPUT_FOLDER_MISSING")

    def test_gate_decision_out_cannot_overwrite_any_input(self):
        rc = self.d / "r.json"
        self.assertEqual(run_json("check", self.media, "--spec", self.spec, "--receipt", rc)[0], 0)
        receipt_before = digest(rc)
        for target in (self.media, self.spec, rc):
            self.refused("gate", self.media, "--spec", self.spec, "--receipt", rc, "--decision-out", target)
        self.assertEqual(digest(rc), receipt_before)
        out = self.d / "decision.json"
        code, res = run_json("gate", self.media, "--spec", self.spec, "--receipt", rc, "--decision-out", out)
        self.assertEqual((code, res["decision"]), (0, "accepted"))
        self.assertEqual(load(out)["decision"], "accepted")

    def test_normal_and_default_receipt_paths_still_work(self):
        code, _ = run_json("check", self.media, "--spec", self.spec)
        self.assertEqual(code, 0)
        self.assertTrue((self.d / "clip.mp4.avproof.json").is_file())
        self.assertEqual(digest(self.media), self.before)


class AtomicWrites(unittest.TestCase):
    def test_replaces_and_leaves_no_temp_files(self):
        d = tmpdir()
        target = d / "out.json"
        target.write_text("old", encoding="utf-8")
        safeio.atomic_write_text(target, "new\n")
        self.assertEqual(target.read_bytes(), b"new\n")
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["out.json"])

    def test_failure_keeps_the_old_file(self):
        d = tmpdir()
        target = d / "out.json"
        target.write_text("old", encoding="utf-8")
        with mock.patch("avproof.safeio.os.replace", side_effect=OSError("disk full")):
            # 0.1.2 (DEF-04): reported as an avproof error, not a bare OSError traceback
            with self.assertRaises(AvproofError) as ctx:
                safeio.atomic_write_text(target, "new")
        self.assertEqual(ctx.exception.code, "OUTPUT_WRITE_FAILED")
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["out.json"])

    def test_symlink_destination_is_replaced_not_written_through(self):
        d = tmpdir()
        other = d / "other.txt"
        other.write_text("keep", encoding="utf-8")
        link = d / "out.json"
        try:
            link.symlink_to(other)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links are not available here")
        safeio.atomic_write_text(link, "new")
        self.assertEqual(other.read_text(encoding="utf-8"), "keep")
        self.assertFalse(link.is_symlink())


class Limits(unittest.TestCase):
    def test_bounded_read(self):
        d = tmpdir()
        big = d / "big.json"
        big.write_bytes(b"x" * 101)
        with self.assertRaises(AvproofError) as cm:
            safeio.read_bounded(big, 100, "SPEC")
        self.assertEqual(cm.exception.code, "SPEC_UNREADABLE")
        self.assertEqual(safeio.read_bounded(big, 101, "SPEC"), b"x" * 101)

    def test_tool_output_over_the_limit_is_an_error(self):
        argv = [sys.executable, "-c", "import sys; sys.stdout.write('y' * 5000)"]
        self.assertEqual(len(run_bounded(argv, timeout=60, limit=5000).stdout), 5000)
        with self.assertRaises(AvproofError) as cm:
            run_bounded(argv, timeout=60, limit=4999)
        self.assertEqual(cm.exception.code, "TOOL_OUTPUT_TOO_LARGE")

    def test_timeout_is_an_error(self):
        with self.assertRaises(AvproofError) as cm:
            run_bounded([sys.executable, "-c", "import time; time.sleep(30)"], timeout=1)
        self.assertEqual(cm.exception.code, "TOOL_TIMEOUT")

    def test_timeout_setting(self):
        with mock.patch.dict(os.environ, {"AVPROOF_TIMEOUT_S": "7200"}):
            self.assertEqual(timeout_s(), 7200)
        for bad in ("abc", "0", "999999999"):
            with mock.patch.dict(os.environ, {"AVPROOF_TIMEOUT_S": bad}):
                with self.assertRaises(AvproofError):
                    timeout_s()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AVPROOF_TIMEOUT_S", None)
            self.assertEqual(timeout_s(), 3600)


if __name__ == "__main__":
    unittest.main()
