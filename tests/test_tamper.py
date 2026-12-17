# SPDX-License-Identifier: Apache-2.0
"""Tamper suite (F3, ADR-0004). Every case must fail closed with exit 4 and a
specific reason code, except the two documented limits of unsigned receipts
(ADR-0001), which are asserted as such so the limit can never silently change.
"""

from __future__ import annotations

import copy
import json
import shutil
import unittest

from _support import (HAVE_FFMPEG, NEED_FFMPEG, SPEC, copy_media, load, media, run, run_json, save,
                      tmpdir, write_spec)

from avproof.receipt import sha256_file


@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Tamper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tmpdir()
        cls.spec = write_spec(cls.d)
        cls.good = copy_media("good", cls.d)
        cls.good_receipt = cls.d / "good.json"
        assert run("check", cls.good, "--spec", cls.spec, "--receipt", cls.good_receipt)[0] == 0
        bd = tmpdir()
        cls.bad = copy_media("black_frame", bd)
        cls.bad_receipt = bd / "bad.json"
        assert run("check", cls.bad, "--spec", cls.spec, "--receipt", cls.bad_receipt)[0] == 1

    # helpers ------------------------------------------------------------
    def verify(self, media_path, receipt, spec=None, *extra):
        return run_json("verify", media_path, "--spec", spec or self.spec, "--receipt", receipt, *extra)

    def assert_invalid(self, code_name, media_path, receipt, spec=None, *extra):
        code, out = self.verify(media_path, receipt, spec, *extra)
        self.assertEqual(code, 4, out)
        self.assertFalse(out["valid"])
        self.assertIn(code_name, [r["code"] for r in out["reasons"]], out)

    def edited(self, source, mutate):
        doc = load(source)
        mutate(doc)
        p = tmpdir() / "edited.json"
        save(p, doc)
        return p

    # baseline -------------------------------------------------------------
    def test_baseline_valid(self):
        code, out = self.verify(self.good, self.good_receipt)
        self.assertEqual((code, out["conformity"]), (0, "pass"))
        self.assertEqual(out["authenticity"], "not established (unsigned receipt)")
        code, out = self.verify(self.bad, self.bad_receipt)
        self.assertEqual((code, out["conformity"]), (1, "fail"))

    # media ----------------------------------------------------------------
    def test_tam_01_one_byte_of_video_changed(self):
        d = tmpdir()
        m = d / "good.mp4"
        data = bytearray(self.good.read_bytes())
        data[len(data) // 2] ^= 0x01
        m.write_bytes(bytes(data))
        self.assert_invalid("SUBJECT_DIGEST_MISMATCH", m, self.good_receipt)

    def test_tam_02_video_replaced_by_another_valid_file(self):
        self.assert_invalid("SUBJECT_DIGEST_MISMATCH", media("other_good"), self.good_receipt)

    def test_tam_02b_previous_render_with_same_name(self):
        d = tmpdir()
        old = d / "good.mp4"
        shutil.copyfile(media("other_good"), old)
        self.assert_invalid("SUBJECT_DIGEST_MISMATCH", self.good, self._receipt_for(old))

    def _receipt_for(self, m):
        r = m.with_suffix(".json")
        run("check", m, "--spec", self.spec, "--receipt", r)
        return r

    def test_tam_receipt_of_another_file(self):
        self.assert_invalid("SUBJECT_DIGEST_MISMATCH", self.good, self.bad_receipt)

    # spec -----------------------------------------------------------------
    def test_tam_03_spec_edited(self):
        loose = copy.deepcopy(SPEC)
        loose["loudness"]["integrated_lufs"]["tolerance"] = 30
        self.assert_invalid("SPEC_DIGEST_MISMATCH", self.good, self.good_receipt,
                            write_spec(tmpdir(), loose))

    def test_tam_04_different_valid_spec(self):
        other = {"avproof_spec": "0.1", "name": "lenient", "video": {"width": 320}}
        self.assert_invalid("SPEC_DIGEST_MISMATCH", self.good, self.good_receipt, write_spec(tmpdir(), other))

    def test_tam_04b_same_spec_reformatted_is_a_different_spec(self):
        p = tmpdir() / "spec.json"
        p.write_text(json.dumps(SPEC), encoding="utf-8")  # same content, other bytes
        self.assert_invalid("SPEC_DIGEST_MISMATCH", self.good, self.good_receipt, p)

    # receipt content --------------------------------------------------------
    def test_tam_05_overall_verdict_fail_to_pass(self):
        r = self.edited(self.bad_receipt, lambda d: d["predicate"].update(verdict="pass"))
        self.assert_invalid("VERDICT_INCONSISTENT", self.bad, r)

    def test_tam_05b_finding_and_verdict_fail_to_pass(self):
        def mutate(d):
            for f in d["predicate"]["findings"]:
                f["verdict"] = "pass"
            d["predicate"]["verdict"] = "pass"
        self.assert_invalid("FINDING_INCONSISTENT", self.bad, self.edited(self.bad_receipt, mutate))

    def test_tam_06_failing_finding_deleted(self):
        def mutate(d):
            d["predicate"]["findings"] = [f for f in d["predicate"]["findings"] if f["verdict"] == "pass"]
            d["predicate"]["verdict"] = "pass"
        self.assert_invalid("REQUIRED_CHECK_MISSING", self.bad, self.edited(self.bad_receipt, mutate))

    def test_tam_06b_allowlist_invented_in_receipt(self):
        def mutate(d):
            for f in d["predicate"]["findings"]:
                if f["checkId"] == "detect.black":
                    f["verdict"] = "pass"
                    f["allowlisted"] = [{"range": ["1.500", "1.542"], "reason": "not in the spec"}]
            d["predicate"]["verdict"] = "pass"
        self.assert_invalid("FINDING_INCONSISTENT", self.bad, self.edited(self.bad_receipt, mutate))

    def test_tam_06c_spec_threshold_copied_into_expected(self):
        def mutate(d):
            for f in d["predicate"]["findings"]:
                if f["checkId"] == "detect.black":
                    f["expected"] = {"maxDurationS": 1.0}
        self.assert_invalid("FINDING_INCONSISTENT", self.bad, self.edited(self.bad_receipt, mutate))

    def test_tam_06d_extra_check_not_in_spec(self):
        def mutate(d):
            d["predicate"]["findings"].append({"checkId": "video.hdr", "checker": "avproof-builtin",
                                               "verdict": "pass", "severity": "required", "message": ""})
        self.assert_invalid("UNEXPECTED_CHECK", self.good, self.edited(self.good_receipt, mutate))

    def test_tam_06e_required_finding_made_advisory(self):
        def mutate(d):
            for f in d["predicate"]["findings"]:
                if f["checkId"] == "detect.black":
                    f["severity"] = "advisory"
            d["predicate"]["verdict"] = "pass"
        self.assert_invalid("FINDING_INCONSISTENT", self.bad, self.edited(self.bad_receipt, mutate))

    def test_tam_07_limit_forged_measurements_need_recheck(self):
        """Documented limit: an unsigned receipt with forged measurements AND verdicts is
        internally consistent. verify says authenticity is not established; --recheck catches it."""
        def mutate(d):
            for f in d["predicate"]["findings"]:
                if f["checkId"] == "detect.black":
                    f["measured"]["segments"] = []
                    f["verdict"], f["message"] = "pass", "no segment over 0.04 s"
            d["predicate"]["verdict"] = "pass"
        forged = self.edited(self.bad_receipt, mutate)
        code, out = self.verify(self.bad, forged)
        self.assertEqual((code, out["authenticity"]), (0, "not established (unsigned receipt)"))
        self.assert_invalid("RECHECK_MISMATCH", self.bad, forged, None, "--recheck")

    def test_tam_07b_limit_subject_digest_rewritten_for_altered_file(self):
        """Documented limit: whoever holds the file can rewrite an unsigned receipt's digest.
        Integrity then holds for the new bytes, and authenticity stays 'not established'."""
        d = tmpdir()
        m = d / "good.mp4"
        data = bytearray(self.good.read_bytes())
        data[-100] ^= 0x01
        m.write_bytes(bytes(data))
        r = self.edited(self.good_receipt, lambda doc: doc["subject"][0]["digest"].update(sha256=sha256_file(m)))
        code, out = self.verify(m, r)
        self.assertEqual(out["authenticity"], "not established (unsigned receipt)")
        self.assertIn(code, (0, 1, 2))

    # type, schema, version ----------------------------------------------
    def test_tam_08_wrong_statement_type(self):
        self.assert_invalid("STATEMENT_TYPE_UNSUPPORTED", self.good,
                            self.edited(self.good_receipt, lambda d: d.update(_type="https://in-toto.io/Statement/v0.1")))

    def test_tam_08b_unknown_predicate_type(self):
        self.assert_invalid("PREDICATE_TYPE_UNSUPPORTED", self.good,
                            self.edited(self.good_receipt, lambda d: d.update(predicateType="https://example.org/qc/v9")))

    def test_tam_09_predicate_missing_field(self):
        self.assert_invalid("PREDICATE_INVALID", self.good,
                            self.edited(self.good_receipt, lambda d: d["predicate"].pop("spec")))

    def test_tam_09b_predicate_extra_field(self):
        self.assert_invalid("PREDICATE_INVALID", self.good,
                            self.edited(self.good_receipt, lambda d: d["predicate"].update(approved=True)))

    def test_tam_09c_unknown_verdict_value(self):
        self.assert_invalid("PREDICATE_INVALID", self.good,
                            self.edited(self.good_receipt, lambda d: d["predicate"].update(verdict="ok")))

    def test_tam_old_version_receipt(self):
        self.assert_invalid("VERSION_UNSUPPORTED", self.good,
                            self.edited(self.good_receipt, lambda d: d["predicate"].update(avproofVersion="0.0.9")))

    def test_tam_10_signed_envelope_not_verified_by_avproof(self):
        p = tmpdir() / "env.json"
        save(p, {"payloadType": "application/vnd.in-toto+json", "payload": "e30=", "signatures": []})
        code, out = run_json("verify", self.good, "--spec", self.spec, "--receipt", p)
        self.assertEqual(code, 2)
        self.assertEqual(out["error"]["code"], "RECEIPT_SIGNED_ENVELOPE")

    def test_tam_11_extra_subject(self):
        def mutate(d):
            d["subject"].append({"name": "other.mp4", "digest": {"sha256": "0" * 64}})
        self.assert_invalid("STATEMENT_INVALID", self.good, self.edited(self.good_receipt, mutate))

    # malformed and ambiguous -----------------------------------------------
    def test_malformed_json(self):
        p = tmpdir() / "broken.json"
        p.write_text(self.good_receipt.read_text(encoding="utf-8")[:-40], encoding="utf-8")
        self.assert_invalid("RECEIPT_MALFORMED", self.good, p)

    def test_nan_in_receipt(self):
        p = tmpdir() / "nan.json"
        p.write_text(self.good_receipt.read_text(encoding="utf-8").replace('"fps": 24.0', '"fps": NaN', 1),
                     encoding="utf-8")
        self.assert_invalid("RECEIPT_MALFORMED", self.good, p)

    def test_ambiguous_duplicate_keys(self):
        p = tmpdir() / "dup.json"
        text = self.bad_receipt.read_text(encoding="utf-8")
        p.write_text(text.replace('"verdict": "fail",\n    "run"', '"verdict": "fail",\n    "verdict": "pass",\n    "run"'),
                     encoding="utf-8")
        self.assertNotEqual(p.read_text(encoding="utf-8"), text)
        self.assert_invalid("RECEIPT_MALFORMED", self.bad, p)

    def test_ambiguous_conflicting_findings(self):
        def mutate(d):
            dup = copy.deepcopy(next(f for f in d["predicate"]["findings"] if f["checkId"] == "detect.black"))
            dup["verdict"] = "pass"
            d["predicate"]["findings"].append(dup)
        self.assert_invalid("FINDING_DUPLICATE", self.bad, self.edited(self.bad_receipt, mutate))

    def test_ambiguous_duplicate_checker(self):
        def mutate(d):
            d["predicate"]["checkers"].append(copy.deepcopy(d["predicate"]["checkers"][0]))
        self.assert_invalid("CHECKER_DUPLICATE", self.good, self.edited(self.good_receipt, mutate))

    def test_missing_receipt(self):
        self.assert_invalid("RECEIPT_MISSING", self.good, tmpdir() / "none.json")

    def test_oversized_receipt(self):
        p = tmpdir() / "big.json"
        p.write_bytes(b" " * (10 * 1024 * 1024 + 1))
        self.assert_invalid("RECEIPT_TOO_LARGE", self.good, p)

    def test_builtin_provenance_altered(self):
        def mutate(d):
            d["predicate"]["checkers"][0]["provenance"]["method"] = "imported"
        self.assert_invalid("PROVENANCE_INCONSISTENT", self.good, self.edited(self.good_receipt, mutate))

    def test_policy_requires_checker(self):
        self.assert_invalid("POLICY_CHECKER_MISSING", self.good, self.good_receipt, None,
                            "--require-checker", "qc-skill")

    def test_recheck_reproduces_good_receipt(self):
        code, out = self.verify(self.good, self.good_receipt, None, "--recheck")
        self.assertEqual(code, 0)
        self.assertTrue(out["authenticity"].startswith("re-measured"))


if __name__ == "__main__":
    unittest.main()
