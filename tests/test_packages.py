"""Run with python -I -B -m unittest discover -s tests from the repository root."""
from pathlib import Path
import runpy
import unittest


report = runpy.run_path(str(Path(__file__).resolve().parents[1] / "preview.py"))["package_report"]


class PackageReportTests(unittest.TestCase):
    def setUp(self):
        # Short stand-ins for registry keys isolate the counting rules from the current layout.
        self.doc = {"mapId": "ashlar", "revision": 1, "objects": {"fern": {"assets": ["leaf", "leaf"]}}}
        self.catalog = {
            "packages": {"Bank": {"cid": "directory", "files": {"leaf": "a", "moss": "b", "paint": "c"}}},
            "assets": {name: {"package": "Bank", "file": name} for name in ("leaf", "moss", "paint")},
        }
        self.catalog["assets"]["rock"] = {"package": "Bank/Stone", "file": "leaf"}
        self.actors = {"shore": {"components": [
            {"name": "trees", "mesh": "leaf", "materials": ["moss", "other", "moss"],
             "instances": {"first": {}, "second": {}}},
            {"name": "bank", "mesh": "rock", "materials": ["moss"]},
            {"name": "empty", "mesh": "leaf", "materials": [], "instances": {}},
        ]}}

    def test_paths_and_indirect_files(self):
        files = report(self.doc, self.actors, self.catalog, "Bank")["files"]
        self.assertEqual(files["leaf"]["mapPaths"], [["objects", "fern", "assets", i] for i in (0, 1)])
        self.assertEqual(files["paint"], {"key": "paint", "sha256": "c", "mapPaths": [], "sceneBindings": []})

    def test_count_components_once_and_slots_individually(self):
        result = report(self.doc, self.actors, self.catalog, "Bank")
        self.assertEqual(result["capturedComponents"], 3)
        self.assertEqual(result["capturedMeshPlacements"], 2)
        self.assertEqual(result["capturedMaterialSlots"], 3)
        uses = result["files"]["moss"]["sceneBindings"]
        self.assertEqual([(b["component"], b["slot"], b["placements"]) for b in uses],
                         [("trees", 0, 2), ("trees", 2, 2), ("bank", 0, 1)])
        meshes = result["files"]["leaf"]["sceneBindings"]
        self.assertEqual([b["placements"] for b in meshes], [2, 0])

    def test_exact_package_key(self):
        for wrong in ("bank", "Ban", "Bank/", ""):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                report(self.doc, self.actors, self.catalog, wrong)
