# SPDX-License-Identifier: Apache-2.0
"""avproof's own checker ("avproof-builtin").

Each check is split in two (ADR-0004):

* **measure**: read the media once (ffprobe + one FFmpeg decode) and record
  raw measurements in the finding's ``measured`` field;
* **evaluate**: a pure function of ``measured`` and the spec.

``avproof verify`` calls the same ``evaluate`` on the measurements stored in
a receipt, so a receipt whose verdicts do not follow from its own
measurements and spec is rejected without decoding the media again. Forging
the measurements themselves is only caught by ``verify --recheck`` (which
measures again) or by a signature (ADR-0001).
"""

from __future__ import annotations

import math
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

from avproof import __version__
from avproof.media import decode, find_tool, probe, safe_float, stream_duration, tool_version, video_pts
from avproof.model import CheckerIdentity, CheckResult, Finding, Provenance, Severity, Verdict

CHECKER = "avproof-builtin"
DETECTORS = {"detect.black": "black_frames", "detect.freeze": "freeze", "detect.silence": "silence"}
_EPS = 1e-6


def _r(x: Any) -> float | None:
    """Round a measurement for the receipt; None when it is missing or not a finite number.

    A receipt is JSON (no NaN/Infinity), and a non-finite value is not a
    measurement, so it is stored as None and evaluates to ``error`` (DEF-02).
    """
    value = safe_float(x)
    return None if value is None else round(value, 6)


def _rate(text: Any) -> float | None:
    try:
        f = Fraction(text if isinstance(text, str) else "")
        return float(f) if f > 0 else None
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def _int(x: Any) -> int | None:
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    value = safe_float(x)
    return int(value) if value is not None and value.is_integer() else None


# ---------------------------------------------------------------- check set

def needs_video(spec: dict[str, Any]) -> bool:
    return any(k in spec for k in ("video", "black_frames", "freeze", "sync"))


def needs_audio(spec: dict[str, Any]) -> bool:
    return any(k in spec for k in ("audio", "loudness", "silence", "sync"))


def audio_expected(spec: dict[str, Any]) -> bool:
    return spec["audio"]["required"] if "audio" in spec else True


def expected_check_ids(spec: dict[str, Any], *, readable: bool, video_present: bool,
                       audio_present: bool) -> list[str]:
    """The exact set of built-in checks a spec implies. Used by check and verify."""
    if not readable:
        return ["media.readable"]
    ids = ["media.readable", "decode.integrity"]
    if "container" in spec:
        ids.append("container.format")
    if "duration" in spec:
        ids.append("duration")
    if needs_video(spec):
        ids.append("video.present")
        if video_present:
            v = spec.get("video", {})
            ids += [cid for key, cid in (("codec", "video.codec"), ("width", "video.width"),
                                         ("height", "video.height"), ("fps", "video.fps"),
                                         ("constant_frame_rate", "video.constant_frame_rate"),
                                         ("max_pts_jitter_s", "video.pts_jitter")) if key in v]
            ids += [cid for cid, sec in DETECTORS.items() if sec in spec and cid != "detect.silence"]
    if needs_audio(spec):
        ids.append("audio.present")
        if audio_present:
            a = spec.get("audio", {})
            ids += [cid for key, cid in (("codec", "audio.codec"), ("sample_rate", "audio.sample_rate"),
                                         ("channels", "audio.channels")) if key in a]
            lo = spec.get("loudness", {})
            ids += [cid for key, cid in (("integrated_lufs", "loudness.integrated"),
                                         ("true_peak_dbtp_max", "loudness.true_peak")) if key in lo]
            if "silence" in spec:
                ids.append("detect.silence")
    if "sync" in spec and video_present and audio_present:
        ids.append("sync.av_duration")
    return ids


# ---------------------------------------------------------------- evaluate

Result = tuple[Verdict, str, dict[str, Any], tuple[dict[str, Any], ...]]

