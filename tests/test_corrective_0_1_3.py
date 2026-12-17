# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the 0.1.3 stabilisation (NEW-01..NEW-05).

The five findings come from the independent review of 0.1.2 (2026-12-17).
NEW-03 is also exercised by tests/test_action.py (two JSON calls in one job).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unittest
from pathlib import Path

from _support import ROOT, load, run, run_json, tmpdir
from test_adapters import qc_response
from test_corrective_0_1_2 import QC_ENTRY, RC_ARGS, WORKSPACE, StubCheckers

import avproof
from avproof.errors import AvproofError
from avproof.spec import load_spec
from avproof.waivers import load_waivers

RC_ENTRY = {"checker": "rendercheck", "args": RC_ARGS}


def error_code(res: dict) -> str | None:
    return (res.get("error") or {}).get("code")


# ----------------------------------------------------------------- NEW-01 release folder

class New01ReleaseFolder(unittest.TestCase):
    def setUp(self):
        if not (WORKSPACE / "checkpoints").is_dir():
            self.skipTest("workspace files not present (repository or package only)")

    def test_new01_release_holds_only_the_current_version(self):
        v = avproof.__version__
        allowed = {f"avproof-{v}-py3-none-any.whl", f"avproof-{v}.tar.gz"}
        names = {p.name for p in (WORKSPACE / "release").iterdir()} if (WORKSPACE / "release").is_dir() else set()
        self.assertFalse(names - allowed, f"release/ must hold only {sorted(allowed)}")

    def test_new01_older_releases_are_archived_unchanged(self):
        for old in ("0.1.1", "0.1.2"):
            manifest = json.loads((WORKSPACE / "checkpoints" / old / f"manifest_{old}.json").read_text(encoding="utf-8"))
            files = manifest.get("files", manifest)
            for name in (f"avproof-{old}-py3-none-any.whl", f"avproof-{old}.tar.gz"):
                with self.subTest(name=name):
                    p = WORKSPACE / "archive" / "releases" / old / name
                    self.assertTrue(p.is_file(), p)
                    self.assertFalse((WORKSPACE / "release" / name).exists())
                    self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), files[f"release/{name}"])


# ----------------------------------------------------------------- NEW-02 duplicate keys in waivers

WAIVER_YAML = ("avproof_waivers: '0.1'\nwaivers:\n  - id: W-001\n    check: detect.black\n"
               "    reason: Intentional one-frame flash in the title card\n"
               "    approved_by: Post-production lead\n    approved_by: Someone else\n")


