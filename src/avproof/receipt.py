# SPDX-License-Identifier: Apache-2.0
"""QC receipts as in-toto Statement v1, and their verification.

ADR-0001: integrity, conformity and authenticity are reported separately.
ADR-0002: a receipt is an in-toto Statement v1 with one media subject.
ADR-0003: avproof has no cryptography of its own; signatures are external.
ADR-0004: what ``verify`` checks, listed in ``verify_receipt`` below.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from avproof import __version__
from avproof.adapters import qc_skill, rendercheck
from avproof.checks import builtin
from avproof.errors import AvproofError, InvalidReceipt
from avproof.model import CheckResult, Finding, checker_warnings, overall_verdict
from avproof.spec import Spec
from avproof.validate import load_schema, validate

STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "https://avproof.dev/qc-result/v0.1"  # provisional URI, see ADR-0002
SUPPORTED_VERSIONS = ("0.1",)
MAX_RECEIPT_BYTES = 10 * 1024 * 1024
#: Deepest JSON nesting a receipt may have (a deeper one is rejected, not parsed recursively).
MAX_RECEIPT_DEPTH = 64
_NOT_MEASURED = "not measured: "        # rendercheck SKIP rows (adapters/rendercheck.py)
_NOTHING_MEASURED = "nothing measured: "  # adapters/base.nothing_measured
_NOT_ACCEPTED = "PASS not accepted: "    # adapters/base.enforce_provenance
_UNKNOWN_STATUS = "unknown status "      # both adapters, for a status they do not know
_CHUNK = 1024 * 1024

#: The external checkers avproof has an adapter for, and the adapter id each one writes.
EXTERNAL_ADAPTERS = {qc_skill.NAME: qc_skill.FORMAT_ID, rendercheck.NAME: rendercheck.FORMAT_ID}
_QC_PASS = re.compile(r"qc-skill (PASS|WARN)(: .*)?", re.S)
_QC_FAIL = re.compile(r"qc-skill FAIL(: .*)?", re.S)


def sha256_file(path: Path) -> str:
    """Hex SHA-256 of a file, streamed so large media never loads into memory."""
    h = hashlib.sha256()
    try:
        with Path(path).open("rb") as fh:
            for block in iter(lambda: fh.read(_CHUNK), b""):
                h.update(block)
    except OSError as exc:
        raise AvproofError("INPUT_UNREADABLE", f"cannot read {Path(path).name}: "
                                               f"{exc.strerror or exc.__class__.__name__}") from None
    return h.hexdigest()


def canonical_json(obj: Any) -> bytes:
    """Deterministic UTF-8 JSON (sorted keys, no whitespace, no NaN)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_statement(*, media_name: str, media_sha256: str, spec: Spec, results: list[CheckResult],
                    findings: list[Finding], waivers: list[dict[str, Any]], started: str,
                    finished: str, environment: dict[str, Any]) -> dict[str, Any]:
    verdict = overall_verdict(findings)
    return {
        "_type": STATEMENT_TYPE,
        "subject": [{"name": media_name, "digest": {"sha256": media_sha256}}],
        "predicateType": PREDICATE_TYPE,
        "predicate": {
            "avproofVersion": __version__,
            "spec": {"name": spec.name, "digest": {"sha256": spec.sha256}},
            "checkers": [r.checker.to_json() for r in results],
            "findings": [f.to_json() for f in findings],
            "waivers": waivers,
            "verdict": verdict.value,
            "run": {"startedOn": started, "finishedOn": finished, "environment": environment},
        },
    }


