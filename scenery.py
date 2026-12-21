"""Prepare an offline comparison of instanced scenery. No Unreal assets are opened."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import sys


ROOT = Path(__file__).resolve().parent
api = runpy.run_path(str(ROOT / "validate.py"))
check, fields, load = api["check"], api["fields"], api["load"]


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def capture():
    api["validate"](ROOT)
    registry = load(ROOT / "assets.json")
    scene = load(ROOT / "ashlar/scene.json")
    doc = load(ROOT / "ashlar/map.json")
    identity = dict(schemaVersion=1, mapId=doc["mapId"], revision=doc["revision"],
                    level=scene["level"], levelSha256=scene["levelSha256"], mapSha256=digest(doc),
                    sceneSha256=digest(scene), registrySha256=digest(registry))
    parts = {}
    for owner, actor in scene["actors"].items():
        for part in actor["components"]:
            if (re.fullmatch(r"HierarchicalInstancedStaticMesh[0-9]*", part["name"])
                    and part.get("collision") == "NO_COLLISION" and part.get("instances")
                    and len(part["materials"]) == 1):
                mesh, slot = part["mesh"], part["materials"][0]
                if (registry["assets"][mesh].get("file", "").startswith("SM_")
                        and registry["assets"][slot].get("file", "").startswith(("M_", "MI_"))):
                    parts[owner + "." + part["name"]] = part
    return identity, registry, parts


def template(folder):
    identity, registry, parts = capture()
    groups = {key: dict(mesh=p["mesh"], material=p["materials"][0], scales={})
              for key, p in parts.items() if registry["assets"][p["mesh"]]["package"] == folder}
    check(groups, "no eligible mesh groups for this package")
    return dict(identity, packages={}, groups=groups)


def extend(registry, packages):
    """Validate a scratch catalog, including transitive files such as textures."""
    check(type(packages) is dict, "packages must be an object")
    names = {name.casefold() for name in registry["packages"]}
    for folder, data in packages.items():
        check(folder.casefold() not in names, "package already exists")
        names.add(folder.casefold())
        fields(data, "cid files", "package")
        check(isinstance(data["cid"], str) and type(data["files"]) is dict, "expected CID and files")
        registry["packages"][folder] = data
        for file, sha in data["files"].items():
            check(isinstance(sha, str), "expected file hash")
            stem = file.removesuffix(".uasset")
            registry["assets"][f"/Game/{folder}/{stem}.{stem}"] = dict(package=folder, file=file)
    return api["catalog"](registry)


def states(part, change, assets):
    fields(change, "mesh material scales", "group")
    for field, prefix in (("mesh", "SM_"), ("material", ("M_", "MI_"))):
        check(isinstance(change[field], str), "expected asset name")
        api["ref"](assets, change[field], prefix, field)
    original = part["instances"]
    modified = original.copy()
    restore = {}
    check(type(change["scales"]) is dict, "scales must be an object")
    for key, xyz in change["scales"].items():
        check(key in original, "unknown instance")
        api["vector"](xyz, .001, 256, "local scale")
        restore[key] = original[key]["scale"]
        check(xyz != restore[key], "omit unchanged scales")
        modified[key] = dict(original[key], scale=xyz)
    before = dict(mesh=part["mesh"], material=part["materials"][0], scales=restore,
                  instancesSha256=digest(original))
    after = dict(change, instancesSha256=digest(modified))
    check(before != after, "omit unchanged groups")
    return dict(count=len(original), collision=part["collision"], before=before, after=after)


def plan(recipe):
    identity, registry, parts = capture()
    fields(recipe, [*identity, "groups", "packages"], "recipe")
    for key, expected in identity.items():
        check(type(recipe[key]) is type(expected) and recipe[key] == expected, "stale or invalid " + key)
    assets = extend(registry, recipe["packages"])
    check(type(recipe["groups"]) is dict and recipe["groups"], "expected one or more groups")
    groups, packages = {}, {}
    for key, change in recipe["groups"].items():
        check(key in parts, "unknown or ineligible group")
        group = groups[key] = states(parts[key], change, assets)
        for state in (group["before"], group["after"]):
            for ref in (state["mesh"], state["material"]):
                folder = assets[ref]["package"]
                packages[folder] = registry["packages"][folder]
    check(recipe["packages"].keys() <= packages.keys(), "unused package")
    return dict(identity, packages=packages, groups=groups)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group(required=True)
    mode.add_argument("--template", metavar="MESH_PACKAGE")
    mode.add_argument("--plan", type=Path, metavar="RECIPE")
    args.add_argument("--output", type=Path, required=True, help="new JSON file outside this checkout")
    opts = args.parse_args()
    output = opts.output.resolve()
    check(output.suffix == ".json" and not output.is_relative_to(ROOT), "choose an external JSON output")
    data = template(opts.template) if opts.plan is None else plan(load(Path(os.path.abspath(opts.plan))))
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, OSError, RecursionError) as error:
        sys.exit(f"Scenery review failed: {error}")
