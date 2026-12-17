# SPDX-License-Identifier: Apache-2.0
"""Authorized exceptions (ADR-0010).

A waiver is not an allowlist. An allowlist lives in the spec and says "this
black/silent/frozen range is intended"; the check passes. A waiver is an
exception granted after a check failed: it names the check, the reason and
who approved it. A waived failure stays a failure in the receipt, and the
overall verdict becomes ``waived``, never ``pass``. Whether ``waived`` is
acceptable is decided by the gate's explicit policy, not by the waiver.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from pathlib import Path
from typing import Any

from avproof.errors import AvproofError
from avproof.media import require_local_file
from avproof.model import Finding, Severity, Verdict
from avproof.safeio import read_bounded
from avproof.spec import MAX_DOCUMENT_BYTES, parse_document
from avproof.validate import load_schema, validate

DEFAULT_CHECKER = "avproof-builtin"


def load_waivers(path: Path, today: dt.date | None = None, *, reject_expired: bool = True) -> list[dict[str, Any]]:
    require_local_file(path, "WAIVERS")
    data = parse_document(read_bounded(Path(path), MAX_DOCUMENT_BYTES, "WAIVERS"), Path(path), "WAIVERS")
    errors = validate(data, load_schema("waivers.schema.json")) if isinstance(data, dict) else ["$: not a mapping"]
    if errors:
        raise AvproofError("WAIVERS_INVALID", "; ".join(errors))
    today = today or dt.date.today()
    out, ids = [], set()
    for w in data["waivers"]:
        if w["id"] in ids:
            raise AvproofError("WAIVERS_INVALID", f"waiver id {w['id']!r} used twice")
        ids.add(w["id"])
        if not w["reason"].strip() or len(w["reason"].strip()) < 10:
            raise AvproofError("WAIVERS_INVALID", f"waiver {w['id']!r} needs a real reason (10+ characters)")
        if not w["approved_by"].strip():
            raise AvproofError("WAIVERS_INVALID", f"waiver {w['id']!r} needs approved_by")
        if "expires" in w:
            try:
                expires = dt.date.fromisoformat(w["expires"])
                if expires.isoformat() != w["expires"]:  # one spelling only, so dates compare as text
                    raise ValueError("not YYYY-MM-DD")
            except (TypeError, ValueError):  # e.g. 2026-02-30 (DEF-04 class, 0.1.2)
                raise AvproofError("WAIVERS_INVALID",
                                   f"waiver {w['id']!r}: expires {w['expires']!r} is not a date (YYYY-MM-DD)") from None
            if reject_expired and expires < today:
                raise AvproofError("WAIVER_EXPIRED", f"waiver {w['id']!r} expired on {w['expires']}")
        entry = {"id": w["id"], "checkId": w["check"], "checker": w.get("checker", DEFAULT_CHECKER),
                 "reason": w["reason"].strip(), "approvedBy": w["approved_by"].strip()}
        if "expires" in w:
            entry["expires"] = w["expires"]
        out.append(entry)
    return out


def apply_waivers(findings: list[Finding], waivers: list[dict[str, Any]]) -> tuple[list[Finding], list[dict[str, Any]], list[str]]:
    """Attach waivers to the failing findings they name.

    Returns (findings, waivers actually used, notes). A waiver that matches no
    failing required finding is not recorded: it would claim an exception that
    was never needed. Errors are never waivable.
    """
    used, notes, out = [], [], []
    by_key = {(w["checker"], w["checkId"]): w for w in waivers}
    if len(by_key) != len(waivers):
        raise AvproofError("WAIVERS_INVALID", "two waivers name the same check")
    matched = set()
    for f in findings:
        w = by_key.get((f.checker, f.check_id))
        if w and f.verdict is Verdict.FAIL and f.severity is Severity.REQUIRED:
            out.append(dataclasses.replace(f, waiver=w["id"]))
            used.append(w)
            matched.add((f.checker, f.check_id))
        else:
            out.append(f)
    for key, w in by_key.items():
        if key not in matched:
            notes.append(f"waiver {w['id']!r} not applied: {key[0]}:{key[1]} did not fail")
    return out, used, notes
