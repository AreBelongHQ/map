"""Check bridge lantern pivots and their keyboard and pointer readouts."""
import json
from pathlib import Path
import runpy
import unittest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
crossing = runpy.run_path(str(ROOT / "preview.py"))["crossing"]
NS = "{http://www.w3.org/2000/svg}"


class BridgeLanternTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        self.actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
        # Supply a legacy fixture even when the current map uses fords.
        env = self.doc["environment"]
        env.pop("riverCrossings", None)
        env.pop("wardPeaks", None)
        self.lamps = env["lanterns"]
        if not self.lamps:
            for i in (114, 116, 118, 120):
                self.lamps[f"bridge.{i}"] = {
                    "parent": f"StaticMeshActor_{i}",
                    "asset": "Ember" if i in (114, 118) else "Azure",
                    "transform": {"positionCm": [22, 22, 108.335], "rotationDeg": [0, 0, 0],
                                  "scale": [.64, .64, .81]},
                }

    def rows(self):
        svg = ET.fromstring(crossing(self.doc, self.actors))
        return svg.findall(f".//{NS}g[@class='lantern']")

    def test_each_row_owns_its_pivot_and_highlight(self):
        rows = self.rows()
        self.assertEqual(len(rows), len(self.lamps))
        for row, key in zip(rows, sorted(self.lamps)):
            obj = self.lamps[key]
            tf = obj["transform"]
            self.assertEqual(row.get("tabindex"), "0")
            self.assertIsNotNone(row.find(f"{NS}rect[@class='row']"))
            pivot = row.find(f"{NS}circle[@class='pivot']")
            link = row.find(f"{NS}g[@class='link']")
            ring = link.find(NS+"circle")
            for axis in ("cx", "cy"):
                self.assertEqual(pivot.get(axis), ring.get(axis))
            self.assertGreater(float(ring.get("r")), float(pivot.get("r")))
            labels = [t.text for t in row.findall(NS+"text")]
            self.assertEqual(labels, [key, f"{round(tf['rotationDeg'][1], 2) or 0:g}°",
                                      " × ".join(f"{n:g}" for n in tf["scale"])])
            tip = row.findtext(NS+"title")
            self.assertEqual(row.get("aria-label"), tip)
            self.assertIn(link.findtext(NS+"text"), tip)
            self.assertIn(key, tip)
            self.assertIn(obj["parent"], tip)

    def test_parent_scale_then_yaw_with_independent_local_yaw(self):
        # Keep the default 24 m half-width even if future shelves move outward.
        for bed in self.doc["environment"]["riverBeds"].values():
            bed.update(alongCm=500, acrossCm=500, radiusCm=40, leafCm=0)
        lamp = self.lamps[sorted(self.lamps)[0]]
        # Keep the captured component unchanged. The actor is the parent.
        self.actors[lamp["parent"]].update(positionCm=[100, -70, 85],
                                           rotationDeg=[0, 90, 0], scale=[2, 3, .5])
        lamp["transform"].update(positionCm=[6, -3, 20], rotationDeg=[0, -293.5, 0], scale=[.2, .4, 1])
        row = self.rows()[0]
        detail = row.find(f"{NS}g[@class='link']").findtext(NS+"text")
        for value in ("World XYZ (109.00, -58.00, 95.00) cm", "Local yaw -293.5°",
                      "ΔXY (+9.00, +12.00) cm", "15.00 cm from parent in XY"):
            self.assertIn(value, detail)
        self.assertEqual([el.text for el in row.findall(NS+"text")][1:], ["-293.5°", "0.2 × 0.4 × 1"])
        pivot = row.find(f"{NS}circle[@class='pivot']")
        self.assertAlmostEqual(float(pivot.get("cx")), 440 - 58*332/2400, places=2)
        self.assertAlmostEqual(float(pivot.get("cy")), 472 - 109*332/2400, places=2)
