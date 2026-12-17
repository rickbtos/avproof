# SPDX-License-Identifier: Apache-2.0
"""Bounded reads and safe writes (ADR-0012).

Two rules hold for every file avproof writes:

1. An output may never be one of the command's inputs. The check compares
   resolved paths (so ``./a/../clip.mp4`` and symbolic links count as the
   same file) and, when the output already exists, asks the operating system
   whether both names are the same file (``os.path.samefile``), which also
   catches hard links and, on Windows, a different letter case.
2. Outputs are written atomically: to a temporary file in the same folder,
   flushed, then moved over the destination with ``os.replace``. A crash
   leaves either the old file or the new one, never half of each. If the
   destination is a symbolic link, the link itself is replaced; avproof
   never writes through it.

Reads are bounded: a file is read at most ``limit + 1`` bytes, so an
oversized input is rejected without loading it into memory.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from avproof.errors import AvproofError


def read_bounded(path: Path, limit: int, what: str) -> bytes:
    """Read ``path`` whole if it is at most ``limit`` bytes, else raise."""
    try:
        with Path(path).open("rb") as fh:
            raw = fh.read(limit + 1)
    except OSError as exc:
        raise AvproofError(f"{what}_UNREADABLE", f"cannot read {Path(path).name}: {exc.strerror}") from None
    if len(raw) > limit:
        raise AvproofError(f"{what}_UNREADABLE", f"{Path(path).name} is larger than {limit} bytes")
    return raw


def _same(a: Path, b: Path) -> bool:
    try:
        if os.path.samefile(a, b):
            return True
    except (OSError, ValueError):  # ValueError: a NUL in a name (refused later as OUTPUT_PATH_INVALID)
        pass
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except (OSError, ValueError):
        return False


def check_outputs(outputs: dict[str, Path], inputs: dict[str, Path]) -> None:
    """Refuse to start when an output would overwrite an input or another output.

    ``outputs`` and ``inputs`` map an option name (for the message) to a path.
    Called before any measuring, so a refused command changes nothing.
    """
    seen: list[tuple[str, Path]] = []
    for oname, out in outputs.items():
        out = Path(out)
        # The name is judged first: probing a device or NUL path for "is it a folder?"
        # can itself fail or touch a device (DEF-04).
        problem = output_path_problem(out)
        if problem:
            raise AvproofError("OUTPUT_PATH_INVALID", f"{oname} {out}: {problem}")
        if out.is_dir():
            raise AvproofError("OUTPUT_IS_DIRECTORY", f"{oname} {out} is a folder, not a file")
        if not out.parent.is_dir() and str(out.parent) not in ("", "."):
            raise AvproofError("OUTPUT_FOLDER_MISSING", f"{oname}: folder {out.parent} does not exist")
        for iname, inp in inputs.items():
            if inp is not None and _same(out, Path(inp)):
                raise AvproofError("OUTPUT_COLLIDES",
                                   f"{oname} {out} is the same file as {iname}; refusing to overwrite an input")
        for prev_name, prev in seen:
            if _same(out, prev):
                raise AvproofError("OUTPUT_COLLIDES", f"{oname} and {prev_name} are the same file")
        if os.path.lexists(out) and not os.path.islink(out):  # a link itself is replaced, never written through
            if not os.path.isfile(out):
                raise AvproofError("OUTPUT_NOT_WRITABLE", f"{oname} {out} exists and is not a regular file")
            if not os.access(out, os.W_OK):
                raise AvproofError("OUTPUT_NOT_WRITABLE",
                                   f"{oname} {out} is read-only; avproof does not overwrite it")
        seen.append((oname, out))


#: Names Windows reserves for devices, in any folder and with any extension
#: (``NUL.json`` is the null device). Refused everywhere, so a command that
#: works on one system works on all (DEF-04, 0.1.2).
_RESERVED = re.compile(r"(CON|PRN|AUX|NUL|COM[1-9\u00b9\u00b2\u00b3]|LPT[1-9\u00b9\u00b2\u00b3]|CONIN\$|CONOUT\$)",
                       re.IGNORECASE)


def output_path_problem(path: Path, *, windows: bool | None = None) -> str | None:
    """Why ``path`` cannot be an output file name, or None (DEF-04, 0.1.2).

    Before 0.1.2 these names reached ``os.replace`` and ended in a traceback
    (alternate data streams, ``NUL``) or wrote somewhere other than a file.
    """
    windows = os.name == "nt" if windows is None else windows
    text = str(path)
    if "\x00" in text:
        return "the name contains a NUL character"
    name = Path(text).name
    stem = name.rstrip(" .").split(".", 1)[0].rstrip(" ")
    if _RESERVED.fullmatch(stem):
        return f"{name!r} is a reserved device name on Windows"
    if windows:
        if text.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./")):
            return "device and \\\\?\\ paths are not accepted; give a plain path"
        if ":" in os.path.splitdrive(text)[1]:
            return "':' after the drive names an alternate data stream, not a file"
        if name != name.rstrip(" ."):
            return "Windows drops a trailing dot or space, so this would write another file"
    return None


def atomic_write_text(path: Path, text: str) -> None:
    """Write ``text`` (UTF-8, LF) to ``path`` atomically.

    On failure the destination is unchanged, the temporary file is removed and
    the error is an ``AvproofError`` (exit 2), never a traceback (DEF-04, 0.1.2).
    """
    path = Path(path)
    data = text.encode("utf-8")
    try:
        fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent or "."))
    except OSError as exc:
        raise AvproofError("OUTPUT_WRITE_FAILED",
                           f"cannot create a file next to {path}: {exc.strerror or exc}") from None
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        if isinstance(exc, OSError):
            raise AvproofError("OUTPUT_WRITE_FAILED", f"cannot write {path}: {exc.strerror or exc}") from None
        raise
