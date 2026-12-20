from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import signal_model as sm
from signal_model import pb
from signal_model.importers import dbc_export

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/signal_libraries"


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.engine, self.implement = [sm.load(EXAMPLES / (n + ".csm.pbtxt"))
                                       for n in ("engine", "implement")]

    def test_reproducible(self):
        for name in ("engine", "implement"):
            doc = sm.read(EXAMPLES / (name + ".pbtxt"), pb.Definitions)
            spec = sm.read(EXAMPLES / (name + ".manifest.pbtxt"), pb.Manifest)
            doc.messages[0].signals.reverse()
            self.assertEqual(sm.encode(sm.build(spec, doc)),
                             (EXAMPLES / (name + ".csm.pbtxt")).read_bytes())
        self.assertEqual(sm.decimal("1.25000e-1"), "0.125")

    def test_integrity_and_version(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.pbtxt"
            data = sm.encode(self.engine)
            p.write_bytes(b"# comment\n" + data)
            self.assertEqual(sm.load(p), self.engine)
            for bad in (data.replace(b"version: 1", b"version: 2"),
                        data.replace(b"rpm", b"rps"), data + b"version: 1",
                        data + b"unknown: 1", data.replace(b"signed: false", b"")):
                p.write_bytes(bad)
                with self.assertRaises(ValueError):
                    sm.load(p)

    def test_composition(self):
        self.assertEqual(len(sm.compose([self.engine, self.implement])), 2)
        with self.assertRaisesRegex(ValueError, "duplicate library"):
            sm.compose([self.engine, self.engine])
        other = pb.Library()
        other.CopyFrom(self.engine)
        other.manifest.library = "clone"
        with self.assertRaisesRegex(ValueError, "conflicting route"):
            sm.compose([self.engine, other])

    def test_invalid_definitions(self):
        data = self.engine.definitions
        s = data.messages[0].signals[0]
        for obj, attr, value in ((s, "start", 23), (s, "width", 17),
                                 (s.conversion, "scale", "NaN"), (s.conversion, "offset", "")):
            old = getattr(obj, attr)
            setattr(obj, attr, value)
            with self.assertRaises(ValueError):
                sm.build(self.engine.manifest, data)
            setattr(obj, attr, old)
        data.messages[0].signals.add().CopyFrom(s)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            sm.build(self.engine.manifest, data)
        del self.implement.definitions.messages[0].signals[0]
        with self.assertRaisesRegex(ValueError, "switch"):
            sm.build(self.implement.manifest, self.implement.definitions)

    def test_offline_selection(self):
        libs = sm.compose([self.engine, self.implement])
        original = [sm.encode(lib) for lib in libs.values()]
        one = sm.select(libs, ["engine:EngineData.RPM"])
        self.assertEqual([s.key for s in one.entries[0].message.signals], ["RPM"])
        query = ["Implement.Rate", "engine:*"]
        selected = sm.select(libs, query)
        self.assertEqual(selected, sm.select(libs, list(reversed(query)) + query))
        entry = selected.entries[1]
        self.assertEqual(list(entry.requested), ["Rate"])
        self.assertEqual([s.key for s in entry.message.signals], ["Mode", "Rate"])
        self.assertEqual(original, [sm.encode(lib) for lib in libs.values()])

    def test_scoped_diagnostic_and_dependency(self):
        data = self.implement.definitions
        data.diagnostics.add(target="Implement.Other", reason="source:9: missing table")
        libs = sm.compose([sm.build(self.implement.manifest, data)])
        self.assertTrue(sm.select(libs, ["Implement.Rate"]).entries)
        for target in ("Implement", "Implement.Other", "implement:*"):
            with self.assertRaisesRegex(ValueError, "missing table"):
                sm.select(libs, [target])
        data.diagnostics.add(target="Implement.Mode", reason="source:4: invalid enum")
        with self.assertRaisesRegex(ValueError, "invalid enum"):
            sm.select(sm.compose([sm.build(self.implement.manifest, data)]), ["Implement.Rate"])

    def test_ambiguous(self):
        other = pb.Library()
        other.CopyFrom(self.engine)
        other.manifest.library = "private"
        other.definitions.messages[0].route.bus = "can1"
        libs = sm.compose([self.engine, sm.build(other.manifest, other.definitions)])
        for bad in ("EngineData", "engine:EngineData.Unknown", "Unknown", "missing:*"):
            with self.assertRaises(ValueError):
                sm.select(libs, [bad])
        self.assertTrue(sm.select(libs, ["private:EngineData.RPM"]).entries)

    @unittest.skipUnless(shutil.which("protoc"), "requires protoc")
    def test_protoc_interoperability(self):
        selection = sm.select(sm.compose([self.implement]), ["Implement.Rate"])
        for obj in (self.engine, selection):
            wire = subprocess.check_output(
                ["protoc", "-I", "schema", "--encode=" + obj.DESCRIPTOR.full_name,
                 "common_signal_model_v1.proto"], cwd=ROOT, input=sm.encode(obj))
            self.assertEqual(wire, obj.SerializeToString(deterministic=True))

    @unittest.skipUnless(shutil.which("protoc"), "requires protoc")
    def test_dbc_import(self):
        data = dbc_export(ROOT / "tests/dbc/model_v1/expected.textproto",
                          ROOT / "schema/dbc_model_v1.proto", "can0")
        lib = sm.build(self.engine.manifest, data)
        self.assertEqual([m.key for m in lib.definitions.messages], ["EEC1_11", "Mixed", "Mux"])
        self.assertTrue(lib.definitions.messages[0].HasField("pgn"))
