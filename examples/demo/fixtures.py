# SPDX-License-Identifier: Apache-2.0
"""Synthetic media fixtures, generated with FFmpeg lavfi sources.

No real audio/video is stored in the repository. Every fixture is built from
``testsrc2``/``color``/``sine`` with fixed parameters, so it is reproducible
on any machine with FFmpeg. Used by the test suite and by the demo.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

W, H, FPS, SECONDS = 320, 180, 24, 3
# A 1 kHz tone at this gain measures about -14 LUFS integrated (EBU R128).
TONE_GAIN = 2.26


def ffmpeg() -> str:
    tool = os.environ.get("AVPROOF_FFMPEG") or shutil.which("ffmpeg")
    if not tool:
        raise RuntimeError("ffmpeg not found")
    return tool


def _run(args: list[str]) -> None:
    subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args],
                   check=True, stdin=subprocess.DEVNULL)


def _encode(out: Path, vfilter: str | None = None, afilter: str | None = None, *,
            audio: bool = True, seconds: float = SECONDS, audio_seconds: float | None = None,
            extra: list[str] | None = None) -> Path:
    args = ["-f", "lavfi", "-i", f"testsrc2=size={W}x{H}:rate={FPS}:duration={seconds}"]
    if audio:
        a_dur = audio_seconds if audio_seconds is not None else seconds
        args += ["-f", "lavfi", "-i", f"sine=frequency=1000:sample_rate=48000:duration={a_dur}"]
    if vfilter:
        args += ["-vf", vfilter]
    if audio:
        chain = f"volume={TONE_GAIN},aformat=channel_layouts=stereo"
        if afilter:
            chain += "," + afilter
        args += ["-af", chain, "-c:a", "aac", "-b:a", "128k"]
    args += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", str(FPS),
             "-bitexact", "-map_metadata", "-1", "-movflags", "+faststart", *(extra or []), str(out)]
    _run(args)
    return out


def good(d: Path) -> Path:
    return _encode(d / "good.mp4")


def other_good(d: Path) -> Path:
    """Valid and passing, but a different file (different test pattern)."""
    return _encode(d / "other.mp4", vfilter="hue=h=90")


def no_audio(d: Path) -> Path:
    return _encode(d / "no_audio.mp4", audio=False)


def black_frame(d: Path, frame: int = 36) -> Path:
    return _encode(d / "black_frame.mp4",
                   vfilter=f"drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='eq(n,{frame})'")


def opening_black(d: Path) -> Path:
    """Intentional 0.25 s black opening: a cinematic fade, allowlisted in the spec."""
    return _encode(d / "opening_black.mp4",
                   vfilter="drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='lt(t,0.25)'")


def frozen(d: Path) -> Path:
    """Frames 24-56 repeat frame 24: a 1.375 s frozen picture."""
    return _encode(d / "frozen.mp4", vfilter="split[a][b];[a][b]freezeframes=first=24:last=56:replace=24",
                   extra=["-g", "240"])


def silent_gap(d: Path) -> Path:
    return _encode(d / "silent_gap.mp4", afilter="volume=enable='between(t,1,2)':volume=0")


def short_video(d: Path) -> Path:
    """Video stream one second shorter than the audio."""
    return _encode(d / "short_video.mp4", seconds=2, audio_seconds=3)


def hot_peak(d: Path) -> Path:
    return _encode(d / "hot_peak.mp4", afilter="volume=8.0")


def vfr(d: Path) -> Path:
    """Frames 30-32 are dropped and timestamps kept: a 125 ms gap (variable frame rate)."""
    return _encode(d / "vfr.mp4", vfilter="select='not(between(n,30,32))'", extra=["-fps_mode", "vfr"])


def truncated(d: Path) -> Path:
    src = good(d)
    data = src.read_bytes()
    out = d / "truncated.mp4"
    out.write_bytes(data[: len(data) * 6 // 10])
    return out


def _audio_only(out: Path, codec: list[str], *, source: str | None = None, afilter: str | None = None,
                extra_inputs: list[str] | None = None, extra: list[str] | None = None) -> Path:
    src = source or f"sine=frequency=1000:sample_rate=48000:duration={SECONDS}"
    chain = f"volume={TONE_GAIN},aformat=channel_layouts=stereo" if source is None else "aformat=channel_layouts=stereo"
    if afilter:
        chain += "," + afilter
    _run(["-f", "lavfi", "-i", src, *(extra_inputs or []), "-af", chain, *codec,
          "-bitexact", "-map_metadata", "-1", *(extra or []), str(out)])
    return out


def audio_wav(d: Path) -> Path:
    """An audio-only master: 3 s, 48 kHz stereo PCM WAV, about -14 LUFS (DEF-01)."""
    return _audio_only(d / "master.wav", ["-c:a", "pcm_s16le"])


def audio_m4a(d: Path) -> Path:
    """An audio-only podcast file: AAC in an M4A container (DEF-01)."""
    return _audio_only(d / "podcast.m4a", ["-c:a", "aac", "-b:a", "128k"])


def audio_with_cover(d: Path) -> Path:
    """AAC audio with cover art (an attached picture, not a video track) (DEF-01).

    The picture is a one-frame JPEG made first, so the muxer sees a single image
    input and the audio keeps its full length.
    """
    art = d / "cover-art.jpg"
    _run(["-f", "lavfi", "-i", "color=c=blue:s=64x64:d=1", "-frames:v", "1", "-bitexact", str(art)])
    return _audio_only(d / "cover.m4a", ["-map", "0:a", "-map", "1:v", "-c:a", "aac", "-b:a", "128k",
                                         "-c:v", "copy", "-disposition:v:0", "attached_pic"],
                       extra_inputs=["-i", str(art)])


def silent_audio(d: Path) -> Path:
    """3 s of digital silence: integrated loudness is undefined (DEF-02)."""
    return _audio_only(d / "silence.wav", ["-c:a", "pcm_s16le"],
                       source=f"anullsrc=r=48000:cl=stereo:d={SECONDS}")


ALL = [good, other_good, no_audio, black_frame, opening_black, frozen, silent_gap,
       short_video, hot_peak, vfr, truncated, audio_wav, audio_m4a, audio_with_cover, silent_audio]