def dump(statement: dict[str, Any]) -> str:
    return json.dumps(statement, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


# ------------------------------------------------------------------ verify

@dataclass
class VerifyReport:
    integrity: str = "ok"                 # media and spec match the receipt
    conformity: str = "error"             # pass | fail | waived | error, recomputed
    authenticity: str = "not established (unsigned receipt)"
    statement: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not valid JSON")


def _strict_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key {k!r}")
        out[k] = v
    return out


def json_depth(doc: Any) -> int:
    """Nesting depth of a parsed JSON value, computed without recursion."""
    deepest, stack = 0, [(doc, 1)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict):
            children = node.values()
        elif isinstance(node, list):
            children = node
        else:
            continue
        deepest = max(deepest, depth)
        if deepest > 10_000:
            return deepest
        stack.extend((child, depth + 1) for child in children)
    return deepest


def read_statement(path: Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise InvalidReceipt([("RECEIPT_MISSING", f"{p} does not exist")])
    try:
        with p.open("rb") as fh:  # bounded read: an oversized receipt is never loaded whole
            raw = fh.read(MAX_RECEIPT_BYTES + 1)
    except OSError as exc:
        raise AvproofError("RECEIPT_UNREADABLE",
                           f"cannot read {p.name}: {exc.strerror or exc.__class__.__name__}") from None
    if len(raw) > MAX_RECEIPT_BYTES:
        raise InvalidReceipt([("RECEIPT_TOO_LARGE", f"more than {MAX_RECEIPT_BYTES} bytes")])
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_pairs,
                         parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as exc:
        raise InvalidReceipt([("RECEIPT_MALFORMED", str(exc)[:200])]) from None
    except RecursionError:
        raise InvalidReceipt([("RECEIPT_MALFORMED", "nested too deeply")]) from None
    if not isinstance(doc, dict):
        raise InvalidReceipt([("RECEIPT_MALFORMED", "top level is not an object")])
    if json_depth(doc) > MAX_RECEIPT_DEPTH:
        raise InvalidReceipt([("RECEIPT_MALFORMED", f"nested more than {MAX_RECEIPT_DEPTH} levels deep")])
    if "payloadType" in doc and "signatures" in doc:
        raise AvproofError("RECEIPT_SIGNED_ENVELOPE",
                           "this is a signed DSSE envelope; verify its signature with your signing tool "
                           "(e.g. cosign), then pass the extracted statement to avproof verify")
    return doc


def verify_receipt(receipt: Path, media: Path, spec: Spec, *, require_checkers: tuple[str, ...] = (),
                   recheck: bool = False) -> VerifyReport:
    st = read_statement(receipt)
    reasons: list[tuple[str, str]] = []
    bad = reasons.append

    # 1. type and shape, before anything else is trusted
    if st.get("_type") != STATEMENT_TYPE:
        raise InvalidReceipt([("STATEMENT_TYPE_UNSUPPORTED", f"_type {st.get('_type')!r}")])
    if st.get("predicateType") != PREDICATE_TYPE:
        raise InvalidReceipt([("PREDICATE_TYPE_UNSUPPORTED", f"predicateType {st.get('predicateType')!r}")])
    errs = validate(st, load_schema("statement.schema.json"))
    if errs:
        raise InvalidReceipt([("STATEMENT_INVALID", e) for e in errs[:10]])
    pred = st["predicate"]
    version = str(pred.get("avproofVersion", ""))
    if ".".join(version.split(".")[:2]) not in SUPPORTED_VERSIONS:
        raise InvalidReceipt([("VERSION_UNSUPPORTED", f"avproofVersion {version!r}")])
    errs = validate(pred, load_schema("qc-result-predicate.schema.json"))
    if errs:
        raise InvalidReceipt([("PREDICATE_INVALID", e) for e in errs[:10]])

    report = VerifyReport(statement=st)

    # 2. integrity: this media, this spec
    subject = st["subject"][0]
    if sha256_file(media) != subject["digest"]["sha256"]:
        bad(("SUBJECT_DIGEST_MISMATCH", f"the media is not the file this receipt covers ({subject['name']})"))
    elif subject["name"] != Path(media).name:
        report.warnings.append(f"file was renamed: receipt names {subject['name']!r}")
    if pred["spec"]["digest"]["sha256"] != spec.sha256:
        bad(("SPEC_DIGEST_MISMATCH", f"receipt was made with a different spec ({pred['spec']['name']!r})"))

    # 3. internal consistency of checkers, findings and waivers
    checkers = {c["name"]: c for c in pred["checkers"]}
    if len(checkers) != len(pred["checkers"]):
        bad(("CHECKER_DUPLICATE", "a checker is listed twice"))
    seen: set[tuple[str, str]] = set()
    for f in pred["findings"]:
        key = (f["checker"], f["checkId"])
        if f["checker"] not in checkers:
            bad(("FINDING_CHECKER_UNKNOWN", f"{key[1]} names unlisted checker {key[0]!r}"))
        if key in seen:
            bad(("FINDING_DUPLICATE", f"{key[0]}:{key[1]} appears twice"))
        seen.add(key)
    for name in require_checkers:
        if name not in checkers:
            bad(("POLICY_CHECKER_MISSING", f"policy requires checker {name!r}"))

    # 3a. built-in findings must follow from their own measurements and the spec
    builtin_rows = [f for f in pred["findings"] if f["checker"] == builtin.CHECKER]
    if spec.has_builtin_checks() or builtin.CHECKER in checkers:
        c = checkers.get(builtin.CHECKER)
        if c is None:
            bad(("CHECKER_MISSING", "the spec requires avproof-builtin checks"))
        elif c["provenance"] != {"method": "builtin", "media": "bound", "config": "bound"}:
            bad(("PROVENANCE_INCONSISTENT", "avproof-builtin provenance altered"))
        reasons.extend(_verify_builtin(builtin_rows, spec.data))

    # 3b. external checkers (DEF-03, 0.1.2). Each row must be one the adapter that
    # names it can write, with the severity the spec gives it. Before 0.1.2 any
    # "not measured" error could be marked advisory, which let an edited receipt
    # turn a failure, or a skip under rendercheck --strict, into a pass.
    declared = {e["checker"]: e for e in spec.data.get("external", [])}
    for name in sorted(set(declared) - set(checkers)):
        bad(("CHECKER_MISSING", f"the spec declares external checker {name!r}"))
    for name, c in checkers.items():
        if name == builtin.CHECKER:
            continue
        if name not in EXTERNAL_ADAPTERS:
            bad(("CHECKER_UNKNOWN", f"no adapter writes findings for checker {name!r}"))
            continue
        reasons.extend(_verify_external(name, c, [f for f in pred["findings"] if f["checker"] == name],
                                        declared.get(name)))

    # 3c. waivers: each used by exactly one failing required finding it names
    waivers = {w["id"]: w for w in pred["waivers"]}
    if len(waivers) != len(pred["waivers"]):
        bad(("WAIVER_INVALID", "duplicate waiver id"))
    used: list[str] = []
    for f in pred["findings"]:
        wid = f.get("waiver")
        if wid is None:
            continue
        w = waivers.get(wid)
        if w is None:
            bad(("WAIVER_INVALID", f"{f['checkId']} cites unknown waiver {wid!r}"))
        elif (w["checkId"], w["checker"]) != (f["checkId"], f["checker"]):
            bad(("WAIVER_INVALID", f"waiver {wid!r} names another check"))
        elif f["verdict"] != "fail" or f["severity"] != "required":
            bad(("WAIVER_INVALID", f"waiver {wid!r} attached to a finding that did not fail"))
        used.append(wid)
    if sorted(used) != sorted(waivers):
        bad(("WAIVER_INVALID", "every recorded waiver must cover exactly one failing finding"))

    # 4. the verdict must be the one the findings imply
    recomputed = overall_verdict(pred["findings"]).value
    if recomputed != pred["verdict"]:
        bad(("VERDICT_INCONSISTENT", f"recorded {pred['verdict']!r}, findings imply {recomputed!r}"))

    if reasons:
        raise InvalidReceipt(reasons)
    report.conformity = recomputed
    for w in checker_warnings(pred["findings"]):  # DEF-05: same warnings as check
        report.warnings.append(f"{w['checker']}:{w['checkId']} {w['message']}")

    # 5. authenticity: only by re-measuring (or an external signature)
    if recheck:
        report.authenticity = _recheck(media, spec, builtin_rows, report, required=frozenset(require_checkers))
    return report


def _external_row_problem(name: str, f: dict[str, Any], established: bool) -> str | None:
    """Why ``f`` is not a row the ``name`` adapter can write, or None if it can."""
    verdict, msg, cid = f["verdict"], f["message"], f["checkId"]
    if cid == "report.measured" or msg.startswith(_NOTHING_MEASURED):
        if cid == "report.measured" and verdict == "error" and msg.startswith(_NOTHING_MEASURED):
            return None
        return "only report.measured, as an error, may say that nothing was measured"
    if msg.startswith(_NOT_ACCEPTED):
        if verdict != "error" or established:
            return "a refused PASS is an error, and only when provenance is not established"
        return None
    if name == qc_skill.NAME:
        if verdict == "pass":
            ok = bool(_QC_PASS.fullmatch(msg))
        elif verdict == "fail":
            ok = bool(_QC_FAIL.fullmatch(msg))
        else:
            ok = msg == "qc-skill could not decide (UNKNOWN)" or msg.startswith(_UNKNOWN_STATUS)
        return None if ok else f"the qc-skill adapter never writes a {verdict} row with this message"
    # rendercheck: PASS/FAIL carry the tool's own detail; errors are a skip or an unknown status
    marked = msg.startswith((_NOT_MEASURED, _UNKNOWN_STATUS))
    if (verdict == "error") != marked:
        return f"the rendercheck adapter never writes a {verdict} row with this message"
    return None


def _verify_external(name: str, c: dict[str, Any], rows: list[dict[str, Any]],
                     entry: dict[str, Any] | None) -> list[tuple[str, str]]:
    """Rows of one external checker against its adapter's rules and the spec (DEF-03)."""
    out: list[tuple[str, str]] = []
    prov = c["provenance"]
    method = prov["method"]
    established = prov["media"] == "bound" and prov["config"] == "bound"
    if c.get("adapter") != EXTERNAL_ADAPTERS[name]:
        out.append(("CHECKER_INCONSISTENT", f"{name}: adapter {c.get('adapter')!r}, "
                                            f"expected {EXTERNAL_ADAPTERS[name]!r}"))
    if method == "builtin":
        out.append(("PROVENANCE_INCONSISTENT", f"{name} claims builtin provenance"))
    elif method == "imported" and prov["config"] == "bound":
        out.append(("PROVENANCE_INCONSISTENT", f"{name}: an imported report cannot have a bound config"))
    elif method == "executed" and prov["config"] != "bound":
        out.append(("PROVENANCE_INCONSISTENT", f"{name}: a run avproof executed has a bound config"))
    if name == rendercheck.NAME and prov["media"] != ("bound" if method == "executed" else "unbound"):
        out.append(("PROVENANCE_INCONSISTENT", f"{name}: media binding does not match method {method!r}"))
    if "reportDigest" not in prov:
        out.append(("PROVENANCE_INCONSISTENT", f"{name}: the report digest is missing"))
    if entry is not None and not any(f["severity"] == "required" for f in rows):
        out.append(("REQUIRED_CHECK_MISSING", f"{name} is declared by the spec but has no required finding"))
    if not rows:
        out.append(("FINDING_MISSING", f"{name} is listed but has no findings"))
    strict = name == rendercheck.NAME and rendercheck.is_strict(entry)
    for f in rows:
        where = f"{name}:{f['checkId']}"
        problem = _external_row_problem(name, f, established)
        if problem:
            out.append(("FINDING_INCONSISTENT", f"{where}: {problem}"))
        # Severity follows from the spec alone: an undeclared (imported) checker is
        # advisory; a declared one is required, except a rendercheck skip without --strict.
        skipped = (name == rendercheck.NAME and f["verdict"] == "error"
                   and f["message"].startswith(_NOT_MEASURED))
        want = "advisory" if entry is None or (skipped and not strict) else "required"
        if f["severity"] != want:
            out.append(("SEVERITY_INCONSISTENT", f"{where} must be {want}"))
        if f["verdict"] == "pass" and not established:
            out.append(("PROVENANCE_VIOLATION", f"{where} passes without established provenance"))
    return out


def _verify_builtin(rows: list[dict[str, Any]], spec: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    by_id = {r["checkId"]: r for r in rows}
    readable = by_id.get("media.readable", {}).get("measured", {}).get("readable") is True
    vp = by_id.get("video.present", {}).get("measured", {}).get("present") is True
    ap = by_id.get("audio.present", {}).get("measured", {}).get("present") is True
    expected = builtin.expected_check_ids(spec, readable=readable, video_present=vp, audio_present=ap)
    for cid in expected:
        if cid not in by_id:
            out.append(("REQUIRED_CHECK_MISSING", f"avproof-builtin:{cid} is missing"))
    for cid in by_id:
        if cid not in expected:
            out.append(("UNEXPECTED_CHECK", f"avproof-builtin:{cid} is not implied by the spec"))
    for cid, row in by_id.items():
        if cid not in expected:
            continue
        again = builtin.evaluate(cid, row.get("measured", {}), spec).to_json()
        for key in ("verdict", "severity", "allowlisted", "expected"):
            if again.get(key) != row.get(key):
                out.append(("FINDING_INCONSISTENT",
                            f"avproof-builtin:{cid} {key} does not follow from its measurements and the spec"))
                break
    return out


def _recheck(media: Path, spec: Spec, rows: list[dict[str, Any]], report: VerifyReport,
             required: frozenset[str] = frozenset()) -> str:
    """Measure again and require the same results (ADR-0004).

    Built-in checks are re-measured. Since 0.1.2 (DEF-03) an external checker
    that avproof executed is executed again with the spec's configuration and
    must give the same rows (check, verdict, severity): before, --recheck left
    external rows unchecked, so an edited external verdict passed it. An
    imported report cannot be re-run and is reported as not re-executed.

    Since 0.1.3 (NEW-04) the re-execution of a checker named by
    ``--require-checker`` is mandatory: if it cannot run here (not installed,
    or an imported report that cannot be re-run) the verification fails
    closed with ``RECHECK_REQUIRED_UNAVAILABLE`` (exit 2). A checker that is
    not required keeps the 0.1.2 behaviour: a warning, and the authenticity
    line says it was not re-executed.
    """
    pred = report.statement["predicate"]
    done: list[str] = []
    skipped: list[str] = []
    unavailable: list[str] = []
    if rows:
        result, _env = builtin.run_builtin(media, spec.data)
        fresh = {f.check_id: f.to_json() for f in result.findings}
        old = {r["checkId"]: r for r in rows}
        mismatches = [cid for cid in sorted(set(fresh) | set(old))
                      if (fresh.get(cid) or {}).get("verdict") != (old.get(cid) or {}).get("verdict")
                      or (fresh.get(cid) or {}).get("allowlisted") != (old.get(cid) or {}).get("allowlisted")]
        if mismatches:
            raise InvalidReceipt([("RECHECK_MISMATCH",
                                   f"re-measuring gives a different result for {', '.join(mismatches)}")])
        drift = [cid for cid in old if fresh[cid].get("measured") != old[cid].get("measured")]
        if drift:
            report.warnings.append(f"measurements differ slightly on re-run (same verdicts): {', '.join(drift)}")
        done.append("built-in findings reproduced")
    declared = {e["checker"]: e for e in spec.data.get("external", [])}
    media_sha = report.statement["subject"][0]["digest"]["sha256"]
    for c in pred["checkers"]:
        name = c["name"]
        if name == builtin.CHECKER:
            continue
        if c["provenance"]["method"] != "executed" or name not in declared:
            if name in required:
                unavailable.append(f"{name} (imported report, cannot be re-executed)")
            skipped.append(f"{name} (imported report)")
            continue
        from avproof.adapters.runner import run_external  # runner imports this module
        try:
            again = run_external(declared[name], media, media_sha)
        except AvproofError as exc:
            if exc.code != "TOOL_NOT_FOUND":
                raise
            if name in required:
                unavailable.append(f"{name} ({exc.message})")
                continue
            skipped.append(f"{name} (not installed here)")
            report.warnings.append(f"{name} could not be re-executed: {exc.message}")
            continue
        fresh_rows = sorted((f.check_id, f.verdict.value, f.severity.value) for f in again.findings)
        old_rows = sorted((f["checkId"], f["verdict"], f["severity"]) for f in pred["findings"]
                          if f["checker"] == name)
        if fresh_rows != old_rows:
            raise InvalidReceipt([("RECHECK_MISMATCH", f"re-executing {name} gives a different result")])
        done.append(f"{name} re-executed with the same result")
    if unavailable:
        # Fail closed (NEW-04): the policy asked for these checkers and --recheck asked
        # for them to be reproduced here; that could not be done, so nothing is decided.
        raise AvproofError("RECHECK_REQUIRED_UNAVAILABLE",
                           "--recheck could not re-execute a checker required by --require-checker: "
                           + "; ".join(unavailable))
    suffix = f"; external checkers not re-executed: {', '.join(skipped)}" if skipped else ""
    if not done:
        return "not established (nothing could be re-measured)" + suffix
    return "re-measured: " + "; ".join(done) + suffix
