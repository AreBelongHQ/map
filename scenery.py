"""Compare captured scenery in an external JSON file. No Unreal assets are opened."""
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


def actor_parts(actors, assets, doc):
    """Only standalone visual roots whose placement has no editable owner."""
    def names(value):
        if isinstance(value, dict):
            yield from value
            for item in value.values():
                yield from names(item)
        elif isinstance(value, list):
            for item in value:
                yield from names(item)
        elif isinstance(value, str):
            yield value

    referenced = set(names(doc))
    for key, actor in actors.items():
        if (actor["type"] != "StaticMeshActor" or actor["tags"] or key in referenced
                or len(actor["components"]) != 1):
            continue
        part, = actor["components"]
        if (part.get("collision") == "NO_COLLISION" and "instances" not in part
                and re.fullmatch(r"StaticMeshComponent[0-9]+", part["name"])
                and all(actor[k] == part[k] for k in api["XYZ"].split())
                and assets[part["mesh"]].get("file", "").startswith("SM_")
                and part["materials"] and all(assets[m].get("file", "").startswith(("M_", "MI_"))
                                              for m in part["materials"])):
            yield key, part


def capture(*, single=False):
    api["validate"](ROOT)
    registry = load(ROOT / "assets.json")
    scene = load(ROOT / "ashlar/scene.json")
    doc = load(ROOT / "ashlar/map.json")
    identity = dict(schemaVersion=1, mapId=doc["mapId"], revision=doc["revision"],
                    level=scene["level"], levelSha256=scene["levelSha256"], mapSha256=digest(doc),
                    sceneSha256=digest(scene), registrySha256=digest(registry))
    if single:
        parts = dict(actor_parts(scene["actors"], registry["assets"], doc))
        return dict(identity, schemaVersion=2), registry, parts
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


def placement(part):
    return {k: part[k] for k in api["XYZ"].split()}


def actor_template(folders):
    identity, registry, parts = capture(single=True)
    actors = {}
    for folder in folders:
        matches = {key: placement(p) for key, p in parts.items()
                   if registry["assets"][p["mesh"]]["package"] == folder}
        check(matches, "no eligible actors for " + folder)
        actors.update(matches)
    return dict(identity, actors=actors)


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


def validate_header(recipe, identity, keys):
    fields(recipe, [*identity, *keys], "recipe")
    for key, expected in identity.items():
        check(type(recipe[key]) is type(expected) and recipe[key] == expected, "stale or invalid " + key)


def plan(recipe):
    if type(recipe) is dict and "actors" in recipe:
        return actor_plan(recipe)
    identity, registry, parts = capture()
    validate_header(recipe, identity, ["groups", "packages"])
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


def actor_plan(recipe):
    identity, registry, parts = capture(single=True)
    validate_header(recipe, identity, ["actors"])
    changes = recipe["actors"]
    check(type(changes) is dict and changes, "expected one or more actors")
    actors, packages = {}, {}
    for key, after in changes.items():
        check(key in parts, "unknown or ineligible actor")
        fields(after, api["XYZ"], key)
        api["transform"](after, key, baked=True)
        part = parts[key]
        before = placement(part)
        check(before != after, "omit unchanged actors")
        actors[key] = dict(component=part["name"], collision=part["collision"], mesh=part["mesh"],
                           materials=part["materials"], before=before, after=after)
        for ref in (part["mesh"], *part["materials"]):
            folder = registry["assets"][ref]["package"]
            packages[folder] = registry["packages"][folder]
    return dict(identity, actors=actors, packages=packages)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group(required=True)
    mode.add_argument("--template", metavar="MESH_PACKAGE")
    mode.add_argument("--actors", nargs="+", metavar="MESH_PACKAGE",
                      help="prepare a world placement template for standalone scenery")
    mode.add_argument("--plan", type=Path, metavar="RECIPE")
    args.add_argument("--output", type=Path, required=True, help="new JSON file outside this checkout")
    opts = args.parse_args()
    output = opts.output.resolve()
    check(output.suffix == ".json" and not output.is_relative_to(ROOT), "choose an external JSON output")
    if opts.actors:
        data = actor_template(opts.actors)
    elif opts.template is not None:
        data = template(opts.template)
    else:
        data = plan(load(Path(os.path.abspath(opts.plan))))
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, OSError, RecursionError) as error:
        sys.exit(f"Scenery review failed: {error}")
