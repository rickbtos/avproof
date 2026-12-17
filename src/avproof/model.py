# SPDX-License-Identifier: Apache-2.0
"""Checker-neutral result model (ADR-0005, ADR-0009, ADR-0010).

Every checker, built in or external, is normalized into these types so that
receipts never depend on one QC engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Verdict(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"    # could not be decided; never treated as pass
    WAIVED = "waived"  # overall only: every failure carries a recorded waiver


class Severity(str, Enum):
    REQUIRED = "required"  # a failure or error decides the overall verdict
    ADVISORY = "advisory"  # reported, never changes the verdict


@dataclass(frozen=True)
class Provenance:
    """How a checker's result is tied to the media and to the spec (ADR-0009).

    method: ``builtin`` (avproof measured it), ``executed`` (avproof ran the
    external tool itself) or ``imported`` (a report produced elsewhere).
    media/config: ``bound`` only when avproof can show the result is about
    this exact file and was produced with the configuration the spec declares.
    """

    method: str
    media: str
    config: str
    report_sha256: str | None = None
    notes: tuple[str, ...] = ()

    @property
    def established(self) -> bool:
        return self.media == "bound" and self.config == "bound"

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"method": self.method, "media": self.media, "config": self.config}
        if self.report_sha256:
            out["reportDigest"] = {"sha256": self.report_sha256}
        if self.notes:
            out["notes"] = list(self.notes)
        return out


@dataclass(frozen=True)
class CheckerIdentity:
    name: str
    version: str
    provenance: Provenance
    uri: str | None = None
    adapter: str | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "version": self.version,
                               "provenance": self.provenance.to_json()}
        if self.uri:
            out["uri"] = self.uri
        if self.adapter:
            out["adapter"] = self.adapter
        return out


@dataclass(frozen=True)
class Finding:
    check_id: str
    checker: str
    verdict: Verdict
    severity: Severity = Severity.REQUIRED
    message: str = ""
    measured: dict[str, Any] = field(default_factory=dict)
    expected: dict[str, Any] = field(default_factory=dict)
    allowlisted: tuple[dict[str, Any], ...] = ()
    waiver: str | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"checkId": self.check_id, "checker": self.checker,
                               "verdict": self.verdict.value, "severity": self.severity.value,
                               "message": self.message}
        if self.measured:
            out["measured"] = self.measured
        if self.expected:
            out["expected"] = self.expected
        if self.allowlisted:
            out["allowlisted"] = list(self.allowlisted)
        if self.waiver:
            out["waiver"] = self.waiver
        return out


@dataclass(frozen=True)
class CheckResult:
    checker: CheckerIdentity
    findings: tuple[Finding, ...]


#: Message prefix the qc-skill adapter gives a WARN row (recorded as a pass, ADR-0009).
WARN_PREFIX = "qc-skill WARN"


def checker_warnings(findings: list[dict[str, Any]] | list[Finding]) -> list[dict[str, str]]:
    """Warnings a checker reported on rows that still pass (DEF-05, 0.1.2).

    A warning never changes the verdict or the exit code, but check, verify and
    gate all list it, in text and in JSON, so it is never seen only with -v.
    """
    rows = [f.to_json() if isinstance(f, Finding) else f for f in findings]
    return [{"checker": f.get("checker", ""), "checkId": f.get("checkId", ""), "message": f.get("message", "")}
            for f in rows
            if f.get("verdict") == "pass" and str(f.get("message", "")).startswith(WARN_PREFIX)]


def overall_verdict(findings: list[dict[str, Any]] | list[Finding]) -> Verdict:
    """The one rule that turns findings into a verdict. Used by check AND verify.

    - nothing required was measured -> error ("nothing measured is not a pass")
    - any required error            -> error (waivers never cover errors)
    - any required fail w/o waiver  -> fail
    - required fails, all waived    -> waived (never pass)
    - otherwise                     -> pass
    """
    rows = [f.to_json() if isinstance(f, Finding) else f for f in findings]
    required = [f for f in rows if f.get("severity") == "required"]
    if not required:
        return Verdict.ERROR
    if any(f.get("verdict") == "error" for f in required):
        return Verdict.ERROR
    if any(f.get("verdict") not in ("pass", "fail") for f in required):
        return Verdict.ERROR
    failing = [f for f in required if f.get("verdict") == "fail"]
    if any(not f.get("waiver") for f in failing):
        return Verdict.FAIL
    if failing:
        return Verdict.WAIVED
    return Verdict.PASS
