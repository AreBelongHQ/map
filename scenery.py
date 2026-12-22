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


def sources():
    api["validate"](ROOT)
    registry = load(ROOT / "assets.json")
    scene = load(ROOT / "ashlar/scene.json")
    doc = load(ROOT / "ashlar/map.json")
    identity = dict(schemaVersion=1, mapId=doc["mapId"], revision=doc["revision"],
                    level=scene["level"], levelSha256=scene["levelSha256"], mapSha256=digest(doc),
                    sceneSha256=digest(scene), registrySha256=digest(registry))
    return identity, registry, scene["actors"], doc


def capture(*, single=False):
    identity, registry, actors, doc = sources()
    if single:
        parts = dict(actor_parts(actors, registry["assets"], doc))
        return dict(identity, schemaVersion=2), registry, parts
    parts = {}
    for owner, actor in actors.items():
        for part in actor["components"]:
            if (re.fullmatch(r"HierarchicalInstancedStaticMesh[0-9]*", part["name"])
                    and part.get("collision") == "NO_COLLISION" and part.get("instances")
                    and len(part["materials"]) == 1):
                mesh, slot = part["mesh"], part["materials"][0]
                if (registry["assets"][mesh].get("file", "").startswith("SM_")
                        and registry["assets"][slot].get("file", "").startswith(("M_", "MI_"))):
                    parts[owner + "." + part["name"]] = part
    return identity, registry, parts


def file_hash(registry, ref):
    asset = registry["assets"][ref]
    return registry["packages"][asset["package"]]["files"][asset["file"]]


def replacement_source():
    identity, registry, actors, doc = sources()
    # Check every captured use, including meshes on ineligible actors.
    slots = {}
    for actor in actors.values():
        for part in actor["components"]:
            slots.setdefault(part["mesh"], set()).add(len(part["materials"]))
    single_slot = {mesh for mesh, counts in slots.items() if counts == {1}}
    parts = {key: p for key, p in actor_parts(actors, registry["assets"], doc)
             if p["mesh"] in single_slot}
    # A proposed package can rename known bytes. Preserve the original slot and role constraints.
    excluded = {"mesh": set(), "material": set()}
    for ref, asset in registry["assets"].items():
        if "file" in asset:
            sha = file_hash(registry, ref)
            if ref not in single_slot or not asset["file"].startswith("SM_"):
                excluded["mesh"].add(sha)
            if not asset["file"].startswith(("M_", "MI_")):
                excluded["material"].add(sha)
    return dict(identity, schemaVersion=3), registry, parts, excluded


def template(folder):
    identity, registry, parts = capture()
    groups = {key: dict(mesh=p["mesh"], material=p["materials"][0], scales={})
              for key, p in parts.items() if registry["assets"][p["mesh"]]["package"] == folder}
    check(groups, "no eligible mesh groups for this package")
    return dict(identity, packages={}, groups=groups)


def placement(part):
    return {k: part[k] for k in api["XYZ"].split()}


def binding(part):
    return dict(mesh=part["mesh"], material=part["materials"][0], transform=placement(part))


def actor_rows(folders, registry, parts, make_row):
    actors = {}
    for folder in folders:
        matches = {key: make_row(p) for key, p in parts.items()
                   if registry["assets"][p["mesh"]]["package"] == folder}
        check(matches, "no eligible actors for " + folder)
        actors.update(matches)
    return actors


def actor_template(folders):
    identity, registry, parts = capture(single=True)
    return dict(identity, actors=actor_rows(folders, registry, parts, placement))


def replacement_template(folders):
    identity, registry, parts, _ = replacement_source()
    return dict(identity, actors=actor_rows(folders, registry, parts, binding), packages={})


def surface_template():
    identity, _, _, doc = sources()
    return dict(identity, schemaVersion=4, surfaces=doc["environment"]["surfaces"], packages={})


def instance_template(keys):
    identity, _, parts = capture()
    check(keys and len(set(keys)) == len(keys), "expected distinct group IDs")
    check(all(k in parts for k in keys), "unknown or ineligible group")
    return dict(identity, schemaVersion=5, groups={k: parts[k]["instances"] for k in keys})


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


