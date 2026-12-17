# SPDX-License-Identifier: Apache-2.0
"""Running an external checker so its result has established provenance.

avproof starts the tool itself (no shell), with the configuration taken from
the spec, on the exact file it hashed, in an empty temporary directory, and
hashes the file again afterwards. That is what makes ``method: executed``
results "bound" (ADR-0009). avproof never installs these tools.

The tool's exit code is part of its result: each adapter states the exit
code its tool gives for a report, and a run whose exit code contradicts its
report measured nothing that avproof can trust, so it is recorded as an
error (exit 2), never as a pass (ADR-0009, 0.1.1).

What avproof promises about the network covers its own code and the FFmpeg
calls it makes. An external checker is someone else's program: avproof only
lets the spec pass rendercheck options that need no network (``--rubric``,
which sends frames to a remote API, is not on the allowlist), and records
the tool and version in the receipt.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from avproof.adapters import qc_skill, rendercheck
from avproof.adapters.base import ReportMismatch, nothing_measured, severity_for
from avproof.errors import AvproofError
from avproof.media import find_tool, run_bounded, timeout_s
from avproof.model import CheckResult
from avproof.receipt import json_depth, sha256_file
from avproof.safeio import read_bounded

#: Checker reports larger than this are treated as unreadable (they measure nothing).
MAX_REPORT_BYTES = 10 * 1024 * 1024


def _argv(tool: str) -> list[str]:
    # A .py tool (used by the test suite's stand-ins) runs with this interpreter.
    return [sys.executable, tool] if tool.endswith(".py") else [tool]


#: Deepest nesting accepted in a checker report: deeper evidence would make a receipt
#: that ``verify`` rejects (receipt.MAX_RECEIPT_DEPTH), so it counts as unreadable.
MAX_REPORT_DEPTH = 32


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not valid JSON")


def _loads(text: str) -> Any:
    """A checker report, or None when it is not strict JSON (NaN/Infinity included) or too deep.

    A receipt is strict JSON, so a report value that cannot be written into one
    is never accepted (DEF-04 class, 0.1.2): such a value could not be written to the receipt.
    """
    try:
        doc = json.loads(text, parse_constant=_reject_constant)
        if json_depth(doc) > MAX_REPORT_DEPTH:
            return None
        json.dumps(doc, ensure_ascii=False).encode("utf-8")  # e.g. a lone surrogate from "\ud800"
    except (ValueError, RecursionError):  # UnicodeEncodeError is a ValueError
        return None
    return doc


def _parse(stdout: str) -> Any:
    if len(stdout.encode("utf-8")) > MAX_REPORT_BYTES:
        return None
    return _loads(stdout)


def _exit_contract(result: CheckResult, name: str, ok: bool, code: int, expected: str) -> CheckResult:
    """Keep ``result`` only if the exit code agrees with the report."""
    if ok:
        return result
    sev = severity_for(declared=True)
    return CheckResult(result.checker, (nothing_measured(
        name, sev, f"exit code {code} contradicts the report ({name} gives {expected} for it); "
                   "result not accepted"),))


def run_external(entry: dict[str, Any], media: Path, media_sha256: str) -> CheckResult:
    name = entry["checker"]
    limit = timeout_s()
    with tempfile.TemporaryDirectory(prefix="avproof-") as tmp:
        if name == "qc-skill":
            tool = find_tool("qc")
            request = {"operation": "check", "kind": entry.get("kind", "video"),
                       "input": str(media.resolve()), "rules": entry["rules"]}
            proc = run_bounded([*_argv(tool), "run", "-", "--json", "--no-cache", "--allowed-input-root",
                                str(media.resolve().parent), "--workspace", tmp],
                               timeout=limit, cwd=tmp, stdin_text=json.dumps(request),
                               limit=MAX_REPORT_BYTES)
            doc = _parse(proc.stdout)
            digest = hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest()
            try:
                result = qc_skill.adapt(doc, media_sha256=media_sha256, method="executed", declared=True,
                                        report_sha256=digest)
            except ReportMismatch as exc:
                raise AvproofError("REPORT_MEDIA_MISMATCH", str(exc)) from None
            ok, expected = qc_skill.exit_code_matches(doc, proc.returncode)
            result = _exit_contract(result, name, ok, proc.returncode, expected)
        elif name == "rendercheck":
            tool = find_tool("rendercheck")
            ver = run_bounded([*_argv(tool), "--version"], timeout=60, cwd=tmp, limit=64 * 1024)
            m = re.search(r"\d+\.\d+(\.\d+)?\S*", ver.stdout + ver.stderr)
            args = list(entry.get("args", []))
            proc = run_bounded([*_argv(tool), "check", str(media.resolve()), "--json", *args],
                               timeout=limit, cwd=tmp, limit=MAX_REPORT_BYTES)
            doc = _parse(proc.stdout)
            digest = hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest()
            try:
                result = rendercheck.adapt(doc, media_name=media.name, method="executed", declared=True,
                                           version=m.group(0) if m else "unknown", report_sha256=digest,
                                           strict="--strict" in args)
            except ReportMismatch as exc:
                raise AvproofError("REPORT_MEDIA_MISMATCH", str(exc)) from None
            ok, expected = rendercheck.exit_code_matches(doc, proc.returncode, strict="--strict" in args)
            result = _exit_contract(result, name, ok, proc.returncode, expected)
        else:  # the schema already restricts names; this is a second line of defence
            raise AvproofError("CHECKER_UNKNOWN", f"no adapter for {name!r}")
    if sha256_file(media) != media_sha256:
        raise AvproofError("MEDIA_CHANGED", f"{media} changed while {name} was running")
    return result


def import_report(name: str, report: Path, media: Path, media_sha256: str, declared: bool,
                  entry: dict[str, Any] | None = None) -> CheckResult:
    """Adapt a report produced elsewhere. ``entry`` is the spec's entry for a declared checker.

    The spec decides how a rendercheck skip counts (--strict), for an imported
    report exactly as for an executed run (DEF-03, 0.1.2): before, an imported
    skip was always advisory even when the spec asked for --strict.
    """
    try:
        raw = read_bounded(report, MAX_REPORT_BYTES, "REPORT")
    except AvproofError:
        raw = b""  # oversized or unreadable: adapted below as "nothing measured"
    try:
        doc = _loads(raw.decode("utf-8")) if raw else None
    except UnicodeDecodeError:
        doc = None  # not UTF-8 JSON: measured nothing
    digest = hashlib.sha256(raw).hexdigest()
    try:
        if name == "qc-skill":
            return qc_skill.adapt(doc, media_sha256=media_sha256, method="imported", declared=declared,
                                  report_sha256=digest)
        if name == "rendercheck":
            return rendercheck.adapt(doc, media_name=media.name, method="imported", declared=declared,
                                     report_sha256=digest,
                                     strict=declared and rendercheck.is_strict(entry))
    except ReportMismatch as exc:
        raise AvproofError("REPORT_MEDIA_MISMATCH", str(exc)) from None
    raise AvproofError("CHECKER_UNKNOWN", f"no adapter for {name!r} (known: qc-skill, rendercheck)")
