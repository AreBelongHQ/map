"""Reversible component-local moves in the offline scenery review."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
scenery = runpy.run_path(str(ROOT / "scenery.py"))
template, plan, digest = (scenery[name] for name in ("instance_template", "plan", "digest"))
VERGE = "Actor_12.HierarchicalInstancedStaticMesh"
FERN = "Actor_42.HierarchicalInstancedStaticMesh"
BORDER = "Actor_44.HierarchicalInstancedStaticMesh"
SANDSTONE = "Actor_2.HierarchicalInstancedStaticMesh"
BLOCKING = "Actor_4.HierarchicalInstancedStaticMesh"


class InstancePoseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = scenery["capture"]()
        cls.identity, cls.registry, cls.parts = cls.snapshot

    def setUp(self):
        capture = patch.dict(plan.__globals__, capture=lambda: self.snapshot)
        capture.start()
        self.addCleanup(capture.stop)
        self.original = self.parts[VERGE]["instances"]
        self.move = deepcopy(self.original["i00002"])
        self.move["positionCm"][0] += 25
        self.slots = {"i00002": self.move}
        self.recipe = dict(self.identity, schemaVersion=5, groups={VERGE: self.slots})

    def test_local_changes_with_rollback_and_full_group_hashes(self):
        keys = [VERGE, FERN, BORDER, SANDSTONE, SANDSTONE + "1"]
        recipe = template(keys)
        self.assertEqual(recipe, dict(self.identity, schemaVersion=5,
                                     groups={k: self.parts[k]["instances"] for k in keys}))
        for k, rows in recipe["groups"].items():
            local = dict(rows["i00002"], rotationDeg=[5, 47, -3], scale=[1, 2, .8])
            recipe["groups"][k] = {"i00002": local}
        recipe["groups"][VERGE] = self.slots
        result = plan(recipe)
        self.assertEqual(plan(recipe), result)
        packages = {}
        for key in keys:
            part = self.parts[key]
            row = result["groups"][key]
            self.assertEqual(row["componentTransform"], scenery["placement"](part))
            self.assertEqual(row["collision"], "NO_COLLISION")
            self.assertEqual((row["mesh"], row["material"]), (part["mesh"], part["materials"][0]))
            for ref in [row["mesh"], row["material"]]:
                folder = self.registry["assets"][ref]["package"]
                packages[folder] = self.registry["packages"][folder]
            original = part["instances"]
            self.assertEqual(row["count"], len(original))
            self.assertEqual(row["before"]["instances"], {"i00002": original["i00002"]})
            self.assertEqual(row["after"]["instances"], recipe["groups"][key])
            modified = {**original, **row["after"]["instances"]}
            self.assertEqual(row["before"]["instancesSha256"], digest(original))
            self.assertEqual(row["after"]["instancesSha256"], digest(modified))
            self.assertEqual({**modified, **row["before"]["instances"]}, original)
        self.assertEqual(result["packages"], packages)

    def test_two_translated_components_keep_separate_local_frames(self):
        keys = [SANDSTONE, SANDSTONE + "1"]
        edits = {}
        for key in keys:
            local = deepcopy(self.parts[key]["instances"]["i00001"])
            local["positionCm"][1] += 10
            edits[key] = {"i00001": local}
        rows = plan(dict(self.recipe, groups=edits))["groups"]
        self.assertNotEqual(rows[keys[0]]["mesh"], rows[keys[1]]["mesh"])
        for key, row in rows.items():
            self.assertEqual(row["componentTransform"]["positionCm"], [-14500, -14500, 300])
            self.assertEqual(row["after"]["instances"], edits[key])
            self.assertEqual(row["before"]["instances"]["i00001"], self.parts[key]["instances"]["i00001"])

    def test_swap_allowed_but_duplicate_final_pivots_rejected(self):
        self.slots["i00002"] = self.original["i00003"]
        with self.assertRaisesRegex(ValueError, "duplicate instance position"):
            plan(self.recipe)
        self.slots["i00003"] = self.original["i00002"]
        self.assertEqual(plan(self.recipe)["groups"][VERGE]["after"]["instances"], self.slots)
        self.slots["i00003"] = dict(self.slots["i00002"], scale=[1, 2, 3])
        with self.assertRaisesRegex(ValueError, "duplicate instance position"):
            plan(self.recipe)

    def test_reject_stale_or_mixed_proposals(self):
        for key in self.identity:
            value = self.recipe[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan(dict(self.recipe, **{key: value + 1 if type(value) is int else ""}))
        for extra in ({"schemaVersion": 5.0}, {"packages": {}}, {"actors": {}}, {"surfaces": {}}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                plan(dict(self.recipe, **extra))
        for key in ("mesh", "material", "scales", "collision", "componentTransform"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan(dict(self.recipe, groups={VERGE: {**self.slots, key: {}}}))

    def test_reject_unknown_or_ineligible_groups_and_slots(self):
        for keys in ([], [VERGE, VERGE], [BLOCKING], [VERGE, "unknown"]):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                template(keys)
        for groups in ({}, [], {VERGE: {}}, {VERGE: []}, {BLOCKING: self.slots}, {"unknown": self.slots},
                       {VERGE: {"i99999": self.move}}, {VERGE: {**self.slots, "i00001": self.original["i00001"]}}):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                plan(dict(self.recipe, groups=groups))

    def test_complete_bounded_transforms(self):
        for change in ({"positionCm": [-50001, 0, 0]}, {"rotationDeg": [0, 361, 0]}, {"scale": [0, 1, 1]},
                       {"scale": [1, 2, 257]}, {"positionCm": [1, True, 1]}, {"rotationDeg": [0, 1]},
                       {"scale": [1, float("nan"), 1]}, {"mesh": "other"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.slots["i00002"] = dict(self.move, **change)
                plan(self.recipe)
        del self.move["scale"]
        self.slots["i00002"] = self.move
        with self.assertRaises(ValueError):
            plan(self.recipe)
