"""Check reversible surface proposals using synthetic package records."""
import base64
from copy import deepcopy
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
scenery = runpy.run_path(str(ROOT / "scenery.py"))
plan = scenery["plan"]
FINISH, DETAIL = "Review/Finish", "Review/Detail"
MATERIAL = f"/Game/{FINISH}/M_Trial.M_Trial"
TEXTURE = f"/Game/{DETAIL}/T_Trial.T_Trial"


def package(file, byte):
    raw = b"\x01\x70\x12\x20" + bytes([byte]) * 32
    cid = "b" + base64.b32encode(raw).decode().rstrip("=").lower()
    return dict(cid=cid, files={file: bytes([byte]).hex() * 32})


class SurfaceReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = scenery["surface_template"]()
        cls.identity, cls.registry, cls.actors, cls.doc = scenery["sources"]()
        cls.current = cls.doc["environment"]["surfaces"]
        cls.assets = cls.registry["assets"]
        cls.folders = {k: cls.assets[v["material"]]["package"] for k, v in cls.current.items()}

    def setUp(self):
        def snapshot():
            return self.identity.copy(), deepcopy(self.registry), self.actors, self.doc

        capture = patch.dict(plan.__globals__, sources=snapshot)
        capture.start()
        self.addCleanup(capture.stop)
        self.row = dict(self.current["road"], material=MATERIAL, textures=[TEXTURE])
        self.packages = {FINISH: package("M_Trial.uasset", 1), DETAIL: package("T_Trial.uasset", 2)}
        self.recipe = dict(self.template, surfaces={"road": self.row}, packages=self.packages)

    def test_single_surface_restore_map_override_and_keep_dependency(self):
        self.assertEqual(self.template, dict(self.identity, schemaVersion=4, surfaces=self.current, packages={}))
        result = plan(self.recipe)
        self.assertEqual(result, plan(self.recipe))
        road = self.current["road"]
        self.assertEqual(result["surfaces"], {
            "road": dict(before=road, after=dict(road, material=MATERIAL), textures=[TEXTURE])
        })
        folder = self.folders["road"]
        self.assertEqual(result["packages"], {folder: self.registry["packages"][folder], **self.packages})
        self.assertNotIn(FINISH, self.registry["packages"])

    def test_registered_alternatives_for_both_surfaces(self):
        rows = deepcopy(self.current)
        paving = self.registry["packages"][self.folders["road"]]["files"]
        for label, row in rows.items():
            row["material"] = next(ref for ref, asset in self.assets.items()
                                   if asset.get("package") == self.folders[label]
                                   and asset["file"].startswith("M_") and ref != row["material"]
                                   and (label == "road" or asset["file"] not in paving))
        result = plan(dict(self.template, surfaces=rows))
        self.assertEqual(set(result["packages"]), set(self.folders.values()))
        for label, row in rows.items():
            self.assertEqual(result["surfaces"][label], dict(before=self.current[label], after=row))

    def test_reject_stale_sources_and_mixed_review_types(self):
        for key in self.identity:
            value = self.recipe[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan(dict(self.recipe, **{key: value + 1 if isinstance(value, int) else ""}))
        for change in ({"schemaVersion": 4.0}, {"actors": {}}, {"groups": {}}, {"surfaces": {}},
                       {"surfaces": []}, {"surfaces": {"other": self.row}}, {"surfaces": self.current}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.recipe, **change))

    def test_reject_retargeted_slot_and_extra_fields(self):
        for change in ({"actor": self.current["water"]["actor"]}, {"slot": 1}, {"slot": 0.0},
                       {"slot": False}, {"transform": {}}, {"collision": "NO_COLLISION"}, {"mesh": MATERIAL}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(self.recipe, surfaces={"road": dict(self.row, **change)}))

    def test_reject_wrong_roles_even_with_new_names(self):
        mesh = self.actors[self.row["actor"]]["components"][0]["mesh"]
        for ref in (self.current["water"]["material"], self.current["road"]["material"], mesh):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                plan(dict(self.template, surfaces={"road": dict(self.current["road"], material=ref)}))
            self.packages[FINISH]["files"]["M_Trial.uasset"] = scenery["file_hash"](self.registry, ref)
            with self.subTest(renamed=ref), self.assertRaises(ValueError):
                plan(self.recipe)
        for material in (TEXTURE, None, [MATERIAL], "missing"):
            with self.subTest(material=material), self.assertRaises(ValueError):
                plan(dict(self.recipe, surfaces={"road": dict(self.row, material=material)}))

    def test_reject_invalid_dependencies_and_unrelated_files(self):
        for textures in (None, TEXTURE, [None], [TEXTURE, TEXTURE], [MATERIAL], ["missing"], []):
            with self.subTest(textures=textures), self.assertRaises(ValueError):
                plan(dict(self.recipe, surfaces={"road": dict(self.row, textures=textures)}))
        self.packages[DETAIL]["files"]["T_Trial.uasset"] = self.packages[FINISH]["files"]["M_Trial.uasset"]
        with self.assertRaises(ValueError):
            plan(self.recipe)
        self.packages[DETAIL] = package("T_Trial.uasset", 2)
        self.packages[DETAIL]["files"]["SM_Unused.uasset"] = "3" * 64
        with self.assertRaisesRegex(ValueError, "unused surface package file"):
            plan(self.recipe)

    def test_reject_missing_invalid_and_shadowed_packages(self):
        for packages in ({}, {FINISH: self.packages[FINISH]},
                         dict(self.packages, **{self.folders["road"].lower(): self.packages[FINISH]}),
                         {**self.packages, DETAIL: dict(self.packages[DETAIL], cid="bad")},
                         {**self.packages, DETAIL: dict(self.packages[DETAIL], files={"T_Trial.uasset": "bad"})}):
            with self.subTest(packages=packages), self.assertRaises(ValueError):
                plan(dict(self.recipe, packages=packages))
