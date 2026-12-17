# SPDX-License-Identifier: Apache-2.0
"""Regression and adversarial tests for the 0.1.2 corrective cycle (DEF-01..DEF-08).

The independent review of 0.1.1 (2026-12-17) found eight defects. Every test
here is named after the defect it pins (``test_defNN_...``) so the checkpoint
can count them. Media tests need FFmpeg; the rest use the stand-in checkers
in tests/data/stubs.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
import unittest
from pathlib import Path
from unittest import mock

from _support import (DATA, HAVE_FFMPEG, NEED_FFMPEG, ROOT, SPEC, copy_media, load, media, run, run_json,
                      save, tmpdir, write_spec)

import avproof
from avproof import safeio
from avproof.checks import builtin
from avproof.model import Verdict, overall_verdict

QC_STUB = str(DATA / "stubs" / "qc_stub.py")
RC_STUB = str(DATA / "stubs" / "rendercheck_stub.py")
QC_ENTRY = {"checker": "qc-skill", "kind": "video",
            "rules": {"video": {"expected_width": 320, "expected_height": 180, "max_single_black_sec": 2.0}}}
RC_ARGS = ["--target-lufs", "-14", "--max-black", "0.5"]
WORKSPACE = ROOT.parent  # the folder that holds the repository, checkpoints and provenance

AUDIO_SPEC = {
    "avproof_spec": "0.1", "name": "audio-master",
    "container": {"format": ["wav"]},
    "audio": {"required": True, "codec": ["pcm_s16le"], "sample_rate": 48000, "channels": 2},
    "duration": {"value": 3, "tolerance": 0.1},
    "loudness": {"integrated_lufs": {"value": -14, "tolerance": 1}, "true_peak_dbtp_max": -1.0},
    "silence": {"max_duration_s": 0.5, "threshold": -45},
}


def m4a_spec() -> dict:
    s = json.loads(json.dumps(AUDIO_SPEC))
    s["container"] = {"format": ["m4a"]}
    s["audio"]["codec"] = ["aac"]
    return s


def digest(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def findings(receipt: Path) -> dict[tuple[str, str], dict]:
    return {(f["checker"], f["checkId"]): f for f in load(receipt)["predicate"]["findings"]}


def edited(source: Path, mutate) -> Path:
    """Copy of a receipt with ``mutate`` applied and the overall verdict made consistent again.

    Recomputing the verdict is what a careful forger does, so the edit is only
    caught if verify checks the rows themselves (DEF-03).
    """
    doc = load(source)
    mutate(doc)
    doc["predicate"]["verdict"] = overall_verdict(doc["predicate"]["findings"]).value
    p = tmpdir() / "edited.json"
    save(p, doc)
    return p


def reason_codes(res: dict) -> list[str]:
    return [r["code"] for r in res.get("reasons", [])]


class StubCheckers(unittest.TestCase):
    """Base class: a fake media file and the stand-in external checkers."""

    def setUp(self):
        self.d = tmpdir()
        self.media = self.d / "clip.mp4"
        self.media.write_bytes(b"pretend this is a video\n")
        self.before = digest(self.media)
        env = mock.patch.dict(os.environ, {"AVPROOF_QC": QC_STUB, "AVPROOF_RENDERCHECK": RC_STUB,
                                           "AVPROOF_STUB_MODE": "pass"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("AVPROOF_DEBUG", None)
        os.environ.pop("AVPROOF_STUB_LOG", None)

    def ext_spec(self, *entries: dict) -> Path:
        return write_spec(self.d, {"avproof_spec": "0.1", "name": "external-only", "external": list(entries)})

    def check(self, *entries: dict, mode: str = "pass", extra=()) -> tuple[int, dict, Path, Path]:
        os.environ["AVPROOF_STUB_MODE"] = mode
        spec = self.ext_spec(*entries)
        rc = self.d / "r.json"
        code, res = run_json("check", self.media, "--spec", spec, "--receipt", rc, *extra)
        return code, res, spec, rc

    def tearDown(self):
        self.assertEqual(digest(self.media), self.before, "the media must never be modified")


# ----------------------------------------------------------------- DEF-01 audio-only deliverables

@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Def01AudioOnly(unittest.TestCase):
    """0.1.1 required a video stream for every file: audio masters could not pass."""

    def checked(self, fixture: str, spec: dict) -> tuple[int, dict, Path, Path, Path]:
        d = tmpdir()
        m = copy_media(fixture, d)
        sp = write_spec(d, spec)
        rc = d / "r.json"
        code, res = run_json("check", m, "--spec", sp, "--receipt", rc)
        return code, res, m, sp, rc

    def test_def01_wav_master_passes_with_no_video_check(self):
        code, res, *_, rc = self.checked("audio_wav", AUDIO_SPEC)
        self.assertEqual((code, res["verdict"]), (0, "pass"), res)
        f = findings(rc)
        self.assertFalse([cid for (_, cid) in f if cid.startswith("video.")])
        for cid in ("audio.present", "audio.codec", "loudness.integrated", "loudness.true_peak", "detect.silence",
                    "container.format", "duration", "decode.integrity"):
            self.assertEqual(f[(builtin.CHECKER, cid)]["verdict"], "pass", cid)

    def test_def01_m4a_container_matches_its_own_name(self):
        # ffprobe names the MP4 family "mov,mp4,m4a,3gp,3g2,mj2": any listed name must match
        code, res, *_ = self.checked("audio_m4a", m4a_spec())
        self.assertEqual(code, 0, res)

    def test_def01_cover_art_is_not_a_video_track(self):
        code, res, *_, rc = self.checked("audio_with_cover", m4a_spec())
        self.assertEqual(code, 0, res)
        self.assertNotIn((builtin.CHECKER, "video.present"), findings(rc))

    def test_def01_cover_art_does_not_satisfy_a_video_requirement(self):
        spec = m4a_spec()
        spec["video"] = {"codec": ["h264"]}
        code, res, *_, rc = self.checked("audio_with_cover", spec)
        self.assertEqual(code, 1, res)
        self.assertEqual(findings(rc)[(builtin.CHECKER, "video.present")]["verdict"], "fail")

    def test_def01_video_spec_still_rejects_an_audio_file(self):
        # no false pass: an audio file never satisfies a video deliverable
        code, res, *_, rc = self.checked("audio_wav", SPEC)
        self.assertEqual(code, 1, res)
        self.assertEqual(findings(rc)[(builtin.CHECKER, "video.present")]["verdict"], "fail")

    def test_def01_audio_receipt_verifies_and_rechecks(self):
        code, _, m, sp, rc = self.checked("audio_wav", AUDIO_SPEC)
        self.assertEqual(code, 0)
        code, res = run_json("verify", m, "--spec", sp, "--receipt", rc, "--recheck")
        self.assertEqual((code, res["conformity"]), (0, "pass"), res)
        self.assertTrue(res["authenticity"].startswith("re-measured"), res)
        code, res = run_json("gate", m, "--spec", sp, "--receipt", rc, "--recheck")
        self.assertEqual((code, res["decision"]), (0, "accepted"), res)


# ----------------------------------------------------------------- DEF-02 inconclusive measurements

@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Def02SilentMedia(unittest.TestCase):
    def test_def02_silence_has_no_integrated_loudness(self):
        d = tmpdir()
        m = copy_media("silent_audio", d)
        sp = write_spec(d, AUDIO_SPEC)
        rc = d / "r.json"
        code, res = run_json("check", m, "--spec", sp, "--receipt", rc)
        self.assertEqual((code, res["verdict"]), (2, "error"), res)
        f = findings(rc)
        loud = f[(builtin.CHECKER, "loudness.integrated")]
        self.assertEqual(loud["verdict"], "error")
        self.assertTrue(loud["message"].startswith(builtin.INCONCLUSIVE), loud)
        # digital silence has a defined true peak (-inf), so that row is not inconclusive
        self.assertEqual(f[(builtin.CHECKER, "loudness.true_peak")]["verdict"], "pass")
        self.assertEqual(run("verify", m, "--spec", sp, "--receipt", rc)[0], 2)

    def test_def02_inconclusive_result_cannot_be_waived(self):
        d = tmpdir()
        m = copy_media("silent_audio", d)
        sp = write_spec(d, AUDIO_SPEC)
        w = d / "waivers.yaml"
        w.write_text('avproof_waivers: "0.1"\nwaivers:\n'
                     '  - id: W-1\n    check: detect.silence\n    reason: "silence is the point"\n    approved_by: "lead"\n'
                     '  - id: W-2\n    check: loudness.integrated\n    reason: "try to waive"\n    approved_by: "lead"\n',
                     encoding="utf-8")
        rc = d / "r.json"
        code, res = run_json("check", m, "--spec", sp, "--waivers", w, "--receipt", rc)
        self.assertEqual(code, 2, res)
        self.assertNotEqual(res.get("verdict"), "waived")
        if rc.exists():
            loud = findings(rc)[(builtin.CHECKER, "loudness.integrated")]
            self.assertEqual((loud["verdict"], loud.get("waiver")), ("error", None))


class Def02Evaluate(unittest.TestCase):
    """A missing, null or non-finite measurement is an error, never a pass or a fail."""

    CASES = [("duration", "seconds"), ("video.fps", "fps"), ("video.pts_jitter", "maxPtsJitterS"),
             ("loudness.integrated", "lufs"), ("loudness.true_peak", "dbtp"), ("sync.av_duration", "diffS"),
             ("video.width", "width"), ("audio.sample_rate", "sampleRate"), ("audio.channels", "channels"),
             ("container.format", "formatName")]

    def test_def02_missing_or_non_finite_measurements_are_errors(self):
        for cid, field in self.CASES:
            for measured in ({}, {field: None}, {field: math.nan}, {field: math.inf}, {field: -math.inf}):
                with self.subTest(check=cid, measured=measured):
                    f = builtin.evaluate(cid, measured, SPEC)
                    self.assertEqual(f.verdict, Verdict.ERROR, f.message)

    def test_def02_decode_without_counts_is_an_error(self):
        for measured in ({}, {"errorCount": None, "exitCode": 0}, {"errorCount": 0, "exitCode": None},
                         {"errorCount": True, "exitCode": 0}):
            self.assertEqual(builtin.evaluate("decode.integrity", measured, SPEC).verdict, Verdict.ERROR, measured)

    def test_def02_presence_unknown_is_an_error(self):
        for cid in ("video.present", "audio.present"):
            self.assertEqual(builtin.evaluate(cid, {"present": None}, SPEC).verdict, Verdict.ERROR, cid)

    def test_def02_loudness_at_the_absolute_gate_is_inconclusive(self):
        for lufs in (-70.0, -70.5, -120.0):
            f = builtin.evaluate("loudness.integrated", {"lufs": lufs}, SPEC)
            self.assertEqual(f.verdict, Verdict.ERROR, lufs)
            self.assertTrue(f.message.startswith(builtin.INCONCLUSIVE))
        self.assertEqual(builtin.evaluate("loudness.integrated", {"lufs": -14.2}, SPEC).verdict, Verdict.PASS)
        self.assertEqual(builtin.evaluate("loudness.integrated", {"lufs": -60.0}, SPEC).verdict, Verdict.FAIL)

    def test_def02_single_timestamp_has_no_jitter(self):
        self.assertIsNone(builtin._jitter([0.0], 24.0))
        self.assertIsNone(builtin._jitter([], 24.0))
        self.assertIsNone(builtin._jitter([0.0, 0.04], None))
        self.assertEqual(builtin._jitter([0.0, 1 / 24, 2 / 24], 24.0), 0.0)

    def test_def02_detector_with_unusable_segments_is_an_error(self):
        spec = dict(SPEC)
        for measured in ({"segments": [[math.nan, 1.0]], "mediaDurationS": 3.0},
                         {"segments": [[0.0, None]], "mediaDurationS": None},
                         {"segments": [[0.0]], "mediaDurationS": 3.0},
                         {"segments": None, "mediaDurationS": 3.0}):
            self.assertEqual(builtin.evaluate("detect.black", measured, spec).verdict, Verdict.ERROR, measured)

    def test_def02_garbage_never_passes(self):
        for cid in builtin.EVALUATORS:
            for measured in ({}, {"x": "y"}):
                with self.subTest(check=cid, measured=measured):
                    self.assertNotEqual(builtin.evaluate(cid, measured, SPEC).verdict, Verdict.PASS)


# ----------------------------------------------------------------- DEF-03 tampered receipts

class Def03ExternalRows(StubCheckers):
    """In 0.1.1 an edited external row passed verify, recheck and gate."""

    def assert_rejected(self, rc: Path, spec: Path, *codes: str):
        for cmd in ("verify", "gate"):
            code, res = run_json(cmd, self.media, "--spec", spec, "--receipt", rc)
            self.assertEqual(code, 4, (cmd, res))
            self.assertTrue(set(codes) & set(reason_codes(res)), (cmd, res))

    def test_def03_strict_rendercheck_skip_downgraded_to_advisory(self):
        # homologation ADV1: a required (strict) skip relabelled advisory to turn "error" into "pass"
        code, _, spec, rc = self.check({"checker": "rendercheck", "args": [*RC_ARGS, "--strict"]})
        pace = findings(rc)[("rendercheck", "pace")]
        self.assertEqual((pace["verdict"], pace["severity"]), ("error", "required"))
        self.assertEqual(code, 2)

        def downgrade(doc):
            for f in doc["predicate"]["findings"]:
                if f["checkId"] == "pace":
                    f["severity"] = "advisory"
        forged = edited(rc, downgrade)
        self.assertEqual(load(forged)["predicate"]["verdict"], "pass")
        self.assert_rejected(forged, spec, "SEVERITY_INCONSISTENT")

    def test_def03_qc_fail_relabelled_as_advisory_not_measured(self):
        # homologation ADV2: a FAIL rewritten as an advisory "not measured" error
        code, _, spec, rc = self.check(QC_ENTRY, mode="fail")
        self.assertEqual(code, 1)

        def relabel(doc):
            for f in doc["predicate"]["findings"]:
                if f["checker"] == "qc-skill" and f["verdict"] == "fail":
                    f.update(verdict="error", severity="advisory", message="not measured: skipped")
        self.assert_rejected(edited(rc, relabel), spec, "SEVERITY_INCONSISTENT", "FINDING_INCONSISTENT")

    def test_def03_any_severity_change_is_rejected(self):
        _, _, spec, rc = self.check(QC_ENTRY)

        def advisory(doc):
            for f in doc["predicate"]["findings"]:
                if f["checker"] == "qc-skill":
                    f["severity"] = "advisory"
        self.assert_rejected(edited(rc, advisory), spec, "SEVERITY_INCONSISTENT", "REQUIRED_CHECK_MISSING")

    def test_def03_imported_pass_cannot_become_bound(self):
        _, _, spec, rc = self.check(QC_ENTRY)

        def builtin_claim(doc):
            for c in doc["predicate"]["checkers"]:
                if c["name"] == "qc-skill":
                    c["provenance"]["method"] = "builtin"
        self.assert_rejected(edited(rc, builtin_claim), spec, "PROVENANCE_INCONSISTENT")

    def test_def03_rows_of_a_listed_checker_removed(self):
        _, _, spec, rc = self.check(QC_ENTRY)

        def drop(doc):
            doc["predicate"]["findings"] = [f for f in doc["predicate"]["findings"] if f["checker"] != "qc-skill"]
        self.assert_rejected(edited(rc, drop), spec, "FINDING_MISSING", "REQUIRED_CHECK_MISSING")

    def test_def03_forged_pass_is_caught_by_recheck(self):
        code, _, spec, rc = self.check(QC_ENTRY, mode="fail")
        self.assertEqual(code, 1)

        def forge(doc):
            for f in doc["predicate"]["findings"]:
                if f["checker"] == "qc-skill" and f["verdict"] == "fail":
                    f.update(verdict="pass", message="qc-skill PASS")
                    for k in ("findingCodes", "finding_codes"):
                        if k in f:
                            f[k] = []
        forged = edited(rc, forge)
        # A complete forgery in the adapter's own words: without --recheck (or a
        # signature) an unsigned receipt cannot tell it apart. Documented limit.
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", forged)
        self.assertEqual((code, res["authenticity"]), (0, "not established (unsigned receipt)"), res)
        # --recheck runs qc-skill again (still failing) and refuses the receipt
        os.environ["AVPROOF_STUB_MODE"] = "fail"
        for cmd in ("verify", "gate"):
            code, res = run_json(cmd, self.media, "--spec", spec, "--receipt", forged, "--recheck")
            self.assertEqual(code, 4, (cmd, res))
            self.assertIn("RECHECK_MISMATCH", reason_codes(res))

    def test_def03_honest_receipt_survives_recheck(self):
        _, _, spec, rc = self.check(QC_ENTRY, RC_ENTRY)
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc, "--recheck")
        self.assertEqual(code, 0, res)
        self.assertIn("qc-skill re-executed with the same result", res["authenticity"])
        self.assertIn("rendercheck re-executed with the same result", res["authenticity"])

    def test_def03_recheck_without_the_tool_warns_and_says_so(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        os.environ["AVPROOF_QC"] = str(self.d / "missing" / "qc")
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc, "--recheck")
        self.assertEqual(code, 0, res)
        self.assertIn("not re-executed: qc-skill (not installed here)", res["authenticity"])
        self.assertFalse(res["authenticity"].startswith("re-measured"))
        self.assertTrue(any("could not be re-executed" in w for w in res["warnings"]), res)


RC_ENTRY = {"checker": "rendercheck", "args": RC_ARGS}


@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Def03BuiltinRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tmpdir()
        cls.spec = write_spec(cls.d)
        cls.good = copy_media("good", cls.d)
        cls.good_rc = cls.d / "good.json"
        assert run("check", cls.good, "--spec", cls.spec, "--receipt", cls.good_rc)[0] == 0
        bd = tmpdir()
        cls.bad = copy_media("black_frame", bd)
        cls.bad_rc = bd / "bad.json"
        assert run("check", cls.bad, "--spec", cls.spec, "--receipt", cls.bad_rc)[0] == 1

    def assert_invalid(self, m: Path, rc: Path, code_name: str):
        code, res = run_json("verify", m, "--spec", self.spec, "--receipt", rc)
        self.assertEqual(code, 4, res)
        self.assertIn(code_name, reason_codes(res))

    def test_def03_builtin_failure_downgraded_to_advisory(self):
        def advisory(doc):
            for f in doc["predicate"]["findings"]:
                if f["checkId"] == "detect.black":
                    f["severity"] = "advisory"
        self.assert_invalid(self.bad, edited(self.bad_rc, advisory), "FINDING_INCONSISTENT")

    def test_def03_builtin_measurement_removed_but_pass_kept(self):
        def blank(doc):
            for f in doc["predicate"]["findings"]:
                if f["checkId"] == "loudness.integrated":
                    f["measured"]["lufs"] = None
        self.assert_invalid(self.good, edited(self.good_rc, blank), "FINDING_INCONSISTENT")

    def test_def03_builtin_fail_rewritten_as_pass(self):
        def flip(doc):
            for f in doc["predicate"]["findings"]:
                if f["checkId"] == "detect.black":
                    f["verdict"] = "pass"
        self.assert_invalid(self.bad, edited(self.bad_rc, flip), "FINDING_INCONSISTENT")

    def test_def03_builtin_check_dropped(self):
        def drop(doc):
            doc["predicate"]["findings"] = [f for f in doc["predicate"]["findings"]
                                            if f["checkId"] != "loudness.true_peak"]
        self.assert_invalid(self.good, edited(self.good_rc, drop), "REQUIRED_CHECK_MISSING")


# ----------------------------------------------------------------- DEF-04 errors, outputs, inputs

class Def04Outputs(StubCheckers):
    def refused(self, receipt, code="OUTPUT_PATH_INVALID", *, cmd="check"):
        spec = self.ext_spec(QC_ENTRY)
        if cmd == "check":
            rc, res = run_json("check", self.media, "--spec", spec, "--receipt", receipt)
        else:
            dummy = self.d / "existing-receipt.json"
            dummy.write_text("{}", encoding="utf-8")
            rc, res = run_json("gate", self.media, "--spec", spec, "--receipt", dummy, "--decision-out", receipt)
        self.assertEqual(rc, 2, res)
        self.assertEqual(res["error"]["code"], code, res)
        self.assertEqual(res["exitCode"], 2)

    def test_def04_nul_in_the_output_name(self):
        self.refused(str(self.d / "r\x00.json"))

    def test_def04_reserved_device_names_everywhere(self):
        for name in ("CON", "nul.json", "Aux.txt", "COM1.json", "lpt9", "CONOUT$"):
            with self.subTest(name=name):
                self.refused(self.d / name)
        self.refused(self.d / "NUL.json", cmd="gate")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_def04_alternate_data_stream_and_trailing_dot(self):
        self.refused(str(self.d / "r.json") + ":hidden")
        self.refused(str(self.d / "r.json") + ".")
        self.refused(str(self.d / "r.json") + " ")
        self.refused("\\\\.\\" + "PhysicalDrive0", cmd="gate")
        self.assertEqual(sorted(p.name for p in self.d.iterdir()), ["clip.mp4", "existing-receipt.json", "spec.json"])

    def test_def04_read_only_receipt_is_not_overwritten(self):
        rc = self.d / "locked.json"
        rc.write_text("keep me", encoding="utf-8")
        os.chmod(rc, stat.S_IREAD)
        self.addCleanup(os.chmod, rc, stat.S_IREAD | stat.S_IWRITE)
        if os.access(rc, os.W_OK):
            self.skipTest("read-only files are writable here (administrator)")
        self.refused(rc, "OUTPUT_NOT_WRITABLE")
        self.assertEqual(rc.read_text(encoding="utf-8"), "keep me")

    def test_def04_unwritable_destination_is_an_error_not_a_traceback(self):
        spec = self.ext_spec(QC_ENTRY)
        rc = self.d / "r.json"
        with mock.patch("avproof.safeio.os.replace", side_effect=PermissionError(13, "Access is denied")):
            code, res = run_json("check", self.media, "--spec", spec, "--receipt", rc)
        self.assertEqual((code, res["error"]["code"]), (2, "OUTPUT_WRITE_FAILED"), res)
        self.assertFalse(rc.exists())
        self.assertFalse([p for p in self.d.iterdir() if p.name.endswith(".tmp")], "temporary file left behind")

    def test_def04_path_rules_on_both_systems(self):
        problem = safeio.output_path_problem
        for name in ("CON", "con.json", "nul", "COM3.txt", "PRN. ", "LPT1"):
            self.assertIsNotNone(problem(Path(name), windows=False), name)
            self.assertIsNotNone(problem(Path(name), windows=True), name)
        self.assertIsNotNone(problem(Path("a.json:ads"), windows=True))
        self.assertIsNone(problem(Path("a:b.json"), windows=False))       # a legal POSIX name
        self.assertIsNotNone(problem(Path("x.json."), windows=True))
        self.assertIsNone(problem(Path("console.json"), windows=True))     # only the exact names
        self.assertIsNone(problem(Path("receipt.json"), windows=True))


class Def04Inputs(StubCheckers):
    def spec_error(self, name: str, text: str, code: str):
        p = self.d / name
        p.write_text(text, encoding="utf-8")
        for cmd in ("check", "verify", "gate"):
            extra = () if cmd == "check" else ("--receipt", str(self.d / "none.json"))
            rc, res = run_json(cmd, self.media, "--spec", p, *extra)
            self.assertEqual((rc, res["error"]["code"]), (2, code), (cmd, res))

    def test_def04_json_spec_with_nan_or_infinity(self):
        self.spec_error("s.json", '{"avproof_spec": "0.1", "name": "x", "duration": {"value": NaN}}', "SPEC_INVALID")
        self.spec_error("s.json", '{"avproof_spec": "0.1", "name": "x", "duration": {"value": Infinity}}',
                        "SPEC_INVALID")

    def test_def04_yaml_spec_with_inf_or_nan(self):
        self.spec_error("s.yaml", 'avproof_spec: "0.1"\nname: x\nduration:\n  value: .inf\n', "SPEC_INVALID")
        self.spec_error("s.yaml", 'avproof_spec: "0.1"\nname: x\nduration:\n  value: .nan\n', "SPEC_INVALID")

    def test_def04_yaml_key_that_is_not_text(self):
        self.spec_error("s.yaml", 'avproof_spec: "0.1"\n? [a, b]\n: 1\n', "SPEC_UNREADABLE")
        self.spec_error("s.yaml", 'avproof_spec: "0.1"\n? {a: 1}\n: 1\n', "SPEC_UNREADABLE")
        self.spec_error("s.yaml", 'avproof_spec: "0.1"\n1: x\n', "SPEC_UNREADABLE")

    def test_def04_invalid_or_hostile_yaml(self):
        self.spec_error("s.yaml", "avproof_spec: [\n", "SPEC_UNREADABLE")
        self.spec_error("s.yaml", "a: &x [1]\nb: *x\n", "SPEC_UNREADABLE")
        self.spec_error("s.yaml", "d: 2026-02-30\n", "SPEC_UNREADABLE")

    def test_def04_nesting_too_deep(self):
        self.spec_error("s.json", "[" * 40 + "]" * 40, "SPEC_UNREADABLE")
        self.spec_error("s.json", "[" * 100000 + "]" * 100000, "SPEC_UNREADABLE")
        self.spec_error("s.yaml", "a: " + "[" * 40 + "]" * 40 + "\n", "SPEC_UNREADABLE")

    def test_def04_receipt_nesting_too_deep(self):
        _spec = self.ext_spec(QC_ENTRY)
        rc = self.d / "deep.json"
        rc.write_text('{"a": ' + "[" * 5000 + "]" * 5000 + "}", encoding="utf-8")
        code, res = run_json("verify", self.media, "--spec", _spec, "--receipt", rc)
        self.assertIn(code, (2, 4), res)
        self.assertNotIn("INTERNAL_ERROR", json.dumps(res))


class Def04JsonContract(StubCheckers):
    """With --json, stdout is exactly one JSON document and the exit code is 2 on any crash."""

    def crash(self, exc: BaseException, expected: str):
        spec = self.ext_spec(QC_ENTRY)
        for cmd, target in (("check", "avproof.cli.cmd_check"), ("verify", "avproof.cli.cmd_verify"),
                            ("gate", "avproof.cli.cmd_gate")):
            extra = () if cmd == "check" else ("--receipt", str(self.d / "r.json"))
            with mock.patch(target, side_effect=exc):
                code, out, err = run(cmd, self.media, "--spec", spec, *extra, "--json")
            self.assertEqual(code, 2, (cmd, out, err))
            doc = json.loads(out)
            self.assertEqual(doc["error"]["code"], expected)
            self.assertEqual(doc["exitCode"], 2)
            self.assertNotIn("Traceback", out + err)

    def test_def04_unexpected_exception_keeps_the_json_contract(self):
        self.crash(RuntimeError("boom"), "INTERNAL_ERROR")

    def test_def04_os_error_keeps_the_json_contract(self):
        self.crash(PermissionError(13, "Access is denied", "x.json"), "IO_ERROR")

    def test_def04_debug_switch_shows_the_traceback(self):
        spec = self.ext_spec(QC_ENTRY)
        with mock.patch.dict(os.environ, {"AVPROOF_DEBUG": "1"}), \
                mock.patch("avproof.cli.cmd_check", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                run("check", self.media, "--spec", spec)

    def test_def04_gate_writes_one_document_when_the_record_cannot_be_written(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        out = self.d / "decision.json"
        with mock.patch("avproof.safeio.os.replace", side_effect=PermissionError(13, "Access is denied")):
            code, stdout, _ = run("gate", self.media, "--spec", spec, "--receipt", rc, "--decision-out", out,
                                  "--json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["error"]["code"], "OUTPUT_WRITE_FAILED")
        self.assertFalse(out.exists())


# ----------------------------------------------------------------- DEF-05 checker warnings

class Def05Warnings(StubCheckers):
    WHERE = "video.black_frames_within_tolerance"

    def test_def05_warning_in_check_json_and_text(self):
        code, res, spec, rc = self.check(QC_ENTRY, mode="warn")
        self.assertEqual(code, 0, res)
        self.assertEqual([(w["checker"], w["checkId"]) for w in res["warnings"]], [("qc-skill", self.WHERE)])
        code, out, _ = run("check", self.media, "--spec", spec, "--receipt", self.d / "r2.json")
        self.assertEqual(code, 0)
        self.assertRegex(out, rf"WARN\s+qc-skill:{re.escape(self.WHERE)}")

    def test_def05_warning_in_verify_and_gate(self):
        _, _, spec, rc = self.check(QC_ENTRY, mode="warn")
        for cmd in ("verify", "gate"):
            code, res = run_json(cmd, self.media, "--spec", spec, "--receipt", rc)
            self.assertEqual(code, 0, res)
            self.assertTrue(any(self.WHERE in w for w in res["warnings"]), (cmd, res))
            code, out, _ = run(cmd, self.media, "--spec", spec, "--receipt", rc)
            self.assertIn("warning: qc-skill:" + self.WHERE, out)

    def test_def05_no_warning_without_one(self):
        code, res, spec, rc = self.check(QC_ENTRY)
        self.assertEqual((code, res["warnings"]), (0, []))
        self.assertEqual(run_json("verify", self.media, "--spec", spec, "--receipt", rc)[1]["warnings"], [])


# ----------------------------------------------------------------- DEF-06 version references

def _first(pattern: str, text: str) -> str:
    m = re.search(pattern, text, re.M)
    if not m:
        raise AssertionError(f"pattern not found: {pattern}")
    return m.group(1)


class Def06Versions(unittest.TestCase):
    def read(self, rel: str) -> str:
        p = ROOT / rel
        if not p.is_file():
            self.skipTest("repository files not present (installed package)")
        return p.read_text(encoding="utf-8")

    def test_def06_one_version_everywhere(self):
        v = avproof.__version__
        self.assertEqual(_first(r'^version\s*=\s*"([^"]+)"', self.read("pyproject.toml")), v)
        self.assertEqual(_first(r"^(?:>\s*)?Status:\s*\**\s*([0-9][0-9.]*)", self.read("README.md")), v)
        self.assertEqual(_first(r"^(?:>\s*)?Situação:\s*\**\s*([0-9][0-9.]*)",
                                self.read("docs/pt-BR/README.md")), v)
        self.assertEqual(_first(r"^## \[([^\]]+)\]", self.read("CHANGELOG.md")), v)

    def test_def06_cli_reports_the_version(self):
        code, out, _ = run("--version")
        self.assertEqual((code, out.strip()), (0, f"avproof {avproof.__version__}"))
        self.assertEqual(avproof.__version__, "0.1.4")  # 0.1.3 and 0.1.4: version bump


# ----------------------------------------------------------------- DEF-07 portable checkpoints

DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/][A-Za-z]")


class Def07Portability(unittest.TestCase):
    def workspace_file(self, rel: str) -> Path:
        p = WORKSPACE / rel
        if not p.is_file():
            self.skipTest("workspace files not present (repository or package only)")
        return p

    def test_def07_checkpoint_has_no_machine_paths(self):
        text = self.workspace_file("checkpoints/verify_0_1_2.py").read_text(encoding="utf-8")
        self.assertFalse(DRIVE_PATH.findall(text), "absolute drive paths in the checkpoint")
        for opt in ("--python", "--ext-bin", "--history", "--originals-root", "--write-manifest"):
            self.assertIn(opt, text)

    def test_def07_originals_baseline_is_relative(self):
        doc = json.loads(self.workspace_file("provenance/originals_baseline.json").read_text(encoding="utf-8"))
        self.assertTrue(doc["files"])
        for f in doc["files"]:
            self.assertNotIn("path", f)
            self.assertTrue(f["root"] and f["relative"])
            self.assertFalse(Path(f["relative"]).is_absolute() or DRIVE_PATH.search(f["relative"]), f)
            self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$")

    def test_def07_checkpoint_runs_from_any_folder(self):
        import subprocess
        import sys
        script = self.workspace_file("checkpoints/verify_0_1_2.py")
        r = subprocess.run([sys.executable, "-I", str(script), "--help"], cwd=str(tmpdir()),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--originals-root", r.stdout)


# ----------------------------------------------------------------- DEF-08 packaging, CI, Action

class Def08Packaging(unittest.TestCase):
    def read(self, base: Path, rel: str) -> str:
        p = base / rel
        if not p.is_file():
            self.skipTest("workspace files not present (repository or package only)")
        return p.read_text(encoding="utf-8")

    def test_def08_build_backend_floor_allows_no_isolation(self):
        text = self.read(ROOT, "pyproject.toml")
        req = _first(r'^requires\s*=\s*\[([^\]]*)\]', text)
        self.assertRegex(req, r'"setuptools>=(\d+(?:\.\d+)?)"')
        floor = tuple(int(x) for x in re.search(r"setuptools>=(\d+(?:\.\d+)?)", req).group(1).split("."))
        # 77 is the first setuptools that reads PEP 639 license fields. 0.1.3 decided 84.1, the first
        # release with no OSV advisory (it also requires Python >=3.10, like avproof): see CHANGELOG.
        self.assertEqual(floor, (84, 1))
        self.assertRegex(text, r'(?m)^license\s*=\s*"Apache-2\.0"')

    def test_def08_pinned_build_and_checker_requirements(self):
        build = self.read(WORKSPACE, "requirements-build.txt")
        for pkg in ("setuptools==", "build==", "packaging==", "pyproject_hooks=="):
            self.assertIn(pkg, build)
        pins = [ln for ln in build.splitlines() if ln and not ln.startswith("#") and "==" in ln]
        self.assertTrue(pins and all("--hash=sha256:" in ln for ln in pins), pins)
        ext = self.read(WORKSPACE, "requirements-ext-win.txt")
        m = re.search(r"third_party/wheels/(qc_skill-1\.4\.5-py3-none-any\.whl)\s+--hash=sha256:([0-9a-f]{64})", ext)
        self.assertIsNotNone(m, "the qc-skill wheel must be bundled and pinned")
        wheel = WORKSPACE / "third_party" / "wheels" / m.group(1)
        self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(), m.group(2))

    def test_def08_action_declares_every_cli_option(self):
        import yaml
        action = yaml.safe_load(self.read(ROOT, "action.yml"))
        for name in ("media", "spec", "receipt", "command", "waivers", "import", "accept-waivers-from",
                     "require-checker", "recheck", "decision-out", "json"):
            self.assertIn(name, action["inputs"])
        for name in ("exit-code", "receipt", "decision", "result-json"):
            self.assertIn(name, action["outputs"])
        run_step = next(s for s in action["runs"]["steps"] if s.get("id") == "run")
        self.assertNotIn("${{", run_step["run"], "inputs must reach the script through env only")

    def test_def08_ci_builds_without_isolation_and_runs_the_action(self):
        import yaml
        ci = yaml.safe_load(self.read(ROOT, ".github/workflows/ci.yml"))
        text = json.dumps(ci)
        self.assertIn("build --no-isolation", text)
        self.assertIn("setuptools==84.1.0", text)  # 0.1.3: the declared floor (was 77.0.3)
        self.assertTrue(any(s.get("uses") == "./" for job in ci["jobs"].values() for s in job.get("steps", [])))
