"""Exercise continuous shop access against known crossings and point quotes."""
import json
import math
from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))


class ShopPassTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        self.shops = json.loads((ROOT / "ashlar/shops.json").read_bytes())["shops"]
        for key, sign in (("shop.nw", 1), ("shop.se", -1)):
            row = self.shops[key]
            row.update(radiusCm=650, maxHeightCm=250)
            prop = self.doc["environment"]["props"][row["anchor"]]
            prop["transform"]["positionCm"] = [13850*sign, -16360*sign, -3]

    def travel(self, start, end):
        return preview["shop_pass"](self.doc, self.shops, start, end)

    def test_full_pass_mirrors(self):
        for key, sign in (("shop.nw", 1), ("shop.se", -1)):
            trip = self.travel([13850*sign, -15060*sign, 90], [13850*sign, -17660*sign, 90])
            self.assertEqual(trip["durationSeconds"], 4)
            self.assertEqual(trip["windows"], [
                dict(shop=key, fromSeconds=1, toSeconds=3, durationSeconds=2, prices=self.shops[key]["prices"])
            ])

    def test_tangent_and_miss(self):
        def sweep(x):
            return self.travel([x, -15860, 247], [x, -16860, 247])["windows"]
        touch, = sweep(14500)
        self.assertEqual(touch["durationSeconds"], 0)
        self.assertAlmostEqual(touch["fromSeconds"], 500/650)
        self.assertEqual(sweep(math.nextafter(14500, math.inf)), [])
        self.assertGreater(sweep(math.nextafter(14500, 0))[0]["durationSeconds"], 0)

    def test_start_stop_and_reverse(self):
        a, b = [13850, -16360, -3], [15150, -16360, -3]
        for start, end, first, last in ((a, b, 0, 1), (b, a, 1, 2), (a, a, 0, 0)):
            row, = self.travel(start, end)["windows"]
            self.assertEqual((row["fromSeconds"], row["toSeconds"]), (first, last))
        self.assertEqual(self.travel(b, b)["windows"], [])
        self.assertEqual(self.travel(b, [14500, -16360, -3])["windows"][0]["fromSeconds"], 1)

    def test_height_only_and_disjoint_limits(self):
        row, = self.travel([14500, -16360, 497], [14500, -16360, -503])["windows"]
        self.assertAlmostEqual(row["fromSeconds"], 250/650)
        self.assertAlmostEqual(row["toSeconds"], 750/650)
        self.assertEqual(self.travel([13850, -16360, 248], [13851, -16360, 248])["windows"], [])
        # Moving out horizontally. The descent reaches the roof at the rim, then too late.
        a = [13850, -16360, 497]
        rim, = self.travel(a, [15150, -16360, -3])["windows"]
        self.assertEqual(rim["durationSeconds"], 0)
        self.assertEqual(self.travel(a, [15150, -16360, -2])["windows"], [])

    def test_two_sites_in_travel_order(self):
        a, b = [13850, -16360, 90], [-13850, 16360, 90]
        for left, right in ((a, b), (b, a)):
            trip = self.travel(left, right)
            first, last = trip["windows"]
            self.assertEqual(first["shop"], preview["shop_at"](self.doc, self.shops, left)["shop"])
            self.assertNotEqual(first["shop"], last["shop"])
            self.assertAlmostEqual(first["durationSeconds"], 1)
            self.assertAlmostEqual(last["fromSeconds"], trip["durationSeconds"]-1)

    def test_sloped_chord_against_quotes(self):
        a, b = [13331, -15311, 613], [14207, -17371, -87]
        trip = self.travel(a, b)
        row, = trip["windows"]
        for i in range(101):
            p = [x + (y-x)*i/100 for x, y in zip(a, b)]
            t = trip["durationSeconds"]*i/100
            quote = preview["shop_at"](self.doc, self.shops, p)
            self.assertEqual(row["fromSeconds"] <= t <= row["toSeconds"], quote["shop"] is not None)

    def test_nonfinite_segment(self):
        for bad in (math.inf, -math.inf, math.nan, 1e308):
            with self.assertRaises(ValueError):
                self.travel([bad, 0, 0], [-bad, 0, 0])

    def test_close_boundaries(self):
        # The height and radius limits are separated by less than a frame.
        near, = self.travel([13850, -16360, 254], [16264.285714285714, -16360, 228])["windows"]
        self.assertGreaterEqual(near["toSeconds"], near["fromSeconds"])
        self.assertGreaterEqual(near["durationSeconds"], 0)
        self.assertLess(near["durationSeconds"], 1e-12)
        p = [14498.768149439304, -16320.001396610614, 0]
        self.assertIsNone(preview["shop_at"](self.doc, self.shops, p)["shop"])
        self.assertEqual(self.travel(p, p)["windows"], [])

    def test_duration_survives_rounding_of_absolute_times(self):
        row, = self.travel([-1e20, -16360, 0], [1e20, -16360, 0])["windows"]
        self.assertAlmostEqual(row["durationSeconds"], 2)
