"""Exercise both side shop approaches and reject ambiguous offers."""
import copy
import math
from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT / "validate.py"))
preview = runpy.run_path(str(ROOT / "preview.py"))


class TidepostTests(unittest.TestCase):
    def setUp(self):
        self.doc = check["load"](ROOT / "ashlar/map.json")
        self.data = check["load"](ROOT / "ashlar/shops.json")
        self.props = self.doc["environment"]["props"]

    def test_quote_boundaries(self):
        quote = preview["shop_at"]
        shops = self.data["shops"]
        check["tideposts"](self.doc, self.data)
        for key, entry in shops.items():
            x, y, z = self.props[entry["anchor"]]["transform"]["positionCm"]
            radius, height = entry["radiusCm"], entry["maxHeightCm"]
            for sign in (-1, 1):
                for dx, dz, inside in ((0, 0, True), (radius, height, True),
                                       (radius + .01, 0, False), (0, height + .01, False)):
                    p = [x + sign * dx, y, z + sign * dz]
                    result = quote(self.doc, shops, p)
                    self.assertEqual(result["shop"], key if inside else None)
                    self.assertEqual(result["prices"], entry["prices"] if inside else {})
                self.assertIsNone(quote(self.doc, shops, [x + radius, y + sign, z])["shop"])
        self.assertIsNone(quote(self.doc, shops, [0, 0, 0])["shop"])
        with self.assertRaises(ValueError):
            quote(self.doc, shops, [math.nan, 0, 0])

    def test_contract(self):
        for field, value in (("team", "ember"), ("script", "other"), ("anchor", "shop.se.beacon"),
                             ("radiusCm", 0), ("maxHeightCm", True), ("radiusCm", 801), ("extra", 1)):
            altered = copy.deepcopy(self.data)
            altered["shops"]["shop.nw"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                check["tideposts"](self.doc, altered)
        self.data["revision"] -= 1
        with self.assertRaises(ValueError):
            check["tideposts"](self.doc, self.data)

    def test_stock_and_resale(self):
        for item, value in (("EmberleafTonic", 37), ("TrailLantern", 50), ("Other", 10),
                            ("EmberleafTonic", True), ("TrailLantern", 100)):
            altered = copy.deepcopy(self.data)
            for row in altered["shops"].values():
                row["prices"][item] = value
            with self.subTest(item=item, value=value), self.assertRaises(ValueError):
                check["tideposts"](self.doc, altered)
        prices = self.data["shops"]["shop.nw"]["prices"]
        prices["TrailLantern"] = 79 if prices["TrailLantern"] != 79 else 78
        with self.assertRaises(ValueError):
            check["tideposts"](self.doc, self.data)

    def test_visually_paired_beacons(self):
        beacon = self.props["shop.se.beacon"]["transform"]
        beacon["positionCm"][0] += 10
        with self.assertRaises(ValueError):
            check["tideposts"](self.doc, self.data)
        del self.props["shop.nw.beacon"]
        with self.assertRaises(ValueError):
            check["tideposts"](self.doc, self.data)
