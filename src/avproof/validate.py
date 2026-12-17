# SPDX-License-Identifier: Apache-2.0
"""Runtime validation against avproof's JSON Schemas (ADR-0008).

avproof validates every spec, receipt and external report at run time, not
only in tests. To keep the runtime dependency-free, this module implements
the subset of JSON Schema draft 2020-12 that avproof's own schemas use. Any
keyword outside that subset makes validation fail loudly instead of being
ignored, so a schema can never silently become more permissive. The test
suite cross-checks this validator against the reference ``jsonschema``
implementation.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from importlib import resources
from typing import Any

from avproof.errors import AvproofError

_ANNOTATIONS = {"$schema", "$id", "title", "description", "$comment", "default", "examples"}
_SUPPORTED = _ANNOTATIONS | {
    "$defs", "$ref", "type", "required", "properties", "additionalProperties", "enum",
    "const", "minimum", "maximum", "exclusiveMinimum", "minLength", "maxLength", "minItems",
    "maxItems", "items", "pattern", "minProperties", "format", "uniqueItems",
}
_DATE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_type(value: Any, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    if name == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (
            isinstance(value, float) and value.is_integer())
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and (
            not isinstance(value, float) or math.isfinite(value))
    raise AvproofError("SCHEMA_UNSUPPORTED", f"unknown type {name!r} in schema")


def _equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


class _Validator:
    def __init__(self, root: dict[str, Any]) -> None:
        self.root = root
        self.errors: list[str] = []

    def _resolve(self, ref: str) -> dict[str, Any]:
        if not ref.startswith("#/$defs/"):
            raise AvproofError("SCHEMA_UNSUPPORTED", f"only local $defs refs are supported: {ref}")
        name = ref[len("#/$defs/"):]
        try:
            return self.root["$defs"][name]
        except KeyError:
            raise AvproofError("SCHEMA_UNSUPPORTED", f"unresolvable $ref {ref}") from None

    def check(self, value: Any, schema: dict[str, Any], path: str) -> None:
        unknown = set(schema) - _SUPPORTED
        if unknown:
            raise AvproofError("SCHEMA_UNSUPPORTED", f"schema keyword(s) {sorted(unknown)} at {path}")
        err = self.errors.append
        if "$ref" in schema:
            self.check(value, self._resolve(schema["$ref"]), path)
        if "type" in schema:
            types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
            if not any(_is_type(value, t) for t in types):
                err(f"{path}: expected {'/'.join(types)}, got {type(value).__name__}")
                return
        if "const" in schema and not _equal(value, schema["const"]):
            err(f"{path}: must be {schema['const']!r}")
        if "enum" in schema and not any(_equal(value, e) for e in schema["enum"]):
            err(f"{path}: {value!r} is not one of {schema['enum']}")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in schema and value < schema["minimum"]:
                err(f"{path}: {value} < minimum {schema['minimum']}")
            if "maximum" in schema and value > schema["maximum"]:
                err(f"{path}: {value} > maximum {schema['maximum']}")
            if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
                err(f"{path}: {value} <= exclusiveMinimum {schema['exclusiveMinimum']}")
        if isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                err(f"{path}: shorter than {schema['minLength']}")
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                err(f"{path}: longer than {schema['maxLength']}")
            if "pattern" in schema and not re.search(schema["pattern"], value):
                err(f"{path}: does not match {schema['pattern']}")
            if schema.get("format") == "date-time" and not _DATE_TIME.match(value):
                err(f"{path}: not an RFC 3339 date-time")
            if schema.get("format") == "date" and not _DATE.match(value):
                err(f"{path}: not a YYYY-MM-DD date")
        if isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                err(f"{path}: fewer than {schema['minItems']} items")
            if "maxItems" in schema and len(value) > schema["maxItems"]:
                err(f"{path}: more than {schema['maxItems']} items")
            if schema.get("uniqueItems"):
                seen = [json.dumps(v, sort_keys=True) for v in value]
                if len(seen) != len(set(seen)):
                    err(f"{path}: items are not unique")
            if "items" in schema:
                for i, item in enumerate(value):
                    self.check(item, schema["items"], f"{path}[{i}]")
        if isinstance(value, dict):
            for key in schema.get("required", []):
                if key not in value:
                    err(f"{path}: missing required field {key!r}")
            if "minProperties" in schema and len(value) < schema["minProperties"]:
                err(f"{path}: fewer than {schema['minProperties']} fields")
            props = schema.get("properties", {})
            extra = schema.get("additionalProperties", True)
            for key, sub in value.items():
                if not isinstance(key, str):
                    err(f"{path}: non-string key {key!r}")
                    continue
                if key in props:
                    self.check(sub, props[key], f"{path}.{key}")
                elif extra is False:
                    err(f"{path}: unexpected field {key!r}")
                elif isinstance(extra, dict):
                    self.check(sub, extra, f"{path}.{key}")


def validate(document: Any, schema: dict[str, Any]) -> list[str]:
    """Return a list of human-readable errors; empty means valid."""
    v = _Validator(schema)
    v.check(document, schema, "$")
    return v.errors


@lru_cache(maxsize=None)
def load_schema(name: str) -> dict[str, Any]:
    """Load a schema shipped in ``avproof/schemas``."""
    text = resources.files("avproof").joinpath("schemas", name).read_text(encoding="utf-8")
    return json.loads(text)