#: Message prefix of a built-in finding whose measurement is missing, not a number,
#: or not meaningful. Such a finding is an ``error``: it is never a pass, and since
#: waivers only cover failures it can never be waived (DEF-02, 0.1.2).
INCONCLUSIVE = "inconclusive: "
#: ebur128 reports the absolute gate (-70 LUFS) when no 400 ms block passed it:
#: the integrated loudness of a clip shorter than one block, or of silence, is undefined.
LUFS_ABSOLUTE_GATE = -70.0
#: How a true peak of -inf (digital silence) is stored, since JSON has no infinity.
SILENT_PEAK_DBTP = -1000.0


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _inconclusive(what: str, expected: dict[str, Any]) -> Result:
    return (Verdict.ERROR, INCONCLUSIVE + what, expected, ())


def _ok(cond: bool, msg_ok: str, msg_bad: str, expected: dict[str, Any]) -> Result:
    return (Verdict.PASS if cond else Verdict.FAIL, msg_ok if cond else msg_bad, expected, ())


def _within(value: float, target: dict[str, Any], default_tol: float) -> bool:
    return abs(value - target["value"]) <= target.get("tolerance", default_tol) + _EPS


def _eval_readable(m: dict[str, Any], s: dict[str, Any]) -> Result:
    return _ok(m.get("readable") is True, "media opened", f"media could not be read: {m.get('error', '')}", {"readable": True})


def _eval_decode(m: dict[str, Any], s: dict[str, Any]) -> Result:
    n, code = m.get("errorCount"), m.get("exitCode")
    exp = {"errorCount": 0, "exitCode": 0}
    if not isinstance(n, int) or isinstance(n, bool) or not isinstance(code, int) or isinstance(code, bool):
        return _inconclusive("the decode pass reported no error count or exit code", exp)
    return _ok(n == 0 and code == 0, "decoded without errors", f"{n} decode error(s), ffmpeg exit {code}", exp)


def _eval_container(m: dict[str, Any], s: dict[str, Any]) -> Result:
    want = s["container"]["format"]
    name = m.get("formatName")
    if not isinstance(name, str) or not name:
        return _inconclusive("the container format could not be read", {"format": want})
    names = name.split(",")
    return _ok(any(w in names for w in want), f"container {name}",
               f"container {name} is not one of {want}", {"format": want})


def _eval_duration(m: dict[str, Any], s: dict[str, Any]) -> Result:
    d, t = m.get("seconds"), s["duration"]
    exp = {"value": t["value"], "tolerance": t.get("tolerance", 0.1)}
    if not _finite(d):
        return _inconclusive("the media duration could not be measured", exp)
    return _ok(_within(d, t, 0.1), f"{d} s", f"duration {d} s, expected {t['value']} ± {exp['tolerance']} s", exp)


def _presence(kind: str, expected: bool) -> Callable[[dict[str, Any], dict[str, Any]], Result]:
    def ev(m: dict[str, Any], s: dict[str, Any]) -> Result:
        exp = audio_expected(s) if kind == "audio" else expected
        present = m.get("present")
        if not isinstance(present, bool):
            return _inconclusive(f"whether a {kind} stream is present is unknown",
                                 {"present": True if exp else "optional"})
        if not exp:
            return (Verdict.PASS, f"{kind} {'present' if present else 'absent'} (not required)", {"present": "optional"}, ())
        return _ok(present, f"{kind} stream present", f"no {kind} stream", {"present": True})
    return ev


def _eq(section: str, key: str, field: str) -> Callable[[dict[str, Any], dict[str, Any]], Result]:
    def ev(m: dict[str, Any], s: dict[str, Any]) -> Result:
        want, got = s[section][key], m.get(field)
        if got is None or isinstance(got, float) and not math.isfinite(got):
            return _inconclusive(f"{field} could not be read from the stream", {field: want})
        if isinstance(want, list):
            return _ok(got in want, f"{field} {got}", f"{field} {got} is not one of {want}", {field: want})
        return _ok(got == want, f"{field} {got}", f"{field} {got}, expected {want}", {field: want})
    return ev


def _eval_fps(m: dict[str, Any], s: dict[str, Any]) -> Result:
    t, got = s["video"]["fps"], m.get("fps")
    exp = {"value": t["value"], "tolerance": t.get("tolerance", 0.01)}
    if not _finite(got):
        return _inconclusive("the frame rate could not be measured", exp)
    return _ok(_within(got, t, 0.01), f"{got} fps", f"{got} fps, expected {t['value']} ± {exp['tolerance']}", exp)


