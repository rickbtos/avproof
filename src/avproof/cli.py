# SPDX-License-Identifier: Apache-2.0
"""Command-line interface: ``avproof check | verify | gate``.

Exit codes (ADR-0011): 0 pass, 1 fail, 2 error, 3 waived and not accepted,
4 receipt invalid.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import sys
from pathlib import Path
from typing import Any

from avproof import EXIT_ERROR, EXIT_FAIL, EXIT_INVALID, EXIT_PASS, EXIT_WAIVED, __version__
from avproof.adapters.runner import import_report, run_external
from avproof.checks.builtin import run_builtin
from avproof.errors import AvproofError, InvalidReceipt
from avproof.media import require_local_file
from avproof.model import CheckResult, Finding, checker_warnings
from avproof.receipt import build_statement, dump, now_utc, sha256_file, verify_receipt
from avproof.safeio import atomic_write_text, check_outputs
from avproof.spec import load_spec
from avproof.waivers import apply_waivers, load_waivers

VERDICT_EXIT = {"pass": EXIT_PASS, "fail": EXIT_FAIL, "error": EXIT_ERROR, "waived": EXIT_WAIVED}


def _say(msg: str) -> None:
    print(msg, file=sys.stderr)


def _emit_json(obj: dict[str, Any]) -> None:
    # ASCII-only, so the document survives any console encoding (DEF-04, 0.1.2).
    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=True) + "\n")


def _tolerant_streams() -> None:
    """Never crash on a character the console cannot show (file names, checker messages)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(errors="backslashreplace")
            except (ValueError, OSError):
                pass


# ------------------------------------------------------------------ check

KNOWN_CHECKERS = ("qc-skill", "rendercheck")


def cmd_check(a: argparse.Namespace) -> int:
    media = require_local_file(Path(a.media))
    spec = load_spec(require_local_file(Path(a.spec), "SPEC"))
    waivers = load_waivers(Path(a.waivers)) if a.waivers else []
    imports: dict[str, Path] = {}
    for item in a.import_report or []:
        name, sep, path = item.partition("=")
        if not sep or not path:
            raise AvproofError("USAGE", f"--import expects NAME=REPORT, got {item!r}")
        if name not in KNOWN_CHECKERS:
            raise AvproofError("CHECKER_UNKNOWN", f"no adapter for {name!r} (known: {', '.join(KNOWN_CHECKERS)})")
        if name in imports:
            raise AvproofError("USAGE", f"--import {name} given twice")
        imports[name] = require_local_file(Path(path), "REPORT")
    out = Path(a.receipt) if a.receipt else media.with_name(media.name + ".avproof.json")
    inputs = {"the media": media, "--spec": Path(a.spec)}
    if a.waivers:
        inputs["--waivers"] = Path(a.waivers)
    inputs.update({f"--import {n}": p for n, p in imports.items()})
    check_outputs({"--receipt": out}, inputs)  # before measuring: a refused run changes nothing
    started = now_utc()
    media_sha = sha256_file(media)
    results: list[CheckResult] = []
    env: dict[str, Any] = {"python": platform.python_version(), "platform": platform.system()}
    if spec.has_builtin_checks():
        res, tools = run_builtin(media, spec.data)
        results.append(res)
        env.update(tools)
    declared = {e["checker"]: e for e in spec.data.get("external", [])}
    for name, entry in declared.items():
        if name in imports:
            results.append(import_report(name, imports[name], media, media_sha, declared=True, entry=entry))
        else:
            results.append(run_external(entry, media, media_sha))
    for name, path in imports.items():
        if name not in declared:
            results.append(import_report(name, path, media, media_sha, declared=False))
    if sha256_file(media) != media_sha:
        raise AvproofError("MEDIA_CHANGED", "the media changed while it was being checked")
    findings: list[Finding] = [f for r in results for f in r.findings]
    findings, used, notes = apply_waivers(findings, waivers)
    for n in notes:
        _say(f"note: {n}")
    st = build_statement(media_name=media.name, media_sha256=media_sha, spec=spec, results=results,
                         findings=findings, waivers=used, started=started, finished=now_utc(),
                         environment=env)
    atomic_write_text(out, dump(st))
    verdict = st["predicate"]["verdict"]
    warnings = checker_warnings(st["predicate"]["findings"])
    if a.json:
        _emit_json({"verdict": verdict, "receipt": str(out),
                    "findings": [f for f in st["predicate"]["findings"] if f["verdict"] != "pass"],
                    "warnings": warnings})
    else:
        warned = {(w["checker"], w["checkId"]) for w in warnings}
        for f in st["predicate"]["findings"]:
            is_warning = (f["checker"], f["checkId"]) in warned
            if f["verdict"] != "pass" or a.verbose or is_warning:
                tag = " (waived: " + f["waiver"] + ")" if f.get("waiver") else ""
                label = "WARN" if is_warning else f["verdict"].upper()
                # Fixed label column and two spaces after it for every label (NEW-05,
                # 0.1.3): "ERROR" used to be followed by one space, the others by two.
                print(f"  {label:<5}  {f['checker']}:{f['checkId']}  {f['message']}{tag}")
        print(f"{verdict.upper()}  {media.name}  receipt: {out}")
    return VERDICT_EXIT[verdict]


