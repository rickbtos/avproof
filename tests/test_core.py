# SPDX-License-Identifier: Apache-2.0
"""Pure-Python units: verdict rules, validator, spec loading. No FFmpeg needed."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import unittest

from _support import SPEC, run, tmpdir, write_spec

import avproof
from avproof.errors import AvproofError
from avproof.model import Verdict, overall_verdict
from avproof.receipt import canonical_json, sha256_file
from avproof.spec import load_spec
from avproof.validate import load_schema, validate


def f(verdict: str, severity: str = "required", waiver: str | None = None) -> dict:
    row = {"checkId": "x", "checker": "c", "verdict": verdict, "severity": severity, "message": ""}
    if waiver:
        row["waiver"] = waiver
    return row


class VerdictRules(unittest.TestCase):
    def test_version_and_exit_codes(self):
        self.assertEqual(avproof.__version__, "0.1.5")
        self.assertEqual((avproof.EXIT_PASS, avproof.EXIT_FAIL, avproof.EXIT_ERROR,
                          avproof.EXIT_WAIVED, avproof.EXIT_INVALID), (0, 1, 2, 3, 4))

    def test_nothing_measured_is_error(self):
        self.assertIs(overall_verdict([]), Verdict.ERROR)
        self.assertIs(overall_verdict([f("pass", "advisory")]), Verdict.ERROR)

    def test_error_beats_fail_and_is_never_waived(self):
        self.assertIs(overall_verdict([f("fail"), f("error")]), Verdict.ERROR)
        self.assertIs(overall_verdict([f("error", waiver="w")]), Verdict.ERROR)

    def test_unknown_verdict_value_is_error(self):
        self.assertIs(overall_verdict([f("ok")]), Verdict.ERROR)

    def test_waived_is_not_pass(self):
        self.assertIs(overall_verdict([f("pass"), f("fail", waiver="w1")]), Verdict.WAIVED)
        self.assertIs(overall_verdict([f("fail", waiver="w1"), f("fail")]), Verdict.FAIL)

    def test_advisory_never_decides(self):
        self.assertIs(overall_verdict([f("pass"), f("fail", "advisory"), f("error", "advisory")]), Verdict.PASS)


class Hashing(unittest.TestCase):
    def test_streamed_sha256_matches_hashlib(self):
        p = tmpdir() / "blob.bin"
        data = bytes(range(256)) * 9000
        p.write_bytes(data)
        self.assertEqual(sha256_file(p), hashlib.sha256(data).hexdigest())
        p.write_bytes(data[:-1] + b"\x00")
        self.assertNotEqual(sha256_file(p), hashlib.sha256(data).hexdigest())

    def test_canonical_json(self):
        self.assertEqual(canonical_json({"b": 1, "a": [2]}), canonical_json({"a": [2], "b": 1}))
        with self.assertRaises(ValueError):
            canonical_json({"x": float("nan")})


class Validator(unittest.TestCase):
    def test_rejects_unknown_schema_keyword(self):
        with self.assertRaises(AvproofError) as ctx:
            validate({}, {"type": "object", "oneOf": []})
        self.assertEqual(ctx.exception.code, "SCHEMA_UNSUPPORTED")

    def test_bool_is_not_integer(self):
        self.assertTrue(validate(True, {"type": "integer"}))
        self.assertFalse(validate(3, {"type": "integer"}))

    def test_all_shipped_schemas_load(self):
        for name in ("spec.schema.json", "statement.schema.json", "qc-result-predicate.schema.json",
                     "waivers.schema.json"):
            schema = load_schema(name)
            self.assertIn("$id", schema)
            validate({}, schema)  # must not raise SCHEMA_UNSUPPORTED


class SpecLoading(unittest.TestCase):
    def expect(self, spec, code, suffix=".json", text=None):
        d = tmpdir()
        p = d / f"s{suffix}"
        p.write_text(text if text is not None else json.dumps(spec), encoding="utf-8")
        with self.assertRaises(AvproofError) as ctx:
            load_spec(p)
        self.assertEqual(ctx.exception.code, code, ctx.exception.message)
        return ctx.exception.message

    def test_valid_spec_and_digest_of_raw_bytes(self):
        p = write_spec(tmpdir())
        s = load_spec(p)
        self.assertEqual(s.sha256, hashlib.sha256(p.read_bytes()).hexdigest())

    def test_unknown_field_rejected(self):
        self.expect({**SPEC, "loudnes": {}}, "SPEC_INVALID")

    def test_wrong_type_rejected(self):
        self.expect({**SPEC, "video": {"width": "1920"}}, "SPEC_INVALID")

    def test_missing_required_rejected(self):
        self.expect({"avproof_spec": "0.1", "name": "x", "silence": {"threshold": -40}}, "SPEC_INVALID")

    def test_empty_spec_rejected(self):
        self.assertIn("no checks", self.expect({"avproof_spec": "0.1", "name": "x"}, "SPEC_INVALID"))

    def test_future_spec_version_rejected(self):
        self.expect({**SPEC, "avproof_spec": "0.2"}, "SPEC_INVALID")

    def test_allow_range_must_be_ordered(self):
        bad = {**SPEC, "black_frames": {"max_duration_s": 0.04,
                                         "allow": [{"start": 2, "end": 1, "reason": "fade"}]}}
        self.expect(bad, "SPEC_INVALID")

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML (runtime dependency) is not installed")
    def test_duplicate_yaml_key_rejected(self):
        self.expect(None, "SPEC_DUPLICATE_KEY", ".yaml",
                    'avproof_spec: "0.1"\nname: a\nduration: {value: 3}\nduration: {value: 9}\n')

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML (runtime dependency) is not installed")
    def test_yaml_aliases_rejected(self):
        bomb = 'avproof_spec: "0.1"\nname: &a x\nduration: {value: 3}\nn2: *a\n'
        self.assertIn("anchors", self.expect(None, "SPEC_UNREADABLE", ".yaml", bomb))

    def test_oversized_spec_rejected(self):
        self.assertIn("larger than", self.expect(None, "SPEC_UNREADABLE", ".json", " " * (1024 * 1024 + 1)))

    def test_duplicate_json_key_rejected(self):
        self.expect(None, "SPEC_DUPLICATE_KEY", ".json", '{"avproof_spec":"0.1","name":"a","name":"b"}')

    def test_rendercheck_args_allowlist(self):
        ext = {"avproof_spec": "0.1", "name": "x", "external": [{"checker": "rendercheck",
                                                                   "args": ["--script", "/etc/passwd"]}]}
        self.expect(ext, "SPEC_INVALID")

    def test_qc_skill_needs_rules(self):
        self.expect({"avproof_spec": "0.1", "name": "x", "external": [{"checker": "qc-skill"}]}, "SPEC_INVALID")


class CliBasics(unittest.TestCase):
    def test_no_command_is_error(self):
        self.assertEqual(run()[0], 2)

    def test_version(self):
        self.assertEqual(run("--version")[0], 0)

    def test_url_media_rejected(self):
        d = tmpdir()
        code, _out, err = run("check", "https://example.com/a.mp4", "--spec", write_spec(d))
        self.assertEqual(code, 2)
        self.assertIn("MEDIA_NOT_LOCAL", err)

    def test_missing_media_is_error(self):
        d = tmpdir()
        code, _out, err = run("check", d / "nope.mp4", "--spec", write_spec(d))
        self.assertEqual(code, 2)
        self.assertIn("MEDIA_NOT_FOUND", err)


if __name__ == "__main__":
    unittest.main()
