"""Check Ember Coast on Ashlar offline. Run with Python 3.11+, no packages required.

scene.json describes a baked Unreal level. Edit map.json for supported changes.
Re-exporting a changed level also requires reviewing its baseline below.
All positions are centimeters. Rotation is pitch, yaw, roll in degrees.
Gate centers, tree collision and marker elevation require a re-bake. Cores
can shift 90 cm, towers 60 cm, either can turn up to 45 degrees. Keep each
barracks within 60 cm and 10 degrees of its slot. Leave at least 600 cm of
straight passage and over 200 cm clear on each side of the lane center.
All structure moves need fresh navigation checks in Unreal. Camp anchors
may move up to 180 cm horizontally. Member spawn coordinates are local to
the camp. Keep 201 cm leader to flanker and 172 cm between flankers.

Nonblocking scenery uses up to 256 named props. Use an UnderstoryV22 or
BridgeLanternsV2 static mesh. Only UnderstoryV22 meshes accept a foliage
material at slot zero. Prop centers stay inside ±18000 cm XY and ±2000 cm Z.
Props support ±360 degrees
and positive scales from 0.1 to 3.0.

JSON checks cover bindings, CID format, spawn separation and fixed anchors.
Build review still needs the real asset bytes, navigation and gameplay tests.
"""
import base64
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
# Level suffix, level SHA-256, canonical editor actor SHA-256, inventory, camp IDs.
BASE = {
    "ashlar": ("47",
        "bf587dd5d018bd6b9d1213802ee64de77f23971024a9f687734fc81a04b98a76",
        "e4d3160b0002e04e9942d077d4b457a0608e9382febdf5c8a478157f108ea87f",
        (677, 915, 10241), ("moss", "cinder", "shale", "heather")),
}
XYZ = "positionCm rotationDeg scale"
BARRACKS_HALF_CM = {"melee": 380, "ranged": 300}
MIN_GATE_OPENING_CM = 600
# A straight approach may run 150 cm off center with a 50 cm sweep radius.
GATE_SWEEP_CM = 150 + 50


def check(ok, where):
    if not ok:
        raise ValueError(where)


def fields(obj, names, where):
    check(type(obj) is dict, where + " must be an object")
    keys = set(names.split()) if isinstance(names, str) else set(names)
    check(keys == obj.keys(), f"{where} missing or unexpected fields {keys ^ obj.keys()}")


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate JSON key")
    return result


def load(path):
    def inspect(value):
        if isinstance(value, str):
            check(not re.search(r"(?i)://|//|\\|(?:http|ipfs|file|data|javascript):|[\x00-\x1f]", value),
                  "URL, external path or control character")
        elif isinstance(value, dict):
            for key, item in value.items():
                inspect(key)
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)
        elif isinstance(value, float):
            check(math.isfinite(value), "non-finite number")

    check(path.resolve() == path and path.is_file() and path.stat().st_size <= 8_000_000,
          "invalid input path or size")
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    inspect(data)
    return data


def number(value, low, high, where):
    check(type(value) in (float, int) and low <= value <= high, f"{where} expected {low} to {high}")


def vector(v, low, high, where):
    check(type(v) is list and len(v) == 3, where + " expected three coordinates")
    for x in v:
        number(x, low, high, where)


def transform(t, where, baked=False):
    if not baked:
        fields(t, XYZ, where)
    limit = 50000 if baked else 30000
    vector(t["positionCm"], -limit, limit, where + ".positionCm")
    vector(t["rotationDeg"], -360, 360, where + ".rotationDeg")
    vector(t["scale"], .001, 256 if baked else 10, where + ".scale")
    return t["positionCm"]


