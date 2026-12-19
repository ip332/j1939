from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import signal_model as sm

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/signal_libraries"


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.engine, self.implement = [sm.load(EXAMPLES / (n + ".csm.json"))
                                       for n in ("engine", "implement")]

    def test_reproducible(self):
        for name in ("engine", "implement"):
            doc = sm.read(EXAMPLES / (name + ".json"))
            spec = sm.read(EXAMPLES / (name + ".manifest.json"))
            self.assertEqual(sm.encode(sm.build(spec, doc["messages"])),
                             (EXAMPLES / (name + ".csm.json")).read_bytes())
        self.assertEqual(sm.decimal("1.25000e-1"), "0.125")

    def test_integrity_and_version(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            for field, value in (("version", 2), ("sha256", "0")):
                p.write_bytes(sm.encode(dict(self.engine, **{field: value})))
                with self.assertRaises(ValueError):
                    sm.load(p)
            p.write_text('{"version":1,"version":1}')
            with self.assertRaisesRegex(ValueError, "duplicate"):
                sm.load(p)

    def test_composition(self):
        self.assertEqual(len(sm.compose([self.engine, self.implement])), 2)
        with self.assertRaisesRegex(ValueError, "duplicate library"):
            sm.compose([self.engine, self.engine])
        other = sm.build(dict(self.engine["manifest"], library="clone"), self.engine["messages"])
        with self.assertRaisesRegex(ValueError, "conflicting route"):
            sm.compose([self.engine, other])

    def test_invalid_definitions(self):
        for attr, value in (("order", "unknown"), ("start", 23), ("signed", 0),
                            ("width", 17), ("scale", "NaN"), ("offset", 0)):
            messages = deepcopy(self.engine["messages"])
            messages["EngineData"]["signals"]["RPM"][attr] = value
            with self.assertRaises(ValueError):
                sm.build(self.engine["manifest"], messages)
        del self.implement["messages"]["Implement"]["signals"]["Mode"]
        with self.assertRaisesRegex(ValueError, "switch"):
            sm.build(self.implement["manifest"], self.implement["messages"])

    def test_offline_selection(self):
        libs = sm.compose([self.engine, self.implement])
        original = sm.encode(libs)
        one = sm.select(libs, ["engine:EngineData.RPM"])
        self.assertEqual(list(one["engine:EngineData"]["message"]["signals"]), ["RPM"])
        query = ["Implement.Rate", "engine:*"]
        selected = sm.select(libs, query)
        self.assertEqual(selected, sm.select(libs, list(reversed(query)) + query))
        self.assertEqual(selected["implement:Implement"]["requested"], ["Rate"])
        self.assertEqual(set(selected["implement:Implement"]["message"]["signals"]), {"Mode", "Rate"})
        self.assertEqual(original, sm.encode(libs))

    def test_scoped_diagnostic_and_dependency(self):
        lib = sm.build(self.implement["manifest"], self.implement["messages"],
                       {"Implement.Other": "source:9: missing table"})
        libs = sm.compose([lib])
        self.assertTrue(sm.select(libs, ["Implement.Rate"]))
        for target in ("Implement", "Implement.Other", "implement:*"):
            with self.assertRaisesRegex(ValueError, "missing table"):
                sm.select(libs, [target])
        lib = sm.build(lib["manifest"], lib["messages"], {"Implement.Mode": "source:4: invalid enum"})
        with self.assertRaisesRegex(ValueError, "invalid enum"):
            sm.select(sm.compose([lib]), ["Implement.Rate"])

    def test_ambiguous(self):
        other = deepcopy(self.engine["messages"])
        other["EngineData"]["route"]["bus"] = "can1"
        libs = sm.compose([self.engine, sm.build(dict(self.engine["manifest"], library="private"), other)])
        for bad in ("EngineData", "engine:EngineData.Unknown", "Unknown", "missing:*"):
            with self.assertRaises(ValueError):
                sm.select(libs, [bad])
        self.assertTrue(sm.select(libs, ["private:EngineData.RPM"]))
