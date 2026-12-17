# SPDX-License-Identifier: Apache-2.0
"""Shared helpers: fixtures are generated once per test process."""

from __future__ import annotations

import atexit
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples" / "demo"))

import fixtures  # noqa: E402

from avproof.cli import main  # noqa: E402

DATA = ROOT / "tests" / "data"
HAVE_FFMPEG = bool((os.environ.get("AVPROOF_FFMPEG") or shutil.which("ffmpeg"))
                   and (os.environ.get("AVPROOF_FFPROBE") or shutil.which("ffprobe")))
NEED_FFMPEG = "FFmpeg/ffprobe not found; media tests are skipped"

_TMP = Path(tempfile.mkdtemp(prefix="avproof-tests-"))
atexit.register(shutil.rmtree, _TMP, True)
_MEDIA: dict[str, Path] = {}

SPEC = {
    "avproof_spec": "0.1",
    "name": "test-320p",
    "container": {"format": ["mp4"]},
    "video": {"codec": ["h264"], "width": 320, "height": 180, "fps": {"value": 24, "tolerance": 0.01},
              "constant_frame_rate": True, "max_pts_jitter_s": 0.008},
    "audio": {"required": True, "codec": ["aac"], "sample_rate": 48000, "channels": 2},
    "duration": {"value": 3, "tolerance": 0.1},
    "sync": {"max_av_duration_diff_s": 0.25},
    "loudness": {"integrated_lufs": {"value": -14, "tolerance": 1}, "true_peak_dbtp_max": -1.0},
    "black_frames": {"max_duration_s": 0.04, "threshold": 0.10},
    "freeze": {"max_duration_s": 1.0, "threshold": 0.001},
    "silence": {"max_duration_s": 0.5, "threshold": -45},
}


def tmpdir() -> Path:
    return Path(tempfile.mkdtemp(dir=_TMP))


def media(name: str) -> Path:
    """Path to a fixture (generated on first use, shared, never modified by tests)."""
    if name not in _MEDIA:
        d = _TMP / "media"
        d.mkdir(exist_ok=True)
        _MEDIA[name] = getattr(fixtures, name)(d)
    return _MEDIA[name]


def copy_media(name: str, d: Path) -> Path:
    src = media(name)
    dst = d / src.name
    shutil.copyfile(src, dst)
    return dst


def write_spec(d: Path, spec: dict | None = None, name: str = "spec.json") -> Path:
    p = d / name
    p.write_text(json.dumps(spec if spec is not None else SPEC, indent=2), encoding="utf-8")
    return p


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


def run_json(*argv: str) -> tuple[int, dict]:
    code, out, err = run(*argv, "--json")
    try:
        return code, json.loads(out)
    except json.JSONDecodeError:
        raise AssertionError(f"no JSON on stdout (exit {code}): {out!r} {err!r}") from None


def load(p: Path) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p: Path, doc: dict) -> None:
    Path(p).write_text(json.dumps(doc, indent=2), encoding="utf-8")
