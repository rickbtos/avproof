# SPDX-License-Identifier: Apache-2.0
"""T-SCH-01..03: the shipped JSON Schemas are real JSON Schema 2020-12.

avproof validates at run time with its own small validator (ADR-0008), so it
needs no dependency for that. These tests use the reference implementation
``jsonschema`` (test-only dependency) to confirm that the two agree on a
corpus of valid and invalid documents, and that receipts avproof writes are
valid against the published schemas. Skipped if jsonschema is not installed.
"""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from _support import HAVE_FFMPEG, NEED_FFMPEG, ROOT, SPEC, copy_media, load, run, tmpdir, write_spec

from avproof.spec import parse_document
from avproof.validate import load_schema, validate

try:
    import jsonschema
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover
    jsonschema = None

SCHEMAS = ("spec.schema.json", "statement.schema.json", "qc-result-predicate.schema.json", "waivers.schema.json")


def ref(schema_name):
    schema = load_schema(schema_name)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def spec_corpus():
    good = [SPEC]
    for p in sorted((ROOT / "examples" / "specs").glob("*.yaml")):
        doc = parse_document(p.read_bytes(), p, "SPEC")
        if "avproof_spec" in doc:
            good.append(doc)
    bad = []
    for mutate in (
        lambda d: d.pop("name"),
        lambda d: d.update(avproof_spec="0.2"),
        lambda d: d.update(colour="blue"),
        lambda d: d["video"].update(width=0),
        lambda d: d["video"].update(width=True),
        lambda d: d["video"].update(width=1.5),
        lambda d: d["video"].update(codec=[]),
        lambda d: d["audio"].pop("required"),
        lambda d: d["black_frames"].pop("max_duration_s"),
        lambda d: d["black_frames"].update(allow=[{"start": 0, "end": 1}]),
        lambda d: d["black_frames"].update(allow=[{"start": 0, "end": 1, "reason": "x"}]),
        lambda d: d["loudness"].update(integrated_lufs=-14),
        lambda d: d.update(external=[]),
        lambda d: d.update(external=[{"checker": "kinocut"}]),
        lambda d: d.update(external=[{"checker": "rendercheck", "args": [1]}]),
        lambda d: d.update(external=[{"checker": "rendercheck", "extra": 1}]),
    ):
        d = copy.deepcopy(SPEC)
        mutate(d)
        bad.append(d)
    return good, bad


@unittest.skipIf(jsonschema is None, "jsonschema (test-only dependency) is not installed")
class SchemaCrossCheck(unittest.TestCase):
    def test_sch_01_schemas_are_valid_2020_12(self):
        for name in SCHEMAS:
            Draft202012Validator.check_schema(load_schema(name))

    def test_sch_02_both_validators_agree_on_specs(self):
        good, bad = spec_corpus()
        v = ref("spec.schema.json")
        for doc in good:
            self.assertEqual(list(v.iter_errors(doc)), [], doc.get("name"))
            self.assertEqual(validate(doc, load_schema("spec.schema.json")), [], doc.get("name"))
        for doc in bad:
            ours = validate(doc, load_schema("spec.schema.json"))
            theirs = list(v.iter_errors(doc))
            self.assertTrue(ours and theirs, f"both must reject: ours={ours} theirs={[e.message for e in theirs]}")

    def test_sch_02b_both_validators_agree_on_waivers(self):
        p = ROOT / "examples" / "specs" / "waivers-example.yaml"
        good = parse_document(p.read_bytes(), p, "WAIVERS")
        v = ref("waivers.schema.json")
        self.assertEqual(list(v.iter_errors(good)), [])
        self.assertEqual(validate(good, load_schema("waivers.schema.json")), [])
        for mutate in (lambda d: d["waivers"][0].update(reason="short"),
                       lambda d: d["waivers"][0].pop("approved_by"),
                       lambda d: d["waivers"][0].update(expires="31/03/2027"),
                       lambda d: d.update(waivers=[])):
            d = copy.deepcopy(good)
            mutate(d)
            self.assertTrue(validate(d, load_schema("waivers.schema.json")) and list(v.iter_errors(d)), d)

    @unittest.skipUnless(HAVE_FFMPEG, NEED_FFMPEG)
    def test_sch_03_receipts_validate_against_published_schemas(self):
        d = tmpdir()
        spec = write_spec(d)
        for name in ("good", "black_frame", "truncated"):
            m = copy_media(name, d)
            run("check", m, "--spec", spec, "--receipt", d / f"{name}.json")
            st = load(d / f"{name}.json")
            self.assertEqual(list(ref("statement.schema.json").iter_errors(st)), [], name)
            self.assertEqual(list(ref("qc-result-predicate.schema.json").iter_errors(st["predicate"])), [], name)
            broken = copy.deepcopy(st)
            broken["predicate"]["verdict"] = "maybe"
            self.assertTrue(list(ref("qc-result-predicate.schema.json").iter_errors(broken["predicate"])))
            self.assertTrue(validate(broken["predicate"], load_schema("qc-result-predicate.schema.json")))


if __name__ == "__main__":
    unittest.main()
