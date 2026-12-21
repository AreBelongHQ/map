"""Check captured lamp associations and horizontal camp distances."""
import json
import math
from pathlib import Path
import runpy
import unittest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))
NS = "{http://www.w3.org/2000/svg}"


class LampTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        cls.actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]

    def groups(self, actors):
        svg = ET.fromstring(preview["clearings"](self.doc, actors))
        return svg.findall(f".//{NS}g[@class='lamp']")

    def test_survey_labels_and_opposite_distances(self):
        groups = self.groups(self.actors)
        self.assertEqual(len(groups), 4)
        distances = {}
        for camp, group in zip(sorted(self.doc["camps"], key=lambda c: c["actor"]), groups):
            self.assertEqual(group.get("tabindex"), "0")
            tip = group.findtext(NS+"title")
            self.assertEqual(group.get("aria-label"), tip)
            labels = [t.text for t in group.findall(NS+"text")]
            bowl, sphere = [self.actors[k]["components"][0] for k in labels if k in self.actors]
            self.assertTrue(bowl["mesh"].endswith(".SM_BrazierPillarV6"))
            self.assertEqual(sphere["mesh"], "/Engine/BasicShapes/Sphere.Sphere")
            p, q = bowl["positionCm"], sphere["positionCm"]
            self.assertEqual(p[:2], q[:2])
            self.assertIn(f"{q[2]-p[2]:+g} cm Z", labels)
            self.assertLessEqual(math.dist(p[:2], camp["positionCm"][:2]), 2800)
            gap, slot = min((math.dist(p[:2], preview["camp_home"](camp, m)[0][:2]), m["slotId"])
                            for m in camp["members"])
            self.assertIn(f"{camp['id']}.{slot} at {gap:.1f} cm in XY", tip)
            self.assertIn(f"{gap/100:.2f} m", labels)
            distances[camp["id"]] = gap
        self.assertAlmostEqual(distances["moss"], distances["shale"])
        self.assertAlmostEqual(distances["cinder"], distances["heather"])

    def test_match_uses_component_positions_and_never_guesses(self):
        def actor(mesh, x, z):
            return {"components": [{"mesh": mesh, "positionCm": [x, -1120, z], "collision": "NO_COLLISION"}]}

        bowl = actor("SM_BrazierPillarV6.SM_BrazierPillarV6", -9420, 100)
        sphere = "/Engine/BasicShapes/Sphere.Sphere"
        actors = {"bowl": bowl, "side": actor(sphere, -9419, 300), "below": actor(sphere, -9420, 99)}
        self.assertIn("No match above", self.groups(actors)[0].get("aria-label"))
        actors["top"] = actor(sphere, -9420, 300)
        self.assertIn("Sphere top +200 cm Z", self.groups(actors)[0].get("aria-label"))
        actors["extra"] = actor(sphere, -9420, 350)
        self.assertIn("Ambiguous match", self.groups(actors)[0].get("aria-label"))
        actors["extra"] = bowl
        for group in self.groups(actors):
            self.assertIn("Ambiguous match", group.get("aria-label"))
            self.assertNotIn("cm Z", group.get("aria-label"))
