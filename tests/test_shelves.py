"""Check deck distances and the four-way shelf overlay in the mid crossing preview."""
import json
import math
from pathlib import Path
import runpy
import unittest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))
gap = preview["deck_gap"]
NS = "{http://www.w3.org/2000/svg}"


class ShelfTests(unittest.TestCase):
    def test_offset_rotated_deck(self):
        deck = {"positionCm": [200, -100, 44], "scale": [2, 1, .5], "rotationDeg": [0, 90, 0]}
        for x, y, expected in [(200, -100, -50), (250, -100, 0), (270, -65, 20),
                               (253, 4, 5), (147, -204, 5)]:
            self.assertAlmostEqual(gap((x, y, 800), deck), expected)

    def test_linked_rows(self):
        doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        doc["environment"].pop("riverCrossings", None)
        doc["environment"].pop("wardPeaks", None)
        actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
        shelves = doc["environment"]["riverBeds"]
        # Offset the deck so the four gaps differ. The nearest circle overlaps.
        deck = actors["StaticMeshActor_16"]["components"][0]
        deck.update(positionCm=[0, 0, 0], scale=[2, 1, .5], rotationDeg=[0, 0, 0])
        key = sorted(shelves)[0]
        shelves[key].update(alongCm=500, acrossCm=500, radiusCm=40)
        deck["positionCm"][0] = 500 * math.sqrt(2) + 130
        image = ET.fromstring(preview["crossing"](doc, actors))
        rows = image.findall(f".//{NS}g[@class='shelf']")
        self.assertEqual(len(rows), len(shelves))
        self.assertIn("-10.0 cm", rows[0].get("aria-label"))
        for row, name in zip(rows, sorted(shelves)):
            self.assertEqual(row.get("tabindex"), "0")
            self.assertEqual(row.findtext(NS+"title"), row.get("aria-label"))
            self.assertIn(name, row.get("aria-label"))
            values = row.findall(NS+"text")
            self.assertEqual(float(values[4].text), shelves[name]["heightCm"])
            rings = row.findall(f"{NS}g[@class='link']/{NS}circle")
            self.assertEqual(len(rings), 4)
            centers = {(float(r.get("cx")), float(r.get("cy"))) for r in rings}
            self.assertEqual(len(centers), 4)
            for x, y in centers:
                self.assertIn((round(880-x, 2), round(944-y, 2)), centers)