# ------------------------------------------------------------------ verify / gate

def _verify(a: argparse.Namespace):
    media = require_local_file(Path(a.media))
    spec = load_spec(require_local_file(Path(a.spec), "SPEC"))
    return media, verify_receipt(Path(a.receipt), media, spec,
                                 require_checkers=tuple(a.require_checker or ()), recheck=a.recheck)


def _report_lines(rep) -> list[str]:
    return [f"integrity:    {rep.integrity}", f"conformity:   {rep.conformity}",
            f"authenticity: {rep.authenticity}", *[f"warning: {w}" for w in rep.warnings]]


def cmd_verify(a: argparse.Namespace) -> int:
    try:
        _media, rep = _verify(a)
    except InvalidReceipt as exc:
        _invalid(a, exc)
        return EXIT_INVALID
    code = VERDICT_EXIT[rep.conformity]
    if a.json:
        _emit_json({"valid": True, "integrity": rep.integrity, "conformity": rep.conformity,
                    "authenticity": rep.authenticity, "warnings": rep.warnings, "exitCode": code})
    else:
        print("\n".join(_report_lines(rep)))
    return code


def _invalid(a: argparse.Namespace, exc: InvalidReceipt) -> None:
    if getattr(a, "json", False):
        _emit_json({"valid": False, "reasons": [{"code": c, "message": m} for c, m in exc.reasons],
                    "exitCode": EXIT_INVALID})
    else:
        print("INVALID receipt:")
        for c, m in exc.reasons:
            print(f"  {c}: {m}")


def cmd_gate(a: argparse.Namespace) -> int:
    decided = now_utc()
    if a.decision_out:
        inputs = {"the media": Path(a.media), "--spec": Path(a.spec), "--receipt": Path(a.receipt)}
        if a.accept_waivers_from:
            inputs["--accept-waivers-from"] = Path(a.accept_waivers_from)
        check_outputs({"--decision-out": Path(a.decision_out)}, inputs)
    try:
        media, rep = _verify(a)
    except InvalidReceipt as exc:
        # The record is written first: if writing it fails, the one JSON document
        # on stdout is the error, never a result followed by an error (DEF-04).
        _decision(a, None, None, "rejected", EXIT_INVALID, decided, [f"{c}: {m}" for c, m in exc.reasons], [])
        _invalid(a, exc)
        return EXIT_INVALID
    verdict, reasons, accepted = rep.conformity, [], []
    code = VERDICT_EXIT[verdict]
    if verdict == "waived":
        if not a.accept_waivers_from:
            reasons.append("verdict is 'waived'; no acceptance policy given (--accept-waivers-from)")
        else:
            allowed = {w["id"]: w for w in load_waivers(Path(a.accept_waivers_from), reject_expired=False)}
            today = dt.date.today().isoformat()
            for w in rep.statement["predicate"]["waivers"]:
                ok = allowed.get(w["id"])
                if ok is None or ok != w:
                    reasons.append(f"waiver {w['id']!r} in the receipt is not in the accepted waivers file")
                elif w.get("expires") and w["expires"] < today:
                    reasons.append(f"waiver {w['id']!r} expired on {w['expires']}")
            if not reasons:
                code, accepted = EXIT_PASS, [w["id"] for w in rep.statement["predicate"]["waivers"]]
    decision = "accepted" if code == EXIT_PASS else "rejected"
    _decision(a, media, rep, decision, code, decided, reasons, accepted)
    if a.json:
        _emit_json({"decision": decision, "verdict": verdict, "integrity": rep.integrity,
                    "authenticity": rep.authenticity, "acceptedWaivers": accepted,
                    "reasons": reasons, "warnings": rep.warnings, "exitCode": code})
    else:
        print("\n".join(_report_lines(rep)))
        for r in reasons:
            print(f"policy: {r}")
        label = "ACCEPTED WITH WAIVERS" if accepted else decision.upper()
        print(f"GATE {label}  ({media.name}, verdict {verdict})")
    return code