def validate_bindings(change, assets):
    for field, prefix in (("mesh", "SM_"), ("material", ("M_", "MI_"))):
        check(isinstance(change[field], str), "expected asset name")
        api["ref"](assets, change[field], prefix, field)


def states(part, change, assets):
    fields(change, "mesh material scales", "group")
    validate_bindings(change, assets)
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


def referenced_packages(refs, registry, assets, proposed):
    folders = {assets[ref]["package"] for ref in refs}
    check(proposed.keys() <= folders, "unused package")
    return {folder: registry["packages"][folder] for folder in sorted(folders)}


def package_records(rows, registry, assets, proposed):
    refs = (state[role] for row in rows.values() for state in (row["before"], row["after"])
            for role in ("mesh", "material"))
    return referenced_packages(refs, registry, assets, proposed)


def plan(recipe):
    if type(recipe) is dict and recipe.get("schemaVersion") == 5:
        return instance_plan(recipe)
    if type(recipe) is dict and "surfaces" in recipe:
        return surface_plan(recipe)
    if type(recipe) is dict and "actors" in recipe:
        if recipe.get("schemaVersion") == 3:
            return replacement_plan(recipe)
        return actor_plan(recipe)
    identity, registry, parts = capture()
    validate_header(recipe, identity, ["groups", "packages"])
    assets = extend(registry, recipe["packages"])
    check(type(recipe["groups"]) is dict and recipe["groups"], "expected one or more groups")
    groups = {}
    for key, change in recipe["groups"].items():
        check(key in parts, "unknown or ineligible group")
        groups[key] = states(parts[key], change, assets)
    packages = package_records(groups, registry, assets, recipe["packages"])
    return dict(identity, packages=packages, groups=groups)


def instance_plan(recipe):
    source, registry, parts = capture()
    identity = dict(source, schemaVersion=5)
    validate_header(recipe, identity, ["groups"])
    check(type(recipe["groups"]) is dict and recipe["groups"], "expected one or more groups")
    groups, refs = {}, set()
    for key, changes in recipe["groups"].items():
        check(key in parts, "unknown or ineligible group")
        check(type(changes) is dict and changes, "expected one or more instances")
        part = parts[key]
        original = part["instances"]
        restore = {}
        for slot, after in changes.items():
            check(slot in original, "unknown instance")
            label = key + "." + slot
            fields(after, api["XYZ"], label)
            api["transform"](after, label, baked=True)
            check(after != original[slot], "omit unchanged instances")
            restore[slot] = original[slot]
        # Compare the final positions together so swapping two local pivots is valid.
        updated = {**original, **changes}
        check(len({tuple(t["positionCm"]) for t in updated.values()}) == len(original),
              key + " duplicate instance position")
        mesh, material = part["mesh"], part["materials"][0]
        refs.update((mesh, material))
        groups[key] = dict(mesh=mesh, material=material, componentTransform=placement(part),
                           collision=part["collision"], count=len(original),
                           before=dict(instances=restore, instancesSha256=digest(original)),
                           after=dict(instances=changes, instancesSha256=digest(updated)))
    packages = referenced_packages(refs, registry, registry["assets"], {})
    return dict(identity, groups=groups, packages=packages)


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


def replacement_plan(recipe):
    identity, registry, parts, excluded = replacement_source()
    validate_header(recipe, identity, ["actors", "packages"])
    assets = extend(registry, recipe["packages"])
    changes = recipe["actors"]
    check(type(changes) is dict and changes, "expected one or more actors")
    actors = {}
    for key, after in changes.items():
        check(key in parts, "unknown or ineligible actor")
        fields(after, "mesh material transform", key)
        validate_bindings(after, assets)
        for role, hashes in excluded.items():
            check(file_hash(registry, after[role]) not in hashes,
                  "registered asset role or slot count incompatible with " + role)
        fields(after["transform"], api["XYZ"], key)
        api["transform"](after["transform"], key, baked=True)
        part = parts[key]
        before = binding(part)
        check(before != after, "omit unchanged actors")
        actors[key] = dict(component=part["name"], collision=part["collision"],
                           before=before, after=after)
    packages = package_records(actors, registry, assets, recipe["packages"])
    return dict(identity, actors=actors, packages=packages)


