# SPDX-License-Identifier: Apache-2.0
"""The GitHub Action's argument building, run locally with bash and a stub avproof (DEF-08).

This is not a GitHub run: the composite action has not been executed on
GitHub-hosted runners (see docs/testing/test-report.md). What is tested here
is the ``run`` step itself, taken verbatim from action.yml, with the same
environment variables GitHub would set, and an ``avproof`` stand-in that
records the arguments it receives.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

from _support import ROOT, tmpdir

STUB = "#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > \"$STUB_ARGS\"\necho '{\"stub\": true}'\nexit \"${STUB_EXIT:-0}\"\n"


def find_bash() -> str | None:
    """bash, but never the WSL launcher in the Windows system folder (it runs another OS)."""
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            for cand in (Path(git).resolve().parent.parent / "bin" / "bash.exe",
                         Path(git).resolve().parent.parent / "usr" / "bin" / "bash.exe"):
                if cand.is_file():
                    return str(cand)
        found = shutil.which("bash")
        if found and "system32" not in found.lower():
            return found
        return None
    return shutil.which("bash")


BASH = find_bash()


def run_script() -> str:
    import yaml
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    return next(s for s in action["runs"]["steps"] if s.get("id") == "run")["run"]


@unittest.skipUnless(BASH, "bash not available")
class ActionRunStep(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.bin = self.d / "bin"
        self.bin.mkdir()
        stub = self.bin / "avproof"
        stub.write_bytes(STUB.encode("ascii"))
        stub.chmod(0o755)
        self.args_file = self.d / "args.txt"
        self.out_file = self.d / "github_output.txt"
        self.out_file.write_text("", encoding="utf-8")
        self.runner_temp = self.d / "runner_temp"
        self.runner_temp.mkdir()

    def action(self, stub_exit: int = 0, **inputs: str) -> tuple[int, list[str] | None, dict[str, str]]:
        env = dict(os.environ)
        defaults = {"media": "clip.mp4", "spec": "spec.yaml", "receipt": "", "command": "check", "waivers": "",
                    "import": "", "accept": "", "require": "", "recheck": "false", "decision": "", "json": "false"}
        defaults.update(inputs)
        for k, v in defaults.items():
            env["IN_" + k.upper()] = v
        env.update(AVPROOF_BIN=self.bin.as_posix(), GITHUB_OUTPUT=self.out_file.as_posix(),
                   RUNNER_TEMP=self.runner_temp.as_posix(), STUB_ARGS=self.args_file.as_posix(),
                   STUB_EXIT=str(stub_exit))
        if self.args_file.exists():
            self.args_file.unlink()
        self.out_file.write_text("", encoding="utf-8")
        r = subprocess.run([BASH, "-c", run_script()], env=env, cwd=str(self.d), capture_output=True,
                           text=True, timeout=60)
        args = self.args_file.read_text(encoding="utf-8").splitlines() if self.args_file.exists() else None
        outputs = dict(line.split("=", 1) for line in self.out_file.read_text(encoding="utf-8").splitlines() if "=" in line)
        return r.returncode, args, outputs

    def test_def08_action_check_with_imports_and_waivers(self):
        code, args, out = self.action(waivers="w.yaml", receipt="r.json",
                                      **{"import": " qc-skill=a.json \r\n\r\nrendercheck=b.json\r\n"})
        self.assertEqual(code, 0)
        self.assertEqual(args, ["check", "clip.mp4", "--spec", "spec.yaml", "--receipt", "r.json",
                                "--waivers", "w.yaml", "--import", "qc-skill=a.json", "--import", "rendercheck=b.json"])
        self.assertEqual((out["exit-code"], out["receipt"]), ("0", "r.json"))

    def test_def08_action_default_receipt_name(self):
        code, args, out = self.action()
        self.assertEqual(code, 0)
        self.assertEqual(args[-2:], ["--receipt", "clip.mp4.avproof.json"])
        self.assertEqual(out["receipt"], "clip.mp4.avproof.json")

    def test_def08_action_gate_with_every_policy_option(self):
        code, args, out = self.action(stub_exit=3, command="gate", receipt="r.json", recheck="true", json="true",
                                      require="qc-skill\nrendercheck\n", accept="ok.yaml", decision="d.json")
        self.assertEqual(code, 3)
        self.assertEqual(args, ["gate", "clip.mp4", "--spec", "spec.yaml", "--receipt", "r.json", "--recheck",
                                "--require-checker", "qc-skill", "--require-checker", "rendercheck",
                                "--accept-waivers-from", "ok.yaml", "--decision-out", "d.json", "--json"])
        self.assertEqual((out["exit-code"], out["decision"]), ("3", "d.json"))
        result = Path(out["result-json"])
        self.assertEqual(result.name, "avproof-result.json")
        self.assertTrue(out["result-json"].startswith(self.runner_temp.as_posix() + "/avproof-result."))
        self.assertIn('"stub": true', result.read_text(encoding="utf-8"))

    def test_new03_two_json_calls_keep_both_results(self):
        # NEW-03 (0.1.3): two avproof steps in one job used to share one result-json path.
        _, _, first = self.action(json="true", receipt="first.json")
        _, _, second = self.action(stub_exit=1, command="verify", receipt="first.json", json="true")
        self.assertNotEqual(first["result-json"], second["result-json"])
        for out in (first, second):
            path = Path(out["result-json"])
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.parent.parent, self.runner_temp)
            self.assertIn('"stub": true', path.read_text(encoding="utf-8"))
        self.assertEqual(second["exit-code"], "1")

    def test_def08_action_verify_with_required_checkers(self):
        code, args, _ = self.action(command="verify", receipt="r.json", require="qc-skill")
        self.assertEqual(code, 0)
        self.assertEqual(args, ["verify", "clip.mp4", "--spec", "spec.yaml", "--receipt", "r.json",
                                "--require-checker", "qc-skill"])

    def test_def08_action_refuses_inputs_of_another_command(self):
        cases = [dict(command="check", decision="d.json"), dict(command="check", accept="ok.yaml"),
                 dict(command="check", require="qc-skill"), dict(command="check", recheck="true"),
                 dict(command="verify", waivers="w.yaml"), dict(command="verify", **{"import": "qc-skill=a.json"}),
                 dict(command="verify", decision="d.json"), dict(command="verify", accept="ok.yaml"),
                 dict(command="gate", waivers="w.yaml"), dict(command="release"),
                 dict(command="check", recheck="yes"), dict(command="gate", json="1")]
        for case in cases:
            with self.subTest(**case):
                code, args, out = self.action(**case)
                self.assertEqual(code, 2)
                self.assertIsNone(args, "avproof must not run")
                self.assertEqual(out.get("exit-code"), "2")