def _decision(a, media, rep, decision, code, decided, reasons, accepted) -> None:
    if not a.decision_out:
        return
    record = {
        "avproofGateDecision": "0.1", "avproofVersion": __version__, "decidedOn": decided,
        "decision": decision, "exitCode": code,
        "media": {"name": Path(a.media).name,
                  "sha256": sha256_file(media) if media else None},
        "receipt": {"sha256": sha256_file(Path(a.receipt)) if Path(a.receipt).is_file() else None},
        "verdict": rep.conformity if rep else None,
        "authenticity": rep.authenticity if rep else None,
        "policy": {"acceptedWaiversFileSha256": (sha256_file(Path(a.accept_waivers_from))
                                         if a.accept_waivers_from else None),
                   "requireChecker": a.require_checker or [], "recheck": a.recheck},
        "acceptedWaivers": accepted, "reasons": reasons,
    }
    atomic_write_text(Path(a.decision_out), json.dumps(record, indent=2) + "\n")


# ------------------------------------------------------------------ parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="avproof",
                                description="Verifiable QC receipts and a delivery gate for audio/video files.")
    p.add_argument("--version", action="version", version=f"avproof {__version__}")
    sub = p.add_subparsers(dest="command")

    c = sub.add_parser("check", help="check a media file against a spec and write a receipt")
    c.add_argument("media")
    c.add_argument("--spec", required=True)
    c.add_argument("--receipt", help="where to write the receipt (default: MEDIA.avproof.json)")
    c.add_argument("--waivers", help="YAML/JSON file of authorized exceptions")
    c.add_argument("--import", dest="import_report", action="append", metavar="NAME=REPORT",
                   help="use an existing report from qc-skill or rendercheck instead of running it")
    c.add_argument("--json", action="store_true", help="machine-readable summary on stdout")
    c.add_argument("-v", "--verbose", action="store_true", help="list passing checks too")
    c.set_defaults(func=cmd_check)

    for name, helptext, func in (("verify", "verify a receipt against a media file and spec", cmd_verify),
                                 ("gate", "decide whether a media file may be delivered", cmd_gate)):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("media")
        s.add_argument("--spec", required=True)
        s.add_argument("--receipt", required=True)
        s.add_argument("--recheck", action="store_true",
                       help="measure the media again and run again the external checkers avproof "
                            "executed; require the same verdicts")
        s.add_argument("--require-checker", action="append", metavar="NAME",
                       help="policy: the receipt must include this checker")
        s.add_argument("--json", action="store_true", help="machine-readable result on stdout")
        if name == "gate":
            s.add_argument("--accept-waivers-from", metavar="FILE",
                           help="policy: accept a 'waived' verdict only for waivers listed, identically, "
                                "in this file (otherwise exit 3)")
            s.add_argument("--decision-out", help="write the gate decision record (JSON) here")
        s.set_defaults(func=func)
    return p


def main(argv: list[str] | None = None) -> int:
    _tolerant_streams()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse: --help/--version exit 0, usage errors exit 2
        return int(exc.code or 0)
    if args.command is None:
        parser.print_help(sys.stderr)
        return EXIT_ERROR
    try:
        return args.func(args)
    except AvproofError as exc:
        return _fail(args, exc.code, exc.message)
    except InvalidReceipt as exc:  # defensive: verify paths handle this themselves
        _say(str(exc))
        return EXIT_INVALID
    except OSError as exc:
        # A file avproof could not read or write (DEF-04, 0.1.2). Before, this ended
        # in a Python traceback with exit 1, which a pipeline reads as "fail".
        where = f" ({Path(exc.filename).name})" if exc.filename else ""
        return _fail(args, "IO_ERROR", f"{exc.strerror or exc.__class__.__name__}{where}")
    except Exception as exc:  # noqa: BLE001 - last line of defence: never exit 1 on a crash
        if os.environ.get("AVPROOF_DEBUG") == "1":
            raise
        return _fail(args, "INTERNAL_ERROR", f"{exc.__class__.__name__}: {str(exc)[:300]} "
                                             "(set AVPROOF_DEBUG=1 for the traceback)")


def _fail(args: argparse.Namespace, code: str, message: str) -> int:
    """Report an error: one line on stderr and, with --json, one JSON document on stdout. Exit 2."""
    _say(f"ERROR {code}: {message}")
    if getattr(args, "json", False):
        _emit_json({"error": {"code": code, "message": message}, "exitCode": EXIT_ERROR})
    return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
