"""Run with python -I -B -m unittest discover -s tests from the repository root."""
from pathlib import Path
import json
import math
import runpy
import unittest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))
survey = preview["clearing_canopies"]
render = preview["clearings"]
NS = "{http://www.w3.org/2000/svg}"


class ClearingTests(unittest.TestCase):
    def test_horizontal_radius_and_scaled_rotated_formation(self):
        camp = {"positionCm": [100, 500, 70], "yawDeg": 90, "scale": [2, 3, 1],
                "members": [{"positionCm": [100, 0, 20], "slotId": "left", "yawDeg": 5},
                            {"positionCm": [0, 100, 30], "slotId": "right", "yawDeg": 15}]}
        trees = [("outside", [100, 3300.01, 70]), ("edge", [100, 3300, 3000]),
                 ("east", [-230, 540, 1500]), ("tie", [100, 750, 70])]
        rows = survey(camp, trees)
        self.assertEqual([r[1] for r in rows], ["east", "tie", "edge"])
        self.assertEqual([r[3] for r in rows], ["right", "left", "left"])
        for row, expected in zip(rows, [50, 50, 2600]):
            self.assertAlmostEqual(row[0], expected)
        camp["members"].reverse()
        self.assertEqual(survey(camp, reversed(trees)), rows)
        self.assertEqual(survey(camp, []), [])

    def test_focusable_rows_resolve_to_captured_instances(self):
        doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
        trees = {key: p for key, _, _, p in preview["canopy_instances"](actors)}
        svg = ET.fromstring(render(doc, actors))
        groups = svg.findall(f".//{NS}g[@class='grove']")
        expected = []
        for camp in sorted(doc["camps"], key=lambda c: c["actor"]):
            homes = {m["slotId"]: preview["camp_home"](camp, m)[0] for m in camp["members"]}
            rows = []
            for key, pos in trees.items():
                if math.dist(pos[:2], camp["positionCm"][:2]) <= 2800:
                    gap, slot = min((math.dist(p[:2], pos[:2]), k) for k, p in homes.items())
                    rows.append((gap, key, slot))
            expected.extend(sorted(rows))
        self.assertEqual(len(groups), len(expected))
        for group, (gap, key, slot) in zip(groups, expected):
            self.assertEqual(group.get("tabindex"), "0")
            tip = group.findtext(NS+"title")
            self.assertIn("--inspect-canopy " + key, tip)
            self.assertIn(f".{slot} at {gap:.1f} cm", tip)
            self.assertEqual(group.get("aria-label"), tip)
            visible = [t.text for t in group.findall(NS+"text")]
            self.assertIn(key, visible)
            self.assertIn(f"{gap/100:.2f} m", visible)
