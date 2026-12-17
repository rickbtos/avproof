# SPDX-License-Identifier: Apache-2.0
"""Adapter for rendercheck (https://github.com/rogermsc/rendercheck, MIT) ``--json`` output.

Mapping: PASS -> pass, FAIL -> fail, SKIP -> advisory error (not measured;
required when the spec passes ``--strict``),
anything else -> error. A report where nothing passed or failed measured
nothing, which is not a pass (rendercheck's own rule). The JSON carries no
hash and no configuration, so only a run executed by avproof, which hashes
the media before and after and passes the spec's ``args``, is bound.

Exit-code contract of ``rendercheck check FILE --json`` (0.4.x, ``cli._verdict``):
1 when any check failed, when nothing passed, or with ``--strict`` when any
check was skipped; 0 otherwise; 2 for a usage error (no report). Any other
combination contradicts the report and is recorded as an error (ADR-0009).
"""

from __future__ import annotations

from pathlib import PurePath
from typing import Any

from avproof.adapters.base import (ReportMismatch, as_text, enforce_provenance, nothing_measured,
                                   severity_for)
from avproof.model import CheckerIdentity, CheckResult, Finding, Provenance, Severity, Verdict
from avproof.validate import validate

NAME = "rendercheck"
FORMAT_ID = "rendercheck-json"
_SHAPE = {
    "type": "object",
    "required": ["file", "results", "failed", "skipped"],
    "properties": {
        "file": {"type": "string", "minLength": 1},
        "failed": {"type": "integer", "minimum": 0},
        "skipped": {"type": "integer", "minimum": 0},
        "results": {"type": "array", "items": {
            "type": "object", "required": ["status", "check"],
            "properties": {"status": {"type": "string"}, "check": {"type": "string", "minLength": 1},
                           "detail": {"type": "string"}}}},
    },
}


def is_strict(entry: dict[str, Any] | None) -> bool:
    """Whether a spec's ``external`` entry runs rendercheck with ``--strict``.

    Under --strict a skipped check counts (it is a required error); without it a
    skip is advisory. check, import and verify all decide it here (DEF-03).
    """
    args = entry.get("args", []) if isinstance(entry, dict) else []
    return isinstance(args, list) and "--strict" in args


def adapt(doc: Any, *, media_name: str, method: str, declared: bool, version: str = "unknown",
          report_sha256: str | None = None, strict: bool = False) -> CheckResult:
    sev = severity_for(declared)
    errors = validate(doc, _SHAPE)
    bound = "bound" if method == "executed" else "unbound"
    notes = () if method == "executed" else (
        "imported report: rendercheck JSON records neither a content hash nor its thresholds",)
    prov = Provenance(method, bound, bound, report_sha256, notes)
    ident = CheckerIdentity(NAME, version or "unknown", prov, uri="https://github.com/rogermsc/rendercheck",
                            adapter=FORMAT_ID)
    if errors:
        return CheckResult(ident, (nothing_measured(NAME, sev, "report does not match rendercheck --json: "
                                                    + "; ".join(errors[:3])),))
    reported = PurePath(doc["file"].replace("\\", "/")).name
    if reported != media_name:
        raise ReportMismatch(f"rendercheck report is about {reported!r}, not {media_name!r}")
    findings: list[Finding] = []
    counts = {"FAIL": 0, "SKIP": 0, "PASS": 0}
    names: dict[str, int] = {}
    for r in doc["results"]:
        status, check = r["status"], r["check"]
        names[check] = names.get(check, 0) + 1
        cid = check if names[check] == 1 else f"{check}#{names[check]}"
        detail = as_text(r.get("detail", ""))
        if status in counts:
            counts[status] += 1
        if status == "PASS":
            findings.append(Finding(cid, NAME, Verdict.PASS, sev, detail))
        elif status == "FAIL":
            findings.append(Finding(cid, NAME, Verdict.FAIL, sev, detail))
        elif status == "SKIP":
            # With --strict the spec asked for every check to be measured, so a skip counts.
            findings.append(Finding(cid, NAME, Verdict.ERROR, sev if strict else Severity.ADVISORY,
                                    f"not measured: {detail}"))  # prefix checked by receipt._NOT_MEASURED
        else:
            findings.append(Finding(cid, NAME, Verdict.ERROR, sev, f"unknown status {as_text(status, 40)!r}"))
    if counts["FAIL"] != doc["failed"] or counts["SKIP"] != doc["skipped"]:
        return CheckResult(ident, (nothing_measured(NAME, sev, "failed/skipped counts do not match the results"),))
    if counts["PASS"] + counts["FAIL"] == 0:
        findings.append(nothing_measured(NAME, sev, "every check was skipped"))
    return CheckResult(ident, tuple(enforce_provenance(findings, prov)))


def exit_code_matches(doc: Any, exit_code: int, *, strict: bool) -> tuple[bool, str]:
    """Whether ``exit_code`` is the one ``rendercheck check --json`` gives for this report."""
    if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
        return False, "a JSON report"
    statuses = [r.get("status") for r in doc["results"] if isinstance(r, dict)]
    failed = statuses.count("FAIL")
    skipped = statuses.count("SKIP")
    passed = len(statuses) - failed - skipped
    expected = 1 if (failed or not passed or (strict and skipped)) else 0
    return exit_code == expected, f"exit {expected}"
