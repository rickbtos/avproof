# SPDX-License-Identifier: Apache-2.0
"""Reproducible end-to-end demo of avproof.

    python examples/demo/run_demo.py [--keep DIR]

Generates synthetic clips with FFmpeg (no real media, no network), then runs
the real ``avproof`` command line through the scenarios below and checks each
exit code. Exits 0 only if every scenario behaves as documented.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import fixtures  # noqa: E402

SPEC = HERE / "demo-spec.yaml"
AUDIO_SPEC = ROOT / "examples" / "specs" / "audio-master-wav.yaml"
WAIVER = {"avproof_waivers": "0.1", "waivers": [{
    "id": "W-DEMO-1", "check": "detect.black", "reason": "One-frame flash approved by the editor",
    "approved_by": "Demo editor"}]}


def avproof(*args) -> tuple[int, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "avproof", *map(str, args)]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    return proc.returncode, proc.stdout + proc.stderr


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--keep", help="write the clips and receipts here instead of a temporary folder")
    a = ap.parse_args()
    work = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="avproof-demo-"))
    work.mkdir(parents=True, exist_ok=True)
    print(f"working folder: {work}")
    print("generating synthetic clips with FFmpeg ...")
    good = fixtures.good(work)
    other = fixtures.other_good(work)
    flash = fixtures.black_frame(work)
    fade = fixtures.opening_black(work)
    master = fixtures.audio_wav(work)
    silence = fixtures.silent_audio(work)
    waivers = work / "waivers.json"
    waivers.write_text(json.dumps(WAIVER, indent=2), encoding="utf-8")
    owner = work / "owner-accepted-waivers.json"
    shutil.copyfile(waivers, owner)
    intent = work / "spec-with-intent.yaml"
    intent.write_text(SPEC.read_text(encoding="utf-8").replace(
        "  threshold: 0.10\n",
        "  threshold: 0.10\n  allow:\n    - {start: 0.0, end: 0.3, reason: \"opening fade from black\"}\n", 1),
        encoding="utf-8")
    tampered = work / "tampered.avproof.json"

    def tamper():
        st = json.loads((work / "flash.json").read_text(encoding="utf-8"))
        for f in st["predicate"]["findings"]:
            if f["verdict"] == "fail":
                f["verdict"] = "pass"
        st["predicate"]["verdict"] = "pass"
        tampered.write_text(json.dumps(st, indent=2), encoding="utf-8")

    steps = [
        ("clean clip passes", 0, ["check", good, "--spec", SPEC, "--receipt", work / "good.json"]),
        ("receipt verifies, and re-measuring reproduces it", 0,
         ["verify", good, "--spec", SPEC, "--receipt", work / "good.json", "--recheck"]),
        ("receipt does not fit a different clip", 4, ["verify", other, "--spec", SPEC, "--receipt", work / "good.json"]),
        ("one black frame fails", 1, ["check", flash, "--spec", SPEC, "--receipt", work / "flash.json"]),
        ("editing the receipt to 'pass' is caught", 4, [tamper, "verify", flash, "--spec", SPEC, "--receipt", tampered]),
        ("an approved waiver gives 'waived', not 'pass'", 3,
         ["check", flash, "--spec", SPEC, "--receipt", work / "flash-waived.json", "--waivers", waivers]),
        ("the gate rejects 'waived' without a policy", 3,
         ["gate", flash, "--spec", SPEC, "--receipt", work / "flash-waived.json"]),
        ("the gate accepts it with the owner's waivers file", 0,
         ["gate", flash, "--spec", SPEC, "--receipt", work / "flash-waived.json",
          "--accept-waivers-from", owner, "--decision-out", work / "decision.json"]),
        ("an opening fade fails when not declared", 1, ["check", fade, "--spec", SPEC, "--receipt", work / "fade.json"]),
        ("the same fade passes when the spec declares it", 0,
         ["check", fade, "--spec", intent, "--receipt", work / "fade-intent.json"]),
        ("an audio-only WAV master passes its audio spec", 0,
         ["check", master, "--spec", AUDIO_SPEC, "--receipt", work / "master.json"]),
        ("and its receipt verifies by re-measuring", 0,
         ["verify", master, "--spec", AUDIO_SPEC, "--receipt", work / "master.json", "--recheck"]),
        ("pure silence has no measurable loudness: error, not pass", 2,
         ["check", silence, "--spec", AUDIO_SPEC, "--receipt", work / "silence.json"]),
    ]
    failures = 0
    for i, (title, want, args) in enumerate(steps, 1):
        if callable(args[0]):
            args[0]()
            args = args[1:]
        code, out = avproof(*args)
        ok = code == want
        failures += not ok
        print(f"\n[{i:2}] {title}\n     $ avproof {' '.join(Path(x).name if isinstance(x, Path) else x for x in args)}")
        print("     " + out.strip().replace("\n", "\n     "))
        print(f"     exit {code} (expected {want}) {'OK' if ok else 'UNEXPECTED'}")
    print(f"\n{len(steps) - failures}/{len(steps)} scenarios behaved as documented.")
    if not a.keep:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
