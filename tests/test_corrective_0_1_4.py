# SPDX-License-Identifier: Apache-2.0
"""Regression tests for 0.1.4, after the first GitHub run of 0.1.3 (2026-12-17).

The CI `action` job ran the demo before installing avproof's dependencies, so
the demo stopped with DEPENDENCY_MISSING and the composite Action never ran.
The private CI guide also gave 14 jobs for a full run; the workflow has 17.
"""

from __future__ import annotations

import hashlib
import json
import re
import unittest

from _support import ROOT
from test_corrective_0_1_2 import WORKSPACE


def workflow() -> dict:
    import yaml
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


def job_count(doc: dict) -> int:
    total = 0
    for job in doc["jobs"].values():
        n = 1
        for values in ((job.get("strategy") or {}).get("matrix") or {}).values():
            if isinstance(values, list):
                n *= len(values)
        total += n
    return total


class ActionJob(unittest.TestCase):
    def test_action_job_installs_avproof_before_the_demo(self):
        runs = [s.get("run", "") for s in workflow()["jobs"]["action"]["steps"]]
        demo = next(i for i, r in enumerate(runs) if "run_demo.py" in r)
        install = [i for i, r in enumerate(runs) if re.search(r"pip install \.(\s|$)", r)]
        self.assertTrue(install and install[0] < demo, "the action job must install avproof before the demo")

    def test_every_job_that_runs_the_demo_installs_first(self):
        for name, job in workflow()["jobs"].items():
            runs = [s.get("run", "") for s in job.get("steps", [])]
            demo = [i for i, r in enumerate(runs) if "run_demo.py" in r]
            if not demo:
                continue
            with self.subTest(job=name):
                install = [i for i, r in enumerate(runs) if "pip install" in r]
                self.assertTrue(install and install[0] < demo[0])

    def test_action_job_still_runs_the_composite_action_twice(self):
        steps = workflow()["jobs"]["action"]["steps"]
        self.assertEqual([s.get("id") for s in steps if s.get("uses") == "./"], ["check", "gate"])


class PrivateCiGuide(unittest.TestCase):
    def test_job_count_matches_the_workflow(self):
        n = job_count(workflow())
        self.assertEqual(n, 17)
        text = (ROOT / "docs" / "testing" / "private-ci.md").read_text(encoding="utf-8")
        self.assertEqual([int(m) for m in re.findall(r"full run is (\d+) jobs", text)], [n])


class ArchivedRelease013(unittest.TestCase):
    def setUp(self):
        if not (WORKSPACE / "checkpoints").is_dir():
            self.skipTest("workspace files not present (repository or package only)")

    def test_0_1_3_release_archived_unchanged(self):
        manifest = json.loads((WORKSPACE / "checkpoints" / "0.1.3" / "manifest_0.1.3.json")
                              .read_text(encoding="utf-8"))["files"]
        for name in ("avproof-0.1.3-py3-none-any.whl", "avproof-0.1.3.tar.gz"):
            with self.subTest(name=name):
                p = WORKSPACE / "archive" / "releases" / "0.1.3" / name
                self.assertTrue(p.is_file(), p)
                self.assertFalse((WORKSPACE / "release" / name).exists())
                self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), manifest[f"release/{name}"])


if __name__ == "__main__":
    unittest.main()
