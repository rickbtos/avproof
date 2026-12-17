# SPDX-License-Identifier: Apache-2.0
"""Adapter for qc-skill (https://github.com/kajisho5/qc-skill, MIT) ``qc/response@1``.

Mapping: PASS -> pass, FAIL -> fail, WARN -> pass (marked WARN), UNKNOWN -> error,
anything else -> error. Media binding comes from ``provenance.input.fingerprint``
(sha256 of the file content), which must equal the media's SHA-256. qc-skill
1.x writes it as 64 bare hex digits (``sha256_file`` in its engine); the
``sha256:<hex>`` form in its README example is accepted too.

Exit-code contract of ``qc run --json`` (qc-skill 1.x, ``cli.cmd_run``):
exit 0 with ``status: completed`` (whatever the QC verdict, FAIL included),
non-zero with ``status: failed``. Any other combination contradicts the
contract and is recorded as an error (ADR-0009). The
response does not echo the rules it evaluated, so an imported response can
never have a bound config; only a run executed by avproof (which builds the
request from the spec's ``rules``) can.
"""

from __future__ import annotations

import re
from typing import Any

from avproof.adapters.base import (ReportMismatch, as_text, enforce_provenance, nothing_measured,
                                   severity_for)
from avproof.model import CheckerIdentity, CheckResult, Finding, Provenance, Severity, Verdict
from avproof.validate import validate

NAME = "qc-skill"
FORMAT_ID = "qc/response@1"
_RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}
_SHAPE = {
    "type": "object",
    "required": ["schema", "status", "skill", "provenance", "report"],
    "properties": {
        "schema": {"const": FORMAT_ID},
        "status": {"type": "string"},
        "skill": {"type": "object", "required": ["id", "version"],
                  "properties": {"id": {"type": "string"}, "version": {"type": "string"}}},
        "provenance": {"type": "object", "required": ["input"],
                       "properties": {"input": {"type": "object"}}},
        "report": {"type": "object", "required": ["operation", "overall_status", "checks"],
                   "properties": {"operation": {"type": "string"}, "overall_status": {"type": "string"},
                                  "checks": {"type": "array", "items": {
                                      "type": "object", "required": ["check_id", "status"],
                                      "properties": {"check_id": {"type": "string", "minLength": 1},
                                                     "status": {"type": "string"}}}}}},
    },
}


def adapt(doc: Any, *, media_sha256: str, method: str, declared: bool,
          report_sha256: str | None = None) -> CheckResult:
    sev = severity_for(declared)
    errors = validate(doc, _SHAPE)
    version = "unknown"
    if isinstance(doc, dict) and isinstance(doc.get("skill"), dict) and isinstance(doc["skill"].get("version"), str):
        version = doc["skill"]["version"] or "unknown"
    notes: list[str] = []
    media = "unbound"
    if not errors:
        fp = doc["provenance"]["input"].get("fingerprint")
        m = re.fullmatch(r"(?:sha256:)?([0-9a-f]{64})", fp) if isinstance(fp, str) else None
        if m and m.group(1) != media_sha256:
            raise ReportMismatch(f"qc-skill response fingerprint {fp} is not this media's sha256")
        if m:
            media = "bound"
        else:
            notes.append("input.fingerprint missing or not a sha256 content hash")
        engine = doc["provenance"].get("engine")
        if isinstance(engine, dict):
            notes.append("engine " + ", ".join(f"{k}={as_text(v, 60)}" for k, v in sorted(engine.items())))
    config = "bound" if method == "executed" else "unbound"
    if method != "executed":
        notes.append("imported response: the rules it evaluated cannot be tied to the spec")
    prov = Provenance(method, media, config, report_sha256, tuple(notes))
    ident = CheckerIdentity(NAME, version, prov, uri="https://github.com/kajisho5/qc-skill", adapter=FORMAT_ID)

    if errors:
        return CheckResult(ident, (nothing_measured(NAME, sev, "response does not match qc/response@1: "
                                                    + "; ".join(errors[:3])),))
    if doc["status"] != "completed":
        return CheckResult(ident, (nothing_measured(NAME, sev, f"qc-skill status {as_text(doc['status'], 40)!r}"),))
    if method == "executed" and doc.get("reused") is not False:
        return CheckResult(ident, (nothing_measured(NAME, sev, "the response was not measured in this run "
                                                    f"(reused={as_text(doc.get('reused'), 20)})"),))
    rep = doc["report"]
    if rep["operation"] != "check":
        return CheckResult(ident, (nothing_measured(NAME, sev, f"operation {as_text(rep['operation'], 40)!r} evaluates no rules"),))
    if not rep["checks"]:
        return CheckResult(ident, (nothing_measured(NAME, sev, "the report has no checks"),))

    findings: list[Finding] = []
    worst = -1
    seen: set[str] = set()
    for c in rep["checks"]:
        cid, status = c["check_id"], c["status"]
        if cid in seen:
            return CheckResult(ident, (nothing_measured(NAME, sev, f"check {cid!r} reported twice"),))
        seen.add(cid)
        worst = max(worst, _RANK.get(status, 99))
        evidence = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
        msg = f"qc-skill {status}" + (f": {', '.join(c.get('finding_codes') or [])}" if c.get("finding_codes") else "")
        if status == "PASS":
            findings.append(Finding(cid, NAME, Verdict.PASS, sev, msg, evidence))
        elif status == "FAIL":
            findings.append(Finding(cid, NAME, Verdict.FAIL, sev, msg, evidence))
        elif status == "WARN":  # qc-skill: a warning does not fail delivery; kept visible in the message
            findings.append(Finding(cid, NAME, Verdict.PASS, sev, msg, evidence))
        elif status == "UNKNOWN":
            findings.append(Finding(cid, NAME, Verdict.ERROR, sev, "qc-skill could not decide (UNKNOWN)", evidence))
        else:
            findings.append(Finding(cid, NAME, Verdict.ERROR, sev, f"unknown status {as_text(status, 40)!r}", evidence))
    overall = rep["overall_status"]
    if overall not in _RANK or worst >= 99 or _RANK[overall] != worst:
        return CheckResult(ident, (nothing_measured(NAME, sev,
                                                    f"overall_status {as_text(overall, 40)!r} does not match its checks"),))
    return CheckResult(ident, tuple(enforce_provenance(findings, prov)))


def exit_code_matches(doc: Any, exit_code: int) -> tuple[bool, str]:
    """Whether ``exit_code`` is the one ``qc run --json`` gives for this response."""
    status = doc.get("status") if isinstance(doc, dict) else None
    if status == "completed":
        return exit_code == 0, "exit 0 (status completed)"
    if status == "failed":
        return exit_code > 0, "a positive exit code (status failed)"
    return False, "a response with status completed or failed"
