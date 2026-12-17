# SPDX-License-Identifier: Apache-2.0
"""Built-in checks on synthetic media (test plan: T-POS, T-NEG, T-ALW, T-ERR)."""

from __future__ import annotations

import copy
import os
import unittest

from _support import HAVE_FFMPEG, NEED_FFMPEG, SPEC, load, media, run, tmpdir, write_spec


def check(fixture: str, spec: dict | None = None):
    d = tmpdir()
    receipt = d / "r.json"
    code, out, err = run("check", media(fixture), "--spec", write_spec(d, spec), "--receipt", receipt)
    findings = {f["checkId"]: f for f in load(receipt)["predicate"]["findings"]} if receipt.exists() else {}
    return code, findings, out + err


@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Detectors(unittest.TestCase):
    def failing(self, findings):
        return sorted(k for k, f in findings.items() if f["verdict"] != "pass")

    def test_pos_01_clean_file_passes(self):
        code, findings, text = check("good")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.failing(findings), [])
        self.assertGreaterEqual(len(findings), 20)

    def test_neg_01_missing_audio(self):
        code, findings, _ = check("no_audio")
        self.assertEqual(code, 1)
        self.assertEqual(self.failing(findings), ["audio.present"])

    def test_neg_02_video_shorter_than_audio(self):
        code, findings, _ = check("short_video")
        self.assertEqual(code, 1)
        self.assertIn("sync.av_duration", self.failing(findings))

    def test_neg_03_single_black_frame(self):
        code, findings, _ = check("black_frame")
        self.assertEqual(code, 1)
        self.assertEqual(self.failing(findings), ["detect.black"])

    def test_neg_04_frozen_picture(self):
        code, findings, _ = check("frozen")
        self.assertEqual(code, 1)
        self.assertEqual(self.failing(findings), ["detect.freeze"])

    def test_neg_05_silence(self):
        code, findings, _ = check("silent_gap")
        self.assertEqual(code, 1)
        self.assertEqual(self.failing(findings), ["detect.silence"])

    def test_neg_06_true_peak(self):
        code, findings, _ = check("hot_peak")
        self.assertEqual(code, 1)
        self.assertIn("loudness.true_peak", self.failing(findings))

    def test_neg_07_variable_frame_rate(self):
        code, findings, _ = check("vfr")
        self.assertEqual(code, 1)
        self.assertIn("video.pts_jitter", self.failing(findings))

    def test_neg_08_truncated_file(self):
        code, findings, _ = check("truncated")
        self.assertEqual(code, 1)
        self.assertIn("decode.integrity", self.failing(findings))

    def test_alw_01_allowlisted_black_passes_and_is_reported(self):
        spec = copy.deepcopy(SPEC)
        spec["black_frames"]["allow"] = [{"start": 1.4, "end": 1.6, "reason": "intentional cut to black"}]
        code, findings, _ = check("black_frame", spec)
        self.assertEqual(code, 0)
        self.assertEqual(findings["detect.black"]["allowlisted"][0]["reason"], "intentional cut to black")

    def test_alw_01b_cinematic_opening_from_black(self):
        spec = copy.deepcopy(SPEC)
        spec["black_frames"]["allow"] = [{"start": 0, "end": 0.5, "reason": "fade in from black"}]
        self.assertEqual(check("opening_black", spec)[0], 0)
        self.assertEqual(check("opening_black")[0], 1)

    def test_alw_02_detection_crossing_allowlist_edge_fails(self):
        spec = copy.deepcopy(SPEC)
        spec["black_frames"]["allow"] = [{"start": 1.4, "end": 1.52, "reason": "partial"}]
        code, findings, _ = check("black_frame", spec)
        self.assertEqual(code, 1)
        self.assertEqual(findings["detect.black"]["verdict"], "fail")

    def test_alw_03_intentional_freeze_and_silence(self):
        spec = copy.deepcopy(SPEC)
        spec["freeze"]["allow"] = [{"start": 0.9, "end": 2.5, "reason": "held frame for title card"}]
        self.assertEqual(check("frozen", spec)[0], 0)
        spec["silence"]["allow"] = [{"start": 0.9, "end": 2.1, "reason": "dramatic pause"}]
        self.assertEqual(check("silent_gap", spec)[0], 0)

    def test_audio_optional_spec(self):
        spec = {"avproof_spec": "0.1", "name": "silent-ok", "audio": {"required": False},
                "video": {"width": 320}}
        code, findings, _ = check("no_audio", spec)
        self.assertEqual(code, 0)
        self.assertNotIn("audio.codec", findings)

    def test_err_01_ffmpeg_missing(self):
        d = tmpdir()
        good = media("good")  # generated before FFmpeg is hidden
        old = os.environ.get("AVPROOF_FFMPEG")
        os.environ["AVPROOF_FFMPEG"] = str(d / "no-such-ffmpeg")
        try:
            code, _out, err = run("check", good, "--spec", write_spec(d), "--receipt", d / "r.json")
        finally:
            if old is None:
                del os.environ["AVPROOF_FFMPEG"]
            else:
                os.environ["AVPROOF_FFMPEG"] = old
        self.assertEqual(code, 2)
        self.assertIn("TOOL_NOT_FOUND", err)
        self.assertFalse((d / "r.json").exists())

    def test_receipt_is_deterministic_except_timestamps(self):
        d = tmpdir()
        spec = write_spec(d)
        for name in ("a.json", "b.json"):
            run("check", media("good"), "--spec", spec, "--receipt", d / name)
        a, b = load(d / "a.json"), load(d / "b.json")
        for doc in (a, b):
            doc["predicate"]["run"].pop("startedOn")
            doc["predicate"]["run"].pop("finishedOn")
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