def _eval_cfr(m: dict[str, Any], s: dict[str, Any]) -> Result:
    if not s["video"]["constant_frame_rate"]:
        return (Verdict.PASS, "constant frame rate not required", {"constant": False}, ())
    r, a = m.get("rFrameRate"), m.get("avgFrameRate")
    if not _finite(r) or not _finite(a) or r <= 0 or a <= 0:
        return _inconclusive("the nominal or average frame rate could not be measured", {"constant": True})
    same = abs(r - a) <= max(r, a) * 0.001
    return _ok(same, "nominal and average frame rates agree",
               f"nominal {r} fps differs from average {a} fps (variable frame rate)", {"constant": True})


def _eval_jitter(m: dict[str, Any], s: dict[str, Any]) -> Result:
    limit, got = s["video"]["max_pts_jitter_s"], m.get("maxPtsJitterS")
    if not _finite(got):
        return _inconclusive("timestamp jitter needs at least two video timestamps and a frame rate",
                             {"maxPtsJitterS": limit})
    return _ok(got <= limit + _EPS, f"max timestamp jitter {got} s",
               f"timestamp jitter {got} s exceeds {limit} s", {"maxPtsJitterS": limit})


def _eval_sync(m: dict[str, Any], s: dict[str, Any]) -> Result:
    limit, diff = s["sync"]["max_av_duration_diff_s"], m.get("diffS")
    if not _finite(diff):
        return _inconclusive("the container records no duration for the audio or the video stream",
                             {"maxDiffS": limit})
    return _ok(diff <= limit + _EPS, f"audio/video durations differ by {diff} s",
               f"audio and video durations differ by {diff} s (limit {limit} s)", {"maxDiffS": limit})


def _eval_integrated(m: dict[str, Any], s: dict[str, Any]) -> Result:
    t, got = s["loudness"]["integrated_lufs"], m.get("lufs")
    exp = {"value": t["value"], "tolerance": t.get("tolerance", 1.0)}
    if not _finite(got):
        return _inconclusive("integrated loudness was not measured", exp)
    if got <= LUFS_ABSOLUTE_GATE + _EPS:
        return _inconclusive(f"integrated loudness is undefined ({got} LUFS: no 400 ms block above the "
                             "-70 LUFS absolute gate, e.g. silence or audio shorter than 0.4 s)", exp)
    return _ok(_within(got, t, 1.0), f"{got} LUFS", f"{got} LUFS, expected {t['value']} ± {exp['tolerance']}", exp)


def _eval_peak(m: dict[str, Any], s: dict[str, Any]) -> Result:
    limit, got = s["loudness"]["true_peak_dbtp_max"], m.get("dbtp")
    if not _finite(got):
        return _inconclusive("true peak was not measured", {"maxDbtp": limit})
    if got <= SILENT_PEAK_DBTP:
        return (Verdict.PASS, "true peak -inf dBTP (digital silence)", {"maxDbtp": limit}, ())
    return _ok(got <= limit + _EPS, f"true peak {got} dBTP", f"true peak {got} dBTP above {limit} dBTP", {"maxDbtp": limit})


def _fmt(x: float) -> str:
    return f"{max(x, 0.0):.3f}"


