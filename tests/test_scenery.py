"""Check reversible scenery plans against the current public map and registry."""
from copy import deepcopy
import json
import math
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
scenery = runpy.run_path(str(ROOT / "scenery.py"))
template, plan = scenery["template"], scenery["plan"]
SOURCE = "AreBelongMOBA/MossOutcropV38"
GROUP = "Actor_14.HierarchicalInstancedStaticMesh"
MILL = "AreBelongMOBA/MillraceV21"
ARCH = "AreBelongMOBA/LowbankV274"
WHEEL = "StaticMeshActor_23"
SPILLWAY = "StaticMeshActor_278"


class PlacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = scenery["actor_template"]([MILL, ARCH])
        cls.snapshot = scenery["capture"](single=True)

    def setUp(self):
        capture = patch.dict(plan.__globals__, capture=lambda **kw: deepcopy(self.snapshot))
        capture.start()
        self.addCleanup(capture.stop)
        self.recipe = deepcopy(self.source)
        self.move = self.recipe["actors"][WHEEL]
        self.recipe["actors"] = {WHEEL: self.move}
        self.move["positionCm"][1] += 25

    def test_absolute_placement_and_ordered_slots(self):
        scene = json.loads((ROOT / "ashlar/scene.json").read_bytes())
        old = scene["actors"][WHEEL]
        part, = old["components"]
        self.move.update(rotationDeg=[10, -110, 5], scale=[1, 2, 3])
        self.recipe["actors"][SPILLWAY] = dict(self.source["actors"][SPILLWAY], scale=[1, 1, .9])
        result = plan(self.recipe)
        self.assertEqual(result["schemaVersion"], 2)
        self.assertEqual(set(result["actors"]), {WHEEL, SPILLWAY})
        row = result["actors"][WHEEL]
        for field in ("positionCm", "rotationDeg", "scale"):
            self.assertEqual(row["before"][field], old[field])
            self.assertEqual(row["after"][field], self.move[field])
        self.assertEqual(row["component"], part["name"])
        self.assertEqual(row["materials"], part["materials"])
        self.assertEqual(len(row["materials"]), 3)
        catalog = self.snapshot[1]
        refs = [ref for key in result["actors"] for ref in
                [result["actors"][key]["mesh"], *result["actors"][key]["materials"]]]
        folders = {catalog["assets"][ref]["package"] for ref in refs}
        self.assertGreater(len(folders), 2)
        self.assertEqual(result["packages"], {k: catalog["packages"][k] for k in folders})
        self.assertEqual(plan(self.recipe), result)

    def test_excluded_roots(self):
        select = scenery["actor_parts"]
        catalog = self.snapshot[1]["assets"]
        scene = json.loads((ROOT / "ashlar/scene.json").read_bytes())
        actor = scene["actors"][WHEEL]
        part, = actor["components"]
        self.assertEqual(dict(select({WHEEL: actor}, catalog, {})), {WHEEL: part})
        for change in ({"type": "Other"}, {"tags": ["marker"]}, {"components": [part, part]},
                       {"positionCm": [0, 0, 0]}, {"components": [dict(part, instances={})]},
                       {"components": [dict(part, collision="QUERY_ONLY")]},
                       {"components": [dict(part, materials=[part["mesh"]])]}):
            self.assertFalse(dict(select({WHEEL: dict(actor, **change)}, catalog, {})))
        for doc in ({WHEEL: {}}, {"list": [{"actor": WHEEL}]}):
            self.assertFalse(dict(select({WHEEL: actor}, catalog, doc)))
        self.assertNotIn("StaticMeshActor_192", self.snapshot[2])

    def test_reject_stale_empty_or_ineligible_proposals(self):
        for change in ({"revision": -1}, {"schemaVersion": 1}, {"sceneSha256": ""},
                       {"packages": {}}, {"groups": {}}, {"actors": {}}, {"actors": []},
                       {"actors": {GROUP: self.move}}, {"actors": {"StaticMeshActor_192": self.move}},
                       {"actors": {WHEEL: self.source["actors"][WHEEL]}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.recipe, **change))
        with self.assertRaises(ValueError):
            scenery["actor_template"]([MILL, "Missing"])

    def test_reject_invalid_or_partial_transforms(self):
        for change in ({"rotationDeg": [361, 0, 0]}, {"positionCm": [0, -50001, 0]},
                       {"positionCm": [math.nan, 1, 2]}, {"scale": [0, 1, 1]},
                       {"scale": [True, 1, 1]}, {"materials": []}, {"mesh": "Other"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.recipe, actors={WHEEL: dict(self.move, **change)}))
        del self.move["rotationDeg"]
        with self.assertRaises(ValueError):
            plan(self.recipe)


class SceneryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = template(SOURCE)
        cls.snapshot = scenery["capture"]()

    def setUp(self):
        # Keep real capture and template validation, then isolate each scratch catalog in memory.
        capture = patch.dict(plan.__globals__, capture=lambda: deepcopy(self.snapshot))
        capture.start()
        self.addCleanup(capture.stop)
        self.recipe = deepcopy(self.source)
        self.group = self.recipe["groups"][GROUP]
        self.recipe["groups"] = {GROUP: self.group}
        self.group["scales"] = {"i00002": [1, 2, 3]}

    def test_template_and_unchanged_groups(self):
        recipe = deepcopy(self.source)
        self.assertEqual(set(recipe["groups"]), {
            f"Actor_{n}.HierarchicalInstancedStaticMesh" for n in (13, 14, 15)
        })
        self.assertTrue(all(g["scales"] == {} for g in recipe["groups"].values()))
        recipe["groups"][GROUP] = self.group
        with self.assertRaises(ValueError):
            plan(recipe)

    def test_sparse_absolute_scale_and_rollback(self):
        scene = json.loads((ROOT / "ashlar/scene.json").read_bytes())
        component, = scene["actors"]["Actor_14"]["components"]
        original = component["instances"]["i00002"]["scale"]
        self.group["scales"]["i00002"] = [0.001, 2, 256]
        result = plan(self.recipe)
        self.assertEqual(set(result["groups"]), {GROUP})
        row = result["groups"][GROUP]
        before, after = row["before"], row["after"]
        self.assertEqual(before["scales"], {"i00002": original})
        self.assertEqual(after["scales"], {"i00002": [0.001, 2, 256]})
        self.assertNotEqual(before["instancesSha256"], after["instancesSha256"])
        self.assertEqual(result, plan(self.recipe))
        self.assertEqual(set(result["packages"]), {SOURCE})
        self.group["scales"]["i00002"] = original
        self.group["mesh"] = self.source["groups"]["Actor_13.HierarchicalInstancedStaticMesh"]["mesh"]
        with self.assertRaises(ValueError):
            plan(self.recipe)

    def test_registered_replacement_preserves_placements(self):
        target = "AreBelongMOBA/UnderstoryV22"
        self.group.update(mesh=f"/Game/{target}/SM_HartsTongue.SM_HartsTongue",
                          material=f"/Game/{target}/M_ForestUnderstory.M_ForestUnderstory", scales={})
        result = plan(self.recipe)
        row = result["groups"][GROUP]
        self.assertEqual(row["before"]["instancesSha256"], row["after"]["instancesSha256"])
        for key in ("mesh", "material"):
            self.assertNotEqual(row["before"][key], row["after"][key])
            self.assertEqual(row["after"][key], self.group[key])
        registry = json.loads((ROOT / "assets.json").read_bytes())["packages"]
        self.assertEqual(set(result["packages"]), {SOURCE, target})
        for folder in (SOURCE, target):
            for field in ("cid", "files"):
                self.assertEqual(result["packages"][folder][field], registry[folder][field])

    def test_stale_identity_and_extra_fields(self):
        for key, value in (("schemaVersion", 2), ("mapId", "unknown"),
                           ("revision", self.recipe["revision"] + 1),
                           ("sceneSha256", "0"*64), ("registrySha256", "0"*64), ("extra", {})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan({**self.recipe, key: value})

    def test_unknown_group_or_shadowed_package(self):
        with self.assertRaises(ValueError):
            plan(dict(self.recipe, groups={"Actor_14.Other": self.group}))
        packages = json.loads((ROOT / "assets.json").read_bytes())["packages"]
        for name in (SOURCE, SOURCE.lower()):
            with self.subTest(name=name), self.assertRaises(ValueError):
                plan(dict(self.recipe, packages={name: packages[SOURCE]}))

    def test_proposed_package_is_local_to_one_plan(self):
        folder = "Review/Outcrops"
        package = deepcopy(self.snapshot[1]["packages"][SOURCE])
        self.recipe["packages"][folder] = package
        with self.assertRaises(ValueError):
            plan(self.recipe)  # No group references this package yet.
        self.group["mesh"] = self.group["mesh"].replace(SOURCE, folder)
        self.assertEqual(plan(self.recipe)["packages"][folder], package)
        with self.assertRaises(ValueError):
            plan(dict(self.recipe, packages={}))
        package["files"]["extra.uasset"] = "invalid"
        with self.assertRaises(ValueError):
            plan(self.recipe)

    def test_wrong_roles_and_extra_transforms(self):
        for field, value in (("mesh", self.group["material"]), ("material", self.group["mesh"]),
                             ("positionCm", [1, 2, 3]), ("rotationDeg", [0, 90, 0])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                plan(dict(self.recipe, groups={GROUP: {**self.group, field: value}}))

    def test_bad_instance_or_scale(self):
        scales = ([1, 2], [0, 1, 1], [1, -1, 1], [1, 1, 0.0009], [257, 1, 1],
                  [math.inf, 1, 1], [1, math.nan, 1], [True, 1, 1])
        for scale in scales:
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                self.group["scales"] = {"i00002": scale}
                plan(self.recipe)
        self.group["scales"] = {"i99999": [1, 2, 3]}
        with self.assertRaises(ValueError):
            plan(self.recipe)
