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
BROOK = "AreBelongMOBA/SilverbrookV18"
SHELF = "StaticMeshActor_172"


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


class ReplacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = scenery["replacement_template"]([BROOK, MILL])
        cls.snapshot = scenery["replacement_source"]()

    def setUp(self):
        capture = patch.dict(plan.__globals__, replacement_source=lambda: deepcopy(self.snapshot))
        capture.start()
        self.addCleanup(capture.stop)
        self.recipe = deepcopy(self.source)
        self.row = self.recipe["actors"][SHELF]
        self.recipe["actors"] = {SHELF: self.row}
        self.row["transform"]["positionCm"][2] += 5

    def test_replace_mesh_material_and_world_transform(self):
        self.assertEqual(self.recipe["schemaVersion"], 3)
        self.assertNotIn(WHEEL, self.source["actors"])
        scene = json.loads((ROOT / "ashlar/scene.json").read_bytes())
        old, = scene["actors"][SHELF]["components"]
        self.row.update(mesh=f"/Game/{SOURCE}/SM_FracturedOutcrop_A_V38.SM_FracturedOutcrop_A_V38",
                        material=f"/Game/{MILL}/M_MillOak.M_MillOak")
        self.row["transform"].update(rotationDeg=[4, -10, 8], scale=[.9, 1, 1.2])
        result = plan(self.recipe)
        self.assertEqual(set(result["actors"]), {SHELF})
        row = result["actors"][SHELF]
        self.assertEqual(row["component"], old["name"])
        self.assertEqual(row["collision"], "NO_COLLISION")
        pose = {k: old[k] for k in ("positionCm", "rotationDeg", "scale")}
        self.assertEqual(row["before"], dict(mesh=old["mesh"], material=old["materials"][0],
                                             transform=pose))
        self.assertEqual(row["after"], self.row)
        packages = self.snapshot[1]["packages"]
        self.assertEqual(result["packages"], {k: packages[k] for k in (BROOK, MILL, SOURCE)})
        self.assertEqual(result, plan(self.recipe))

    def test_scratch_package_validation_and_scope(self):
        folder = "Review/Shelves"
        package = deepcopy(self.snapshot[1]["packages"][BROOK])
        self.recipe["packages"][folder] = package
        with self.assertRaisesRegex(ValueError, "unused package"):
            plan(self.recipe)
        self.row["mesh"] = self.row["mesh"].replace(BROOK, folder)
        self.assertEqual(plan(self.recipe)["packages"][folder], package)
        with self.assertRaises(ValueError):
            plan(dict(self.recipe, packages={}))
        for change in ({"cid": ""}, {"files": {"SM_SilverShelf_A.uasset": "invalid"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.recipe, packages={folder: dict(package, **change)}))

    def test_renamed_assets_keep_registered_roles_and_slot_constraints(self):
        folder = "Review/Shelves"
        packages = self.snapshot[1]["packages"]
        self.recipe["packages"][folder] = deepcopy(packages[BROOK])
        files = self.recipe["packages"][folder]["files"]
        self.row["mesh"] = self.row["mesh"].replace(BROOK, folder)
        for sha in (packages[MILL]["files"]["SM_MillwheelTimber.uasset"], files["M_WetSchist.uasset"]):
            files["SM_SilverShelf_A.uasset"] = sha
            with self.assertRaisesRegex(ValueError, "incompatible with mesh"):
                plan(self.recipe)

    def test_reject_stale_or_ineligible_actors(self):
        for change in ({"mapSha256": ""}, {"schemaVersion": 3.0}, {"actors": {}},
                       {"actors": {WHEEL: self.row}}, {"actors": {GROUP: self.row}},
                       {"actors": {SHELF: self.source["actors"][SHELF]}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.recipe, **change))

    def test_reject_invalid_roles_slots_and_placement(self):
        pose = self.row["transform"]
        for change in ({"mesh": self.row["material"]}, {"material": self.row["mesh"]},
                       {"mesh": f"/Game/{MILL}/SM_MillwheelTimber.SM_MillwheelTimber"},
                       {"mesh": "/Game/AreBelongMOBA/AbilityMarksV1/SM_Burst.SM_Burst"},
                       {"material": [self.row["material"]]}, {"materials": []},
                       {"component": "Other"}, {"collision": "QUERY_ONLY"},
                       {"transform": {}}, {"transform": dict(pose, scale=[0, 1, 1])},
                       {"transform": dict(pose, collision="QUERY_ONLY")}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.recipe, actors={SHELF: dict(self.row, **change)}))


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