def catalog(doc):
    fields(doc, "schemaVersion packages assets", "catalog")
    check(type(doc["schemaVersion"]) is int and doc["schemaVersion"] == 1, "catalog version")
    expected = {f"/Engine/{d}/{k}.{k}": {"builtin": True}
                for d, names in (("BasicShapes", "Cube Cylinder Plane Sphere"),
                                 ("EngineMaterials", "DefaultMaterial WorldGridMaterial"))
                for k in names.split()}
    for folder, pkg in doc["packages"].items():
        check(re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", folder), "invalid package key")
        fields(pkg, "cid files", folder)
        cid = pkg["cid"]
        check(re.fullmatch(r"bafybei[a-z2-7]{51}[aeimquy4]", cid), folder + " invalid CID")
        raw = base64.b32decode(cid[1:].upper() + "======")
        check(raw[:4] == bytes.fromhex("01701220") and len(raw) == 36, folder + " expected UnixFS CIDv1")
        check(pkg["files"], folder + " is empty")
        for file, digest in pkg["files"].items():
            check(re.fullmatch(r"[A-Za-z0-9_-]+[.]uasset", file) and
                  re.fullmatch("[a-f0-9]{64}", digest), folder + "/" + file + " invalid asset or hash")
            stem = file[:-7]
            expected[f"/Game/{folder}/{stem}.{stem}"] = {"package": folder, "file": file}
    check(len({k.casefold() for k in expected}) == len(expected), "case-ambiguous assets")
    check(doc["assets"] == expected and all(doc["assets"][key]["builtin"] is True
          for key in expected if key.startswith("/Engine/")), "asset names must match exact package members")
    return expected


def scene(name, level, doc, assets):
    fields(doc, "schemaVersion mapId level levelSha256 actors", "scene")
    check((doc["schemaVersion"], doc["mapId"], doc["level"], doc["levelSha256"]) ==
          (1, name, level, BASE[name][1]) and type(doc["schemaVersion"]) is int, "baked level mismatch")
    actors = doc["actors"]
    parts = instances = 0
    for key, actor in actors.items():
        transform(actor, key, True)
        names = set()
        for c in actor["components"]:
            check(c["name"] not in names, key + " duplicate component")
            names.add(c["name"])
            parts += 1
            transform(c, key, True)
            for ref in (c["mesh"], *c["materials"]):
                check(ref in assets, key + " missing asset " + ref)
            group = c.get("instances", {})
            fields(group, {f"i{i:05}" for i in range(len(group))}, key + " instance IDs")
            seen = set()
            for i, t in group.items():
                pos = tuple(transform(t, key + "/" + i, True))
                check(pos not in seen, key + " duplicate instance position")
                seen.add(pos)
                instances += 1
    check((len(actors), parts, instances) == BASE[name][3], "scene inventory changed")
    encoded = json.dumps(actors, sort_keys=True, separators=(",", ":")).encode()
    check(hashlib.sha256(encoded).hexdigest() == BASE[name][2],
          "baked scene changed. Re-export and review collision and navigation before updating this baseline")
    return actors


def ref(assets, key, prefixes, where):
    check(key in assets and assets[key].get("file", "").startswith(prefixes), where + " invalid asset")


def asset(assets, folder, stem):
    key = f"/Game/AreBelongMOBA/{folder}/{stem}.{stem}"
    check(key in assets, "missing catalog entry " + key)
    return key


def separated(disks, where):
    for (a, ra), (b, rb) in combinations(disks, 2):
        check(math.dist(a[:2], b[:2]) >= ra + rb, where + " overlapping spawn footprints")


def camps(name, rows, actors, assets):
    ids = BASE[name][4]
    check(type(rows) is list and len(rows) == len(ids) and {c["id"] for c in rows} == set(ids), "camp IDs")
    roles = (("leader", "leader"), ("left", "left-flanker"), ("right", "right-flanker"))
    rewards = dict(zip(BASE["ashlar"][4], ("Mossheart", "BriarFang", "MireCarapace", "RiverTalisman")))
    for camp in rows:
        k = camp["id"]
        fields(camp, "id actor biome positionCm yawDeg leashCm respawnSeconds relic members script scale", k)
        a = actors[camp["actor"]]
        biome = k.split("-")[-1]
        check(camp["script"] == "camp.pack" and camp["biome"] == biome and camp["relic"] == rewards[biome]
              and camp["actor"] == f"ArenaJungleCamp_{ids.index(k)}", k + " invalid binding")
        vector(camp["positionCm"], -30000, 30000, k)
        number(camp["yawDeg"], -180, 180, k)
        vector(camp["scale"], 1, 1, k)
        check(camp["positionCm"][2] == a["positionCm"][2]
              and math.dist(camp["positionCm"], a["positionCm"]) <= 180,
              k + " camp must stay on its baked clearing, within 180 cm of the marker")
        number(camp["leashCm"], 500, 3000, k)
        number(camp["respawnSeconds"], 5, 600, k)
        check(len(camp["members"]) == 3 and {m["index"] for m in camp["members"]} == {0, 1, 2}, k + " slots")
        disks = []
        yaw = math.radians(camp["yawDeg"])
        cs, sn = math.cos(yaw), math.sin(yaw)
        for m in camp["members"]:
            fields(m, "slotId role index unitType positionCm yawDeg asset animation scale home", k)
            i = m["index"]
            check(type(i) is int and (m["slotId"], m["role"]) == roles[i] and m["home"] == "spawn", k + " slot")
            burrow = (biome in ("moss", "shale")) == (i == 0)
            suffix = ("Burrower" if burrow else "CrestRunner") + "_" + biome.title()
            check(m["unitType"] == ("burrower" if burrow else "crest-runner")
                  and m["asset"] == asset(assets, "WildDenV13/Fauna", "SM_Wild" + suffix)
                  and m["animation"] == asset(assets, "WildDenV14/Motion", "DA_" + suffix),
                  k + " fauna or motion binding")
            pos = m["positionCm"]
            vector(pos, -1500, 1500, k)
            check(40 <= pos[2] <= 130 and math.hypot(*pos[:2]) < camp["leashCm"], k + " spawn outside leash")
            number(m["yawDeg"], -180, 180, k)
            size = 1.05 if i == 0 else .73
            vector(m["scale"], size, size, k)
            radius = 115 if i == 0 else 86
            disks.append((pos, radius))
            px, py, _ = camp["positionCm"]
            world = (px + cs * pos[0] - sn * pos[1], py + sn * pos[0] + cs * pos[1])
            for tree in actors.values():
                if tree["type"] == "ArenaTree":
                    check(math.dist(world, tree["positionCm"][:2]) >= radius + 155, k + " spawn overlaps tree")
        separated(disks, k)


def gate_frame(team, lane):
    """Azure faces the opposite way and its two side lanes exchange axes."""
    side = int(team == "azure")
    axis = lane if side == 0 or lane == 0 else 3 - lane
    return axis, (45, 90, 0)[axis] - 180 * side


def gate_clearances_cm(gate, melee, ranged):
    """Free space from the centerline toward each standing footprint, independent of art."""
    _, yaw = gate_frame(gate["team"], gate["lane"])
    angle = math.radians(yaw)
    x, y, _ = gate["centerCm"]

    def clearance(t, kind):
        px, py, _ = t["positionCm"]
        offset = abs((py - y) * math.cos(angle) - (px - x) * math.sin(angle))
        # Project both axes of the rotated square onto the lane normal.
        turn = math.radians(t["rotationDeg"][1] - yaw)
        reach = BARRACKS_HALF_CM[kind] * (abs(math.cos(turn)) + abs(math.sin(turn)))
        return offset - reach

    return clearance(melee, "melee"), clearance(ranged, "ranged")


def structures(name, doc, actors, assets):
    objects, gates = doc["objects"], doc["gates"]
    teams, lanes = ("ember", "azure"), ("mid", "bottom", "top")
    fields(gates, {t + "." + lane for t in teams for lane in lanes}, "gates")
    expected = set()
    occupied = set()

    def bind(key, actor, script, extra="", baked=True):
        expected.add(key)
        obj = objects[key]
        fields(obj, "actor script transform " + extra, key)
        check(obj["actor"] == actor and obj["script"] == script, key + " invalid actor or script")
        t = obj["transform"]
        pos = transform(t, key)
        check(tuple(pos[:2]) not in occupied, key + " overlapping objects")
        occupied.add(tuple(pos[:2]))
        if script in ("core.siege", "tower.faceLane"):
            anchor = actors[actor]["positionCm"]
            pitch, yaw, roll = t["rotationDeg"]
            limit = 90 if script == "core.siege" else 60
            check(pos[2] == anchor[2] and math.dist(pos, anchor) <= limit
                  and pitch == roll == 0 and abs(yaw) <= 45, key + " exceeds placement or facing limits")
        elif baked:
            check(pos == actors[actor]["positionCm"] and t["rotationDeg"] == actors[actor]["rotationDeg"],
                  key + " moved baked anchor. Rebuild navigation first")
        return obj

    for actor, record in actors.items():
        if record["type"] in ("ArenaTree", "ArenaGuardian"):
            tree = record["type"] == "ArenaTree"
            key = "tree." + actor.split("_")[-1].zfill(3) if tree else "river.guardian"
            obj = bind(key, actor, "tree.break" if tree else "guardian.lair")
            check(obj["transform"]["scale"] == record["scale"], key + " must preserve collision")

    for side, team in enumerate(teams):
        sign = 1 - 2 * side

        def court(parts):
            return [asset(assets, "AstralCourtV1681", "SM_" + team.title() + part) for part in parts.split()]

        core = bind(team + ".core", f"ArenaSiegeCore_{side}", "core.siege", "team assets collisionRadiusCm")
        home = bind(team + ".sanctuary", f"ArenaFountain_{side}", "sanctuary.guard", "team seats")
        check(core["team"] == home["team"] == team and core["assets"] == court("Citadel Veil Sun")
              and core["collisionRadiusCm"] == 650, team + " wrong core or spawn team")
        vector(core["transform"]["scale"], .1, 1.5, team + " core")
        vector(home["transform"]["scale"], 1, 1, team + " sanctuary")
        seats = home["seats"]
        fields(seats, {"0", "1", "2", "3", "4"}, team + " seats")
        for point in seats.values():
            vector(point, -680, 680, team + " seat")
            check(point[2] == 0 and all(sign * x > 0 for x in point[:2])
                  and 500 <= math.hypot(*point[:2]) <= 680, team + " seat outside arrival area")
        check(all(math.dist(a[:2], b[:2]) > 200 for a, b in combinations(seats.values(), 2)),
              team + " player seats must be more than 200 cm apart")

        # Ashlar stores the midpoint between the two structures.
        mid, edge = 11000, 8700
        for lane, suffix in enumerate(lanes):
            key = team + "." + suffix
            gate = gates[key]
            fields(gate, "team lane centerCm", key)
            axis, yaw = gate_frame(team, lane)
            x, y = ((mid, mid), (14500, edge), (edge, 14500))[axis]
            center = [-sign * x, -sign * y, 0]
            vector(gate["centerCm"], -16000, 16000, key)
            check(gate["team"] == team and type(gate["lane"]) is int and gate["lane"] == lane
                  and gate["centerCm"] == center, key + " invalid baked gate or lane")
            u = 650 / math.sqrt(2)
            dx, dy = ((-u, u), (650, 0), (0, 650))[axis]
            pair = []
            for form, direction in (("melee", 1), ("ranged", -1)):
                melee = form == "melee"
                actor = f"ArenaBarracks_{side * 3 + lane}" if melee else None
                b = bind(key + "." + form, actor, "barracks.pair", "gate kind assets", False)
                check(b["gate"] == key and b["kind"] == form and b["assets"] ==
                      court("Bastion Blade Remains" if melee else "Conduit Star Remains"), key + " pair")
                target = [center[0] + sign * direction * dx, center[1] + sign * direction * dy, 300]
                t = b["transform"]
                pitch, facing, roll = t["rotationDeg"]
                check(t["positionCm"][2] == 300 and math.dist(t["positionCm"], target) <= 60.00001
                      and pitch == roll == 0 and abs(facing - yaw) <= 10,
                      key + " barracks needs to stay within 60 cm of its 650 cm offset and within 10 degrees")
                pair.append(t)
                vector(t["scale"], .85, 1.15, key)
            clearances = gate_clearances_cm(gate, *pair)
            opening = sum(clearances)
            check(opening >= MIN_GATE_OPENING_CM - 1e-5,
                  f"{key} opening is {opening:.5f} cm. Leave at least {MIN_GATE_OPENING_CM} cm across the lane")
            check(min(clearances) > GATE_SWEEP_CM + 1e-5,
                  f"{key} nearest edge is {min(clearances):.5f} cm from the centerline. "
                  f"Leave more than {GATE_SWEEP_CM} cm on both sides")
            for tier, order in (("inner", side), ("outer", 1 - side)):
                actor = f"ArenaTower_{lane * 4 + side * 2 + order}"
                t = bind(key + "." + tier, actor, "tower.faceLane", "gate materials animation")
                check(t["gate"] == key and t["animation"] == "tower.fracture" and t["materials"] ==
                      [asset(assets, "WatchtowersV18", "M_Watch" + x)
                       for x in ("Ashlar", "Forged", "Glaze", "Lens")], key + " tower binding")
                vector(t["transform"]["scale"], .1, 1.5, key + " tower")
    fields(objects, expected, "objects")


def environment(name, env, assets, gates):
    fields(env, "surfaces lanterns riverCrossings wardPeaks riverBeds props", "environment")
    fields(env["surfaces"], "road water", "surfaces")
    for label, index, group in (("water", 192, "CalderaStonesV1796_03"),
                                ("road", 0, "CalderaStrataV1841_03")):
        s = env["surfaces"][label]
        fields(s, "actor slot material", label)
        check(s["actor"] == f"StaticMeshActor_{index}" and type(s["slot"]) is int and s["slot"] == 0,
              label + " wrong actor or material slot")
        ref(assets, s["material"], "M_", label)
        check(assets[s["material"]]["package"] == "AreBelongMOBA/" + group, label + " wrong surface group")
        if label == "water":
            # This package also contains paving materials.
            check(assets[s["material"]]["file"] in ("M_BerylChannel.uasset", "M_Lagoon.uasset"),
                  "water needs M_BerylChannel or M_Lagoon")

    # The positions of the retired slabs and the measured, open sections of
    # riverbed are tied to the captured v47 terrain. A move requires a new survey.
    fields(env["lanterns"], set(), "no bridge lanterns on open water")
    for group, script, member, slots in (
        ("riverCrossings", "river.ford", "centerCm",
         {"mid": [0, 0, 0], "nw": [14500, -14500, 0], "se": [-14500, 14500, 0]}),
        ("wardPeaks", "ward.peak", "positionCm",
         {"mid.ember": [-5250, -1800, 505], "mid.azure": [5250, 1800, 505],
          "outer.ember": [1550, -9600, 456], "outer.azure": [-1550, 9600, 456]}),
    ):
        fields(env[group], slots, group)
        for key, expected in slots.items():
            site = env[group][key]
            fields(site, {"script", member}, key)
            vector(site[member], -16000, 16000, key)
            check(site["script"] == script and site[member] == expected, key + " unverified terrain site")

    beds = env["riverBeds"]
    fields(beds, {f"shelf.{i:02}" for i in range(9)}, "river beds")
    limits = {"alongCm": (100, 3000), "acrossCm": (100, 3000), "radiusCm": (10, 300),
              "heightCm": (1, 200), "leafCm": (0, 400)}
    for key, bed in beds.items():
        fields(bed, limits, key)
        for attr, (low, high) in limits.items():
            number(bed[attr], low, high, key + "." + attr)

    props = env["props"]
    check(type(props) is dict and len(props) <= 256, "expected at most 256 nonblocking props")
    seen = set()
    for key, prop in props.items():
        check(re.fullmatch(r"[a-z][a-z0-9._-]{0,63}", key), "invalid prop ID " + key)
        fields(prop, "asset transform material" if "material" in prop else "asset transform", key)
        ref(assets, prop["asset"], "SM_", key)
        check(assets[prop["asset"]]["package"] in ("AreBelongMOBA/UnderstoryV22",
              "AreBelongMOBA/BridgeLanternsV2"), key + " unsupported prop mesh")
        if "material" in prop:
            ref(assets, prop["material"], "M_", key)
            check(assets[prop["material"]]["package"] == "AreBelongMOBA/UnderstoryV22", key + " invalid material")
            check(assets[prop["asset"]]["package"] == assets[prop["material"]]["package"],
                  key + " uses a lantern mesh. Omit material to keep its built-in finish")
        pos = transform(prop["transform"], key)
        vector(pos, -18000, 18000, key)
        number(pos[2], -2000, 2000, key + " elevation")
        vector(prop["transform"]["scale"], .1, 3, key + " scale")
        check(tuple(pos) not in seen, key + " duplicate prop position")
        check(all(math.dist(pos[:2], g["centerCm"][:2]) > 155 for g in gates.values()),
              key + " keep the gate center clear")
        seen.add(tuple(pos))


def tideposts(doc, data):
    """Resolve both neutral counters against the same revision as the visible beacons."""
    fields(data, "schemaVersion mapId revision shops", "side shops")
    check(type(data["schemaVersion"]) is int and data["schemaVersion"] == 1
          and data["mapId"] == doc["mapId"] and type(data["revision"]) is int
          and data["revision"] == doc["revision"], "side shop version mismatch")
    shops = data["shops"]
    fields(shops, "shop.nw shop.se", "side shops")
    props = doc["environment"]["props"]
    for key, sign in (("shop.nw", 1), ("shop.se", -1)):
        row = shops[key]
        fields(row, "anchor script team radiusCm maxHeightCm prices", key)
        check(row["script"] == "shop.tidepost" and row["team"] == "neutral", key + " behavior")
        anchor = row["anchor"]
        check(anchor == key + ".beacon" and anchor in props, key + " missing beacon")
        check(props[anchor]["asset"].endswith(".SM_AzureTideLantern"), key + " beacon mesh")
        x, y, z = props[anchor]["transform"]["positionCm"]
        check(12000 <= sign*x <= 16000 and -17500 <= sign*y <= -15000, key + " outside lane bend")
        check(type(row["radiusCm"]) is int and 0 < row["radiusCm"] <= 800
              and type(row["maxHeightCm"]) is int and 0 < row["maxHeightCm"] <= 300, key + " reach")
        fields(row["prices"], "EmberleafTonic TrailLantern", key + " stock")
        for item, ordinary in (("EmberleafTonic", 75), ("TrailLantern", 100)):
            price = row["prices"][item]
            # Keep the local price above ordinary resale value.
            check(type(price) is int and ordinary // 2 < price < ordinary, key + " price for " + item)
    a, b = (props[shops[k]["anchor"]]["transform"] for k in ("shop.nw", "shop.se"))
    x, y, z = a["positionCm"]
    check(b["positionCm"] == [-x, -y, z] and a["scale"] == b["scale"]
          and a["rotationDeg"][::2] == b["rotationDeg"][::2]
          and math.remainder(a["rotationDeg"][1] - b["rotationDeg"][1], 360) in (-180, 180),
          "side shop beacons must mirror across mid")
    for field in ("radiusCm", "maxHeightCm", "prices"):
        check(shops["shop.nw"][field] == shops["shop.se"][field], "side shops differ in " + field)


def validate(root: Path):
    """Inspect the fixed JSON inputs. Never follow links or run map scripts."""
    root = Path(root).resolve(strict=True)
    check({p.relative_to(root).as_posix() for p in root.glob("*/map.json")} == {"ashlar/map.json"},
          "Ashlar must be the only arena")
    assets = catalog(load(root / "assets.json"))
    for name, (suffix, *_) in BASE.items():
        try:
            doc = load(root / name / "map.json")
            fields(doc, "schemaVersion mapId revision level scene catalog gates objects camps environment", name)
            level = "/Game/Maps/AreBelong_MOBA_ArtPass_v" + suffix
            check(type(doc["schemaVersion"]) is int and doc["schemaVersion"] == 2 and doc["mapId"] == name
                  and doc["level"] == level and doc["scene"] == "scene.json" and doc["catalog"] == "../assets.json"
                  and type(doc["revision"]) is int and 0 < doc["revision"] < 2**31, "invalid map identity")
            actors = scene(name, level, load(root / name / "scene.json"), assets)
            structures(name, doc, actors, assets)
            camps(name, doc["camps"], actors, assets)
            environment(name, doc["environment"], assets, doc["gates"])
            tideposts(doc, load(root / name / "shops.json"))
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError) as error:
            raise ValueError(f"{name}: {error}") from error


if __name__ == "__main__":
    try:
        validate(ROOT)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, RecursionError) as error:
        sys.exit(f"Map validation failed: {error}")
    print("Ashlar JSON passed. Asset bytes and navigation require the game build checks.")
