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
