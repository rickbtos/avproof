# SPDX-License-Identifier: Apache-2.0
"""Loading and validating deliverable specs (FR-SPEC, ADR-0008)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from avproof.errors import AvproofError
from avproof.safeio import read_bounded
from avproof.validate import load_schema, validate

#: Sections that make avproof's built-in checker run.
BUILTIN_SECTIONS = ("container", "video", "audio", "duration", "sync", "loudness",
                    "black_frames", "freeze", "silence")

#: rendercheck flags a spec may pass. All take one value except --strict.
#: Flags that read files (--script, --captions, ...) are excluded on purpose:
#: everything that decides the result must be inside the spec.
RENDERCHECK_FLAGS = {
    "--preset", "--target-lufs", "--loudness-tol", "--max-true-peak", "--max-silence",
    "--silence-threshold", "--min-tail-drop", "--max-clipped", "--max-black",
    "--max-freeze", "--duration-tol", "--min-ratio", "--max-stream-gap",
    "--max-start-skew", "--expect-seconds", "--expect-width", "--expect-height",
    "--expect-fps",
}
RENDERCHECK_SWITCHES = {"--strict"}

#: Specs and waivers are small hand-written files; anything larger is refused unread.
MAX_DOCUMENT_BYTES = 1024 * 1024


@dataclass(frozen=True)
class Spec:
    data: dict[str, Any]
    sha256: str
    path: Path

    @property
    def name(self) -> str:
        return self.data["name"]

    def has_builtin_checks(self) -> bool:
        return any(k in self.data for k in BUILTIN_SECTIONS)

    def external(self, checker: str) -> dict[str, Any] | None:
        for entry in self.data.get("external", []):
            if entry["checker"] == checker:
                return entry
        return None


def _load_yaml(text: str, what: str = "SPEC") -> Any:
    try:
        import yaml
    except ImportError:  # pragma: no cover - exercised only without PyYAML
        raise AvproofError("DEPENDENCY_MISSING",
                           "PyYAML is needed to read YAML specs; use a .json spec or install PyYAML") from None

    class Loader(yaml.SafeLoader):
        pass

    def construct_mapping(loader: Any, node: Any, deep: bool = False) -> dict[Any, Any]:
        mapping: dict[Any, Any] = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                # Checked before "key in mapping": a list or mapping key is not hashable
                # and used to crash with a TypeError traceback (DEF-04, 0.1.2).
                raise AvproofError(f"{what}_UNREADABLE",
                                   f"keys must be text (line {key_node.start_mark.line + 1})")
            if key in mapping:
                # Named after the document read, like the JSON path (NEW-02, 0.1.3): a
                # waivers.yaml duplicate used to report SPEC_DUPLICATE_KEY.
                raise AvproofError(f"{what}_DUPLICATE_KEY",
                                   f"duplicate key {key!r} (line {key_node.start_mark.line + 1})")
            mapping[key] = loader.construct_object(value_node, deep=deep)
        return mapping

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, construct_mapping)
    try:
        # Anchors and aliases are refused: a few lines could otherwise expand into
        # a structure far larger than the file, and a spec never needs them.
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
                raise AvproofError(f"{what}_UNREADABLE",
                                   f"YAML anchors and aliases are not allowed (line {event.start_mark.line + 1})")
        return yaml.load(text, Loader=Loader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        raise AvproofError(f"{what}_UNREADABLE", f"invalid YAML: {exc}") from None
    except RecursionError:
        raise AvproofError(f"{what}_UNREADABLE", "nested too deeply") from None
    except (TypeError, ValueError, OverflowError) as exc:  # e.g. an impossible date such as 2026-02-30
        raise AvproofError(f"{what}_UNREADABLE", f"invalid YAML value: {exc}") from None


#: Deepest nesting a spec or waivers file may have; real ones use fewer than 6 levels.
MAX_DOCUMENT_DEPTH = 32


def _check_values(doc: Any, what: str) -> None:
    """Refuse numbers that are not finite (YAML .inf/.nan) and absurd nesting (DEF-04, 0.1.2).

    Walked without recursion, so a hostile document cannot exhaust the stack.
    """
    stack = [(doc, 1)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, float) and not math.isfinite(node):
            raise AvproofError(f"{what}_INVALID", f"{node} is not a finite number")
        if isinstance(node, (dict, list)):
            if depth > MAX_DOCUMENT_DEPTH:
                raise AvproofError(f"{what}_UNREADABLE", f"nested more than {MAX_DOCUMENT_DEPTH} levels deep")
            children = node.values() if isinstance(node, dict) else node
            stack.extend((child, depth + 1) for child in children)


def parse_document(raw: bytes, path: Path, what: str) -> Any:
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise AvproofError(f"{what}_UNREADABLE", f"{path.name} is larger than {MAX_DOCUMENT_BYTES} bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise AvproofError(f"{what}_UNREADABLE", f"{path} is not UTF-8") from None
    if path.suffix.lower() == ".json":
        def reject_constant(name: str) -> Any:  # NaN, Infinity, -Infinity: same code as YAML .nan/.inf
            raise AvproofError(f"{what}_INVALID", f"{name} is not a finite number")

        try:
            doc = json.loads(text, object_pairs_hook=_no_duplicates(what), parse_constant=reject_constant)
        except ValueError as exc:  # JSONDecodeError, NaN/Infinity
            raise AvproofError(f"{what}_UNREADABLE", f"invalid JSON: {exc}") from None
        except RecursionError:
            raise AvproofError(f"{what}_UNREADABLE", "nested too deeply") from None
    else:
        doc = _load_yaml(text, what)
    _check_values(doc, what)
    return doc


def _no_duplicates(what: str):
    def hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise AvproofError(f"{what}_DUPLICATE_KEY", f"duplicate key {k!r}")
            out[k] = v
        return out
    return hook


def _semantic_errors(data: dict[str, Any]) -> list[str]:
    errors = []
    if not data.get("external") and not any(k in data for k in BUILTIN_SECTIONS):
        errors.append("$: the spec declares no checks; nothing would be measured")
    for section in ("black_frames", "freeze", "silence"):
        for i, rng in enumerate(data.get(section, {}).get("allow", [])):
            if rng["end"] <= rng["start"]:
                errors.append(f"$.{section}.allow[{i}]: end must be after start")
    seen = set()
    for i, ext in enumerate(data.get("external", [])):
        name = ext["checker"]
        if name in seen:
            errors.append(f"$.external[{i}]: checker {name!r} declared twice")
        seen.add(name)
        if name == "qc-skill":
            if "args" in ext:
                errors.append(f"$.external[{i}]: 'args' is for rendercheck; qc-skill takes 'rules'")
            if "rules" not in ext:
                errors.append(f"$.external[{i}]: qc-skill needs 'rules' (what it must evaluate)")
        if name == "rendercheck":
            if "rules" in ext or "kind" in ext:
                errors.append(f"$.external[{i}]: rendercheck takes 'args' only")
            errors.extend(f"$.external[{i}].args: {e}" for e in rendercheck_arg_errors(ext.get("args", [])))
    return errors


def rendercheck_arg_errors(args: list[str]) -> list[str]:
    errors, i = [], 0
    while i < len(args):
        flag = args[i]
        if flag in RENDERCHECK_SWITCHES:
            i += 1
            continue
        if flag not in RENDERCHECK_FLAGS:
            errors.append(f"flag {flag!r} is not allowed")
            i += 1
            continue
        if i + 1 >= len(args) or args[i + 1].startswith("--"):
            errors.append(f"flag {flag!r} needs a value")
            i += 1
            continue
        i += 2
    return errors


def load_spec(path: Path) -> Spec:
    path = Path(path)
    raw = read_bounded(path, MAX_DOCUMENT_BYTES, "SPEC")
    data = parse_document(raw, path, "SPEC")
    if not isinstance(data, dict):
        raise AvproofError("SPEC_INVALID", "the spec must be a mapping")
    errors = validate(data, load_schema("spec.schema.json"))
    if not errors:
        errors = _semantic_errors(data)
    if errors:
        raise AvproofError("SPEC_INVALID", "; ".join(errors))
    return Spec(data=data, sha256=hashlib.sha256(raw).hexdigest(), path=path)
