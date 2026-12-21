"""Run with python -I -B -m unittest discover -s tests from the repository root."""
from pathlib import Path
import math
import runpy
import unittest


report = runpy.run_path(str(Path(__file__).resolve().parents[1] / "preview.py"))["nearby_trees"]


class NearbyTreeTests(unittest.TestCase):
    def test_independent_lists_and_signed_offsets(self):
        def tree(x, y, z):
            return {"script": "tree.break", "actor": "Oak", "transform": {"positionCm": [x, y, z]}}

        objects = {"second": tree(7, -26, 0), "first": tree(13, -34, 5000),
                   "further": tree(10, -24, 0), "skip": {"script": "other"}}
        parent = {"mesh": "SM_FirWhole", "name": "Crowns", "collision": "NO_COLLISION",
                  "positionCm": [10, -30, -200], "rotationDeg": [0, 90, 0], "scale": [2, 3, 1],
                  "instances": {"i00001": {"positionCm": [2, -1, 900]}}}
        parts = [parent, dict(parent, name="Collider", collision="BLOCK")]
        result = report({"objects": objects}, {"Stand": {"components": parts}}, (10, -30))
        self.assertIn("5.00 cm XY  dX +3.00  dY -4.00  first / Oak", result)
        self.assertIn("5.00 cm XY  dX +3.00  dY +4.00  Stand.Crowns.i00001", result)
        self.assertLess(result.index("first / Oak"), result.index("second / Oak"))
        self.assertNotIn("further", result)
        self.assertNotIn("Collider", result)

    def test_empty_and_invalid(self):
        doc = {"objects": {}}
        self.assertEqual(report(doc, {}, (0, 0)).count("  None"), 2)
        for xy in ((math.inf, 0), (0, -math.inf), (math.nan, 0)):
            with self.subTest(xy=xy), self.assertRaises(ValueError):
                report(doc, {}, xy)
