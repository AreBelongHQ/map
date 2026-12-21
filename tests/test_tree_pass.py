"""Check continuous XY clearance against breakable tree collision bounds."""
import json
import math
from pathlib import Path
import runpy
import unittest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
preview = runpy.run_path(str(ROOT / "preview.py"))


class TreePassTests(unittest.TestCase):
    def setUp(self):
        self.doc = {"objects": {"other": {"script": "tower.faceLane"}}}
        self.actors = {}

    def tree(self, key, x, y, mesh="Pine_Trellis", scale=1):
        actor = "Tree_" + key
        transform = dict(positionCm=[x, y, 9000], rotationDeg=[0, 73, 0], scale=[scale]*3)
        self.doc["objects"][key] = dict(actor=actor, script="tree.break", transform=transform)
        self.actors[actor] = {"components": [
            dict(name="StaticMesh1", collision="NO_COLLISION", mesh="SM_FirCrown"),
            dict(name="Crown", collision="QUERY_AND_PHYSICS", mesh=f"{mesh}.{mesh}"),
        ]}
        return transform

    def travel(self, start, end, *args):
        return preview["tree_pass"](self.doc, self.actors, start, end, *args)

    def test_diagonal_chord(self):
        self.tree("pine", 240, -180)
        trip = self.travel((-300, -400), (300, 400), 95)
        self.assertEqual(trip["distanceCm"], 1000)
        self.assertEqual(trip["bodyRadiusCm"], 95)
        row, = trip["checks"]
        self.assertEqual(row["tree"], "pine")
        # Perpendicular offset 300 and radius 500 give a half-chord of 400.
        for field, value in (("fromCm", 100), ("toCm", 900), ("closestCm", 300), ("marginCm", -200)):
            self.assertAlmostEqual(row[field], value)

    def test_default_body_radius_added_after_scaling(self):
        self.tree("oak", 0, 0, "Oak_Tripo", 2)
        trip = self.travel((0, 0), (1200, 0))
        self.assertEqual(trip["bodyRadiusCm"], 34)
        self.assertEqual(trip["checks"], [
            dict(tree="oak", fromCm=0, toCm=976, closestCm=0, marginCm=-976)
        ])

    def test_tangent_and_near_miss(self):
        self.tree("touch", 0, -439)
        self.tree("miss", 0, math.nextafter(439, math.inf))
        self.assertEqual(self.travel((-800, 0), (800, 0))["checks"], [
            dict(tree="touch", fromCm=800, toCm=800, closestCm=439, marginCm=0)
        ])

    def test_closest_point_is_endpoint_in_either_direction(self):
        self.tree("outside", 300, 400)
        for start, end, contact in (((-600, 0), (0, 0), 600), ((0, 0), (-600, 0), 0)):
            with self.subTest(start=start):
                row, = self.travel(start, end, 95)["checks"]
                self.assertEqual((row["fromCm"], row["toCm"]), (contact, contact))
                self.assertEqual((row["closestCm"], row["marginCm"]), (500, 0))
        self.assertEqual(self.travel((-600, 0), (-1, 0), 95)["checks"], [])

    def test_stationary_point_and_zero_body_radius(self):
        self.tree("pine", 0, 0)
        for x in (0, 405):
            trip = self.travel((x, 0), (x, 0), 0)
            self.assertEqual(trip["distanceCm"], 0)
            self.assertEqual(trip["checks"], [
                dict(tree="pine", fromCm=0, toCm=0, closestCm=x, marginCm=x-405)
            ])
        self.assertEqual(self.travel((406, 0), (406, 0), 0)["checks"], [])

    def test_sort_clipped_overlapping_intervals(self):
        for name, x in (("a", 600), ("z", -200), ("c", 0), ("b", 0)):
            self.tree(name, x, 0)
        rows = self.travel((0, 0), (700, 0), 0)["checks"]
        self.assertEqual([r["tree"] for r in rows], ["z", "b", "c", "a"])
        for row, (lo, hi) in zip(rows, [(0, 205), (0, 405), (0, 405), (195, 700)]):
            self.assertAlmostEqual(row["fromCm"], lo)
            self.assertAlmostEqual(row["toCm"], hi)

    def test_cut_one_tree_leaves_neighbor_in_place(self):
        self.tree("a", 0, 0)
        self.tree("b", 250, 0)
        cut = self.travel((-600, 0), (600, 0), 34, ["a"])
        self.assertEqual(cut["felled"], ["a"])
        self.assertEqual([r["tree"] for r in cut["checks"]], ["b"])
        self.assertEqual(len(self.travel((-600, 0), (600, 0))["checks"]), 2)
        with self.assertRaises(ValueError):
            self.travel((-600, 0), (600, 0), 34, ["other"])

    def test_changed_body_or_disabled_proxy_requires_review(self):
        self.tree("fir", 0, 0)
        proxy = self.actors["Tree_fir"]["components"][1]
        for edit in ({"positionCm": [1, 0, 0]}, {"collision": "NO_COLLISION"}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.actors["Tree_fir"]["components"][1] = {**proxy, **edit}
                self.travel((0, 0), (1, 0))

    def test_invalid_segment_or_radius(self):
        for bad in (math.nan, math.inf, -math.inf):
            for a, b in (((bad, 0), (1, 0)), ((1, 0), (0, bad))):
                with self.subTest(start=a, end=b), self.assertRaises(ValueError):
                    self.travel(a, b)
        for bad in (-1, math.nan, math.inf, -math.inf):
            with self.subTest(radius=bad), self.assertRaises(ValueError):
                self.travel((0, 0), (1, 0), bad)

    def test_unknown_mesh_or_nonuniform_scale(self):
        self.tree("test", 0, 0, "Unknown")
        with self.assertRaises(ValueError):
            self.travel((0, 0), (1, 0))
        transform = self.tree("test", 0, 0)
        transform["scale"][1] = 2
        with self.assertRaises(ValueError):
            self.travel((0, 0), (1, 0))

    def test_opposite_firs_in_captured_scene(self):
        doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
        for key in ("tree.012", "tree.013"):
            transform = doc["objects"][key]["transform"]
            xy = transform["positionCm"][:2]
            rows = preview["tree_pass"](doc, actors, xy, xy)["checks"]
            row, = [r for r in rows if r["tree"] == key]
            self.assertAlmostEqual(row["marginCm"], -405*transform["scale"][0]-34)

    def test_camp_survey_matches_standing_bounds(self):
        doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
        tree = ET.fromstring(preview["clearings"](doc, actors))
        ns = "{http://www.w3.org/2000/svg}"
        groups = tree.findall(f".//{ns}g[@class='timber']")
        expected = sorted(k for c in doc["camps"] for k, obj in doc["objects"].items()
                          if obj["script"] == "tree.break" and
                          math.dist(c["positionCm"][:2], obj["transform"]["positionCm"][:2]) <= 2800)
        self.assertTrue(expected)
        self.assertEqual(sorted(g.get("aria-label").split()[0] for g in groups), expected)
        for group in groups:
            tip = group.findtext(ns + "title")
            self.assertEqual(group.get("aria-label"), tip)
            self.assertEqual(group.get("tabindex"), "0")
            key = tip.split()[0]
            bound = preview["tree_bound"](key, doc["objects"][key], actors)
            ring = group.find(f"{ns}g[@class='guide']/{ns}circle")
            self.assertAlmostEqual(float(ring.get("r")), (bound+34)*114/2800, places=3)
