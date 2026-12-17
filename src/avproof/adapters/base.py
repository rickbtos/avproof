# SPDX-License-Identifier: Apache-2.0
"""Shared rules for external checkers (ADR-0005, ADR-0009).

Every adapter turns a tool's own report into neutral findings and applies the
same three rules:

1. A status the adapter does not know becomes ``error``, never ``pass``.
2. A report that is incomplete or contradicts itself becomes ``error``.
3. A ``pass`` only counts when provenance is established: the report is
   provably about this media file (media bound) and was produced with the
   configuration the spec declares (config bound). Otherwise each pass is
   recorded as ``error`` with the reason. Failures are always kept as
   failures: a fail is informative whatever its provenance.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from avproof.model import Finding, Provenance, Severity, Verdict


class ReportMismatch(Exception):
    """The report is about a different file than the one being checked."""


def severity_for(declared: bool) -> Severity:
    return Severity.REQUIRED if declared else Severity.ADVISORY


def enforce_provenance(findings: list[Finding], prov: Provenance) -> list[Finding]:
    if prov.established:
        return findings
    why = f"provenance not established (media {prov.media}, config {prov.config})"
    out = []
    for f in findings:
        if f.verdict is Verdict.PASS:
            out.append(dataclasses.replace(f, verdict=Verdict.ERROR,
                                           message=f"PASS not accepted: {why}. Tool said: {f.message}"))
        else:
            out.append(f)
    return out


def nothing_measured(checker: str, severity: Severity, why: str) -> Finding:
    return Finding("report.measured", checker, Verdict.ERROR, severity, f"nothing measured: {why}")


def as_text(value: Any, limit: int = 300) -> str:
    return str(value)[:limit]
