"""Check shallow crossings independently of old bridge geometry."""
import json
import math
from pathlib import Path
import runpy
import unittest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))


class FordPreviews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def read(name):
            return json.loads((ROOT / "ashlar" / name).read_bytes())

        cls.doc = read("map.json")
        cls.env = cls.doc["environment"]
        cls.shops = read("shops.json")["shops"]
        actors = read("scene.json")["actors"]
        for i in (16, 17, 18, 114, 116, 118, 120):
            actors.pop(f"StaticMeshActor_{i}", None)
        cls.overview = ET.fromstring(preview["render"](cls.doc, cls.shops))
        cls.mid = ET.fromstring(preview["crossing"](cls.doc, actors))
        cls.sides = ET.fromstring(preview["sides"](cls.doc, actors, cls.shops))

    def test_open_crossings(self):
        self.assertEqual(set(self.env["riverCrossings"]), {"mid", "nw", "se"})
        for view, count in ((self.overview, 3), (self.mid, 2), (self.sides, 2)):
            # The mid sheet includes a wider view of the two approaches.
            fords = view.findall(".//{*}g[@class='ford']")
            self.assertEqual(len(fords), count)
            for group in fords:
                self.assertIsNotNone(group.find("{*}path[@class='passage']"))
            self.assertNotIn("deck", "".join(view.itertext()).lower())
            self.assertFalse(view.findall(".//{*}g[@class='lantern']"))
        for key, group in zip(sorted(self.env["riverCrossings"]), self.overview.findall(".//{*}g[@class='ford']")):
            x, y, _ = self.env["riverCrossings"][key]["centerCm"]
            self.assertTrue(group.get("transform").startswith(f"translate({560+.024*y:.3f} {610-.024*x:.3f})"))
            self.assertIn(key + " ford", group.findtext("{*}title"))

    def test_peak_top_centers_and_radii(self):
        peaks = self.env["wardPeaks"]
        self.assertEqual(len(peaks), 4)
        marks = self.overview.findall(".//{*}g[@class='peak']")
        rows = self.mid.findall(".//{*}g[@class='summit']")
        self.assertEqual((len(marks), len(rows)), (4, 4))
        for key, mark, row in zip(sorted(peaks), marks, rows):
            x, y, z = peaks[key]["positionCm"]
            self.assertEqual(mark.get("transform"), f"translate({560+.024*y:.3f} {610-.024*x:.3f})")
            self.assertAlmostEqual(float(mark.find("{*}circle").get("r")), .024*140)
            self.assertIn(key, mark.findtext("{*}title"))
            self.assertEqual(row.get("tabindex"), "0")
            self.assertEqual([el.text for el in row.findall("{*}text")], [key, f"{x:g}", f"{y:g}", f"{z:g}"])
            self.assertEqual(row.get("aria-label"), row.findtext("{*}title"))
            self.assertIn("140 cm", row.get("aria-label"))
        # Off-lane markers belong on the overview, outside the close ford views.
        for detail in (self.mid, self.sides):
            self.assertFalse(detail.findall(".//{*}g[@class='peak']"))
        self.assertFalse(self.mid.findall(".//{*}g[@class='summit']/{*}g/{*}circle"))

    def test_jungle_shoulders(self):
        peaks = self.env["wardPeaks"]
        for slot in ("mid", "outer"):
            x, y, z = peaks[slot + ".ember"]["positionCm"]
            self.assertEqual(peaks[slot + ".azure"]["positionCm"], [-x, -y, z])
            self.assertGreater(abs(x-y)/math.sqrt(2), 2000)
            self.assertGreater(14500 - max(abs(x), abs(y)), 2000)
            for camp in self.doc["camps"]:
                self.assertGreater(math.dist((x, y), camp["positionCm"][:2]), camp["leashCm"] + 400)

    def test_shelves_use_distance_to_mid(self):
        rows = self.mid.findall(".//{*}g[@class='shelf']")
        beds = self.env["riverBeds"]
        self.assertEqual(len(rows), len(beds))
        for key, row in zip(sorted(beds), rows):
            bed = beds[key]
            gap = math.hypot(bed["alongCm"], bed["acrossCm"]) - bed["radiusCm"]
            self.assertIn(f"{gap:+.1f} cm", row.get("aria-label"))
            self.assertEqual(len(row.findall("{*}g[@class='link']/{*}circle")), 4)

    def test_shop_reach_from_each_ford(self):
        circles = self.sides.findall(".//{*}circle[@class='reach']")
        self.assertEqual(len(circles), 2)
        for region, circle in zip(("nw", "se"), circles):
            shop = self.shops["shop." + region]
            x, y, _ = self.env["props"][shop["anchor"]]["transform"]["positionCm"]
            u, v, _ = self.env["riverCrossings"][region]["centerCm"]
            self.assertGreater(u if region == "nw" else -u, 0)
            gap = math.hypot(x-u, y-v) - shop["radiusCm"]
            self.assertIn(f"{gap:+.1f} cm to ford center", circle.findtext("{*}title"))
            self.assertAlmostEqual(float(circle.get("cy")), 479 - .128*(x-u), places=2)
        self.assertEqual(len(self.sides.findall(".//{*}polyline[@class='wave']")), 2)