class New02WaiverDuplicateKey(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()

    def code_of(self, fn, path: Path) -> str:
        with self.assertRaises(AvproofError) as ctx:
            fn(path)
        return ctx.exception.code

    def test_new02_yaml_duplicate_is_a_waivers_error(self):
        p = self.d / "waivers.yaml"
        p.write_text(WAIVER_YAML, encoding="utf-8")
        self.assertEqual(self.code_of(load_waivers, p), "WAIVERS_DUPLICATE_KEY")

    def test_new02_json_duplicate_is_the_same_code(self):
        p = self.d / "waivers.json"
        p.write_text('{"avproof_waivers": "0.1", "waivers": [], "waivers": []}', encoding="utf-8")
        self.assertEqual(self.code_of(load_waivers, p), "WAIVERS_DUPLICATE_KEY")

    def test_new02_spec_duplicate_keeps_its_code(self):
        p = self.d / "spec.yaml"
        p.write_text("avproof_spec: '0.1'\nname: a\nname: b\n", encoding="utf-8")
        self.assertEqual(self.code_of(load_spec, p), "SPEC_DUPLICATE_KEY")


class New02Cli(StubCheckers):
    def test_new02_check_reports_the_waivers_code(self):
        w = self.d / "waivers.yaml"
        w.write_text(WAIVER_YAML, encoding="utf-8")
        code, res, _, _ = self.check(QC_ENTRY, extra=("--waivers", w))
        self.assertEqual((code, error_code(res)), (2, "WAIVERS_DUPLICATE_KEY"), res)


# ----------------------------------------------------------------- NEW-03 Action result file

class New03ActionResult(unittest.TestCase):
    def test_new03_each_json_call_gets_its_own_file(self):
        import yaml
        action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
        script = next(s for s in action["runs"]["steps"] if s.get("id") == "run")["run"]
        self.assertIn("mktemp -d", script)
        self.assertNotRegex(script, r'RESULT="\$\{RUNNER_TEMP[^"]*\}/avproof-result\.json"')
        # mktemp failing must not fall back to a shared path
        self.assertRegex(script, r'mktemp -d [^\n]*\|\| \{[^}]*exit 2; \}')


# ----------------------------------------------------------------- NEW-04 required recheck fails closed

class New04RequiredRecheck(StubCheckers):
    def uninstall_qc(self):
        os.environ["AVPROOF_QC"] = str(self.d / "missing" / "qc")

    def test_new04_required_checker_missing_fails_closed(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        self.uninstall_qc()
        decision = self.d / "decision.json"
        for cmd, extra in (("verify", ()), ("gate", ("--decision-out", decision))):
            with self.subTest(cmd=cmd):
                code, res = run_json(cmd, self.media, "--spec", spec, "--receipt", rc, "--recheck",
                                     "--require-checker", "qc-skill", *extra)
                self.assertEqual((code, error_code(res)), (2, "RECHECK_REQUIRED_UNAVAILABLE"), res)
                self.assertIn("qc-skill", res["error"]["message"])
        self.assertFalse(decision.exists(), "no gate decision may be recorded as accepted")

    def test_new04_text_mode_says_why(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        self.uninstall_qc()
        code, out, err = run("verify", self.media, "--spec", spec, "--receipt", rc, "--recheck",
                             "--require-checker", "qc-skill")
        self.assertEqual(code, 2)
        self.assertIn("RECHECK_REQUIRED_UNAVAILABLE", out + err)

    def test_new04_optional_checker_missing_still_warns(self):
        # rendercheck is required and installed; qc-skill is not required: 0.1.2 behaviour kept
        _, _, spec, rc = self.check(QC_ENTRY, RC_ENTRY)
        self.uninstall_qc()
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc, "--recheck",
                             "--require-checker", "rendercheck")
        self.assertEqual(code, 0, res)
        self.assertIn("rendercheck re-executed with the same result", res["authenticity"])
        self.assertIn("not re-executed: qc-skill (not installed here)", res["authenticity"])
        self.assertTrue(any("could not be re-executed" in w for w in res["warnings"]), res)

    def test_new04_required_checker_installed_is_reexecuted(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        code, res = run_json("gate", self.media, "--spec", spec, "--receipt", rc, "--recheck",
                             "--require-checker", "qc-skill")
        self.assertEqual((code, res["decision"]), (0, "accepted"), res)
        self.assertIn("qc-skill re-executed with the same result", res["authenticity"])

    def test_new04_without_recheck_nothing_changes(self):
        _, _, spec, rc = self.check(QC_ENTRY)
        self.uninstall_qc()
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc, "--require-checker", "qc-skill")
        self.assertEqual(code, 0, res)

    def test_new04_required_imported_report_cannot_be_reexecuted(self):
        sha = hashlib.sha256(self.media.read_bytes()).hexdigest()
        rep = self.d / "qc-report.json"
        rep.write_text(json.dumps(qc_response(sha, {"video.resolution_matches_expected": "PASS"})), encoding="utf-8")
        spec = self.ext_spec(QC_ENTRY)
        rc = self.d / "imported.json"
        run_json("check", self.media, "--spec", spec, "--receipt", rc, "--import", f"qc-skill={rep}")
        self.assertEqual(load(rc)["predicate"]["checkers"][0]["provenance"]["method"], "imported")
        code, res = run_json("verify", self.media, "--spec", spec, "--receipt", rc, "--recheck",
                             "--require-checker", "qc-skill")
        self.assertEqual((code, error_code(res)), (2, "RECHECK_REQUIRED_UNAVAILABLE"), res)
        self.assertIn("imported", res["error"]["message"])


# ----------------------------------------------------------------- NEW-05 text alignment

FINDING_LINE = re.compile(r"^  (PASS|FAIL|WARN|ERROR)( +)(\S+:\S)")


class New05TextAlignment(StubCheckers):
    def test_new05_every_label_has_the_same_gap_and_column(self):
        for mode in ("pass", "fail", "warn"):
            with self.subTest(mode=mode):
                os.environ["AVPROOF_STUB_MODE"] = mode
                spec = self.ext_spec(QC_ENTRY, RC_ENTRY)
                _, out, _ = run("check", self.media, "--spec", spec, "--receipt", self.d / f"{mode}.json", "--verbose")
                rows = [FINDING_LINE.match(line) for line in out.splitlines() if line.startswith("  ")]
                self.assertTrue(rows and all(rows), out)
                labels = {m.group(1) for m in rows}
                self.assertIn("ERROR", labels, "the stub always reports an unmeasured rendercheck row")
                self.assertEqual({m.start(3) for m in rows}, {9}, out)
                self.assertTrue(all(len(m.group(2)) >= 2 for m in rows), out)
