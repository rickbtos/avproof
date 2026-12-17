# SPDX-License-Identifier: Apache-2.0
"""Everything avproof learns about a media file comes from here.

Only local files are read. Every FFmpeg/ffprobe call passes
``-protocol_whitelist file`` so a crafted input (a playlist, a concat list)
cannot make avproof open a network connection (no network during checks).
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from avproof.errors import AvproofError

_URL = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]+:")


def require_local_file(path: Path, what: str = "MEDIA") -> Path:
    text = str(path)
    if _URL.match(text) and not re.match(r"^[a-zA-Z]:[\\/]", text):
        raise AvproofError(f"{what}_NOT_LOCAL", f"{text!r} looks like a URL; avproof reads local files only")
    p = Path(path)
    if not p.is_file():
        raise AvproofError(f"{what}_NOT_FOUND", f"{p} is not an existing regular file")
    return p


def find_tool(name: str) -> str:
    env = os.environ.get(f"AVPROOF_{name.upper()}")
    if env:
        if not Path(env).is_file():
            raise AvproofError("TOOL_NOT_FOUND", f"AVPROOF_{name.upper()}={env} does not exist")
        return env
    found = shutil.which(name)
    if not found:
        raise AvproofError("TOOL_NOT_FOUND", f"{name} not found on PATH (set AVPROOF_{name.upper()})")
    return found


#: Most output avproof keeps from one FFmpeg/ffprobe run (stdout and stderr each).
#: Output goes to temporary files first, so memory stays bounded whatever the tool prints.
MAX_TOOL_OUTPUT_BYTES = 64 * 1024 * 1024
#: Default limit for one tool run, in seconds; AVPROOF_TIMEOUT_S overrides it.
DEFAULT_TIMEOUT_S = 3600


def timeout_s() -> float:
    raw = os.environ.get("AVPROOF_TIMEOUT_S")
    if not raw:
        return DEFAULT_TIMEOUT_S
    try:
        value = float(raw)
    except ValueError:
        raise AvproofError("USAGE", f"AVPROOF_TIMEOUT_S={raw!r} is not a number of seconds") from None
    if not 1 <= value <= 7 * 24 * 3600:
        raise AvproofError("USAGE", "AVPROOF_TIMEOUT_S must be between 1 and 604800 seconds")
    return value


def run_bounded(argv: list[str], *, timeout: float, cwd: str | None = None, stdin_text: str | None = None,
                limit: int = MAX_TOOL_OUTPUT_BYTES) -> subprocess.CompletedProcess[str]:
    """Run ``argv`` without a shell; stdout/stderr go through temporary files.

    Raises TOOL_OUTPUT_TOO_LARGE when either stream exceeds ``limit`` bytes,
    TOOL_TIMEOUT when the run takes longer than ``timeout`` seconds.
    """
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.run(argv, input=stdin_text.encode("utf-8") if stdin_text is not None else None,
                                  stdout=out, stderr=err, cwd=cwd, timeout=timeout, check=False,
                                  stdin=None if stdin_text is not None else subprocess.DEVNULL)
        except FileNotFoundError:
            raise AvproofError("TOOL_NOT_FOUND", f"cannot execute {argv[0]}") from None
        except PermissionError:
            raise AvproofError("TOOL_NOT_FOUND", f"{argv[0]} is not executable") from None
        except subprocess.TimeoutExpired:
            raise AvproofError("TOOL_TIMEOUT", f"{Path(argv[0]).name} did not finish in {timeout:.0f} s "
                                               "(raise AVPROOF_TIMEOUT_S for long media)") from None
        texts = []
        for fh in (out, err):
            fh.seek(0)
            data = fh.read(limit + 1)
            if len(data) > limit:
                raise AvproofError("TOOL_OUTPUT_TOO_LARGE",
                                   f"{Path(argv[0]).name} printed more than {limit} bytes; nothing was decided")
            texts.append(data.decode("utf-8", errors="replace"))
    return subprocess.CompletedProcess(argv, proc.returncode, texts[0], texts[1])


def _run(argv: list[str], timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    return run_bounded(argv, timeout=timeout if timeout is not None else timeout_s())


def tool_version(tool: str) -> str:
    out = _run([tool, "-hide_banner", "-version"], timeout=60).stdout
    first = out.splitlines()[0] if out else ""
    m = re.match(r"\S+ version (\S+)", first)
    return m.group(1) if m else "unknown"


@dataclass
class Probe:
    ok: bool
    error: str = ""
    format: dict[str, Any] = field(default_factory=dict)
    streams: list[dict[str, Any]] = field(default_factory=list)

    def first(self, kind: str) -> dict[str, Any] | None:
        """First stream of ``kind`` ("video" or "audio").

        Cover art (a still picture attached to an audio file, ``disposition.attached_pic``)
        is not a video stream: an MP3/M4A/FLAC with artwork is an audio-only deliverable.
        """
        for s in self.streams:
            if s.get("codec_type") != kind:
                continue
            disposition = s.get("disposition") if isinstance(s.get("disposition"), dict) else {}
            if kind == "video" and disposition.get("attached_pic") == 1:
                continue
            return s
        return None


def safe_float(value: Any) -> float | None:
    """A finite float from ffprobe/ffmpeg text, or None ("N/A", "", "nan", "inf", garbage)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def stream_duration(stream: dict[str, Any] | None) -> float | None:
    """Duration of one stream in seconds, or None when the container does not record it.

    ffprobe gives ``duration`` for most containers. Matroska/WebM keep it in a
    per-stream ``DURATION`` tag (``HH:MM:SS.nnnnnnnnn``) instead, so that tag
    is read when ``duration`` is missing (DEF-02, 0.1.2).
    """
    if not stream:
        return None
    d = safe_float(stream.get("duration"))
    if d is not None and d >= 0:
        return d
    tags = stream.get("tags") if isinstance(stream.get("tags"), dict) else {}
    for key, raw in tags.items():
        if str(key).upper() != "DURATION" or not isinstance(raw, str):
            continue
        m = re.fullmatch(r"\s*(\d+):([0-5]?\d):([0-5]?\d(?:\.\d+)?)\s*", raw)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return None


