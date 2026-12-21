"""Check route geometry independently of a matching pair of offers."""
import json
import math
from pathlib import Path
import runpy
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))


class ShopAccessTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        self.shops = json.loads((ROOT / "ashlar/shops.json").read_bytes())["shops"]

    def pair(self, x=13850, y=-16360, z=-3, radius=650):
        for key, sign in (("shop.nw", 1), ("shop.se", -1)):
            row = self.shops[key]
            row.update(radiusCm=radius, maxHeightCm=250)
            beacon = self.doc["environment"]["props"][row["anchor"]]
            beacon["transform"]["positionCm"] = [sign*x, sign*y, z]
        return preview["shop_access"](self.doc, self.shops)

    def test_turn_and_outer_approaches(self):
        # Fix the four origins so tower edits need no new expected times.
        for key, xy in (("ember.top", [4800, -14500]), ("azure.top", [14500, -10300]),
                        ("azure.bottom", [-4800, 14500]), ("ember.bottom", [-14500, 10300])):
            self.doc["objects"][key+".outer"]["transform"]["positionCm"] = [*xy, 0]
        report = self.pair()
        self.assertTrue(report["pairedOuterApproaches"])
        detour = math.hypot(437.5, 772.5) - 650
        for key, sign, tower in (("shop.nw", 1, "azure.top.outer"), ("shop.se", -1, "ember.bottom.outer")):
            row = report["shops"][key]
            self.assertEqual(tuple(row["nearestTurnXYCm"]), (sign*13412.5, -sign*15587.5))
            self.assertAlmostEqual(row["oneWayCm"], detour)
            self.assertAlmostEqual(math.dist(row["entryXYCm"], (sign*13850, -sign*16360)), 650)
            self.assertAlmostEqual(math.dist(row["entryXYCm"], row["closestXYCm"]), detour)
            self.assertAlmostEqual(row["waveGapCm"], detour - 165)
            self.assertAlmostEqual(row["roundTripSeconds"], 2*detour/650)
            self.assertTrue(row["offersAtSampleZ"])
            self.assertEqual(row["shorterOuter"], tower)
            self.assertAlmostEqual(row["outerApproachCm"][tower], 6908.655, places=3)
            self.assertAlmostEqual(row["leadSeconds"], (8982.032-6908.655)/650, places=5)
        self.doc["objects"]["ember.top.outer"]["transform"]["positionCm"][0] += 50
        self.assertFalse(self.pair()["pairedOuterApproaches"])

    def test_projection_between_turns_and_overlap(self):
        # Inside the diagonal segment. Project to x - y = 29000.
        row = self.pair(14000, -15400, radius=250)["shops"]["shop.nw"]
        self.assertEqual(tuple(row["closestXYCm"]), (13800, -15200))
        self.assertAlmostEqual(row["oneWayCm"], math.hypot(200, 200) - 250)
        self.assertLess(row["waveGapCm"], 0)
        report = self.pair(13700, -15300)
        self.assertTrue(report["pairedOuterApproaches"])
        for row in report["shops"].values():
            self.assertEqual(row["oneWayCm"], 0)
            self.assertEqual(row["entryXYCm"], row["closestXYCm"])
            self.assertAlmostEqual(row["waveGapCm"], -815)

    def test_height_and_plate(self):
        self.assertTrue(self.pair(z=340)["shops"]["shop.nw"]["offersAtSampleZ"])
        report = self.pair(z=340.01)
        self.assertTrue(report["pairedOuterApproaches"])
        self.assertFalse(any(r["offersAtSampleZ"] for r in report["shops"].values()))
        actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
        image = ET.fromstring(preview["sides"](self.doc, actors, self.shops))
        self.assertEqual("".join(image.itertext()).count("No offer at Z 90 cm"), 2)
        self.assertTrue(image.findall(".//{*}g[@class='prop'][@tabindex='0']"))
        self.assertEqual(len(image.findall(".//{*}path[@class='detour']")), 2)
        self.assertEqual(len(image.findall(".//{*}polyline[@class='wave']")), 2)