def _detector(check_id: str) -> Callable[[dict[str, Any], dict[str, Any]], Result]:
    section = DETECTORS[check_id]

    def ev(m: dict[str, Any], s: dict[str, Any]) -> Result:
        cfg = s[section]
        limit = cfg["max_duration_s"]
        total = m.get("mediaDurationS")
        segments = m.get("segments")
        if not isinstance(segments, list):
            return (Verdict.ERROR, "detector output missing", {"maxDurationS": limit}, ())
        for seg in segments:
            if (not isinstance(seg, list) or len(seg) != 2 or not _finite(seg[0])
                    or not (seg[1] is None or _finite(seg[1]))):
                return _inconclusive("the detector reported a segment that is not a pair of times",
                                     {"maxDurationS": limit})
            if seg[1] is None and not _finite(total):
                return _inconclusive("a segment runs to the end of the media but the media duration is unknown",
                                     {"maxDurationS": limit})
        violations, allowed = [], []
        for seg in segments:
            start, end = seg[0], seg[1] if seg[1] is not None else total
            if end - start <= limit + _EPS:
                continue
            match = next((a for a in cfg.get("allow", [])
                          if start >= a["start"] - _EPS and end <= a["end"] + _EPS), None)
            if match:
                allowed.append({"range": [_fmt(start), _fmt(end)], "reason": match["reason"]})
            else:
                violations.append(f"{start:.3f}-{end:.3f} s")
        expected = {"maxDurationS": limit}
        if violations:
            return (Verdict.FAIL, f"{len(violations)} segment(s) over {limit} s: {', '.join(violations[:5])}",
                    expected, tuple(allowed))
        note = f", {len(allowed)} allowlisted" if allowed else ""
        return (Verdict.PASS, f"no segment over {limit} s{note}", expected, tuple(allowed))
    return ev


EVALUATORS: dict[str, Callable[[dict[str, Any], dict[str, Any]], Result]] = {
    "media.readable": _eval_readable,
    "decode.integrity": _eval_decode,
    "container.format": _eval_container,
    "duration": _eval_duration,
    "video.present": _presence("video", True),
    "video.codec": _eq("video", "codec", "codec"),
    "video.width": _eq("video", "width", "width"),
    "video.height": _eq("video", "height", "height"),
    "video.fps": _eval_fps,
    "video.constant_frame_rate": _eval_cfr,
    "video.pts_jitter": _eval_jitter,
    "audio.present": _presence("audio", True),
    "audio.codec": _eq("audio", "codec", "codec"),
    "audio.sample_rate": _eq("audio", "sample_rate", "sampleRate"),
    "audio.channels": _eq("audio", "channels", "channels"),
    "loudness.integrated": _eval_integrated,
    "loudness.true_peak": _eval_peak,
    "sync.av_duration": _eval_sync,
    **{cid: _detector(cid) for cid in DETECTORS},
}


def evaluate(check_id: str, measured: dict[str, Any], spec: dict[str, Any]) -> Finding:
    ev = EVALUATORS.get(check_id)
    if ev is None:
        return Finding(check_id, CHECKER, Verdict.ERROR, message="unknown check", measured=measured)
    try:
        verdict, message, expected, allowlisted = ev(measured, spec)
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError, IndexError) as exc:
        # incomplete or malformed measurement -> error, never pass
        verdict, message, expected, allowlisted = Verdict.ERROR, f"cannot evaluate: {exc!r}", {}, ()
    return Finding(check_id, CHECKER, verdict, Severity.REQUIRED, message, measured, expected, allowlisted)


# ---------------------------------------------------------------- measure

def _jitter(pts: list[float], fps: float | None) -> float | None:
    """Largest deviation of a frame interval from 1/fps; None when it cannot be measured.

    One timestamp (a single-frame clip) has no interval, so there is nothing to
    measure: that is ``inconclusive``, never a failure (DEF-02).
    """
    if len(pts) < 2 or not fps:
        return None
    nominal = 1.0 / fps
    return max(abs((b - a) - nominal) for a, b in zip(pts, pts[1:]))


def _segments(events: list[tuple[float, float | None]]) -> list[list[float | None]]:
    """Detector events for the receipt (JSON has no NaN/Infinity).

    An end of None means "still active at the end of the media". A start or an
    end that FFmpeg printed as nan/inf is not a time: it is stored as the text
    "not a number", which the evaluator reports as inconclusive (DEF-02).
    """
    def end(e: float | None) -> float | str | None:
        if e is None:
            return None
        value = _r(e)
        return "not a number" if value is None else value

    return [[_r(s) if _r(s) is not None else "not a number", end(e)] for s, e in events]