def probe(media: Path, ffprobe: str) -> Probe:
    proc = _run([ffprobe, "-v", "error", "-protocol_whitelist", "file", "-print_format", "json",
                 "-show_format", "-show_streams", str(media)], timeout=300)
    if proc.returncode != 0:
        return Probe(ok=False, error=(proc.stderr.strip().splitlines() or ["ffprobe failed"])[-1])
    try:
        data = json.loads(proc.stdout)
    except (json.JSONDecodeError, RecursionError):
        return Probe(ok=False, error="ffprobe returned unreadable output")
    fmt = data.get("format", {}) if isinstance(data, dict) else None
    streams = data.get("streams", []) if isinstance(data, dict) else None
    if not isinstance(fmt, dict) or not isinstance(streams, list) or not all(isinstance(s, dict) for s in streams):
        return Probe(ok=False, error="ffprobe returned output avproof does not understand")
    return Probe(ok=True, format=fmt, streams=streams)


def video_pts(media: Path, ffprobe: str, stream_index: int | None = None) -> list[float]:
    """Presentation timestamps of one video stream (``stream_index``, default the first)."""
    select = str(stream_index) if stream_index is not None else "v:0"
    proc = _run([ffprobe, "-v", "error", "-protocol_whitelist", "file", "-select_streams", select,
                 "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(media)], timeout=max(1800, timeout_s()))
    if proc.returncode != 0:
        raise AvproofError("PROBE_FAILED", "ffprobe could not list video packets")
    values = []
    for line in proc.stdout.split():
        value = safe_float(line.strip().rstrip(","))
        if value is not None:  # "N/A" and anything unreadable carry no timestamp
            values.append(value)
    return sorted(values)


@dataclass
class DecodeReport:
    returncode: int
    errors: list[str]
    black: list[tuple[float, float | None]]
    freeze: list[tuple[float, float | None]]
    silence: list[tuple[float, float | None]]
    integrated_lufs: float | None
    true_peak_dbtp: float | None
    loudness_measured: bool


_FLOAT = r"(-?[0-9]+(?:\.[0-9]+)?(?:e[-+]?[0-9]+)?|-?inf|nan)"


def _num(text: str) -> float:
    return float(text)


def decode(media: Path, ffmpeg: str, *, video_index: int | None, audio_index: int | None,
           black: dict[str, Any] | None, freeze: dict[str, Any] | None, silence: dict[str, Any] | None,
           loudness: bool) -> DecodeReport:
    """One full decode pass that produces every detector's events.

    ``video_index``/``audio_index`` are the ffprobe stream indexes to decode,
    or None when the file has no such stream (or it is not needed). The filter
    graph only names streams that exist, so an audio-only deliverable (WAV,
    M4A, FLAC, MP3) is decoded through its audio branch alone (DEF-01, 0.1.2);
    0.1.1 always referenced ``[0:v:0]`` and FFmpeg refused audio-only files.

    Detector thresholds come from the spec; a segment is reported whatever its
    length (``d=0`` for black, the spec limit for freeze/silence) and the
    decision is made later in checks/builtin.py, where allowlists apply.
    """
    graph: list[str] = []
    maps: list[str] = []
    if video_index is not None:
        vchain = []
        if black is not None:
            pix = black.get("threshold", 0.10)
            vchain.append(f"blackdetect=d=0:pix_th={pix}")
        if freeze is not None:
            noise = freeze.get("threshold", 0.001)
            vchain.append(f"freezedetect=n={noise}:d={max(freeze['max_duration_s'], 0.01)}")
        graph.append(f"[0:{int(video_index)}]{','.join(vchain) or 'null'}[vout]")
        maps += ["-map", "[vout]", "-f", "null", "-"]
    if audio_index is not None:
        achain = []
        if loudness:
            achain.append("ebur128=peak=true:framelog=verbose")
        if silence is not None:
            noise_db = silence.get("threshold", -60)
            achain.append(f"silencedetect=n={noise_db}dB:d={max(silence['max_duration_s'], 0.01)}")
        graph.append(f"[0:{int(audio_index)}]{','.join(achain) or 'anull'}[aout]")
        maps += ["-map", "[aout]", "-f", "null", "-"]
    argv = [ffmpeg, "-hide_banner", "-nostats", "-nostdin", "-loglevel", "level+info",
            "-protocol_whitelist", "file", "-i", str(media)]
    if graph:
        argv += ["-filter_complex", ";".join(graph), *maps]
    else:  # no audio or video stream to decode: let FFmpeg read every stream it can
        argv += ["-map", "0", "-f", "null", "-"]
    proc = _run(argv)
    log = proc.stderr
    errors = [ln.strip() for ln in log.splitlines() if re.search(r"\[(error|fatal|panic)\]", ln)]

    black_events = [(_num(a), _num(b)) for a, b in
                    re.findall(rf"black_start:{_FLOAT}\s+black_end:{_FLOAT}", log)]
    freeze_events = _pair_events(log, r"lavfi\.freezedetect\.freeze_start:\s*" + _FLOAT,
                                 r"lavfi\.freezedetect\.freeze_end:\s*" + _FLOAT)
    silence_events = _pair_events(log, r"silence_start:\s*" + _FLOAT, r"silence_end:\s*" + _FLOAT)

    integrated = peak = None
    measured = False
    summary = log.rfind("Summary:")
    if loudness and summary != -1:
        tail = log[summary:]
        m = re.search(r"I:\s+" + _FLOAT + r" LUFS", tail)
        if m:
            integrated = _num(m.group(1))
            measured = True
        tp = tail.find("True peak:")
        if tp != -1:
            m = re.search(r"Peak:\s+" + _FLOAT + r" dBFS", tail[tp:])
            if m:
                peak = _num(m.group(1))
    return DecodeReport(proc.returncode, errors, black_events, freeze_events, silence_events,
                        integrated, peak, measured)


def _pair_events(log: str, start_re: str, end_re: str) -> list[tuple[float, float | None]]:
    events: list[tuple[float, float | None]] = []
    pending: float | None = None
    for m in re.finditer(f"(?:{start_re})|(?:{end_re})", log):
        if m.group(1) is not None:
            if pending is not None:
                events.append((pending, None))
            pending = _num(m.group(1))
        elif pending is not None:
            events.append((pending, _num(m.group(2))))
            pending = None
    if pending is not None:
        events.append((pending, None))  # still active at end of stream
    return events
