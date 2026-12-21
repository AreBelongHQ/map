"""Check tower reach along the actual lane bends and their rotated counterparts."""
import json
import math
from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))


class CoverageIntervalTests(unittest.TestCase):
    def test_turn_and_reentry(self):
        # Start inside, leave on the lower chord, return on the upper chord
        # and stay covered around the last turn, including its repeated point.
        route = [(2, -2), (8, -2), (8, 4), (2, 4), (2, 4), (2, 1)]
        self.assertEqual(preview["coverage_intervals"](route, (2, 1), 5), [(0, 4), (14, 21)])

    def test_closed_disk(self):
        intervals = preview["coverage_intervals"]
        self.assertEqual(intervals([(7, -3), (7, 5)], (2, 1), 5), [(4, 4)])
        self.assertEqual(intervals([(7, -3), (7, 1), (7, 1), (7, 5)], (2, 1), 5), [(4, 4)])
        self.assertEqual(intervals([(8, -3), (8, 5)], (2, 1), 5), [])


class LaneCoverageTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        self.shops = json.loads((ROOT / "ashlar/shops.json").read_bytes())["shops"]
        # Use fixed v47 anchors so valid future edits need no new baseline.
        actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
        for obj in self.doc["objects"].values():
            if obj["script"] == "tower.faceLane":
                obj["transform"]["positionCm"] = actors[obj["actor"]]["positionCm"].copy()

    def report(self):
        return preview["lane_coverage"](self.doc, self.shops)

    def test_visual_scale_and_facing_leave_range_unchanged(self):
        report = self.report()
        tower = self.doc["objects"]["ember.mid.outer"]["transform"]
        tower["scale"] = [.2, 1.4, .7]
        self.assertEqual(self.report(), report)
        tower["rotationDeg"][1] = 45
        outer = self.report()["lanes"]["mid"]["towers"]["ember.mid.outer"]
        self.assertAlmostEqual(outer["facingDeg"], 90)
        self.assertAlmostEqual(outer["turnToEntryDeg"], -45)
        self.assertEqual(outer["spansCm"], report["lanes"]["mid"]["towers"]["ember.mid.outer"]["spansCm"])

    def test_mid_retreat_and_tower_edit(self):
        report = self.report()
        self.assertEqual(report["towerRangeCm"], 1400)
        self.assertEqual(report["speedCmPerSecond"], 650)
        mid = report["lanes"]["mid"]
        distance = 4200 * math.sqrt(2) - 1400
        self.assertEqual(tuple(mid["midpointXYCm"]), (0, 0))
        self.assertAlmostEqual(mid["lengthCm"], 22000 * math.sqrt(2))
        self.assertAlmostEqual(mid["outerGapCm"], 2 * distance)
        for team in ("ember", "azure"):
            self.assertAlmostEqual(mid["retreatSeconds"][team], distance / 650)

        tower = self.doc["objects"]["ember.mid.outer"]["transform"]
        # An X edit moves the tower both along and across the diagonal.
        for dx in (-60, 60):
            tower["positionCm"][0] = -4200 + dx
            moved = self.report()["lanes"]["mid"]
            outer = moved["towers"]["ember.mid.outer"]
            self.assertEqual(tuple(outer["centerXYCm"]), (-4200 + dx, -4200))
            self.assertLess(math.dist(outer["closestXYCm"], [-4200 + dx/2]*2), 1e-6)
            shift = dx / math.sqrt(2)
            advance = shift + math.sqrt(1400**2 - shift**2) - 1400
            self.assertAlmostEqual(outer["offsetCm"], abs(shift))
            self.assertAlmostEqual(moved["outerGapCm"], 2 * distance - advance)
            self.assertAlmostEqual(moved["retreatSeconds"]["ember"], (distance - advance) / 650)
            self.assertAlmostEqual(moved["retreatSeconds"]["azure"], distance / 650)

    def test_outer_range_straddles_top_bend(self):
        top = self.report()["lanes"]["top"]
        # The last bend is at (14500, -8990). Its sloping segment runs
        # 1087.5 cm across and 4422.5 cm along the final straight's axis.
        slope = math.hypot(1087.5, 4422.5)
        length = 2 * (17690 + slope) + 2175 * math.sqrt(2)
        self.assertAlmostEqual(top["lengthCm"], length)
        self.assertLess(math.dist(top["midpointXYCm"], (14500, -14500)), 1e-6)
        tower = top["towers"]["azure.top.outer"]
        bend = length - 17690
        offset = 1310 * 1087.5 / slope
        station = bend - 1310 * 4422.5 / slope
        self.assertAlmostEqual(tower["offsetCm"], offset)
        self.assertAlmostEqual(tower["stationCm"], station)
        (start, end), = tower["spansCm"]
        self.assertAlmostEqual(start, station - math.sqrt(1400**2 - offset**2))
        self.assertAlmostEqual(end, bend + 90)
        self.assertAlmostEqual(top["outerGapCm"], start - (13500 + 1400))
        self.assertAlmostEqual(top["retreatSeconds"]["azure"], (start - length/2) / 650)

    def test_approach_heading_includes_visual_turn(self):
        for key in ("azure.top.outer", "ember.bottom.outer"):
            tower = self.doc["objects"][key]["transform"]
            tower["rotationDeg"][1] = 0
            lane = key.split(".")[1]
            before = self.report()["lanes"][lane]["towers"][key]
            self.assertAlmostEqual(math.dist(before["entryXYCm"], tower["positionCm"][:2]), 1400)
            self.assertAlmostEqual(before["turnToEntryDeg"], math.degrees(math.asin(before["offsetCm"]/1400)))
            tower["rotationDeg"][1] = 12.91
            after = self.report()["lanes"][lane]["towers"][key]
            self.assertEqual(after["entryXYCm"], before["entryXYCm"])
            self.assertLess(abs(after["turnToEntryDeg"]), .005)

    def test_shop_clearance_uses_both_radii_in_xy(self):
        lanes = self.report()["lanes"]
        self.assertNotIn("shop", lanes["mid"])
        for lane, key in (("top", "shop.nw"), ("bottom", "shop.se")):
            shop = self.shops[key]
            beacon = self.doc["environment"]["props"][shop["anchor"]]["transform"]["positionCm"]
            row = lanes[lane]["shop"]
            self.assertEqual(row["id"], key)
            for team in ("ember", "azure"):
                tower = f"{team}.{lane}.outer"
                center = self.doc["objects"][tower]["transform"]["positionCm"]
                gap = math.dist(beacon[:2], center[:2]) - 1400 - shop["radiusCm"]
                self.assertAlmostEqual(row["outerRangeGapsCm"][tower], gap)

    def test_half_turn_exchanges_teams_and_side_lanes(self):
        lanes = self.report()["lanes"]
        for lane, opposite in (("top", "bottom"), ("bottom", "top"), ("mid", "mid")):
            a, b = lanes[lane], lanes[opposite]
            self.assertEqual([(-x, -y) for x, y in reversed(a["routeXYCm"])],
                             [tuple(p) for p in b["routeXYCm"]])
            self.assertAlmostEqual(a["outerGapCm"], b["outerGapCm"])
            self.assertAlmostEqual(a["retreatSeconds"]["ember"], b["retreatSeconds"]["azure"])
            for tier in ("outer", "inner"):
                left = a["towers"][f"ember.{lane}.{tier}"]
                right = b["towers"][f"azure.{opposite}.{tier}"]
                self.assertAlmostEqual(left["offsetCm"], right["offsetCm"])
                self.assertAlmostEqual(left["stationCm"] + right["stationCm"], a["lengthCm"])
                (start, end), = left["spansCm"]
                (other_start, other_end), = right["spansCm"]
                self.assertAlmostEqual(start + other_end, a["lengthCm"])
                self.assertAlmostEqual(end + other_start, a["lengthCm"])