def surface_plan(recipe):
    identity, registry, _, doc = sources()
    identity["schemaVersion"] = 4
    validate_header(recipe, identity, ["surfaces", "packages"])
    changes = recipe["surfaces"]
    check(type(changes) is dict and changes, "expected one or more surfaces")
    # Keep known bytes subject to the map's surface rules even under a new filename.
    known = {}
    for ref, asset in registry["assets"].items():
        if "file" in asset:
            known.setdefault(file_hash(registry, ref), []).append(ref)
    assets = extend(registry, recipe["packages"])
    env = doc["environment"]
    current = env["surfaces"]
    rows = {}
    refs, materials, textures = set(), set(), set()
    for label, change in changes.items():
        check(label in current, "unknown surface")
        check(type(change) is dict, label + " must be an object")
        after = change.copy()
        dependencies = after.pop("textures", [])
        fields(after, "actor slot material", label)
        before = current[label]  # The editable override can differ from the captured default.
        check(after["actor"] == before["actor"] and type(after["slot"]) is int
              and after["slot"] == before["slot"], label + " wrong actor or slot")
        ref = after["material"]
        check(isinstance(ref, str), "expected material name")
        api["ref"](assets, ref, "M_", label)
        sha = file_hash(registry, ref)
        check(sha != file_hash(registry, before["material"]), "omit unchanged surfaces")
        check(sha not in materials, "road and water require distinct materials")
        materials.add(sha)
        for original in known.get(sha, ()):
            trial = dict(current, **{label: dict(after, material=original)})
            api["environment"](doc["mapId"], dict(env, surfaces=trial), assets, doc["gates"])
        rows[label] = dict(before=before, after=after)
        refs.update((before["material"], ref))
        check(type(dependencies) is list and all(isinstance(t, str) for t in dependencies)
              and len(set(dependencies)) == len(dependencies), "expected unique texture names")
        for texture in dependencies:
            api["ref"](assets, texture, "T_", label)
            sha = file_hash(registry, texture)
            for original in known.get(sha, ()):
                api["ref"](assets, original, "T_", label)
            textures.add(sha)
        if dependencies:
            rows[label]["textures"] = dependencies
            refs.update(dependencies)
    check(materials.isdisjoint(textures), "material bytes reused as a texture")
    packages = referenced_packages(refs, registry, assets, recipe["packages"])
    for ref, asset in assets.items():
        if asset.get("package") in recipe["packages"]:
            check(ref in refs, "unused surface package file")
    return dict(identity, surfaces=rows, packages=packages)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group(required=True)
    mode.add_argument("--template", metavar="MESH_PACKAGE")
    mode.add_argument("--actors", nargs="+", metavar="MESH_PACKAGE",
                      help="prepare a world placement template for standalone scenery")
    mode.add_argument("--replace-actors", nargs="+", metavar="MESH_PACKAGE",
                      help="review mesh, material and world placement for single-slot scenery")
    mode.add_argument("--surfaces", action="store_true",
                      help="prepare a material review for the editable road and water surfaces")
    mode.add_argument("--instances", nargs="+", metavar="ACTOR.COMPONENT",
                      help="prepare local placement edits for individual scenery instances")
    mode.add_argument("--plan", type=Path, metavar="RECIPE")
    args.add_argument("--output", type=Path, required=True, help="new JSON file outside this checkout")
    opts = args.parse_args()
    output = opts.output.resolve()
    check(output.suffix == ".json" and not output.is_relative_to(ROOT), "choose an external JSON output")
    if opts.actors:
        data = actor_template(opts.actors)
    elif opts.replace_actors:
        data = replacement_template(opts.replace_actors)
    elif opts.surfaces:
        data = surface_template()
    elif opts.instances:
        data = instance_template(opts.instances)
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
