# SPDX-License-Identifier: Apache-2.0
"""External checkers: qc-skill and rendercheck (ADR-0005, ADR-0009).

Covers T-ADP-* in docs/testing/test-plan.md. Most tests need no FFmpeg: they
use a spec with external checkers only. "Executed" mode runs the stand-ins in
tests/data/stubs (they are not the real tools; see the README there).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from _support import DATA, HAVE_FFMPEG, NEED_FFMPEG, SPEC, copy_media, load, run, run_json, save, tmpdir, write_spec

from avproof.adapters import qc_skill, rendercheck
from avproof.adapters.base import ReportMismatch
from avproof.model import Severity, Verdict

QC_EXAMPLE = DATA / "third_party" / "qc-skill" / "readme-response-example.json"
RC_EXAMPLE = DATA / "third_party" / "rendercheck" / "readme-json-example.json"
QC_STUB = str(DATA / "stubs" / "qc_stub.py")
RC_STUB = str(DATA / "stubs" / "rendercheck_stub.py")
RULES = {"video": {"expected_width": 320, "expected_height": 180, "max_single_black_sec": 2.0}}  # qc-skill 1.x rules
RC_ARGS = ["--target-lufs", "-14", "--max-black", "0.5"]


def ext_spec(*entries: dict) -> dict:
    return {"avproof_spec": "0.1", "name": "external-only", "external": list(entries)}


QC_ENTRY = {"checker": "qc-skill", "kind": "video", "rules": RULES}
RC_ENTRY = {"checker": "rendercheck", "args": RC_ARGS}


def fake_media(d: Path, name: str = "clip.mp4", payload: bytes = b"not really a video\n") -> tuple[Path, str]:
    p = d / name
    p.write_bytes(payload)
    return p, hashlib.sha256(payload).hexdigest()


def qc_response(sha: str, statuses: dict[str, str], overall: str | None = None) -> dict:
    doc = json.loads(QC_EXAMPLE.read_text(encoding="utf-8"))
    doc["provenance"]["input"]["fingerprint"] = "sha256:" + sha
    doc["report"]["checks"] = [{"check_id": k, "category": "video", "status": v, "measurement_ids": [],
                                "finding_codes": [], "evidence": {}} for k, v in statuses.items()]
    rank = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}
    doc["report"]["overall_status"] = overall or max(statuses.values(), key=lambda s: rank.get(s, 99))
    return doc


def by_check(receipt: dict, checker: str) -> dict[str, dict]:
    return {f["checkId"]: f for f in receipt["predicate"]["findings"] if f["checker"] == checker}


def checker_entry(receipt: dict, name: str) -> dict:
    return next(c for c in receipt["predicate"]["checkers"] if c["name"] == name)


class PublishedExamples(unittest.TestCase):
    """T-ADP-01/02: the formats exactly as their authors publish them."""

    def test_qc_readme_example_is_parsed_and_its_pass_is_not_trusted(self):
        doc = json.loads(QC_EXAMPLE.read_text(encoding="utf-8"))
        res = qc_skill.adapt(doc, media_sha256="a" * 64, method="imported", declared=True)
        f = {x.check_id: x for x in res.findings}
        self.assertEqual(f["video.black_frames_within_tolerance"].verdict, Verdict.FAIL)
        # "sha256:..." is a placeholder: media cannot be bound, so the PASS is not accepted
        self.assertEqual(f["video.resolution_matches_expected"].verdict, Verdict.ERROR)
        self.assertIn("provenance not established", f["video.resolution_matches_expected"].message)
        self.assertEqual(res.checker.provenance.media, "unbound")
        self.assertEqual(res.checker.version, "0.1.0")

    def test_rendercheck_readme_example_is_parsed(self):
        doc = json.loads(RC_EXAMPLE.read_text(encoding="utf-8"))
        res = rendercheck.adapt(doc, media_name="lesson.mp4", method="imported", declared=True)
        f = {x.check_id: x for x in res.findings}
        self.assertEqual(f["loudness"].verdict, Verdict.FAIL)
        self.assertEqual(f["dead air"].verdict, Verdict.ERROR)        # imported pass: unbound
        self.assertEqual(f["pace"].verdict, Verdict.ERROR)            # SKIP = not measured
        self.assertEqual(f["pace"].severity, Severity.ADVISORY)

    def test_rendercheck_readme_example_is_about_another_file(self):
        d = tmpdir()
        media, _ = fake_media(d)
        spec = write_spec(d, ext_spec(RC_ENTRY))
        code, out, err = run("check", media, "--spec", spec, "--import", f"rendercheck={RC_EXAMPLE}")
        self.assertEqual(code, 2)
        self.assertIn("REPORT_MEDIA_MISMATCH", out + err)


class ImportedReports(unittest.TestCase):
    """T-ADP-03..06: imported reports never earn a pass on their own."""

    def setUp(self):
        self.d = tmpdir()
        self.media, self.sha = fake_media(self.d)

    def write(self, doc: dict, name: str = "report.json") -> Path:
        p = self.d / name
        save(p, doc)
        return p

    def test_declared_import_with_real_hash_is_error_not_pass(self):
        rep = self.write(qc_response(self.sha, {"video.resolution_matches_expected": "PASS"}))
        spec = write_spec(self.d, ext_spec(QC_ENTRY))
        rc = self.d / "r.json"
        code, _ = run_json("check", self.media, "--spec", spec, "--receipt", rc, "--import", f"qc-skill={rep}")
        self.assertEqual(code, 2)
        st = load(rc)
        prov = checker_entry(st, "qc-skill")["provenance"]
        self.assertEqual((prov["method"], prov["media"], prov["config"]), ("imported", "bound", "unbound"))
        self.assertEqual(prov["reportDigest"]["sha256"], hashlib.sha256(rep.read_bytes()).hexdigest())
        self.assertEqual(st["predicate"]["verdict"], "error")
        # the receipt itself is valid: it records an honest "error"
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc)
        self.assertEqual((code, res["conformity"]), (2, "error"))

    def test_declared_import_keeps_failures(self):
        rep = self.write(qc_response(self.sha, {"video.black_frames_within_tolerance": "FAIL"}))
        spec = write_spec(self.d, ext_spec(QC_ENTRY))
        code, res = run_json("check", self.media, "--spec", spec, "--receipt", self.d / "r.json",
                             "--import", f"qc-skill={rep}")
        self.assertEqual(code, 1)
        self.assertEqual(res["verdict"], "fail")

    @unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
    def test_undeclared_import_is_advisory(self):
        media = copy_media("good", self.d)
        sha = hashlib.sha256(media.read_bytes()).hexdigest()
        rep = self.write(qc_response(sha, {"video.resolution_matches_expected": "PASS"}))
        spec = write_spec(self.d)
        rc = self.d / "r.json"
        code, _ = run_json("check", media, "--spec", spec, "--receipt", rc, "--import", f"qc-skill={rep}")
        self.assertEqual(code, 0)
        f = by_check(load(rc), "qc-skill")["video.resolution_matches_expected"]
        self.assertEqual((f["verdict"], f["severity"]), ("error", "advisory"))
        self.assertEqual(run("verify", media, "--spec", spec, "--receipt", rc)[0], 0)

    def test_report_for_another_file_is_rejected(self):
        rep = self.write(qc_response("b" * 64, {"video.resolution_matches_expected": "PASS"}))
        spec = write_spec(self.d, ext_spec(QC_ENTRY))
        code, res = run_json("check", self.media, "--spec", spec, "--import", f"qc-skill={rep}")
        self.assertEqual((code, res["error"]["code"]), (2, "REPORT_MEDIA_MISMATCH"))

    def test_unknown_checker_name(self):
        rep = self.write({"x": 1})
        code, res = run_json("check", self.media, "--spec", write_spec(self.d, ext_spec(QC_ENTRY)),
                             "--import", f"kinocut={rep}")
        self.assertEqual((code, res["error"]["code"]), (2, "CHECKER_UNKNOWN"))

    def test_not_json_is_nothing_measured(self):
        p = self.d / "junk.json"
        p.write_text("{not json", encoding="utf-8")
        code, res = run_json("check", self.media, "--spec", write_spec(self.d, ext_spec(QC_ENTRY)),
                             "--receipt", self.d / "r.json", "--import", f"qc-skill={p}")
        self.assertEqual(code, 2)
        self.assertEqual(res["findings"][0]["checkId"], "report.measured")


    def test_oversized_report_is_nothing_measured(self):
        from avproof.adapters.runner import MAX_REPORT_BYTES
        good = json.dumps(qc_response(self.sha, {"video.resolution_matches_expected": "PASS"}))
        p = self.d / "huge.json"
        p.write_text(good + " " * (MAX_REPORT_BYTES + 1 - len(good)), encoding="utf-8")
        code, res = run_json("check", self.media, "--spec", write_spec(self.d, ext_spec(QC_ENTRY)),
                             "--receipt", self.d / "r.json", "--import", f"qc-skill={p}")
        self.assertEqual(code, 2)
        self.assertEqual(res["findings"][0]["checkId"], "report.measured")


class QcSkillMapping(unittest.TestCase):
    """T-ADP-07: every status maps safely; inconsistent reports measure nothing."""

    sha = "c" * 64

    def adapt(self, statuses, overall=None, method="executed"):
        return qc_skill.adapt(qc_response(self.sha, statuses, overall), media_sha256=self.sha,
                              method=method, declared=True)

    def test_statuses(self):
        res = self.adapt({"a": "PASS", "b": "WARN", "c": "UNKNOWN", "d": "FAIL"})
        got = {f.check_id: f.verdict for f in res.findings}
        self.assertEqual(got, {"a": Verdict.PASS, "b": Verdict.PASS, "c": Verdict.ERROR, "d": Verdict.FAIL})
        self.assertIn("WARN", next(f for f in res.findings if f.check_id == "b").message)

    def test_unknown_status_is_error(self):
        res = self.adapt({"a": "PASS", "b": "MAYBE"}, overall="PASS")
        self.assertEqual([f.check_id for f in res.findings], ["report.measured"])
        self.assertEqual(res.findings[0].verdict, Verdict.ERROR)

    def test_overall_status_must_match_checks(self):
        res = self.adapt({"a": "FAIL"}, overall="PASS")
        self.assertEqual(res.findings[0].check_id, "report.measured")

    def test_other_operations_and_statuses_measure_nothing(self):
        doc = qc_response(self.sha, {"a": "PASS"})
        doc["report"]["operation"] = "probe"
        self.assertEqual(qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
                         .findings[0].check_id, "report.measured")
        doc = qc_response(self.sha, {"a": "PASS"})
        doc["status"] = "failed"
        self.assertEqual(qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
                         .findings[0].check_id, "report.measured")
        doc = qc_response(self.sha, {"a": "PASS"})
        doc["report"]["checks"] = []
        self.assertEqual(qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
                         .findings[0].check_id, "report.measured")

    def test_duplicate_check_ids(self):
        doc = qc_response(self.sha, {"a": "PASS"})
        doc["report"]["checks"] *= 2
        self.assertEqual(qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
                         .findings[0].check_id, "report.measured")

    def test_wrong_fingerprint_raises(self):
        with self.assertRaises(ReportMismatch):
            qc_skill.adapt(qc_response("d" * 64, {"a": "PASS"}), media_sha256=self.sha, method="executed",
                           declared=True)

    def test_fingerprint_forms(self):
        """qc-skill 1.x writes bare hex; the README example shows sha256:<hex>. Both bind (0.1.1)."""
        for fp in (self.sha, "sha256:" + self.sha):
            doc = qc_response(self.sha, {"a": "PASS"})
            doc["provenance"]["input"]["fingerprint"] = fp
            res = qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
            self.assertEqual((res.checker.provenance.media, res.findings[0].verdict), ("bound", Verdict.PASS), fp)
        for fp in ("md5:" + "c" * 32, "C" * 64, self.sha + "0"):
            doc = qc_response(self.sha, {"a": "PASS"})
            doc["provenance"]["input"]["fingerprint"] = fp
            res = qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
            self.assertEqual(res.checker.provenance.media, "unbound", fp)

    def test_executed_reused_response_measured_nothing(self):
        for reused in (True, None, "no"):
            doc = qc_response(self.sha, {"a": "PASS"})
            doc["reused"] = reused
            res = qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
            self.assertEqual(res.findings[0].check_id, "report.measured", reused)

    def test_exit_code_contract(self):
        done = qc_response(self.sha, {"a": "FAIL"})
        self.assertTrue(qc_skill.exit_code_matches(done, 0)[0])       # a QC FAIL still exits 0
        self.assertFalse(qc_skill.exit_code_matches(done, 1)[0])
        self.assertFalse(qc_skill.exit_code_matches(done, 2)[0])
        failed = {"schema": "qc/response@1", "status": "failed"}
        self.assertTrue(qc_skill.exit_code_matches(failed, 2)[0])
        self.assertFalse(qc_skill.exit_code_matches(failed, 0)[0])
        self.assertFalse(qc_skill.exit_code_matches(None, 0)[0])
        self.assertFalse(qc_skill.exit_code_matches(done, -9)[0])     # killed by a signal

    def test_executed_without_fingerprint_is_not_bound(self):
        doc = qc_response(self.sha, {"a": "PASS"})
        del doc["provenance"]["input"]["fingerprint"]
        res = qc_skill.adapt(doc, media_sha256=self.sha, method="executed", declared=True)
        self.assertEqual(res.checker.provenance.media, "unbound")
        self.assertEqual(res.findings[0].verdict, Verdict.ERROR)


class RendercheckMapping(unittest.TestCase):
    """T-ADP-08."""

    def adapt(self, results, failed=None, skipped=None, name="clip.mp4"):
        doc = {"file": f"/somewhere/{name}", "results": results,
               "failed": sum(r["status"] == "FAIL" for r in results) if failed is None else failed,
               "skipped": sum(r["status"] == "SKIP" for r in results) if skipped is None else skipped}
        return rendercheck.adapt(doc, media_name="clip.mp4", method="executed", declared=True)

    def test_counts_must_match(self):
        res = self.adapt([{"status": "FAIL", "check": "loudness"}], failed=0)
        self.assertEqual([f.check_id for f in res.findings], ["report.measured"])

    def test_all_skipped_measured_nothing(self):
        res = self.adapt([{"status": "SKIP", "check": "pace"}])
        self.assertIn("report.measured", [f.check_id for f in res.findings])
        self.assertEqual(next(f for f in res.findings if f.check_id == "report.measured").severity,
                         Severity.REQUIRED)

    def test_unknown_status(self):
        res = self.adapt([{"status": "PASS", "check": "a"}, {"status": "OK", "check": "b"}])
        self.assertEqual({f.check_id: f.verdict for f in res.findings}["b"], Verdict.ERROR)

    def test_repeated_check_names_stay_distinct(self):
        res = self.adapt([{"status": "PASS", "check": "a"}, {"status": "FAIL", "check": "a"}])
        self.assertEqual([f.check_id for f in res.findings], ["a", "a#2"])

    def test_windows_path_in_report(self):
        windows_path = "\\".join(["X:", "renders", "clip.mp4"])   # built at run time on purpose
        doc = {"file": windows_path, "results": [{"status": "PASS", "check": "a"}],
               "failed": 0, "skipped": 0}
        res = rendercheck.adapt(doc, media_name="clip.mp4", method="executed", declared=True)
        self.assertEqual(res.findings[0].verdict, Verdict.PASS)

    def test_other_file(self):
        with self.assertRaises(ReportMismatch):
            self.adapt([{"status": "PASS", "check": "a"}], name="other.mp4")

    def test_exit_code_contract(self):
        def doc(*statuses):
            return {"file": "clip.mp4", "results": [{"status": s, "check": f"c{i}"} for i, s in enumerate(statuses)],
                    "failed": statuses.count("FAIL"), "skipped": statuses.count("SKIP")}
        m = rendercheck.exit_code_matches
        self.assertTrue(m(doc("PASS", "SKIP"), 0, strict=False)[0])
        self.assertFalse(m(doc("PASS", "SKIP"), 1, strict=False)[0])
        self.assertTrue(m(doc("PASS", "SKIP"), 1, strict=True)[0])
        self.assertTrue(m(doc("PASS", "FAIL"), 1, strict=False)[0])
        self.assertFalse(m(doc("PASS", "FAIL"), 0, strict=False)[0])
        self.assertTrue(m(doc("SKIP"), 1, strict=False)[0])          # nothing measured exits 1
        self.assertFalse(m(doc("PASS"), 2, strict=False)[0])         # 2 is a usage error, never a report
        self.assertFalse(m(None, 0, strict=False)[0])

    def test_strict_makes_skips_required(self):
        doc = {"file": "clip.mp4", "results": [{"status": "PASS", "check": "a"}, {"status": "SKIP", "check": "b"}],
               "failed": 0, "skipped": 1}
        loose = rendercheck.adapt(doc, media_name="clip.mp4", method="executed", declared=True)
        strict = rendercheck.adapt(doc, media_name="clip.mp4", method="executed", declared=True, strict=True)
        self.assertEqual(loose.findings[1].severity, Severity.ADVISORY)
        self.assertEqual(strict.findings[1].severity, Severity.REQUIRED)


class Executed(unittest.TestCase):
    """T-ADP-09..12: avproof runs the checker itself (stand-ins, not the real tools)."""

    def setUp(self):
        self.d = tmpdir()
        self.media, self.sha = fake_media(self.d)
        self.log = self.d / "stub-log.json"
        self.env = mock.patch.dict(os.environ, {"AVPROOF_QC": QC_STUB, "AVPROOF_RENDERCHECK": RC_STUB,
                                                "AVPROOF_STUB_LOG": str(self.log), "AVPROOF_STUB_MODE": "pass"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def check(self, *entries, mode="pass", extra=()):
        os.environ["AVPROOF_STUB_MODE"] = mode
        spec = write_spec(self.d, ext_spec(*entries))
        rc = self.d / "r.json"
        code, res = run_json("check", self.media, "--spec", spec, "--receipt", rc, *extra)
        return code, res, spec, rc

    def test_qc_executed_pass_is_bound(self):
        code, _, spec, rc = self.check(QC_ENTRY)
        self.assertEqual(code, 0)
        st = load(rc)
        prov = checker_entry(st, "qc-skill")["provenance"]
        self.assertEqual((prov["method"], prov["media"], prov["config"]), ("executed", "bound", "bound"))
        req = json.loads(self.log.read_text(encoding="utf-8"))
        self.assertEqual(req["request"]["rules"], RULES)                 # the spec's rules, verbatim
        self.assertEqual(req["request"]["input"], str(self.media.resolve()))
        self.assertIn("--allowed-input-root", req["argv"])
        self.assertEqual(req["cwd_entries"], [])                         # empty scratch directory
        self.assertNotEqual(Path(req["cwd"]).resolve(), self.d.resolve())
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc, "--require-checker", "qc-skill")
        self.assertEqual(code, 0)
        self.assertEqual(res["authenticity"], "not established (unsigned receipt)")

    def test_qc_executed_fail(self):
        code, res, *_ = self.check(QC_ENTRY, mode="fail")
        self.assertEqual((code, res["verdict"]), (1, "fail"))

    def test_qc_reports_another_file(self):
        code, res, *_ = self.check(QC_ENTRY, mode="other-file")
        self.assertEqual((code, res["error"]["code"]), (2, "REPORT_MEDIA_MISMATCH"))

    def test_media_changed_by_checker(self):
        code, res, *_ = self.check(QC_ENTRY, mode="mutate")
        self.assertEqual((code, res["error"]["code"]), (2, "MEDIA_CHANGED"))

    def test_qc_garbage_output(self):
        code, res, *_ = self.check(QC_ENTRY, mode="garbage")
        self.assertEqual(code, 2)
        self.assertEqual(res["findings"][0]["checkId"], "report.measured")

    def test_rendercheck_executed_with_spec_args(self):
        code, _, spec, rc = self.check(RC_ENTRY)
        self.assertEqual(code, 0)                                         # pace SKIP is advisory
        log = json.loads(self.log.read_text(encoding="utf-8"))
        self.assertEqual(log["argv"][:3], ["check", str(self.media.resolve()), "--json"])
        self.assertEqual(log["argv"][3:], RC_ARGS)
        st = load(rc)
        self.assertEqual(checker_entry(st, "rendercheck")["version"], "0.4.1")
        f = by_check(st, "rendercheck")
        self.assertEqual((f["pace"]["verdict"], f["pace"]["severity"]), ("error", "advisory"))
        self.assertEqual(f["loudness"]["verdict"], "pass")

    def test_rendercheck_fail_and_all_skipped(self):
        self.assertEqual(self.check(RC_ENTRY, mode="fail")[0], 1)
        self.assertEqual(self.check(RC_ENTRY, mode="all-skip")[0], 2)
        self.assertEqual(self.check(RC_ENTRY, mode="other-file")[1]["error"]["code"], "REPORT_MEDIA_MISMATCH")

    # --- audit 2026-12-15, defect 01: exit code vs report (regression) -----------------

    def assert_exit_contradiction(self, entry, mode, checker):
        code, res, _, rc = self.check(entry, mode=mode)
        self.assertEqual((code, res["verdict"]), (2, "error"), mode)
        f = by_check(load(rc), checker)
        self.assertEqual(list(f), ["report.measured"], mode)
        self.assertIn("contradicts the report", f["report.measured"]["message"])
        self.assertNotIn("pass", [x["verdict"] for x in load(rc)["predicate"]["findings"]])

    def test_audit01_qc_pass_report_with_exit_2_is_not_a_pass(self):
        self.assert_exit_contradiction(QC_ENTRY, "bad-exit", "qc-skill")

    def test_audit01_qc_completed_report_with_exit_1_is_error(self):
        self.assert_exit_contradiction(QC_ENTRY, "fail-exit-1", "qc-skill")

    def test_audit01_rendercheck_pass_report_with_exit_2_is_not_a_pass(self):
        self.assert_exit_contradiction(RC_ENTRY, "bad-exit", "rendercheck")

    def test_audit01_rendercheck_fail_report_with_exit_0_is_error(self):
        self.assert_exit_contradiction(RC_ENTRY, "fail-exit-0", "rendercheck")

    def test_qc_failed_envelope_with_nonzero_exit_measured_nothing(self):
        code, res, _, rc = self.check(QC_ENTRY, mode="failed-envelope")
        self.assertEqual(code, 2)
        self.assertEqual(list(by_check(load(rc), "qc-skill")), ["report.measured"])

    def test_qc_runs_without_cache(self):
        self.check(QC_ENTRY)
        self.assertIn("--no-cache", json.loads(self.log.read_text(encoding="utf-8"))["argv"])

    def test_qc_readme_fingerprint_form_still_binds(self):
        code, _, _, rc = self.check(QC_ENTRY, mode="prefixed")
        self.assertEqual(code, 0)
        self.assertEqual(checker_entry(load(rc), "qc-skill")["provenance"]["media"], "bound")

    def test_rendercheck_strict_exit_1_is_consistent_and_skips_count(self):
        entry = {"checker": "rendercheck", "args": [*RC_ARGS, "--strict"]}
        code, res, _, rc = self.check(entry)
        self.assertEqual(code, 2)                         # pace was skipped, and --strict asked for it
        self.assertEqual(by_check(load(rc), "rendercheck")["pace"]["severity"], "required")

    def test_rendercheck_flag_outside_allowlist_is_refused(self):
        spec = write_spec(self.d, ext_spec({"checker": "rendercheck", "args": ["--output", "x"]}))
        code, res = run_json("check", self.media, "--spec", spec)
        self.assertEqual((code, res["error"]["code"]), (2, "SPEC_INVALID"))
        # --rubric would send frames to a remote API (rendercheck's looks_ok); not allowed
        spec = write_spec(self.d, ext_spec({"checker": "rendercheck", "args": ["--rubric", "x"]}))
        code, res = run_json("check", self.media, "--spec", spec)
        self.assertEqual((code, res["error"]["code"]), (2, "SPEC_INVALID"))

    def test_missing_tool(self):
        os.environ["AVPROOF_QC"] = str(self.d / "nope.py")
        code, res, *_ = self.check(QC_ENTRY)
        self.assertEqual((code, res["error"]["code"]), (2, "TOOL_NOT_FOUND"))

    def test_both_checkers_each_finding_names_its_checker(self):
        code, _, spec, rc = self.check(QC_ENTRY, RC_ENTRY)
        self.assertEqual(code, 0)
        st = load(rc)
        names = {c["name"] for c in st["predicate"]["checkers"]}
        self.assertEqual(names, {"qc-skill", "rendercheck"})
        self.assertTrue(all(f["checker"] in names for f in st["predicate"]["findings"]))
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc,
                             "--require-checker", "qc-skill", "--require-checker", "rendercheck")
        self.assertEqual(code, 0)

    def test_declared_checker_missing_from_receipt(self):
        _, _, spec, rc = self.check(QC_ENTRY, RC_ENTRY)
        st = load(rc)
        st["predicate"]["checkers"] = [c for c in st["predicate"]["checkers"] if c["name"] != "rendercheck"]
        st["predicate"]["findings"] = [f for f in st["predicate"]["findings"] if f["checker"] != "rendercheck"]
        save(rc, st)
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc)
        self.assertEqual(code, 4)
        self.assertIn("CHECKER_MISSING", [r["code"] for r in res["reasons"]])

    def test_receipt_claims_provenance_it_does_not_have(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        st = load(rc)
        checker_entry(st, "qc-skill")["provenance"]["config"] = "unbound"   # pass without bound config
        save(rc, st)
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc)
        self.assertEqual(code, 4)
        self.assertIn("PROVENANCE_VIOLATION", [r["code"] for r in res["reasons"]])

    def test_imported_report_cannot_claim_bound_config(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        st = load(rc)
        checker_entry(st, "qc-skill")["provenance"]["method"] = "imported"
        save(rc, st)
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc)
        self.assertEqual(code, 4)
        self.assertIn("PROVENANCE_INCONSISTENT", [r["code"] for r in res["reasons"]])

    def test_declared_checker_findings_cannot_all_disappear(self):
        _, _, spec, rc = self.check(QC_ENTRY, mode="fail")
        st = load(rc)
        st["predicate"]["findings"] = []
        st["predicate"]["verdict"] = "pass"
        save(rc, st)
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc)
        self.assertEqual(code, 4)
        self.assertIn("REQUIRED_CHECK_MISSING", [r["code"] for r in res["reasons"]])

    def test_declared_findings_cannot_be_downgraded_to_advisory(self):
        _, _, spec, rc = self.check(QC_ENTRY, mode="fail")
        st = load(rc)
        for f in st["predicate"]["findings"]:
            f["severity"] = "advisory"
        st["predicate"]["verdict"] = "pass"
        save(rc, st)
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc)
        self.assertEqual(code, 4)
        self.assertIn("SEVERITY_INCONSISTENT", [r["code"] for r in res["reasons"]])


@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Combined(unittest.TestCase):
    """T-ADP-13: built-in checks and both external checkers in one receipt."""

    def test_combined_receipt(self):
        d = tmpdir()
        media = copy_media("good", d)
        spec_doc = dict(SPEC, external=[QC_ENTRY, RC_ENTRY])
        spec = write_spec(d, spec_doc)
        rc = d / "r.json"
        with mock.patch.dict(os.environ, {"AVPROOF_QC": QC_STUB, "AVPROOF_RENDERCHECK": RC_STUB,
                                          "AVPROOF_STUB_MODE": "pass"}):
            code, _ = run_json("check", media, "--spec", spec, "--receipt", rc)
        self.assertEqual(code, 0)
        st = load(rc)
        self.assertEqual({c["name"] for c in st["predicate"]["checkers"]},
                         {"avproof-builtin", "qc-skill", "rendercheck"})
        # 0.1.2 (DEF-03): --recheck re-executes the checkers avproof executed ...
        with mock.patch.dict(os.environ, {"AVPROOF_QC": QC_STUB, "AVPROOF_RENDERCHECK": RC_STUB,
                                          "AVPROOF_STUB_MODE": "pass"}):
            code, res = run_json("verify", media, "--spec", spec, "--receipt", rc, "--recheck")
        self.assertEqual(code, 0)
        self.assertIn("re-executed with the same result", res["authenticity"])
        for name in ("qc-skill", "rendercheck"):
            self.assertIn(name, res["authenticity"])
        # ... and says so, with a warning, when they are not installed where verify runs.
        missing = str(d / "not-installed")
        with mock.patch.dict(os.environ, {"AVPROOF_QC": missing, "AVPROOF_RENDERCHECK": missing}):
            code, res = run_json("verify", media, "--spec", spec, "--receipt", rc, "--recheck")
        self.assertEqual(code, 0)
        self.assertIn("external checkers not re-executed: qc-skill (not installed here), "
                      "rendercheck (not installed here)", res["authenticity"])
        self.assertEqual(len(res["warnings"]), 2)


if __name__ == "__main__":
    unittest.main()