def run_builtin(media: Path, spec: dict[str, Any]) -> tuple[CheckResult, dict[str, str]]:
    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    env = {"ffmpeg": tool_version(ffmpeg), "ffprobe": tool_version(ffprobe)}
    p = probe(media, ffprobe)
    measured: dict[str, dict[str, Any]] = {}
    if not p.ok:
        measured["media.readable"] = {"readable": False, "error": p.error[:300]}
        return _result(spec, measured, readable=False, video=False, audio=False), env
    measured["media.readable"] = {"readable": True}
    v, a = p.first("video"), p.first("audio")
    vdur, adur = _r(stream_duration(v)), _r(stream_duration(a))
    fmt_duration = _r(p.format.get("duration"))
    if fmt_duration is None:  # some containers record only per-stream durations
        known = [d for d in (vdur, adur) if d is not None]
        fmt_duration = max(known) if known else None

    # Decode only streams that exist (DEF-01). Audio is decoded when the spec
    # needs it, and always when there is no video, so an audio-only file still
    # has its decode integrity checked.
    decode_audio = a is not None and (needs_audio(spec) or v is None)
    rep = decode(media, ffmpeg,
                 video_index=_int(v.get("index")) if v is not None else None,
                 audio_index=_int(a.get("index")) if decode_audio else None,
                 black=spec.get("black_frames") if v else None,
                 freeze=spec.get("freeze") if v else None,
                 silence=spec.get("silence") if decode_audio else None,
                 loudness=decode_audio and "loudness" in spec)
    measured["decode.integrity"] = {"errorCount": len(rep.errors), "exitCode": rep.returncode,
                                    "firstErrors": rep.errors[:5]}
    measured["container.format"] = {"formatName": p.format.get("format_name", "")}
    measured["duration"] = {"seconds": fmt_duration}
    measured["video.present"] = {"present": v is not None}
    measured["audio.present"] = {"present": a is not None}
    if v is not None:
        fps = _rate(v.get("avg_frame_rate"))
        measured["video.codec"] = {"codec": v.get("codec_name")}
        measured["video.width"] = {"width": _int(v.get("width"))}
        measured["video.height"] = {"height": _int(v.get("height"))}
        measured["video.fps"] = {"fps": _r(fps)}
        measured["video.constant_frame_rate"] = {"rFrameRate": _r(_rate(v.get("r_frame_rate"))),
                                                 "avgFrameRate": _r(fps)}
        if "max_pts_jitter_s" in spec.get("video", {}):
            pts = video_pts(media, ffprobe, _int(v.get("index")))
            measured["video.pts_jitter"] = {"maxPtsJitterS": _r(_jitter(pts, fps)), "timestamps": len(pts)}
        dur = fmt_duration if fmt_duration is not None else vdur
        measured["detect.black"] = {"segments": _segments(rep.black), "mediaDurationS": dur}
        measured["detect.freeze"] = {"segments": _segments(rep.freeze), "mediaDurationS": dur}
    if a is not None:
        measured["audio.codec"] = {"codec": a.get("codec_name")}
        measured["audio.sample_rate"] = {"sampleRate": _int(a.get("sample_rate"))}
        measured["audio.channels"] = {"channels": _int(a.get("channels"))}
        measured["loudness.integrated"] = {"lufs": _r(rep.integrated_lufs)}
        peak = rep.true_peak_dbtp
        measured["loudness.true_peak"] = {"dbtp": SILENT_PEAK_DBTP if peak == float("-inf") else _r(peak)}
        dur = fmt_duration if fmt_duration is not None else adur
        measured["detect.silence"] = {"segments": _segments(rep.silence), "mediaDurationS": dur}
    if v is not None and a is not None:
        measured["sync.av_duration"] = {"videoS": vdur, "audioS": adur,
                                        "diffS": _r(abs(vdur - adur)) if vdur is not None and adur is not None
                                        else None}
    return _result(spec, measured, readable=True, video=v is not None, audio=a is not None), env


def _result(spec: dict[str, Any], measured: dict[str, dict[str, Any]], *, readable: bool,
            video: bool, audio: bool) -> CheckResult:
    ids = expected_check_ids(spec, readable=readable, video_present=video, audio_present=audio)
    findings = tuple(evaluate(cid, measured.get(cid, {}), spec) for cid in ids)
    ident = CheckerIdentity(CHECKER, __version__, Provenance("builtin", "bound", "bound"),
                            uri="https://avproof.dev/checkers/builtin")
    return CheckResult(ident, findings)
