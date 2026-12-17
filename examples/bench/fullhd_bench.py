# SPDX-License-Identifier: Apache-2.0
"""Full HD benchmark: synthetic 1080p media of a chosen length through check and verify --recheck.

    python examples/bench/fullhd_bench.py --seconds 600 --out bench-out

Generates a 1920x1080 25 fps H.264 + stereo AAC file with FFmpeg lavfi
sources (no real media), checks it against ``fullhd-spec.yaml``, then runs
``verify --recheck`` on the receipt, and prints wall time, the media's size
and peak memory as JSON. Peak memory is avproof's own process; on Linux and
macOS the largest child process (FFmpeg/ffprobe) is reported too.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from avproof.cli import main  # noqa: E402

TONE_GAIN = 2.26  # 1 kHz sine at this gain is about -14 LUFS (see examples/demo/fixtures.py)


def make_media(out: Path, seconds: int) -> float:
    ffmpeg = os.environ.get("AVPROOF_FFMPEG") or shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ffmpeg not found")
    t0 = time.perf_counter()
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                    "-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate=25:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=1000:sample_rate=48000:duration={seconds}",
                    "-af", f"volume={TONE_GAIN}", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-g", "50", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-movflags", "+faststart",
                    str(out)], check=True, stdin=subprocess.DEVNULL)
    return time.perf_counter() - t0


def peak_memory() -> dict[str, float | None]:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi")
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        return {"avproof_peak_mib": round(pmc.PeakWorkingSetSize / 2**20, 1), "largest_child_peak_mib": None}
    import resource
    scale = 1 if sys.platform == "darwin" else 1024  # ru_maxrss: bytes on macOS, KiB on Linux
    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale
    kids = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * scale
    return {"avproof_peak_mib": round(own / 2**20, 1), "largest_child_peak_mib": round(kids / 2**20, 1)}


def timed(*argv: str) -> tuple[int, float]:
    t0 = time.perf_counter()
    code = main([str(a) for a in argv])
    return code, time.perf_counter() - t0


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=600)
    ap.add_argument("--out", default="bench-out")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    media = out / f"fullhd-{a.seconds}s.mp4"
    spec = out / "fullhd-spec.yaml"
    spec.write_text((HERE / "fullhd-spec.yaml").read_text(encoding="utf-8").replace("@SECONDS@", str(a.seconds)),
                    encoding="utf-8")
    gen = make_media(media, a.seconds)
    receipt = out / (media.name + ".avproof.json")
    check_code, check_s = timed("check", media, "--spec", spec, "--receipt", receipt)
    verify_code, verify_s = timed("verify", media, "--spec", spec, "--receipt", receipt, "--recheck")
    result = {
        "platform": platform.platform(), "python": platform.python_version(),
        "media": {"seconds": a.seconds, "size_mib": round(media.stat().st_size / 2**20, 1),
                  "format": "1920x1080 25 fps H.264 + AAC stereo 48 kHz"},
        "generate_s": round(gen, 1),
        "check": {"exit": check_code, "seconds": round(check_s, 1), "x_realtime": round(a.seconds / check_s, 1)},
        "verify_recheck": {"exit": verify_code, "seconds": round(verify_s, 1)},
        "receipt_bytes": receipt.stat().st_size,
        **peak_memory(),
    }
    print(json.dumps(result, indent=2))
    return 0 if (check_code, verify_code) == (0, 0) else 1


if __name__ == "__main__":
    raise SystemExit(run())
