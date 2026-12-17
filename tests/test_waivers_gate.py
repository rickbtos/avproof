# SPDX-License-Identifier: Apache-2.0
"""Authorized exceptions and the gate's acceptance policy (ADR-0010, ADR-0011).

Covers T-WVR-* and T-GATE-* in docs/testing/test-plan.md. A waiver never turns
a failure into a normal pass: the verdict becomes ``waived`` (exit 3), and only
a gate given the owner's own waivers file accepts it.
"""

from __future__ import annotations

import datetime as dt
import json
import unittest

from _support import HAVE_FFMPEG, NEED_FFMPEG, copy_media, load, run, run_json, save, tmpdir, write_spec

TODAY = dt.date.today()
WAIVER = {"id": "W-001", "check": "detect.black", "reason": "Intentional one-frame flash in the title card",
          "approved_by": "Post-production lead", "expires": (TODAY + dt.timedelta(days=30)).isoformat()}


def waivers_file(d, *entries, name="waivers.json"):
    p = d / name
    p.write_text(json.dumps({"avproof_waivers": "0.1", "waivers": list(entries)}, indent=2), encoding="utf-8")
    return p


@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Waivers(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.media = copy_media("black_frame", self.d)
        self.spec = write_spec(self.d)
        self.rc = self.d / "r.json"

    def check(self, *extra):
        return run_json("check", self.media, "--spec", self.spec, "--receipt", self.rc, *extra)

    def test_wvr_01_waiver_gives_waived_not_pass(self):
        w = waivers_file(self.d, WAIVER)
        code, res = self.check("--waivers", w)
        self.assertEqual((code, res["verdict"]), (3, "waived"))
        st = load(self.rc)
        f = next(f for f in st["predicate"]["findings"] if f["checkId"] == "detect.black")
        self.assertEqual((f["verdict"], f["waiver"]), ("fail", "W-001"))     # the failure stays a failure
        rec = st["predicate"]["waivers"][0]
        self.assertEqual((rec["reason"], rec["approvedBy"]), (WAIVER["reason"], WAIVER["approved_by"]))
        code, res = run_json("verify", self.media, "--spec", self.spec, "--receipt", self.rc)
        self.assertEqual((code, res["conformity"]), (3, "waived"))

    def test_wvr_02_without_waiver_it_fails(self):
        self.assertEqual(self.check()[0], 1)

    def test_wvr_03_expired_waiver_is_refused_at_check(self):
        w = waivers_file(self.d, dict(WAIVER, expires=(TODAY - dt.timedelta(days=1)).isoformat()))
        code, res = self.check("--waivers", w)
        self.assertEqual((code, res["error"]["code"]), (2, "WAIVER_EXPIRED"))

    def test_wvr_04_reason_and_approver_are_mandatory(self):
        for bad in (dict(WAIVER, reason="ok"), dict(WAIVER, approved_by="  "),
                    {k: v for k, v in WAIVER.items() if k != "approved_by"}):
            code, res = self.check("--waivers", waivers_file(self.d, bad))
            self.assertEqual((code, res["error"]["code"]), (2, "WAIVERS_INVALID"), bad)

    def test_wvr_05_waiver_for_a_passing_check_is_not_recorded(self):
        w = waivers_file(self.d, WAIVER, dict(WAIVER, id="W-002", check="video.codec"))
        code, out, err = run("check", self.media, "--spec", self.spec, "--receipt", self.rc, "--waivers", w)
        self.assertEqual(code, 3)
        self.assertIn("'W-002' not applied", err + out)
        self.assertEqual([x["id"] for x in load(self.rc)["predicate"]["waivers"]], ["W-001"])

    def test_wvr_06_errors_are_never_waivable(self):
        from avproof.model import Finding, Severity, Verdict, overall_verdict
        from avproof.waivers import apply_waivers
        err = Finding("loudness.integrated", "avproof-builtin", Verdict.ERROR, Severity.REQUIRED, "not measured")
        w = {"id": "W-1", "checkId": "loudness.integrated", "checker": "avproof-builtin",
             "reason": "x" * 12, "approvedBy": "lead"}
        out, used, notes = apply_waivers([err], [w])
        self.assertEqual((out[0].waiver, used), (None, []))
        self.assertEqual(overall_verdict(out), Verdict.ERROR)
        self.assertTrue(notes)

    def test_wvr_07_waiver_added_to_receipt_by_hand(self):
        self.check()
        st = load(self.rc)
        f = next(f for f in st["predicate"]["findings"] if f["checkId"] == "detect.black")
        f["waiver"] = "W-009"                                   # cites a waiver that is not recorded
        st["predicate"]["verdict"] = "waived"
        save(self.rc, st)
        code, res = run_json("verify", self.media, "--spec", self.spec, "--receipt", self.rc)
        self.assertEqual(code, 4)
        self.assertIn("WAIVER_INVALID", [r["code"] for r in res["reasons"]])

    def test_wvr_08_waived_cannot_be_relabelled_pass(self):
        self.check("--waivers", waivers_file(self.d, WAIVER))
        st = load(self.rc)
        st["predicate"]["verdict"] = "pass"
        save(self.rc, st)
        code, res = run_json("verify", self.media, "--spec", self.spec, "--receipt", self.rc)
        self.assertEqual(code, 4)
        self.assertIn("VERDICT_INCONSISTENT", [r["code"] for r in res["reasons"]])


@unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
class Gate(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.media = copy_media("black_frame", self.d)
        self.spec = write_spec(self.d)
        self.rc = self.d / "r.json"
        self.w = waivers_file(self.d, WAIVER)
        run("check", self.media, "--spec", self.spec, "--receipt", self.rc, "--waivers", self.w)

    def gate(self, *extra):
        return run("gate", self.media, "--spec", self.spec, "--receipt", self.rc, *extra)

    def test_gate_01_waived_without_policy_is_rejected(self):
        code, out, _ = self.gate()
        self.assertEqual(code, 3)
        self.assertIn("no acceptance policy", out)

    def test_gate_02_owner_file_accepts(self):
        owner = waivers_file(self.d, WAIVER, name="owner-waivers.json")
        decision = self.d / "decision.json"
        code, out, _ = self.gate("--accept-waivers-from", owner, "--decision-out", decision)
        self.assertEqual(code, 0)
        self.assertIn("GATE ACCEPTED WITH WAIVERS", out)
        rec = load(decision)
        self.assertEqual((rec["decision"], rec["verdict"], rec["acceptedWaivers"]), ("accepted", "waived", ["W-001"]))
        self.assertEqual(len(rec["policy"]["acceptedWaiversFileSha256"]), 64)
        self.assertEqual(len(rec["receipt"]["sha256"]), 64)

    def test_gate_03_receipt_waiver_must_match_owner_file_exactly(self):
        owner = waivers_file(self.d, dict(WAIVER, reason="A different justification entirely"), name="o.json")
        code, out, _ = self.gate("--accept-waivers-from", owner)
        self.assertEqual(code, 3)
        self.assertIn("not in the accepted waivers file", out)

    def test_gate_04_forged_waiver_in_receipt_is_rejected(self):
        st = load(self.rc)
        st["predicate"]["waivers"][0]["approvedBy"] = "Somebody else"
        save(self.rc, st)
        owner = waivers_file(self.d, WAIVER, name="o.json")
        code, _, _ = self.gate("--accept-waivers-from", owner)
        self.assertEqual(code, 3)

    def test_gate_05_waiver_expired_since_check(self):
        st = load(self.rc)
        old = (TODAY - dt.timedelta(days=2)).isoformat()
        st["predicate"]["waivers"][0]["expires"] = old
        save(self.rc, st)
        owner = waivers_file(self.d, dict(WAIVER, expires=old), name="o.json")
        code, out, _ = self.gate("--accept-waivers-from", owner)
        self.assertEqual(code, 3)
        self.assertIn("expired", out)

    def test_gate_06_missing_or_invalid_receipt(self):
        decision = self.d / "decision.json"
        code, _, _ = run("gate", self.media, "--spec", self.spec, "--receipt", self.d / "none.json",
                         "--decision-out", decision)
        self.assertEqual(code, 4)
        self.assertEqual(load(decision)["decision"], "rejected")
        other = copy_media("good", tmpdir())
        code, _, _ = run("gate", other, "--spec", self.spec, "--receipt", self.rc)
        self.assertEqual(code, 4)

    def test_gate_07_plain_fail_and_pass(self):
        d = tmpdir()
        spec = write_spec(d)
        for name, want in (("black_frame", 1), ("good", 0)):
            m = copy_media(name, d)
            run("check", m, "--spec", spec, "--receipt", d / f"{name}.json")
            code, res = run_json("gate", m, "--spec", spec, "--receipt", d / f"{name}.json")
            self.assertEqual((code, res["exitCode"]), (want, want), name)


if __name__ == "__main__":
    unittest.main()
