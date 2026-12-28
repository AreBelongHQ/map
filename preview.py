"""Render the authored XY positions without Unreal, network access or dependencies.

    python -I -B map/preview.py path/to/empty/output
    python -I -B map/preview.py --check-homes path/to/observed.json
    python -I -B map/preview.py --check-camp-pairs
    python -I -B map/preview.py --shop-at 13850 -15800 90
    python -I -B map/preview.py --shop-pass 13850 -15060 90 13850 -17660 90
    python -I -B map/preview.py --shop-access
    python -I -B map/preview.py --lane-coverage
    python -I -B map/preview.py --inspect-tree tree.001
    python -I -B map/preview.py --trees-near -8400 -1700
    python -I -B map/preview.py --tree-pass -8400 -1700 -7900 -3500
    python -I -B map/preview.py --inspect-canopy Actor_30.HierarchicalInstancedStaticMesh.i00122
    python -I -B map/preview.py --inspect-package AreBelongMOBA/MossOutcropV38

Open ashlar.svg, crossing.svg, sides.svg, camps.svg, bases.svg, towers.svg, lanes.svg and guardian.svg
in a browser. Hover markers for IDs and cm.
Use camp-homes.json as the reference for an observed spawn or return.
The overview uses world scale. Camp details enlarge that same XY
projection. The lane view follows the bends between gates. Check movement and sight in play.
"""
import argparse
from fractions import Fraction
from html import escape
import json
import math
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent
TRAVEL_SPEED = 650  # cm/s for both lane comparisons and straight passes
HERO_RADIUS_CM = 34  # Default capsule radius for route screening
TOWER_RANGE_CM = 1400  # v47 center-to-center XY test, independent of shell scale
SCALE = .024
TEAM = {"ember": "#ff9063", "azure": "#6ed5ff"}
INK, PAPER, MUTED = "#0c1a24", "#f4f3e9", "#a1b8c2"
LEAF, CAMP, GOLD = "#63c69e", "#d8adff", "#ffd77e"
WATER, PEAK = "#54e4d4", "#ffde93"
PEAK_RADIUS_CM = 140


def project(pos):
    return 560 + SCALE * pos[1], 610 - SCALE * pos[0]


def world(origin, yaw, offset, scale=(1, 1, 1)):
    # Unreal yaw rotates +X toward +Y. A sanctuary seat uses no scale.
    angle = math.radians(yaw)
    c, s = math.cos(angle), math.sin(angle)
    x, y, z = (v * factor for v, factor in zip(offset, scale))
    return origin[0] + c*x - s*y, origin[1] + s*x + c*y, origin[2] + z


def camp_home(camp, member):
    pos = world(camp["positionCm"], camp["yawDeg"], member["positionCm"], camp["scale"])
    return pos, math.remainder(camp["yawDeg"] + member["yawDeg"], 360)


def camp_homes(doc):
    poses = {}
    for camp in doc["camps"]:
        for member in camp["members"]:
            key = f"{camp['id']}.{member['slotId']}"
            pos, facing = camp_home(camp, member)
            poses[key] = {"positionCm": list(pos), "yawDeg": facing}
    return {"phase": "reference", "poses": poses}


def camp_pair_differences(doc):
    """Compare opposite formations after validation. The second camp is measured against the first."""
    camps = {camp["id"]: camp for camp in doc["camps"]}
    differences = []

    def compare_pose(label, first, second):
        (x, y, z), yaw = first
        pos, facing = second
        # A half-turn around world Z reverses X and Y but preserves height.
        dx, dy, dz = pos[0]+x, pos[1]+y, pos[2]-z
        distance = math.hypot(dx, dy, dz)
        turn = math.remainder(facing - yaw - 180, 360)
        # Allow only for roundoff in the world transforms.
        if distance > 1e-8:
            differences.append(f"{label}  position off by {distance:.8g} cm "
                               f"(XYZ {dx:+.8g}, {dy:+.8g}, {dz:+.8g} cm)")
        if abs(turn) > 1e-8:
            differences.append(f"{label}  facing off by {turn:+.8g} deg")

    def compare_fields(label, first, second, fields):
        for field in fields:
            if first[field] != second[field]:
                differences.append(f"{label}  {field} differs ({first[field]} vs {second[field]})")

    for a, b in (("moss", "shale"), ("cinder", "heather")):
        first, second = camps[a], camps[b]
        pair = f"{a} -> {b}"
        compare_pose(pair, (first["positionCm"], first["yawDeg"]), (second["positionCm"], second["yawDeg"]))
        compare_fields(pair, first, second, ("scale", "respawnSeconds", "leashCm"))
        counterparts = {member["slotId"]: member for member in second["members"]}
        for member in sorted(first["members"], key=lambda m: m["slotId"]):
            slot = member["slotId"]
            other = counterparts[slot]
            label = f"{a}.{slot} -> {b}.{slot}"
            compare_pose(label, camp_home(first, member), camp_home(second, other))
            compare_fields(label, member, other, ("unitType", "scale", "index", "role"))
    return differences


def check_homes(reference, sample, api):
    """Compare all slots by ID. A reference alone cannot pass as a measurement."""
    expected = reference["poses"]
    check = api["check"]
    check(type(sample) is dict and sample.keys() == {"phase", "poses"}
          and sample["phase"] in ("spawn", "return"), "Expected a spawn or return sample.")
    observed = sample["poses"]
    check(type(observed) is dict and observed.keys() == expected.keys(),
          "Expected exactly one observation for every camp slot.")
    failures = []
    for key, home in expected.items():
        pose = observed[key]
        check(type(pose) is dict and pose.keys() == {"positionCm", "yawDeg"}, key + " invalid pose")
        api["vector"](pose["positionCm"], -50000, 50000, key + ".positionCm")
        api["number"](pose["yawDeg"], -360, 360, key + ".yawDeg")
        distance = math.dist(pose["positionCm"], home["positionCm"])
        turn = abs(math.remainder(pose["yawDeg"] - home["yawDeg"], 360))
        if distance > 1 or turn > 1:
            failures.append(f"{key}  {distance:.3f} cm off home, {turn:.3f} deg off heading")
    check(not failures, "\n".join(failures))


def text(x, y, value, size=16, color=PAPER, weight=500, anchor="start", spacing=0):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}" letter-spacing="{spacing}">{escape(str(value))}</text>')


def line(x, y, u, v, color="#304753", width=1):
    return f'<path d="M{x:.3f} {y:.3f} L{u:.3f} {v:.3f}" stroke="{color}" stroke-width="{width}"/>'


def mark(icon, point, color, label="", size=1, position=None):
    x, y = point
    title = ""
    if label:
        if position is not None:
            label += "   •   " + ", ".join(f"{k:.2f}" for k in position) + " cm"
        title = f"<title>{escape(label)}</title>"
    return (f'<g transform="translate({x:.4f} {y:.4f}) scale({size:.4f})" color="{color}">'
            f'{title}<use href="#{icon}"/></g>')


def place(icon, pos, color, label, size=1):
    return mark(icon, project(pos), color, label, size, pos)


def shallows(key, pos, xy, zoom):
    """Symbolic ripples along the river, with a continuous lane through the center."""
    x, y = xy(pos)
    label = escape(f"{key} ford   •   Center XYZ {pos} cm")
    return (f'<g class="ford" transform="translate({x:.3f} {y:.3f}) rotate(45) scale({zoom:.5f})">'
            f'<title>{label}</title>'
            '<path d="M-1750 -180Q-920 -880 0 -665T1750 -255Q1180 710 0 650T-1750 -180" '
            'fill="#227d81" opacity=".75"/>'
            '<path d="M-1370 -65Q-780 -580 0 -385T1320 -100Q920 410 0 355T-1370 -65" '
            'fill="#39b8b0" opacity=".45"/>'
            '<path d="M-1090 -150q210 -115 420 -30t355 -45 M320 185q195 -86 375 -30t385 -50" '
            f'fill="none" stroke="{WATER}" stroke-width="32" stroke-linecap="round"/>'
            f'<path class="passage" d="M0 -1320V1320" stroke="{WATER}" stroke-width="30"/>'
            f'<circle r="64" fill="{INK}" stroke="{WATER}" stroke-width="28"/></g>')


def peak(key, pos, xy, zoom):
    """An enlarged summit symbol over a true-size circle at the ward position."""
    x, y = xy(pos)
    label = escape(f"{key}   •   Ward peak top XYZ {pos} cm   •   Radius {PEAK_RADIUS_CM} cm")
    return (f'<g class="peak" transform="translate({x:.3f} {y:.3f})" tabindex="0" aria-label="{label}">'
            f'<title>{label}</title><circle r="{PEAK_RADIUS_CM*zoom:.3f}" fill="#593a30" '
            f'stroke="{PEAK}" stroke-width="1.5"/>'
            f'<path d="M-8 4L0 -10L8 4H4L0 -3L-4 4Z" stroke="{INK}" fill="{PEAK}"/></g>')


SYMBOLS = """ <g id="tree" stroke="#0a2526" stroke-width="1.2">
  <path d="M0 -7 5 -3 6 2 2 6 -3 5 -6 1 -5 -4Z" fill="#28725f"/>
  <path d="M-4 0 -2 -4 2 -4 4 -2 1 0 -1 3 Z" fill="currentColor" stroke="none"/>
 </g>
 <g id="tower" stroke="currentColor" stroke-width="2">
  <circle r="13" fill="#10202d"/>
  <path d="M-6 -7H-3V-4H-1V-7H1V-4H3V-7H6V-1L4 1 6 7H-6L-4 1 -6 -1Z"
        stroke="none" fill="currentColor"/>
  <path d="M0 4v3" stroke="#10202d" stroke-width="2"/>
 </g>
 <g id="core" stroke="currentColor" fill="#10202d">
  <path d="M-9 -18 H9 L18 -9 V9 L9 18 H-9 L-18 9 V-9Z" stroke-width="2"/>
  <path d="M0 -13 10 0 0 13 -10 0Z" fill="currentColor"/>
  <path d="M0 -7 5 0 0 7 -5 0Z" stroke="none"/>
 </g>
 <g id="start" fill="#10202d" stroke="currentColor" stroke-width="2.2">
  <path d="M-10 -8 Q-5 -8 0 -12 Q5 -8 10 -8 V0 Q10 8 0 13 Q-10 8 -10 0Z"/>
  <path d="M-4 0H4 M0 -4V4"/>
 </g>
 <circle id="seat" r="2.6" fill="currentColor" stroke="#091620" stroke-width=".8"/>
 <rect id="melee" x="-7" y="-7" width="14" height="14" rx="2" fill="currentColor" stroke="#0a1822" stroke-width="2"/>
 <path id="ranged" d="M0 -8 8 0 0 8 -8 0Z" fill="#0e1b25" stroke="currentColor" stroke-width="2.5"/>
 <circle id="gate" r="3.2" fill="#0e1b25" stroke="currentColor" stroke-width="1.8"/>
 <g id="guardian" stroke="currentColor" stroke-width="2">
  <circle r="19" fill="#2a2628"/>
  <path d="M-12 -10 -8 -6 0 -8 8 -6 12 -10 10 1 6 4 3 10H-3L-6 4 -10 1Z" fill="currentColor"/>
  <path d="M-6 -1 -3 1 M6 -1 3 1" stroke="#292327" stroke-width="3"/>
 </g>
 <path id="leader" d="M0 -4 4 0 0 4 -4 0Z" fill="currentColor" stroke="#150f23" stroke-width="1"/>
 <circle id="flank" r="2.7" fill="currentColor" stroke="#150f23" stroke-width="1"/>
 <path id="prop" d="M0 -4V4M-4 0H4" stroke="currentColor" stroke-width="1.8"/>
"""


HEADER = """<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="1170" viewBox="0 0 1540 1170"
 font-family="Segoe UI, Arial, sans-serif" stroke-linejoin="round" stroke-linecap="round">
<defs>
 <linearGradient id="sea" x1="0" y1="1" x2="1" y2="0">
  <stop stop-color="#39292a"/><stop offset=".28" stop-color="#102430"/>
  <stop offset=".7" stop-color="#102430"/><stop offset="1" stop-color="#0f384d"/>
 </linearGradient>
 <pattern id="grid" x="560" y="610" width="24" height="24" patternUnits="userSpaceOnUse">
  <circle cx="1" cy="1" r=".9" fill="#38505c"/>
 </pattern>
 <g id="tidepost" stroke="#12252c" stroke-width="1.2" fill="currentColor">
  <path d="M-8 0H8V9H-8Z M-5 2V6H5V2Z" fill-rule="evenodd"/>
  <path d="M-7 -8H7L11 -1Q9 4 5 1Q0 5 -5 1Q-9 4 -11 -1Z"/>
  <path d="M-3 -8L-5 1 M3 -8L5 1" fill="none"/>
 </g>
""" + SYMBOLS + """</defs>
<rect width="1540" height="1170" fill="#0a151e"/>
<rect x="56" y="106" width="1008" height="1008" rx="14" fill="url(#sea)" stroke="#445e6e"/>
<rect x="56" y="106" width="1008" height="1008" rx="14" fill="url(#grid)"/>
"""


def board(out, doc):
    title = doc["mapId"].title()
    out += [text(55, 37, "AREBELONG    /    ARENA ATLAS", 14, GOLD, 700, spacing=2.5),
            text(54, 81, title, 39, weight=700),
            text(1064, 74, f"PLACEMENT STUDY     /     REV. {doc['revision']:02}", 15, MUTED, 600, "end", 1.5)]
    for value in range(-200, 201, 50):
        x, y = project((100 * value, 100 * value))
        color = "#537181" if value == 0 else "#273f4c"
        out += [line(x, 106, x, 1114, color), line(56, y, 1064, y, color),
                text(x, 1138, value, 13, MUTED, 500, "middle"), text(43, y+5, value, 13, MUTED, 500, "end")]
    out += [text(86, 160, "+X", 14, PAPER, 700, "middle"), text(145, 207, "+Y", 14, PAPER, 700),
            '<path d="M86 171V202H135 M82 176L86 171 90 176 M130 198L135 202 130 206" fill="none" stroke="#cddde0" stroke-width="2"/>',
            text(1036, 1058, "50 m", 15, PAPER, 600, "end"),
            '<path d="M916 1070V1077H1036V1070 M976 1072V1077" fill="none" stroke="#d3e6ec" stroke-width="2"/>',
            text(1095, 37, "FIELD KEY", 14, GOLD, 700, spacing=2.5),
            text(1095, 76, "Ember", 24, TEAM["ember"], 700),
            text(1210, 76, "Azure", 24, TEAM["azure"], 700), line(1096, 106, 1490, 106)]


def draw_objects(out, doc):
    objects = doc["objects"]
    for key, obj in sorted(objects.items()):
        tf = obj["transform"]
        p = tf["positionCm"]
        if obj["script"] == "tree.break":
            out.append(place("tree", p, LEAF, key, max(.7, min(1.4, tf["scale"][0]))))
    for key, prop in sorted(doc["environment"].get("props", {}).items()):
        if not key.startswith("shop."):
            out.append(place("prop", prop["transform"]["positionCm"], PAPER, key))
    for key, gate in sorted(doc["gates"].items()):
        color = TEAM[gate["team"]]
        positions = [objects[key + "." + k]["transform"]["positionCm"] for k in ("melee", "ranged")]
        out.append(line(*project(positions[0]), *project(positions[1]), color, 1.4))
        out.append(place("gate", gate["centerCm"], PAPER, key + " gate"))
        for form, pos in zip(("melee", "ranged"), positions):
            out.append(place(form, pos, color, key + "." + form))
    for key, obj in sorted(objects.items()):
        tf = obj["transform"]
        p = tf["positionCm"]
        if obj["script"] == "tower.faceLane":
            out.append(place("tower", p, TEAM[doc["gates"][obj["gate"]]["team"]], key))
        elif obj["script"] == "core.siege":
            out.append(place("core", p, TEAM[obj["team"]], key))
        elif obj["script"] == "guardian.lair":
            out.append(place("guardian", p, GOLD, key))
        elif obj["script"] == "sanctuary.guard":
            color = TEAM[obj["team"]]
            out.append(place("start", p, color, key, .85))
            for seat, delta in sorted(obj["seats"].items()):
                out.append(place("seat", world(p, tf["rotationDeg"][1], delta), color, key + " seat " + seat))


def arrival_detail(out, doc):
    """Use spare space on the two-camp sheet for protected arrival formations."""
    out += [line(1096, 720, 1490, 720), text(1096, 754, "PLAYER ARRIVALS", 14, GOLD, 700, spacing=2)]
    for i, team in enumerate(TEAM):
        x, y = 1183 + i*206, 838
        obj = doc["objects"][team + ".sanctuary"]
        tf = obj["transform"]
        p = tf["positionCm"]
        out += [f'<circle cx="{x}" cy="{y}" r="68" fill="#122531" stroke="#364c56"/>',
                line(x-64, y, x+64, y), line(x, y-64, x, y+64),
                mark("start", (x, y), TEAM[team]),
                text(x, 928, team.title(), 16, TEAM[team], 650, "middle")]
        for seat, delta in sorted(obj["seats"].items()):
            q = world(p, tf["rotationDeg"][1], delta)
            pos = (x + .085*(q[1]-p[1]), y - .085*(q[0]-p[0]))
            out += [mark("seat", pos, TEAM[team], team + " seat " + seat, 3.7, q),
                    text(pos[0], pos[1]+4, seat, 11, INK, 700, "middle")]


def legend(out, doc):
    fords = "riverCrossings" in doc["environment"]
    symbols = [("core", "Core", PAPER), ("start", "Protected start", PAPER),
               ("tower", "Tower", PAPER), ("seat", "Player seat", PAPER),
               ("melee", "Melee barracks", PAPER), ("ranged", "Ranged barracks", PAPER),
               ("gate", "Gate center", PAPER), ("tree", "Tree", LEAF),
               ("guardian", "Guardian", GOLD), ("prop", "Scenery prop", PAPER)]
    for i, (icon, label, color) in enumerate(symbols):
        x, y = 1114 + 195 * (i % 2), 146 + (38 if fords else 44) * (i // 2)
        size = {"core": .72, "guardian": .73, "gate": 1.6, "seat": 1.9, "tree": 1.75}.get(icon, 1)
        out += [mark(icon, (x, y), color, size=size), text(x+23, y+6, label, 16)]
    if fords:
        out += ['<path d="M1101 335q6 -7 13 -1t13 -1M1101 341q6 -7 13 -1t13 -1" '
                f'fill="none" stroke="{WATER}" stroke-width="2"/>',
                text(1137, 342, "Shallow ford", 16),
                f'<path d="M1301 340L1309 326L1317 340H1313L1309 333L1305 340Z" fill="{PEAK}"/>',
                text(1332, 342, "Ward peak", 16)]
    out += [line(1096, 360, 1490, 360), text(1096, 396, "JUNGLE CAMPS", 14, CAMP, 700, spacing=2),
            mark("leader", (1103, 428), GOLD, size=1.8), text(1120, 434, "Leader", 16),
            mark("flank", (1213, 428), CAMP, size=1.8), text(1229, 434, "Flankers", 16),
            text(1096, 465, "Dashed ring shows leash distance.", 15, MUTED)]
    for index, camp in enumerate(sorted(doc["camps"], key=lambda c: c["actor"]), 1):
        p = camp["positionCm"]
        x, y = project(p)
        r = camp["leashCm"] * SCALE
        name = camp["id"].replace("-", " ").title()
        row = 536 + (index - 1)*116
        out += [f'<circle cx="{x}" cy="{y}" r="{r}" fill="#c698ff" fill-opacity=".065" stroke="{CAMP}" stroke-opacity=".76" stroke-dasharray="4 5"/>',
                text(x, y-13, f"{index:02}", 13, CAMP, 700, "middle"),
                f'<circle cx="1141" cy="{row}" r="44" fill="#162335" stroke="#364358"/>',
                line(1106, row, 1176, row), line(1141, row-35, 1141, row+35),
                text(1205, row-15, f"{index:02}", 16, CAMP, 700),
                text(1239, row-15, name, 19, PAPER, 650),
                text(1205, row+11, f"{camp['respawnSeconds']:g} s respawn    /    {camp['leashCm']/100:g} m leash", 15, MUTED),
                text(1205, row+34, f"X {p[0]/100:+g} m    Y {p[1]/100:+g} m", 15, MUTED)]
        points = [(m, world(p, camp["yawDeg"], m["positionCm"], camp["scale"])) for m in camp["members"]]
        zoom = 35 / max(math.dist(v[:2], p[:2]) for _, v in points)
        for m, v in points:
            symbol, color = ("leader", GOLD) if m["index"] == 0 else ("flank", CAMP)
            label = f"{name} • {m['slotId']} • {m['unitType']}"
            inset = (1141 + (v[1]-p[1])*zoom, row - (v[0]-p[0])*zoom)
            out += [place(symbol, v, color, label), mark(symbol, inset, color, label, 1.9, v)]
    if len(doc["camps"]) == 2:
        arrival_detail(out, doc)
    out += [line(1096, 950, 1490, 950), text(1096, 990, "MAP GUIDE", 14, GOLD, 700, spacing=2),
            text(1096, 1023, "Axes in meters. Hover for exact centers.", 16, MUTED),
            text(1096, 1050, "Details are enlarged independently.", 16, MUTED),
            text(1096, 1077, "Icon sizes are symbolic.", 16, MUTED),
            text(1096, 1104, "Check terrain and routes in play." if fords else "Terrain and paths are omitted.", 16, MUTED)]


def shop_at(doc, shops, position):
    """Planar distance and vertical tolerance for a direct, in-person quote."""
    if not all(math.isfinite(v) for v in position):
        raise ValueError("Use finite world coordinates in cm.")
    props = doc["environment"]["props"]
    for key, row in shops.items():
        center = props[row["anchor"]]["transform"]["positionCm"]
        if offer_interval(position, position, center, row["radiusCm"], row["maxHeightCm"]) is not None:
            return {"shop": key, "prices": row["prices"]}
    return {"shop": None, "prices": {}}


def offer_interval(start, end, center, radius, height):
    """Return first and last contact as fractions of a segment."""
    # Keep the boundary decisions exact even for a tangent on the height limit.
    x, y, z = (Fraction(a) - Fraction(b) for a, b in zip(start, center))
    dx, dy, dz = (Fraction(b) - Fraction(a) for a, b in zip(start, end))
    lo, hi = Fraction(0), Fraction(1)
    if dz:
        floor, roof = sorted(((-height-z) / dz, (height-z) / dz))
        lo, hi = max(lo, floor), min(hi, roof)
        if lo > hi:
            return None
    elif abs(z) > height:
        return None

    def excess(t):
        return (x + dx*t)**2 + (y + dy*t)**2 - radius**2

    if excess(lo) <= 0 and excess(hi) <= 0:
        return lo, hi
    length_sq = dx*dx + dy*dy
    if not length_sq:
        return None
    mid = -(x*dx + y*dy) / length_sq
    closest = min(hi, max(lo, mid))
    clearance = -excess(closest)
    if clearance < 0:
        return None
    if not float(clearance):
        return closest, closest

    # From the closest point in the height band, measure outward to the rim.
    # Rationalize the difference of square roots for a near-tangent approach.
    offset_sq = (closest-mid)**2 * length_sq
    reach = float(clearance) / (math.sqrt(offset_sq + clearance) + math.sqrt(offset_sq))
    step = Fraction(reach / math.hypot(dx, dy))
    return max(lo, closest-step), min(hi, closest+step)


def shop_pass(doc, shops, start, end):
    """Report offer windows in travel order at constant speed along a 3D segment."""
    distance = math.dist(start, end)
    if not math.isfinite(distance):
        raise ValueError("Use a finite segment in world cm.")
    duration = distance / TRAVEL_SPEED
    hits = []
    for key, row in shops.items():
        center = doc["environment"]["props"][row["anchor"]]["transform"]["positionCm"]
        hit = offer_interval(start, end, center, row["radiusCm"], row["maxHeightCm"])
        if hit is not None:
            hits.append((*hit, key))
    # Sort and subtract before rounding the contacts to seconds.
    windows = [{"shop": key, "fromSeconds": a*duration, "toSeconds": b*duration,
                "durationSeconds": (b-a)*duration, "prices": shops[key]["prices"]}
               for a, b, key in sorted(hits)]
    return {"speedCmPerSecond": TRAVEL_SPEED, "distanceCm": distance, "durationSeconds": duration,
            "windows": windows}


def side_route(doc, lane):
    """v47 river approaches, Ember to Azure. Omit collinear waypoints."""
    start, end = (doc["gates"][team + "." + lane]["centerCm"][:2] for team in ("ember", "azure"))
    c = max(map(abs, start))
    bends = [(-c, .62*c), (-1.075*c, .925*c), (-.925*c, 1.075*c), (-.62*c, c)]
    if lane == "top":
        bends = [(y, x) for x, y in bends]
    return [start, *bends, end]


def coverage_intervals(route, center, radius):
    """Closed XY range spans in cm along the route, including single-point contacts."""
    distance = 0.
    spans = []
    for a, b in zip(route, route[1:]):
        length = math.dist(a, b)
        hit = offer_interval((*a, 0), (*b, 0), (*center, 0), radius, 0)
        if hit is not None:
            lo, hi = (distance + length * t for t in hit)
            if spans and spans[-1][1] == lo:
                lo = spans.pop()[0]
            spans.append((lo, hi))
        distance += length
    return spans


def route_point(route, station):
    """XY and forward yaw at a distance in cm from the Ember gate."""
    for i, (a, b) in enumerate(zip(route, route[1:]), 1):
        length = math.dist(a, b)
        if length and (station <= length or i == len(route)-1):
            fraction = max(0, min(1, station/length))
            p = [u+(v-u)*fraction for u, v in zip(a, b)]
            return p, math.degrees(math.atan2(b[1]-a[1], b[0]-a[0]))
        station -= length
    raise ValueError("Empty lane route")


def lane_coverage(doc, shops):
    """Opponents share a road. Compare their range edges along it, starting at Ember."""
    lanes = {}
    for lane, shop in (("top", "shop.nw"), ("mid", None), ("bottom", "shop.se")):
        if lane == "mid":
            route = [doc["gates"][team+".mid"]["centerCm"][:2] for team in TEAM]
        else:
            route = side_route(doc, lane)
        length = sum(map(math.dist, route, route[1:]))
        midpoint, _ = route_point(route, length/2)
        towers = {}
        for team in TEAM:
            for tier in ("inner", "outer"):
                key = f"{team}.{lane}.{tier}"
                transform = doc["objects"][key]["transform"]
                xy = transform["positionCm"][:2]
                offset, station, foot = lane_projection(route, xy)
                spans = coverage_intervals(route, xy, TOWER_RANGE_CM)
                if not spans:
                    raise ValueError(f"{key} does not reach its lane")
                # The shell looks toward the enemy along the closest road segment.
                # At a bend, the first point in range can be off that axis.
                _, tangent = route_point(route, station)
                facing = (tangent + (180 if team == "azure" else 0) + transform["rotationDeg"][1]) % 360
                entry_at = spans[-1][1] if team == "ember" else spans[0][0]
                entry, _ = route_point(route, entry_at)
                bearing = math.degrees(math.atan2(entry[1]-xy[1], entry[0]-xy[0]))
                towers[key] = {"centerXYCm": xy, "closestXYCm": foot, "stationCm": station,
                               "offsetCm": offset, "spansCm": spans, "entryXYCm": entry, "entryStationCm": entry_at,
                               "facingDeg": facing, "turnToEntryDeg": math.remainder(bearing-facing, 360)}
        left = towers[f"ember.{lane}.outer"]["entryStationCm"]
        right = towers[f"azure.{lane}.outer"]["entryStationCm"]
        retreat = {"ember": max(0, length/2-left)/TRAVEL_SPEED,
                   "azure": max(0, right-length/2)/TRAVEL_SPEED}
        lanes[lane] = {"routeXYCm": route, "lengthCm": length, "midpointXYCm": midpoint,
                       "towers": towers, "outerGapCm": right-left, "retreatSeconds": retreat}
        if shop:
            counter = shops[shop]
            xy = doc["environment"]["props"][counter["anchor"]]["transform"]["positionCm"][:2]
            gaps = {key: math.dist(xy, t["centerXYCm"])-counter["radiusCm"]-TOWER_RANGE_CM
                    for key, t in towers.items() if key.endswith(".outer")}
            lanes[lane]["shop"] = {"id": shop, "centerXYCm": xy, "radiusCm": counter["radiusCm"],
                                   "outerRangeGapsCm": gaps}
    return {"towerRangeCm": TOWER_RANGE_CM, "speedCmPerSecond": TRAVEL_SPEED, "lanes": lanes}


def lane_projection(route, position):
    """Return lateral distance, distance along the lane and closest XY, all in cm."""
    travel = 0
    best = None
    for a, b in zip(route, route[1:]):
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy)
        t = ((position[0]-a[0])*dx + (position[1]-a[1])*dy) / (length * length)
        t = max(0, min(1, t))
        foot = (a[0]+dx*t, a[1]+dy*t)
        candidate = (math.dist(position[:2], foot), travel + t*length, foot)
        if best is None or candidate[0] < best[0]:
            best = candidate
        travel += length
    return best


def shop_access(doc, shops):
    """Plan-view estimates. The height probe is independent of route symmetry."""
    speed, sample_z = TRAVEL_SPEED, 90
    wave = 100 + 65  # Initial slot offset and body radius. Moving units can spread farther.
    rows = {}
    for key, lane in (("shop.nw", "top"), ("shop.se", "bottom")):
        shop = shops[key]
        beacon = doc["environment"]["props"][shop["anchor"]]["transform"]["positionCm"]
        route = side_route(doc, lane)
        distance, along, foot = lane_projection(route, beacon)
        turn = min(route[1:-1], key=lambda p: math.dist(p, beacon[:2]))
        gap = distance - shop["radiusCm"]
        detour = max(0, gap)
        entry = tuple(f + (b-f) * detour / distance for f, b in zip(foot, beacon)) if detour else foot
        outer = {}
        for team in ("ember", "azure"):
            tower = f"{team}.{lane}.outer"
            pos = doc["objects"][tower]["transform"]["positionCm"]
            offset, station, _ = lane_projection(route, pos)
            outer[tower] = offset + abs(station-along) + detour
        first, last = sorted(outer, key=outer.get)
        lead = outer[last] - outer[first]
        rows[key] = {
            "routeXYCm": route, "nearestTurnXYCm": turn, "closestXYCm": foot, "entryXYCm": entry,
            "centerlineCm": distance, "waveGapCm": gap-wave,
            "oneWayCm": detour, "oneWaySeconds": detour/speed, "roundTripSeconds": 2*detour/speed,
            "offersAtSampleZ": shop_at(doc, shops, [*beacon[:2], sample_z])["shop"] == key,
            "outerApproachCm": outer, "shorterOuter": first if lead > 1e-8 else None,
            "leadCm": lead, "leadSeconds": lead/speed,
        }
    nw, se = rows["shop.nw"], rows["shop.se"]
    paired = all(math.isclose(nw["outerApproachCm"][a+".top.outer"],
                              se["outerApproachCm"][b+".bottom.outer"], abs_tol=1e-8)
                 for a, b in (("ember", "azure"), ("azure", "ember")))
    return {"speedCmPerSecond": speed, "waveHalfWidthCm": wave, "sampleZCm": sample_z,
            "pairedOuterApproaches": paired, "shops": rows}


def draw_shops(out, doc, shops):
    for key, row in shops.items():
        p = doc["environment"]["props"][row["anchor"]]["transform"]["positionCm"]
        x, y = project(p)
        r = row["radiusCm"] * SCALE
        prices = row["prices"]
        desc = (f"{key} • {row['radiusCm']} cm XY • ±{row['maxHeightCm']} cm Z"
                f" • Tonic {prices['EmberleafTonic']} • Lantern {prices['TrailLantern']}")
        out += [f'<g tabindex="0" class="market" aria-label="{escape(desc)}">',
                f'<title>{escape(desc)}</title>',
                f'<circle cx="{x}" cy="{y}" r="{r}" stroke="{GOLD}" fill="#213134" stroke-dasharray="3 2"/>',
                place("tidepost", p, GOLD, row["anchor"]), '</g>']
    out += [line(1096, 1117, 1490, 1117), mark("tidepost", (1109, 1140), GOLD),
            text(1131, 1145, "Tideposts", 16, GOLD, 700)]
    row = shops["shop.nw"]
    out.append(text(1490, 1145, f"Tonic {row['prices']['EmberleafTonic']}   •   Lantern {row['prices']['TrailLantern']}"
                    f"   •   {row['radiusCm']/100:g} m", 15, MUTED, 500, "end"))


def render(doc, shops):
    out = [HEADER, "<title>AreBelong • " + escape(doc["mapId"].title()) + " placement study</title>"]
    board(out, doc)
    env = doc["environment"]
    for key, ford in sorted(env.get("riverCrossings", {}).items()):
        out.append(shallows(key, ford["centerCm"], project, SCALE))
    draw_objects(out, doc)
    legend(out, doc)
    draw_shops(out, doc, shops)
    for key, obj in sorted(env.get("wardPeaks", {}).items()):
        out.append(peak(key, obj["positionCm"], project, SCALE))
    return "\n".join([*out, "</svg>", ""])


def river_props(env, actors, corners):
    """Locate editable mid props against the nearest captured canopy in XY."""
    center, zoom = (325, 1328), .067

    def xy(p):
        return center[0] + zoom*p[1], center[1] - zoom*p[0]

    def inside(p):
        return max(abs(p[0]), abs(p[1])) <= 4000

    trees = [(key, p) for key, _, _, p in canopy_instances(actors)]
    out = ['<style>.bank {color:#f4f3e9} .bank:hover,.bank:focus {color:#ffd77e} '
           '.guide {opacity:0;pointer-events:none} .bank:hover .guide,.bank:focus .guide {opacity:1}</style>',
           line(40, 955, 1260, 955),
           text(40, 1000, "River approaches", 28, weight=700),
           text(40, 1032, "White arrows show prop yaw. Green dots mark canopy pivots.", 16, MUTED),
           '<rect x="40" y="1043" width="570" height="570" rx="12" fill="#102631"/>']
    for cm in range(-4000, 4001, 1000):
        x, y = xy((cm, cm))
        out += [line(x, 1060, x, 1596), line(57, y, 593, y)]
    if "riverCrossings" in env:
        out.append(shallows("mid", env["riverCrossings"]["mid"]["centerCm"], xy, zoom))
        for key, obj in sorted(env["wardPeaks"].items()):
            if inside(obj["positionCm"]):
                out.append(peak(key, obj["positionCm"], xy, zoom))
    else:
        path = " ".join(f"{x:.2f},{y:.2f}" for x, y in map(xy, corners))
        out.append(f'<polygon points="{path}" fill="#74675a" stroke="#f4d69f"/>')
    for key, point in trees:
        if inside(point):
            x, y = xy(point)
            out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="5" fill="{LEAF}"><title>{escape(key)}</title></circle>')
    out += [text(644, 993, "EDITABLE PROPS    /    ±40 M PER AXIS", 14, GOLD, 700, spacing=1.5),
            text(644, 1030, "ID", 15, MUTED, 600), text(932, 1030, "Mesh", 15, MUTED, 600),
            text(1144, 1030, "Yaw", 15, MUTED, 600, "end"), text(1256, 1030, "Tree ΔXY", 15, MUTED, 600, "end")]
    row = 1064
    for key, item in sorted(env["props"].items()):
        t = item["transform"]
        p, yaw = t["positionCm"], t["rotationDeg"][1]
        if not inside(p):
            continue
        mesh = item["asset"].split(".")[-1].removeprefix("SM_")
        x, y = xy(p)
        tip = f"{key}   •   {mesh}   •   XYZ {p} cm   •   Rotation {t['rotationDeg']}°   •   Scale {t['scale']}"
        guide = f'<circle cx="{x:.2f}" cy="{y:.2f}" r="13" fill="none" stroke="{GOLD}" stroke-width="2"/>'
        dist = "—"
        if trees:
            gap, tree, pos = min((math.dist(p[:2], q[:2]), name, q) for name, q in trees)
            dist = f"{gap/100:.2f} m"
            tip += f"   •   Nearest canopy {tree} at {gap:.1f} cm in XY"
            if inside(pos):
                guide += line(x, y, *xy(pos), GOLD, 2)
        short = key if len(key) <= 29 else key[:17] + "…" + key[-11:]
        heading = f"{round(yaw, 2) or 0:.2f}".rstrip("0").rstrip(".")
        out += [f'<g class="bank" tabindex="0"><title>{escape(tip)}</title>',
                f'<rect x="642" y="{row-22}" width="618" height="31" fill="transparent"/>',
                f'<g font-family="Consolas, monospace">{text(644, row, short, 14, "currentColor", 600)}</g>',
                text(932, row, mesh[:16], 14, "currentColor"),
                text(1144, row, f"{heading}°", 14, "currentColor", 500, "end"),
                text(1256, row, dist, 15, "currentColor", 600, "end"),
                f'<g class="guide">{guide}</g>',
                f'<g transform="translate({x:.2f} {y:.2f}) rotate({yaw:.3f})">',
                '<circle r="4" fill="currentColor" stroke="#102631"/>',
                '<path d="M-3 -6L0 -12L3 -6Z" fill="currentColor"/></g></g>']
        row += 31
    bottom = max(1652, row+20)
    out += [text(40, bottom, "Hover or focus a row to locate the prop. Tree distances measure pivot spacing in XY. "
                 "Test silhouettes and movement in Unreal.", 16, MUTED)]
    return out, bottom + 30


def deck_gap(p, deck):
    """Signed XY distance to the rectangular v47 deck footprint, in cm."""
    dx, dy = (a-b for a, b in zip(p[:2], deck["positionCm"][:2]))
    x, y, _ = world((0, 0, 0), -deck["rotationDeg"][1], (dx, dy, 0))
    u = abs(x) - 50 * abs(deck["scale"][0])
    v = abs(y) - 50 * abs(deck["scale"][1])
    return math.hypot(max(0, u), max(0, v)) + min(0, max(u, v))


def crossing(doc, actors):
    """Plan view of the four bank groups. Sizes show inputs, not traced geometry."""
    env = doc["environment"]
    ford = env.get("riverCrossings", {}).get("mid")
    cx, cy = 440, 472
    extent = max((b["alongCm"] + b["acrossCm"])/math.sqrt(2) + max(b["radiusCm"], b["leafCm"])
                 for b in env["riverBeds"].values())
    zoom = 332 / max(2400, extent)

    def xy(p):
        return cx + zoom*p[1], cy - zoom*p[0]

    def point(p, label, symbol):
        x, y = xy(p)
        desc = escape(f"{label}   •   X {p[0]:.1f}   Y {p[1]:.1f} cm")
        return f'<g transform="translate({x:.2f} {y:.2f})"><title>{desc}</title>{symbol}</g>'

    corners = []
    if not ford:
        # Legacy maps use a captured UE cube with 100 cm sides.
        deck = actors["StaticMeshActor_16"]["components"][0]
        hx, hy = [50 * n for n in deck["scale"][:2]]
        yaw = deck["rotationDeg"][1]
        corners = [world(deck["positionCm"], yaw, (u, v, 0))
                   for u, v in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
    field, height = river_props(env, actors, corners)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1300" height="{height}" viewBox="0 0 1300 {height}" '
           'font-family="Segoe UI, Arial, sans-serif" text-anchor="start">',
           '<title>Ember Coast • Mid crossing placement detail</title>',
           f'<rect width="1300" height="{height}" fill="#0a151e"/>',
           text(40, 37, "EMBER COAST    /    ASHLAR", 14, GOLD, 700, spacing=2),
           text(38, 80, "Mid crossing", 34, weight=700),
           text(834, 74, f"REV. {doc['revision']:02}", 17, MUTED, 600, "end"),
           '<defs><clipPath id="field"><rect x="40" y="104" width="800" height="736" rx="12"/></clipPath></defs>',
           '<g clip-path="url(#field)"><rect x="40" y="104" width="800" height="736" fill="#102631"/>']
    for cm in range(-2000, 2001, 500):
        x, y = xy((cm, cm))
        out += [line(x, 104, x, 840), line(40, y, 840, y)]
    if ford:
        out += [shallows("mid", ford["centerCm"], xy, zoom),
                f'<path d="M150 762L730 182" stroke="{WATER}" stroke-dasharray="8 8" opacity=".7"/>']
    else:
        path = " ".join(f"{x:.2f},{y:.2f}" for x, y in map(xy, corners))
        out += [f'<polygon points="{path}" fill="#74675a" stroke="#f4d69f" stroke-width="2"/>',
                '<path d="M150 762L395 517 M485 427L730 182" stroke="#f4d69f" stroke-dasharray="8 8" opacity=".6"/>']
    out += [text(115, 806, "EMBER", 18, TEAM["ember"], 700, "middle", 2),
            text(765, 151, "AZURE", 18, TEAM["azure"], 700, "middle", 2)]
    if not ford:
        out.append(text(cx, cy + 6, f"{2*hx/100:g} × {2*hy/100:g} m", 17, PAPER, 700, "middle"))
    selector = ':is(.shelf,.summit)' if ford else ':is(.shelf,.lantern)'
    table = [f'<style>{selector} .link' '{opacity:0;pointer-events:none}'
             f'{selector}:is(:hover,:focus) .link' '{opacity:1}'
             f'{selector}:is(:hover,:focus) .row' '{fill:#224651;stroke:#ffd77e}'
             f'{selector}:focus' '{outline:none}'
             f'svg:has({selector}:hover) :focus:not(:hover) .link' '{opacity:0}'
             f'svg:has({selector}:hover) :focus:not(:hover) .row' '{fill:transparent;stroke:#a1b8c2}</style>',
             text(880, 36, "MIRRORED SHELVES    /    CM", 14, GOLD, 700, spacing=2)]
    columns = (905, 980, 1056, 1127, 1183, 1250)
    for x, label in zip(columns, ("ID", "Along", "Across", "Rock R", "Rise", "Leaf")):
        table.append(text(x, 79, label, 15, MUTED, 600, "end"))
    blooms = []
    for i, (key, bed) in enumerate(sorted(env["riverBeds"].items())):
        s, t, r, h, leaves = (bed[a+"Cm"] for a in ("along", "across", "radius", "height", "leaf"))
        number = key.split(".")[-1]
        # CalderaBanks uses the fixed midlane diagonal and a bloom threshold of 150 cm.
        tint = "#ff8694" if leaves > 150 else LEAF if leaves else "#b2adbd"
        copies = [world((0, 0, 0), 45, (s*sign, t*side, 0))
                  for sign in (-1, 1) for side in (-1, 1)]
        if ford:
            gap = min(math.dist(p[:2], ford["centerCm"][:2]) for p in copies) - r
            detail = f"{key}    /    Nearest rock edge to ford center    {gap:+.1f} cm"
        else:
            gap = min(deck_gap(p, deck) for p in copies) - r
            detail = f"{key}    /    Minimum rock circle gap to deck    {gap:+.1f} cm"
        tip = escape(f"{detail}. Rise {h:g} cm. Four input circles, before terrain sampling.")
        table += [f'<g class="shelf" tabindex="0" aria-label="{tip}"><title>{tip}</title>',
                  f'<rect class="row" x="872" y="{95+31*i}" width="390" height="30" rx="5" fill="transparent"/>']
        for x, value in zip(columns, (number, f"{s:g}", f"{t:g}", f"{r:g}", f"{h:g}", f"{leaves:g}")):
            table.append(text(x, 117+31*i, value, 16, tint if x == columns[0] else PAPER, 600, "end"))
        table.append('<g class="link" aria-hidden="true">')
        for p in copies:
            glyph = f'<circle r="{r*zoom:.2f}" fill="#837e92" stroke="#ccc5d3"/>'
            if leaves:
                glyph += (f'<circle r="{leaves*zoom:.2f}" stroke="#72dfb9" '
                          'fill="#176c54" fill-opacity=".72"/>')
            if leaves > 150:
                blooms.append(point(p, key, '<circle r="6" fill="#ff8694" stroke="#481e2a"/>'))
            out.append(point(p, f"{key}   •   rise {h:g} cm", glyph))
            x, y = xy(p)
            table.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r*zoom:.2f}" '
                         'stroke="#ffd77e" stroke-width="3" fill="#563421" fill-opacity=".65"/>')
        table += [text(251, 880, detail, 16, GOLD, 600), '</g></g>']
    out.extend(blooms)
    table.append(line(880, 392, 1260, 392))
    if ford:
        table += [text(880, 420, "WARD PEAKS    /    TOP CENTER IN CM", 14, PEAK, 700, spacing=1.5),
                  text(880, 449, "ID", 15, MUTED, 600)]
        columns = (1080, 1170, 1254)
        for x, axis in zip(columns, "XYZ"):
            table.append(text(x, 449, axis, 15, MUTED, 600, "end"))
        for i, (key, obj) in enumerate(sorted(env["wardPeaks"].items())):
            pos = obj["positionCm"]
            detail = f"{key}    /    Top XYZ {pos} cm    /    Radius {PEAK_RADIUS_CM} cm"
            tip = escape(detail)
            row = 478 + 31*i
            table += [f'<g class="summit" tabindex="0" aria-label="{tip}"><title>{tip}</title>',
                      f'<rect class="row" x="872" y="{row-22}" width="390" height="30" rx="5" fill="transparent"/>',
                      text(880, row, key, 16, PEAK, 600)]
            for x, value in zip(columns, pos):
                table.append(text(x, row, f"{value:g}", 15, PAPER, 600, "end"))
            table.append('<g class="link" aria-hidden="true">')
            x, y = xy(pos)
            if 40 <= x <= 840 and 104 <= y <= 840:
                out.append(peak(key, pos, xy, zoom))
                table.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{PEAK_RADIUS_CM*zoom+5:.2f}" '
                             f'stroke="{PEAK}" stroke-width="3" fill="none"/>')
            table += [text(251, 880, detail, 16, PEAK, 600), '</g></g>']
    else:
        table += [text(880, 420, "BRIDGE LANTERNS", 14, GOLD, 700, spacing=1.5),
                  text(880, 449, "ID", 15, MUTED, 600),
                  text(1034, 449, "Local yaw", 15, MUTED, 600, "end"),
                  text(1254, 449, "XYZ scale", 15, MUTED, 600, "end")]
    for i, (key, obj) in enumerate(sorted(env["lanterns"].items())):
        base, tf = actors[obj["parent"]], obj["transform"]
        origin = base["positionCm"]
        p = world(origin, base["rotationDeg"][1], tf["positionCm"], base["scale"])
        x, y = xy(p)
        dx, dy = p[0] - origin[0], p[1] - origin[1]
        local_yaw = tf["rotationDeg"][1]
        tint = TEAM["ember" if "Ember" in obj["asset"] else "azure"]
        scale = " × ".join(f"{n:g}" for n in tf["scale"])
        detail = (f"{key}    •    World XYZ ({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f}) cm"
                  f"    •    Local yaw {local_yaw:g}°    •    ΔXY ({dx:+.2f}, {dy:+.2f}) cm"
                  f"    •    {math.hypot(dx, dy):.2f} cm from parent in XY")
        tip = escape(f"{detail}. Parent {obj['parent']}. XYZ scale {scale}.")
        row = 478 + 31*i
        table += [f'<g class="lantern" tabindex="0" aria-label="{tip}"><title>{tip}</title>',
                  f'<rect class="row" x="872" y="{row-22}" width="390" height="30" rx="5" fill="transparent"/>',
                  text(880, row, key, 16, tint, 600),
                  text(1034, row, f"{round(local_yaw, 2) or 0:g}°", 15, PAPER, 600, "end"),
                  text(1254, row, scale, 15, PAPER, 600, "end"),
                  f'<circle class="pivot" cx="{x:.2f}" cy="{y:.2f}" r="8" stroke="#fff2d0" fill="{tint}"/>',
                  '<g class="link" aria-hidden="true">',
                  f'<circle cx="{x:.2f}" cy="{y:.2f}" r="14" fill="none" stroke="{GOLD}" stroke-width="3"/>',
                  text(251, 880, detail, 15, GOLD, 600), '</g></g>']
    count = 0
    for key, prop in sorted(env["props"].items()):
        p = prop["transform"]["positionCm"]
        x, y = xy(p)
        if 40 <= x <= 840 and 104 <= y <= 840:
            out.append(point(p, key, '<path d="M-7 0H7 M0 -7V7" stroke="white" stroke-width="3"/>'))
            count += 1
    out += ['</g>', *table, line(880, 592, 1260, 592),
            text(880, 630, "HOVER OR TAB THROUGH BOTH TABLES", 14, GOLD, 700, spacing=1),
            text(880, 668, "Grey discs show the rock radius.", 16, "#ccc5d3"),
            text(880, 699, "Green rings show the leaf parameter.", 16, LEAF),
            text(880, 730, "Pink centers indicate flowers.", 16, "#ff8694"),
            text(880, 761, f"White crosses mark prop centers ({count}).", 16),
            text(880, 792, "Turquoise marks the open ford." if ford else "Gold edges trace the deck collider.",
                 16, WATER if ford else GOLD),
            text(880, 823, "Gold chevrons mark ward peaks." if ford else "Lantern dots mark world pivots.",
                 16, PEAK if ford else MUTED),
            line(40, 874, 40+500*zoom, 874, PAPER, 3), text(143, 880, "5 m", 15),
            text(40, 916, "X points up and Y points right. Hover for coordinates. Check terrain contact, visibility and pathfinding in Unreal.", 16, MUTED)]
    return "\n".join([*out, *field, "</svg>", ""])


def sides(doc, actors, shops):
    """Show both v47 crossings at the same scale, with north fixed to +X."""
    zoom = .128
    fords = doc["environment"].get("riverCrossings")
    access = shop_access(doc, shops)
    out = ['<title>Ember Coast • Side crossing placements</title>',
           '<style>.prop {color:#f4f3e9} .prop:hover,.prop:focus {color:#ffd77e} '
           '.halo {opacity:0;pointer-events:none} .prop:hover .halo,.prop:focus .halo {opacity:1}</style>',
           text(40, 38, "EMBER COAST    /    ASHLAR", 14, GOLD, 700, spacing=2),
           text(38, 86, "Side crossings", 36, weight=700),
           text(1500, 82, f"REV. {doc['revision']:02}", 17, MUTED, 600, "end")]
    # The capture stores component transforms in world space and reed instances locally.
    reeds = actors["Actor_37"]["components"][0]
    markers = []
    for slot, t in sorted(reeds["instances"].items()):
        pos = world(reeds["positionCm"], reeds["rotationDeg"][1], t["positionCm"], reeds["scale"])
        markers.append((pos, "Actor_37." + slot, "reed"))
    for actor, data in sorted(actors.items()):
        for c in data["components"]:
            if c.get("mesh", "").split(".")[-1] in ("SM_SilverShelf_A", "SM_SilverShelf_B"):
                markers.append((c["positionCm"], actor, "shelf"))
    for key, prop in sorted(doc["environment"]["props"].items()):
        markers.append((prop["transform"]["positionCm"], key, "prop"))

    glyphs = {
        "reed": '<circle r="4.5" fill="#77cfb1" stroke="#092b2e" stroke-width="1.5"/>',
        "shelf": '<rect x="-4" y="-4" width="8" height="8" fill="#a1b8c2" stroke="#132430"/>',
        "prop": '<path d="M-5 0H5 M0 -5V5" stroke="currentColor" stroke-width="2.5"/>',
    }
    rows = 0
    for cx, suffix, name, key in ((396, 18, "Northwest", "shop.nw"), (1144, 17, "Southeast", "shop.se")):
        if fords:
            region = key.split(".")[-1]
            origin = fords[region]["centerCm"]
        else:
            deck = actors[f"StaticMeshActor_{suffix}"]["components"][0]
            origin, yaw = deck["positionCm"], deck["rotationDeg"][1]

        def xy(p):
            return cx + zoom*(p[1]-origin[1]), 479 - zoom*(p[0]-origin[0])

        out += [text(cx-356, 139, name, 21, PAPER, 650),
                f'<rect x="{cx-356}" y="159" width="712" height="640" rx="12" fill="#102631"/>']
        for cm in range(-2500, 2501, 500):
            offset = cm * zoom
            out.append(line(cx+offset, 159, cx+offset, 799))
            if abs(cm) < 2500:
                out.append(line(cx-356, 479+offset, cx+356, 479+offset))
        info = access["shops"][key]
        route = " ".join(f"{x:.2f},{y:.2f}" for x, y in map(xy, info["routeXYCm"]))
        tx, ty = info["nearestTurnXYCm"]
        px, py = xy((tx, ty))
        out.append(f'<clipPath id="lane{suffix}"><rect x="{cx-356}" y="159" width="712" height="640"/></clipPath>')
        if fords:
            out.append(shallows(region, origin, xy, zoom))
        else:
            hx, hy = [50 * n for n in deck["scale"][:2]]
            corners = [xy(world(origin, yaw, (x, y, 0)))
                       for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
            path = " ".join(f"{x:.2f},{y:.2f}" for x, y in corners)
            out.append(f'<polygon points="{path}" fill="#645e54" stroke="{GOLD}" stroke-width="2">'
                       f'<title>StaticMeshActor_{suffix} • Deck collider</title></polygon>')
        width = 2 * zoom * access["waveHalfWidthCm"]
        fx, fy = xy(info["closestXYCm"])
        ex, ey = xy(info["entryXYCm"])
        out += [f'<g clip-path="url(#lane{suffix})">',
                f'<polyline class="wave" points="{route}" fill="none" stroke="{CAMP}" stroke-opacity=".15" '
                f'stroke-linejoin="round" stroke-width="{width:.2f}" pointer-events="none"/>',
                f'<polyline points="{route}" fill="none" stroke="{CAMP}" stroke-width="2" '
                f'stroke-dasharray="8 5" pointer-events="none"/>',
                f'<path class="detour" d="M{fx:.2f} {fy:.2f}L{ex:.2f} {ey:.2f}" stroke="{GOLD}" stroke-width="3">'
                f'<title>Off lane • {info["oneWayCm"]:.1f} cm to offer radius</title></path>',
                f'<circle cx="{px:.2f}" cy="{py:.2f}" r="5" fill="{CAMP}">'
                f'<title>Nearest turn • X {tx:g} Y {ty:g} cm</title></circle></g>']
        if not fords:
            out += [f'<rect x="{cx-49}" y="464" width="98" height="30" rx="5" fill="#433f40"/>',
                    text(cx, 485, f"{hx/50:g} × {hy/50:g} m", 17, PAPER, 650, "middle")]
        shop = shops[key]
        beacon = doc["environment"]["props"][shop["anchor"]]["transform"]["positionCm"]
        u, v = xy(beacon)
        if fords:
            gap = math.dist(beacon[:2], origin[:2]) - shop["radiusCm"]
            target = "ford center"
            measure = "Offer rim to ford center"
        else:
            dx, dy, _ = world((0, 0, 0), -yaw, [a-b for a, b in zip(beacon, origin)])
            gap = math.hypot(max(0, abs(dx)-hx), max(0, abs(dy)-hy)) - shop["radiusCm"]
            target = "deck edge"
            measure = "Tidepost to deck edge"
        out += [f'<circle class="reach" cx="{u:.2f}" cy="{v:.2f}" r="{shop["radiusCm"]*zoom:.2f}" '
                f'clip-path="url(#lane{suffix})" fill="none" stroke="{LEAF}" stroke-width="2" stroke-dasharray="6 4">'
                f'<title>{key} • {gap:+.1f} cm to {target}</title></circle>',
                text(cx-336, 773, f"{measure}   {gap/100:+.2f} m", 15, LEAF, 650)]
        tower = info["shorterOuter"]
        lead = (f"{tower.split('.')[0].title()} outer ahead by {info['leadSeconds']:.2f} s"
                if tower else "Outer approaches tied")
        if not info["offersAtSampleZ"]:
            lead = f"No offer at Z {access['sampleZCm']} cm"
        out.append(text(cx-356, 826, f"Spawn band gap {info['waveGapCm']/100:+.2f} m    •    "
                        f"Off lane {info['oneWayCm']/100:.2f} m / {info['oneWaySeconds']:.2f} s    •    {lead}",
                        16, PAPER, 600))
        out += [text(cx-356, 948, name.upper() + "    /    PROP", 14, GOLD, 700, spacing=1),
                text(cx-74, 948, "MESH", 14, MUTED, 600),
                text(cx+137, 948, "YAW", 14, MUTED, 600, "end"),
                text(cx+356, 948, "SCALE    X  /  Y  /  Z", 14, MUTED, 600, "end")]
        count = 0
        for p, label, kind in markers:
            x, y = xy(p)
            if abs(x-cx) > 348 or abs(y-479) > 312:
                continue
            tip = f"{label}   •   X {p[0]:.1f}   Y {p[1]:.1f}   Z {p[2]:.1f} cm"
            marker = f'<g transform="translate({x:.2f} {y:.2f})">'
            if kind != "prop":
                out.append(f'{marker}<title>{escape(tip)}</title>{glyphs[kind]}</g>')
                continue
            prop = doc["environment"]["props"][label]
            mesh = prop["asset"].split(".")[-1].removeprefix("SM_")
            tr = prop["transform"]
            scale = " / ".join(f"{v:g}" for v in tr["scale"])
            tip += f"   •   {mesh}   •   Pitch / yaw / roll {tr['rotationDeg']}°   •   Scale {tr['scale']}"
            row = 983 + 34 * count
            count += 1
            short = label if len(label) <= 28 else label[:25] + "…"
            out += [f'<g class="prop" tabindex="0"><title>{escape(tip)}</title>',
                    f'<rect x="{cx-356}" y="{row-23}" width="712" height="34" fill="transparent"/>',
                    text(cx-356, row, short, 15, "currentColor", 600),
                    text(cx-74, row, mesh, 15, "currentColor"),
                    text(cx+137, row, f"{tr['rotationDeg'][1]:g}°", 15, "currentColor", 500, "end"),
                    text(cx+356, row, scale, 15, "currentColor", 600, "end"),
                    marker, '<circle class="halo" r="13" fill="none" stroke="currentColor" stroke-width="2"/>',
                    glyphs[kind], '</g></g>']
        rows = max(rows, count)
        if fords:
            for peak_key, obj in sorted(doc["environment"]["wardPeaks"].items()):
                x, y = xy(obj["positionCm"])
                if abs(x-cx) <= 336 and abs(y-479) <= 300:
                    out.append(peak(peak_key, obj["positionCm"], xy, zoom))
        out.append(text(cx+356, 139, f"{count} editable prop centers", 16, MUTED, 500, "end"))
    for x, key, label in ((46, "prop", "Editable prop"), (258, "reed", "Captured reed"), (480, "shelf", "Silver shelf")):
        out += [f'<g transform="translate({x} 858)">{glyphs[key]}</g>', text(x+16, 864, label)]
    out += [line(690, 858, 740, 858, WATER if fords else GOLD, 2),
            text(756, 864, "Shallow ford" if fords else "Deck collider"),
            f'<path d="M950 858h48" stroke="{LEAF}" stroke-width="2" stroke-dasharray="6 4"/>',
            text(1010, 864, "Tidepost reach"),
            f'<path d="M1180 858h48" stroke="{CAMP}" stroke-width="2" stroke-dasharray="8 5"/>',
            text(1240, 864, "Lane route"),
            line(1390, 858, 1390+500*zoom, 858, PAPER, 3), text(1465, 864, "5 m"),
            text(40, 899, "X points up and Y points right. Hover a marker or focus a prop row to locate the pivot. "
                 f"Outer approaches follow the lane at {access['speedCmPerSecond']} cm/s. Verify in play.", 16, MUTED)]
    height = 995 + 34 * rows
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="{height}" '
                      f'viewBox="0 0 1540 {height}" font-family="Segoe UI, Arial, sans-serif" color="white">',
                      f'<rect width="1540" height="{height}" fill="#0a151e"/>', *out, "</svg>", ""])


CAMP_SURVEY_CM = 2800


def clearing_pivots(camp, pivots):
    """Order pivots by horizontal distance to their nearest resting slot in this camp."""
    homes = [(m["slotId"], camp_home(camp, m)[0]) for m in camp["members"]]
    rows = []
    for key, pos, *details in pivots:
        if math.dist(pos[:2], camp["positionCm"][:2]) <= CAMP_SURVEY_CM:
            gap, slot, home = min((math.dist(pos[:2], p[:2]), name, p) for name, p in homes)
            rows.append((gap, key, pos, slot, home, *details))
    return sorted(rows)


def clearing_canopies(camp, trees):
    return clearing_pivots(camp, trees)


def captured_lamps(actors):
    """Match only unique bowl and sphere components on the same vertical axis."""
    bowls, spheres = {}, {}
    for key, actor in sorted(actors.items()):
        for c in actor["components"]:
            mesh = c.get("mesh", "")
            if mesh.endswith(".SM_BrazierPillarV6"):
                group = bowls
            elif mesh == "/Engine/BasicShapes/Sphere.Sphere":
                group = spheres
            else:
                continue
            x, y, z = c["positionCm"]
            group.setdefault((x, y), []).append((key, z))
    lamps = []
    for xy, bases in bowls.items():
        for key, z in bases:
            matches = [(s, h-z) for s, h in spheres.get(xy, []) if h > z]
            if not matches:
                sphere, dz = "No match above", None
            elif len(matches) != 1 or len(bases) != 1:
                sphere, dz = "Ambiguous match", None
            else:
                sphere, dz = matches[0]
            lamps.append((key, [*xy, z], sphere, dz))
    return lamps


def clearing_inset(camp, rows, fixed, glyph, x, y, height, lamps, formation, bounds):
    """Keep the formation crop intact and add an aligned survey of its surroundings."""
    scale = 114 / CAMP_SURVEY_CM
    cx, cy = x + 124, y + (height - 34) // 2
    blue = "#84ddf7"

    def point(pos, view=(cx, cy, scale)):
        ox, oy, zoom = view
        delta = [a-b for a, b in zip(pos, camp["positionCm"])]
        dx, dy, _ = world((0, 0, 0), -camp["yawDeg"], delta)
        return round(ox + dy*zoom, 3), round(oy - dx*zoom, 3)

    out = [line(x+18, y, x+698, y),
           f'<circle cx="{cx}" cy="{cy}" r="114" fill="#0b1e2b" stroke="#416171"/>',
           line(cx-114, cy, cx+114, cy), line(cx, cy-114, cx, cy+114),
           text(x+248, y+34, "DECORATIVE CANOPY", 13, blue, 700, spacing=1.2),
           text(x+696, y+34, "NEAREST SLOT   /   XY", 13, MUTED, 650, "end", 1),
           text(cx, cy+145, f"{CAMP_SURVEY_CM/100:g} m radius", 14, MUTED, 600, "middle")]
    for key, pos, kind in fixed:
        if kind == "tree" and math.dist(pos[:2], camp["positionCm"][:2]) <= CAMP_SURVEY_CM:
            u, v = point(pos)
            radius = bounds[key] + HERO_RADIUS_CM
            info = (f"{key} • World XY {pos[0]:.1f}, {pos[1]:.1f} cm • "
                    f"Check a {HERO_RADIUS_CM} cm body within {radius:.1f} cm • --inspect-tree {key}")
            out += [f'<g class="timber" tabindex="0" aria-label="{escape(info)}">',
                    f'<title>{escape(info)}</title>',
                    f'<circle cx="{u}" cy="{v}" r="8" fill="transparent"/>',
                    f'<g transform="translate({u} {v})">{glyph[kind]}</g>',
                    '<g class="guide" pointer-events="none">',
                    f'<circle cx="{u}" cy="{v}" r="{radius*scale:.3f}" fill="{GOLD}" fill-opacity=".13" '
                    f'stroke="{GOLD}" stroke-width="1.6" stroke-dasharray="3 2"/>',
                    text(cx, cy+164, f"{key}   /   Check {radius/100:.2f} m", 13, GOLD, 650, "middle"),
                    '</g></g>']
    for m in camp["members"]:
        u, v = point(camp_home(camp, m)[0])
        out.append(f'<circle cx="{u}" cy="{v}" r="3" fill="{GOLD if m["index"] == 0 else CAMP}"/>')
    if not rows:
        out.append(text(x+248, y+74, "No decorative pivots in range.", 16, MUTED))
    for n, (gap, key, pos, slot, home) in enumerate(rows, 1):
        u, v = point(pos)
        target = point(home)
        baseline = y + 39 + 34*n
        command = f"--inspect-canopy {key}"
        info = (f"{key} • World XYZ " + ", ".join(f"{a:.1f}" for a in pos)
                + f" cm • {camp['id']}.{slot} at {gap:.1f} cm in XY • {command}")
        out += [f'<g class="grove" tabindex="0" aria-label="{escape(info)}">',
                f'<title>{escape(info)}</title>',
                f'<rect x="{x+242}" y="{baseline-22}" width="458" height="32" rx="4" fill="transparent"/>',
                '<g class="guide" pointer-events="none">',
                line(u, v, *target, GOLD, 1.5),
                f'<circle cx="{target[0]}" cy="{target[1]}" r="5" fill="{GOLD}"/>', '</g>',
                f'<circle cx="{u}" cy="{v}" r="8.5" fill="#102631" stroke="currentColor" stroke-width="1.6"/>',
                text(u, v+4, n, 11, "currentColor", 700, "middle"),
                text(x+250, baseline, n, 14, "currentColor", 700),
                text(x+272, baseline, key, 13, PAPER),
                text(x+626, baseline, slot.title(), 14, MUTED, 500, "end"),
                text(x+696, baseline, f"{gap/100:.2f} m", 14, "currentColor", 650, "end"), '</g>']
    for n, (gap, key, pos, slot, home, sphere, dz) in enumerate(lamps):
        u, v = point(pos)
        a, b = point(pos, formation)
        target = point(home)
        baseline = y + height - 62*(len(lamps)-n) + 15
        offset = f"{dz:+g} cm Z" if dz is not None else ""
        info = (f"Lamp bowl {key} • World XYZ " + ", ".join(f"{p:.1f}" for p in pos)
                + f" cm • {camp['id']}.{slot} at {gap:.1f} cm in XY • Sphere {sphere} {offset}").rstrip()
        out += [line(x+244, baseline-23, x+696, baseline-23),
                f'<g class="lamp" tabindex="0" aria-label="{escape(info)}">',
                f'<title>{escape(info)}</title>',
                f'<rect x="{x+242}" y="{baseline-19}" width="458" height="54" rx="4" fill="transparent"/>',
                '<g class="guide" pointer-events="none">', line(u, v, *target, GOLD, 1.5),
                f'<circle cx="{target[0]}" cy="{target[1]}" r="5" fill="{GOLD}"/>', '</g>',
                f'<g transform="translate({u} {v})">{glyph["lamp"]}</g>',
                f'<g transform="translate({x+256} {baseline-5})">{glyph["lamp"]}</g>',
                text(x+274, baseline, "Bowl", 14, "currentColor", 650),
                text(x+341, baseline, key, 14),
                text(x+626, baseline, slot.title(), 14, MUTED, 500, "end"),
                text(x+696, baseline, f"{gap/100:.2f} m", 14, "currentColor", 650, "end"),
                text(x+274, baseline+23, "Sphere", 14, "currentColor", 650),
                text(x+341, baseline+23, sphere, 14),
                text(x+696, baseline+23, offset, 14, MUTED, 500, "end")]
        if max(abs(a-formation[0]), abs(b-formation[1])) <= 208:
            out.append(f'<g transform="translate({a} {b})">{glyph["lamp"]}</g>')
        out.append('</g>')
    return out


def clearings(doc, actors):
    """Compare the four formations with the positive local X axis pointing up."""
    camps = sorted(doc["camps"], key=lambda c: c["actor"])
    zoom = 198 / max(1500, *(c["leashCm"] for c in camps))
    trees = [(key, p) for key, _, _, p in canopy_instances(actors)]
    surveys = [clearing_canopies(c, trees) for c in camps]
    lamps = captured_lamps(actors)
    lamp_rows = [clearing_pivots(c, lamps) for c in camps]
    extra = max(320, 74 + 34 * max(map(len, surveys))) + 62 * max(map(len, lamp_rows))
    height = 1210 + 2*extra
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="{height}" viewBox="0 0 1540 {height}" '
           'font-family="Segoe UI, Arial, sans-serif">',
           '<title>Ember Coast • Jungle camps in local coordinates</title>',
           f'<rect width="1540" height="{height}" fill="#0a151e"/>',
           '<style>.grove{color:#84ddf7}.lamp{color:#ffa879}.guide{opacity:0}'
           'g[tabindex]:hover,g[tabindex]:focus{color:#ffd77e}'
           'g[tabindex]:hover .guide,g[tabindex]:focus .guide{opacity:1}'
           'g[tabindex]:hover rect,g[tabindex]:focus rect{fill:#204353}'
           'g[tabindex]:focus{outline:none}g[tabindex]:focus rect{stroke:#ffd77e;stroke-width:1.5}</style>',
           text(40, 40, "EMBER COAST    /    ASHLAR", 14, GOLD, 700, spacing=2),
           text(39, 85, "Jungle clearings", 36, weight=700),
           text(1500, 50, f"REV. {doc['revision']:02}", 17, MUTED, 600, "end"),
           text(1500, 86, "All camps face up. Hover for world coordinates in cm.", 17, PAPER, 500, "end")]
    fixed = []
    bounds = {}
    for key, actor in sorted(actors.items()):
        for c in actor["components"]:
            mesh = c.get("mesh", "").split(".")[-1]
            if mesh.startswith(("SM_DenRoot_", "SM_DenSlate_", "SM_CinderKiln")):
                fixed.append((key + " • " + mesh, c["positionCm"], "stone"))
    for key, obj in sorted(doc["objects"].items()):
        if obj["script"] == "tree.break" and obj["actor"] in actors:
            bounds[key] = tree_bound(key, obj, actors)
            fixed.append((key, obj["transform"]["positionCm"], "tree"))
    for key, obj in sorted(doc["environment"]["props"].items()):
        fixed.append((key, obj["transform"]["positionCm"], "prop"))

    glyph = {
        "stone": '<rect x="-4" y="-4" width="8" height="8" fill="#a1b8c2"/>',
        "tree": '<path d="M0 -7L6 5H-6Z" fill="#63c69e"/>',
        "prop": '<path d="M-5 0H5M0 -5V5" stroke="white" stroke-width="2.4"/>',
        "lamp": '<path d="M0 -8L7 0L0 8L-7 0Z" fill="#102631" stroke="currentColor" stroke-width="2"/>'
                '<circle r="2.5" fill="currentColor"/>',
    }
    for index, camp in enumerate(camps):
        cx, cy = 268 + index % 2 * 744, 345 + index // 2 * (470 + extra)
        origin, yaw = camp["positionCm"], camp["yawDeg"]
        r = camp["leashCm"] * zoom
        out += [f'<rect x="{cx-228}" y="{cy-224}" width="716" height="{448+extra}" rx="12" fill="#102631"/>',
                line(cx, cy-206, cx, cy+206), line(cx-206, cy, cx+206, cy),
                f'<circle cx="{cx}" cy="{cy}" r="{r:.3f}" fill="#c698ff" fill-opacity=".04" '
                f'stroke="{CAMP}" stroke-width="1.5" stroke-dasharray="5 5"/>']
        for label, pos, kind in fixed:
            dx, dy, _ = world((0, 0, 0), -yaw, [a-b for a, b in zip(pos, origin)])
            if max(abs(dx), abs(dy)) * zoom > 208:
                continue
            tip = escape(label + " • " + ", ".join(f"{n:.1f}" for n in pos) + " cm")
            out.append(f'<g transform="translate({cx+dy*zoom:.3f} {cy-dx*zoom:.3f})">'
                       f'<title>{tip}</title>{glyph[kind]}</g>')

        left = cx + 230
        out += [text(left, cy-154, camp["id"].title(), 28, PAPER, 700),
                text(left, cy-116, f"World yaw   {yaw:+g}°", 17, MUTED),
                text(left, cy-86, f"Leash   {camp['leashCm']/100:g} m", 17, CAMP),
                text(left, cy-56, f"Respawn   {camp['respawnSeconds']:g} s", 17, MUTED),
                line(left, cy-23, left+215, cy-23),
                text(left, cy+13, "SLOT", 13, MUTED, 700, spacing=1.5),
                text(left+78, cy+13, "UNIT", 13, MUTED, 700, spacing=1.5)]
        for m in sorted(camp["members"], key=lambda row: row["index"]):
            pos, facing = camp_home(camp, m)
            angle = m["yawDeg"]
            fx, fy, _ = [v*s for v, s in zip(m["positionCm"], camp["scale"])]
            radius = (115 if m["index"] == 0 else 86) * zoom
            color = GOLD if m["index"] == 0 else CAMP
            tag = f"{camp['id']}.{m['slotId']} • " + ", ".join(f"{n:.1f}" for n in pos)
            row = cy + 48 + m["index"] * 34
            out += [f'<g transform="translate({cx+fy*zoom:.3f} {cy-fx*zoom:.3f}) rotate({angle:g})">',
                    f'<title>{escape(tag)} cm • World yaw {facing:+g}°</title>',
                    f'<circle r="{radius:.3f}" fill="#071827" stroke="{color}" stroke-width="1.75"/>',
                    f'<path d="M0 {-radius*.75:.3f}L4 4L0 2L-4 4Z" fill="{color}"/></g>',
                    text(left, row, m["slotId"].title(), 16, color, 650),
                    text(left+78, row, m["unitType"].replace("-", " ").title(), 16)]
        out += [line(left, cy+165, left+500*zoom, cy+165, PAPER, 3),
                text(left+500*zoom+12, cy+171, "5 m", 16, MUTED)]
        out += clearing_inset(camp, surveys[index], fixed, glyph, cx-228, cy+220, extra,
                              lamp_rows[index], (cx, cy, zoom), bounds)
    out.append(f'<g transform="translate(0 {2*extra})">')
    for x, key, label in ((46, "prop", "Editable prop"), (240, "tree", "Breakable tree"),
                          (440, "stone", "Root, slate or kiln")):
        out += [f'<g transform="translate({x} 1092)">{glyph[key]}</g>', text(x+16, 1098, label)]
    out += [f'<g transform="translate(666 1092)" color="#ffa879">{glyph["lamp"]}</g>',
            text(682, 1098, "Lamp bowl"),
            text(844, 1098, "Focus a green triangle for a conservative hero clearance check.", 16, "#84ddf7"),
            text(40, 1143, "Circles show resting selection radii. Arrows show each creature’s facing relative to camp. The dashed circle marks leash distance.", 17),
            text(40, 1178, "Distances run from each captured pivot to the nearest resting slot in that camp. Check visibility, clearance and return paths in play.", 16, MUTED), "</g>"]
    return "\n".join([*out, "</svg>", ""])


def bases(doc, api):
    """Orient both sanctuaries toward mid. Draw the core and barracks footprints to scale."""
    zoom = .053
    objects = doc["objects"]
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="1160" viewBox="0 0 1540 1160" '
           'font-family="Segoe UI, Arial, sans-serif" stroke-linejoin="round" stroke-linecap="round">',
           '<title>Ember Coast • Base entrances and defensive spacing</title>',
           '<defs>', SYMBOLS, '</defs>',
           '<rect width="1540" height="1160" fill="#0a151e"/>',
           text(40, 40, "EMBER COAST    /    ASHLAR", 14, GOLD, 700, spacing=2),
           text(39, 85, "Base entrances", 36, weight=700),
           text(1500, 50, f"REV. {doc['revision']:02}", 17, MUTED, 600, "end"),
           text(1500, 86, "Both bases face mid at the same scale. Hover for world coordinates in cm.",
                17, PAPER, 500, "end")]

    def distance(a, b):
        return math.dist(a[:2], b[:2])

    def meters(a, b):
        return f"{distance(a, b)/100:.2f} m"

    def point(key):
        return objects[key]["transform"]["positionCm"]

    for index, (team, color) in enumerate(TEAM.items()):
        cx, cy = 396 + index * 748, 734
        left = cx - 356
        start, core = team + ".sanctuary", team + ".core"
        origin, center = point(start), point(core)
        radius = objects[core]["collisionRadiusCm"]
        gates = {key: gate["centerCm"] for key, gate in doc["gates"].items() if gate["team"] == team}
        mid = gates[team + ".mid"]
        yaw = math.atan2(mid[1]-origin[1], mid[0]-origin[0])
        c, s = math.cos(yaw), math.sin(yaw)

        def xy(p):
            dx, dy = p[0]-origin[0], p[1]-origin[1]
            return cx + zoom*(dy*c - dx*s), cy - zoom*(dx*c + dy*s)

        # Rotating the plan swaps the two side lanes between factions.
        lanes = sorted(gates, key=lambda key: xy(gates[key])[0])
        out += [f'<rect x="{left}" y="115" width="712" height="887" rx="14" fill="#102631"/>',
                text(left+24, 157, team.title(), 25, color, 700),
                text(cx+244, 154, "10 m", 15, PAPER, 600, "end"),
                line(cx+259, 149, cx+259+1000*zoom, 149, PAPER, 2.5)]
        for tick in (0, 500, 1000):
            x = cx + 259 + tick*zoom
            out.append(line(x, 144, x, 154, PAPER, 2))
        for tick in range(-6, 7):
            x = cx + tick*1000*zoom
            out.append(line(x, 188, x, 759, "#284452" if tick else "#42606c"))
        for tick in range(11):
            y = cy - tick*1000*zoom
            out.append(line(left+18, y, left+694, y, "#243e4b"))

        # Draw labels last so the line to mid cannot cross a measurement.
        labels = []
        out.append('<g stroke-dasharray="4 5">')
        for i, j in ((0, 1), (1, 2), (0, 2)):
            a, b = gates[lanes[i]], gates[lanes[j]]
            x, y = xy(a)
            u, v = xy(b)
            offset = 52 if (i, j) == (0, 2) else -52
            out += [line(x, y, x, y+offset, "#846e46"), line(u, v, u, v+offset, "#846e46"),
                    line(x, y+offset, u, v+offset, GOLD, 1.4)]
            tx, ty = (x+u)/2, (y+v)/2 + offset
            labels += [f'<rect x="{tx-43:.2f}" y="{ty-13:.2f}" width="86" height="26" rx="6" fill="#102631"/>',
                       text(tx, ty+6, meters(a, b), 16, GOLD, 650, "middle")]
        out.append("</g>")

        x, y = xy(center)
        out += [line(cx, cy, x, y, color, 1.5),
                text(cx-17, (cy+y)/2+5, meters(origin, center), 16, PAPER, 600, "end")]
        for key in lanes:
            gate = gates[key]
            tower = point(key + ".inner")
            sx, sy = xy(gate)
            tx, ty = xy(tower)
            out += [line(x, y, sx, sy, color, 1.5), line(sx, sy, tx, ty, color, 1.5),
                    line(*xy(point(key+".melee")), *xy(point(key+".ranged")), MUTED, 2),
                    mark("tower", (tx, ty), color, key+".inner", 1.1, tower),
                    text(tx, ty-25, key.split(".")[1].upper(), 14, PAPER, 700, "middle", 1.5),
                    mark("gate", (sx, sy), GOLD, key+" gate", 1.65, gate)]
            for kind in ("melee", "ranged"):
                name = key + "." + kind
                px, py = xy(point(name))
                half = zoom * api["BARRACKS_HALF_CM"][kind]
                turn = objects[name]["transform"]["rotationDeg"][1] - math.degrees(yaw)
                out += [f'<rect x="{px-half:.2f}" y="{py-half:.2f}" width="{2*half:.2f}" height="{2*half:.2f}" '
                        f'transform="rotate({turn:.3f} {px:.2f} {py:.2f})" fill="{color}" fill-opacity=".15" '
                        f'stroke="{color}" stroke-width="1.3"/>',
                        mark(kind, (px, py), color, name, 1.18, point(name))]

        midpoint = [(a+b)/2 for a, b in zip(origin[:2], mid[:2])]
        offset = distance(center, midpoint)
        scale = " × ".join(f"{n:g}" for n in objects[core]["transform"]["scale"])
        out += labels
        out += [f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{radius*zoom:.3f}" fill="#0a151e" '
                f'stroke="{color}" stroke-width="2"/>', mark("core", (x, y), color, core, 1, center),
                text(x+56, y+4, f"Core radius   {radius/100:.2f} m", 16, PAPER, 600),
                text(x+56, y+32, f"Art scale   {scale}", 15, MUTED),
                text(x-56, y+4, f"{offset:.1f} cm", 16, PAPER, 600, "end"),
                text(x-56, y+32, "From halfway to the mid gate", 15, MUTED, 500, "end"),
                mark("start", (cx, cy), color, start, 1.05, origin)]
        seats = []
        for slot, delta in sorted(objects[start]["seats"].items()):
            p = world(origin, objects[start]["transform"]["rotationDeg"][1], delta)
            seats.append(p)
            out.append(mark("seat", xy(p), color, start+" seat "+slot, 2.1, p))
        closest = min(distance(a, b) for i, a in enumerate(seats) for b in seats[:i])
        out += [text(cx+56, cy-24, f"Nearest seats   {closest/100:.2f} m", 16, MUTED),
                text(cx+56, cy+6, "Sanctuary", 16, PAPER, 600)]

        columns = (216, 311, 416, 545, 685)
        out += [line(left+22, 781, left+690, 781, "#42606c"),
                text(left+26, 819, "Lane", 16, MUTED, 600)]
        for col, label in zip(columns, ("Core to gate", "Pair", "Opening", "Gate to inner", "Inner to outer")):
            out.append(text(left+col, 819, label, 16, MUTED, 600, "end"))
        for row, key in enumerate(lanes):
            y = 866 + row*52
            inner, outer = point(key+".inner"), point(key+".outer")
            out += [line(left+22, y-29, left+690, y-29),
                    text(left+26, y, key.split(".")[1].title(), 18, color, 650)]
            pairs = ((center, gates[key]), (point(key+".melee"), point(key+".ranged")), (gates[key], inner))
            gaps = api["gate_clearances_cm"](doc["gates"][key], objects[key+".melee"]["transform"],
                                             objects[key+".ranged"]["transform"])
            out += [f"<g><title>From centerline   •   Melee {gaps[0]:.2f} cm   •   Ranged {gaps[1]:.2f} cm</title>",
                    text(left+columns[2], y, f"{sum(gaps)/100:.2f} m", 17, GOLD, 600, "end"), "</g>"]
            for col, pair in zip((columns[0], columns[1], columns[3]), pairs):
                out.append(text(left+col, y, meters(*pair), 17, PAPER, 600, "end"))
            coords = ", ".join(f"{n:.2f}" for n in outer)
            out += [f"<g><title>{escape(key)}.outer   •   {coords} cm</title>",
                    text(left+columns[-1], y, meters(inner, outer), 17, PAPER, 600, "end"), "</g>"]

    for x, icon, label, size in ((54, "tower", "Inner tower", .95), (251, "gate", "Gate center", 1.65),
                                 (446, "melee", "Melee barracks", 1.15), (666, "ranged", "Ranged barracks", 1.1),
                                 (894, "seat", "Arrival seat", 2.1)):
        out += [mark(icon, (x, 1047), GOLD if icon == "gate" else PAPER, size=size),
                text(x+23, 1053, label, 16)]
    out += [f'<g stroke-dasharray="4 5">{line(1102,1047,1150,1047,GOLD,1.5)}</g>',
            text(1164, 1053, "Gate separation", 16),
            text(40, 1100, "Pair measures the distance between barracks centers. Opening measures the straight gap between their edges. "
                 "Outer towers are beyond the plan.", 17),
            text(40, 1133, "Hover over an opening to check both sides. The squares and core circle show collision. Test walls, movement and tower reach in play.", 16, MUTED)]
    return "\n".join([*out, "</svg>", ""])


def towers(doc):
    """Compare rotated counterparts and measure opponents in the original world frame."""
    pairs = (("top", "bottom"), ("mid", "mid"), ("bottom", "top"))
    zoom = .023
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="1170" viewBox="0 0 1540 1170" '
           'font-family="Segoe UI, Arial, sans-serif" stroke-linecap="round" stroke-linejoin="round">',
           '<title>Ember Coast • Tower spacing and visual offsets</title>',
           '<defs>', SYMBOLS,
           '<circle id="ring" r="16" fill="#10202d" stroke="currentColor" stroke-width="2.4"/>',
           '</defs>', '<rect width="1540" height="1170" fill="#0a151e"/>',
           text(40, 40, "EMBER COAST    /    ASHLAR", 14, GOLD, 700, spacing=2),
           text(39, 85, "Tower spacing", 36, weight=700),
           text(1500, 50, f"REV. {doc['revision']:02}", 17, MUTED, 600, "end"),
           text(1500, 86, "Azure rotates 180° around the map center. Hover for original world coordinates in cm.",
                17, PAPER, 500, "end"),
           '<rect x="40" y="115" width="720" height="724" rx="14" fill="#102631"/>',
           '<rect x="780" y="115" width="720" height="724" rx="14" fill="#102631"/>',
           text(66, 157, "Aligned positions", 23, weight=700),
           text(806, 157, "Tower pairs", 23, weight=700),
           text(1474, 157, "Center gap after rotation", 16, MUTED, 500, "end")]

    def transform(key):
        return doc["objects"][key]["transform"]

    def position(key):
        return transform(key)["positionCm"]

    def xy(p, sign=1):
        return 445 + sign*p[1]*zoom, 457 - sign*p[0]*zoom

    def distance(a, b):
        return math.dist(a[:2], b[:2])

    for tick in range(-6, 6):
        x, y = xy((2500*tick, 2500*tick))
        color = "#436474" if not tick else "#203d49"
        out.append(line(x, 186, x, 818, color))
        if y >= 186:
            out.append(line(62, y, 738, y, color))
    out += [text(455, 201, "+X", 14, MUTED), text(736, 446, "+Y", 14, MUTED, 500, "end"),
            mark("gate", xy((0, 0)), MUTED, "Map center", 1.3),
            text(459, 480, "Center", 14, MUTED),
            line(91, 223, 91+5000*zoom, 223, PAPER, 2.5), text(224, 229, "50 m", 16),
            mark("gate", (99, 266), GOLD, size=1.85), text(119, 272, "Gate center", 16),
            mark("ring", (378, 150), TEAM["ember"]), text(404, 156, "Ember", 17, TEAM["ember"], 650),
            mark("tower", (525, 150), TEAM["azure"], size=.8), text(548, 156, "Azure", 17, TEAM["azure"], 650)]
    for tick in (0, 2500, 5000):
        x = 91+tick*zoom
        out.append(line(x, 218, x, 228, PAPER, 2))

    # Real opponents share the lane name. Rotated counterparts swap side lanes.
    out += ['<rect x="470" y="214" width="264" height="178" rx="10" fill="#0b1b26"/>',
            text(490, 245, "Opposing outer towers", 18, weight=650),
            text(490, 268, "Same lane, before rotation", 14, MUTED)]
    for i, (lane, _) in enumerate(pairs):
        span = distance(position(f"ember.{lane}.outer"), position(f"azure.{lane}.outer"))
        out += [text(490, 302+33*i, lane.title()), text(713, 302+33*i, f"{span/100:.2f} m", 17, GOLD, 650, "end")]

    for x, label in ((806, "Lane and tier"), (1010, "Yaw offset"), (1136, "Art scale   X × Y × Z"), (1422, "XY gap")):
        out.append(text(x, 204, label, 15, MUTED, 600))
    out += [text(40, 889, "Approach distances", 22, weight=650),
            text(1500, 889, "Distances use XY centers. Differences compare rotated counterparts, Azure minus Ember.",
                 16, MUTED, 500, "end")]

    for row, (lane, opposite) in enumerate(pairs):
        a, b = "ember."+lane, "azure."+opposite
        # The validated gates coincide in this frame. Use segments only as dimension guides.
        gate = doc["gates"][a]["centerCm"]
        out += ['<g stroke-dasharray="4 6">',
                line(*xy(gate), *xy(position(a+".inner")), "#7f9aa8", 1.5),
                line(*xy(position(a+".inner")), *xy(position(a+".outer")), "#7f9aa8", 1.5),
                "</g>", mark("gate", xy(gate), GOLD, a+" gate", 1.8, gate)]
        for i, tier in enumerate(("inner", "outer")):
            left, right = a+"."+tier, b+"."+tier
            p, q = position(left), position(right)
            dx, dy = -q[0]-p[0], -q[1]-p[1]
            gap = math.hypot(dx, dy)
            x, y = xy(p)
            out += [mark("ring", (x, y), TEAM["ember"], left, 1, p),
                    mark("tower", xy(q, -1), TEAM["azure"], right, .8, q)]
            tx, ty = x+28, y-8
            if lane == "bottom":
                tx, ty = x+(-30 if i else 24), y-72
            out += [text(tx, ty, tier.upper(), 13, MUTED, 650, spacing=1.4),
                    text(tx, ty+23, lane.title(), 16, TEAM["ember"], 650),
                    text(tx, ty+44, opposite.title(), 16, TEAM["azure"], 650)]

            top = 219 + (2*row+i)*101
            out += [line(804, top, 1476, top, "#436474" if not i else "#294450"),
                    f"<g><title>Rotated Azure minus Ember   •   X {dx:+.3f} cm   Y {dy:+.3f} cm</title>",
                    text(1474, top+55, f"{gap:.1f} cm", 17, GOLD if gap else PAPER, 600, "end"), "</g>"]
            for j, key in enumerate((left, right)):
                team, name, _ = key.split(".")
                t = transform(key)
                yaw = t["rotationDeg"][1]
                scale = " × ".join(f"{v:.4f}" for v in t["scale"])
                pos = ", ".join(f"{v:.2f}" for v in position(key))
                y = top+37+37*j
                out += [f'<g><title>{escape(key)}   •   {pos} cm   •   XYZ scale {t["scale"]}</title>',
                        f'<rect x="802" y="{y-24}" width="566" height="35" fill="transparent"/>',
                        text(806, y, f"{name.title()}   /   {tier}", 17, TEAM[team], 600),
                        text(1090, y, f"{yaw:+g}°" if yaw else "0°", 17, GOLD if yaw else MUTED, 600, "end"),
                        text(1136, y, scale), "</g>"]

        # Show the two spans separately so an inner tower edit remains visible.
        x = 40+494*row
        out += [line(x, 911, x+470, 911, "#42606c"),
                text(x+246, 943, lane.title(), 16, TEAM["ember"], 650, "end"),
                text(x+352, 943, opposite.title(), 16, TEAM["azure"], 650, "end"),
                text(x+457, 943, "Difference", 15, MUTED, 600, "end")]
        for j, label in enumerate(("Gate to inner", "Inner to outer")):
            spans = []
            for key in (a, b):
                end = position(key+".outer") if j else doc["gates"][key]["centerCm"]
                spans.append(distance(position(key+".inner"), end))
            delta = spans[1]-spans[0]
            y = 984+38*j
            out += [text(x, y, label, 16, MUTED),
                    text(x+246, y, f"{spans[0]/100:.2f} m", 17, PAPER, 600, "end"),
                    text(x+352, y, f"{spans[1]/100:.2f} m", 17, PAPER, 600, "end"),
                    text(x+457, y, f"{delta:+.1f} cm" if delta else "0 cm", 16, GOLD if delta else MUTED, 600, "end")]

    out += [line(40, 1056, 1500, 1056),
            text(40, 1098, "Yaw offsets turn the artwork relative to the lane. Positive turns are clockwise. "
                 "The game determines facing from the lane route.", 17),
            text(40, 1135, "Rings and icons mark centers. Dashed lines connect Ember positions for measurement. "
                 "Verify paths, attack coverage and silhouettes in play.", 16, MUTED)]
    return "\n".join([*out, "</svg>", ""])


def lanes(doc, shops):
    """Compare range in plan and on three straightened routes at one common scale."""
    report = lane_coverage(doc, shops)
    zoom = .021
    radius = report["towerRangeCm"] * zoom
    track_scale = 580 / max(row["lengthCm"] for row in report["lanes"].values())

    def xy(p):
        return 422 + p[1]*zoom, 501 - p[0]*zoom

    def diamond(x, y):
        return f'<path d="M{x-7} {y}l7 7 7-7-7-7Z" fill="{GOLD}" stroke="{INK}" stroke-width="2"/>'

    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="1060" viewBox="0 0 1540 1060" '
           'font-family="Segoe UI, Arial, sans-serif" stroke-linecap="round" stroke-linejoin="round">',
           '<title>Ember Coast • Lane coverage</title><defs>', SYMBOLS, '</defs>',
           '<style>.detail{opacity:0;pointer-events:none}.post:focus{outline:none}'
           '.post:is(:hover,:focus) .detail{opacity:1}'
           'svg:has(.post:hover) .post:focus:not(:hover) .detail{opacity:0}</style>',
           '<rect width="1540" height="1060" fill="#0a151e"/>',
           text(40, 39, "EMBER COAST    /    ASHLAR", 14, GOLD, 700, spacing=2),
           text(39, 87, "Return to tower range", 36, weight=700),
           text(1500, 42, f"REV. {doc['revision']:02}", 17, MUTED, 600, "end"),
           text(1500, 85, f"From each lane midpoint along the road at {report['speedCmPerSecond']} cm/s",
                19, PAPER, 500, "end"),
           '<rect x="40" y="120" width="764" height="764" rx="14" fill="#102631"/>']
    for n in range(-3, 4):
        x, y = xy([n*5000]*2)
        out += [line(x, 140, x, 864, "#203f4e"), line(60, y, 784, y, "#203f4e")]
    out += [line(72, 149, 72+5000*zoom, 149, PAPER, 2), text(190, 154, "50 m", 15),
            text(770, 154, "AZURE", 15, TEAM["azure"], 700, "end", 2),
            text(71, 855, "EMBER", 15, TEAM["ember"], 700, spacing=2),
            f'<circle cx="336" cy="850" r="8" fill="none" stroke="{CAMP}" stroke-width="2"/>',
            text(354, 855, "Tidepost offer radius", 15, MUTED),
            diamond(858, 143), text(879, 149, "Lane midpoint", 16),
            line(1048, 143, 1077, 143, LEAF, 6), text(1092, 149, "Between outer ranges", 16),
            mark("tower", (1324, 143), GOLD), text(1345, 149, "Tower coverage", 16)]
    posts = []
    for i, (lane, row) in enumerate(report["lanes"].items()):
        y = 177 + i*242
        route = row["routeXYCm"]
        length = row["lengthCm"]

        def along(s):
            return 1168 + (s-length/2)*track_scale

        points = " ".join(f"{x:.2f},{v:.2f}" for x, v in map(xy, route))
        out += [f'<polyline points="{points}" fill="none" stroke="#617d89" stroke-width="5"/>',
                f'<rect x="836" y="{y}" width="664" height="222" rx="14" fill="#102631"/>',
                text(865, y+40, lane.title(), 24, weight=700),
                text(1471, y+40, f"{length/100:.1f} m gate to gate", 16, MUTED, 500, "end"),
                line(along(0), y+89, along(length), y+89, "#617d89", 5)]
        # Trace the open stretch through any intervening bends.
        left, right = [row["towers"][f"{team}.{lane}.outer"] for team in TEAM]
        a, b = left["entryStationCm"], right["entryStationCm"]
        if b > a:
            bends = [p for p in route[1:-1] if a < lane_projection(route, p)[1] < b]
            line_points = [left["entryXYCm"], *bends, right["entryXYCm"]]
            coords = " ".join(f"{x:.2f},{v:.2f}" for x, v in map(xy, line_points))
            out += [f'<polyline points="{coords}" fill="none" stroke="{LEAF}" stroke-width="5"/>',
                    line(along(a), y+89, along(b), y+89, LEAF, 6)]
        out += [diamond(*xy(row["midpointXYCm"])), diamond(1168, y+89),
                text(1168, y+145, f"{row['outerGapCm']/100:.2f} m", 19, LEAF, 700, "middle"),
                text(1168, y+168, "Between ranges", 14, MUTED, 500, "middle")]
        for team, end, anchor, x in (("ember", 0, "start", 865), ("azure", -1, "end", 1471)):
            color = TEAM[team]
            secs = row["retreatSeconds"][team]
            role = ""
            if lane != "mid":
                safe_lane = "bottom" if team == "ember" else "top"
                role = " · Safe lane" if lane == safe_lane else " · Offlane"
            out += [mark("gate", xy(route[end]), color, f"{team}.{lane} gate", 1.75),
                    text(x, y+146, f"{secs:.2f} s", 25, color, 700, anchor),
                    text(x, y+168, team.title()+role, 15, PAPER, 600, anchor)]
        caption = "Times end at the first edge of your outer tower’s range."
        if "shop" in row:
            shop = row["shop"]
            sx, sy = xy(shop["centerXYCm"])
            gap = min(shop["outerRangeGapsCm"].values())
            caption = f"Tidepost to nearest outer range   {gap/100:+.2f} m   •   Direct edge gap"
            out.append(f'<circle cx="{sx}" cy="{sy}" r="{shop["radiusCm"]*zoom}" fill="none" '
                       f'stroke="{CAMP}" stroke-width="2"><title>{shop["id"]} offer radius</title></circle>')
        out.append(text(1168, y+204, caption, 15, MUTED, 500, "middle"))
        for key, t in row["towers"].items():
            color = TEAM[key.split(".")[0]]
            x, v = xy(t["centerXYCm"])
            ex, ey = xy(t["entryXYCm"])
            u = along(t["stationCm"])
            angle = math.radians(t["facingDeg"])
            turn = round(t["turnToEntryDeg"], 2)
            alignment = f"Turn to entry {turn:+.2f}°" if turn else "Faces entry"
            label = (f"{key}    •    {t['offsetCm']/100:.2f} m off lane    •    Facing {t['facingDeg']:.2f}°"
                     f"    •    {alignment}"
                     f"    •    Entry XY ({t['entryXYCm'][0]:.1f}, {t['entryXYCm'][1]:.1f}) cm")
            posts += [f'<g class="post" tabindex="0" aria-label="{escape(label)}"><title>{escape(label)}</title>',
                      f'<circle cx="{x}" cy="{v}" r="{radius}" fill="{color}" fill-opacity=".12" stroke="{color}"/>',
                      line(x, v, x+radius*math.sin(angle), v-radius*math.cos(angle), color, 2.5),
                      mark("tower", (x, v), color, size=1.35)]
            for lo, hi in t["spansCm"]:
                posts.append(f'<rect x="{along(lo)}" y="{y+82}" width="{(hi-lo)*track_scale}" height="14" '
                             f'rx="3" fill="{color}"/>')
            posts += [mark("tower", (u, y+67), color), '<g class="detail" aria-hidden="true">',
                      f'<circle cx="{x}" cy="{v}" r="{radius}" fill="none" stroke="{GOLD}" stroke-width="3"/>',
                      f'<circle cx="{ex}" cy="{ey}" r="5" fill="{GOLD}" stroke="{INK}"/>',
                      f'<circle cx="{u}" cy="{y+67}" r="13" fill="none" stroke="{GOLD}" stroke-width="2"/>',
                      text(40, 964, label, 18, GOLD, 600), '</g></g>']
    out += posts + [text(40, 924, "Hover or tab through the towers. A short spoke shows the facing. The gold dot marks where an enemy following the road enters range.", 17),
                    line(40, 985, 1500, 985),
                    text(40, 1024, f"Each tower covers {report['towerRangeCm']/100:g} m in XY. Times exclude terrain, blockers and combat. Check sight, targeting and wave position in play.", 16, MUTED),
                    '</svg>', '']
    return "\n".join(out)


def instance_point(component, local):
    """Transform an instance pivot by its captured world component, including tilted parents."""
    pitch, yaw, roll = component["rotationDeg"]
    x, y, z = (a*b for a, b in zip(local, component["scale"]))
    p, r = math.radians(pitch), math.radians(roll)
    y, z = y*math.cos(r)+z*math.sin(r), z*math.cos(r)-y*math.sin(r)
    x, z = x*math.cos(p)-z*math.sin(p), z*math.cos(p)+x*math.sin(p)
    return world(component["positionCm"], yaw, (x, y, z))


def guardian(doc, actors):
    """Plot the Millrace survey in world XY. All markers refer to pivots."""
    origin = doc["objects"]["river.guardian"]["transform"]["positionCm"]
    cx, cy, zoom = 500, 590, .086
    radius = 5000

    def distance(p):
        return math.dist(p[:2], origin[:2])

    def xy(p):
        return cx + (p[1]-origin[1])*zoom, cy - (p[0]-origin[0])*zoom

    props = [(key, obj["transform"]["positionCm"], obj["asset"].split(".")[-1])
             for key, obj in sorted(doc["environment"]["props"].items())
             if distance(obj["transform"]["positionCm"]) <= radius]
    height = 1180 + 36*max(0, len(props)-14)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="{height}" viewBox="0 0 1540 {height}" '
           'font-family="Segoe UI, Arial, sans-serif" stroke-linecap="round" stroke-linejoin="round">',
           '<title>Ember Coast • Guardian lair and Millrace</title>',
           '<style>.spot {color:#f4f3e9} .halo {pointer-events:none} .spot:hover,.spot:focus {color:#ffd77e} '
           '.spot:hover .halo,.spot:focus .halo {opacity:1}</style>',
           '<defs>', SYMBOLS,
           '<circle id="leaf" r="2.7" fill="currentColor"/>',
           '<circle id="canopy" r="5" fill="#102b31" stroke="currentColor" stroke-width="2"/>',
           '<rect id="rock" x="-3.7" y="-3.7" width="7.4" height="7.4" fill="currentColor" rx="1"/>',
           '<path id="sluice" d="M-8 -5L3 -8L9 -2L7 6L-3 8L-9 2Z" fill="currentColor" stroke="#081621" stroke-width="2"/>',
           '<path id="seam" d="M-8 0Q-4 -7 0 0T8 0" fill="none" stroke="currentColor" stroke-width="3"/>',
           '<path id="spill" d="M0 -11L11 0L0 11L-11 0Z" fill="#0b202b" stroke="currentColor" stroke-width="3"/>',
           '<g id="wheel" stroke="currentColor"><circle r="14" fill="#0b202b" stroke-width="3"/>'
           '<path d="M-14 0H14M0 -14V14M-10 -10L10 10M10 -10L-10 10" stroke-width="1.8"/>'
           '<circle r="4" fill="currentColor"/></g>',
           '</defs>', f'<rect width="1540" height="{height}" fill="#0a151e"/>',
           text(40, 40, "EMBER COAST    /    ASHLAR", 14, GOLD, 700, spacing=2),
           text(39, 85, "Guardian lair", 36, weight=700),
           text(1500, 50, f"REV. {doc['revision']:02}", 17, MUTED, 600, "end"),
           text(1500, 86, "Millrace   /   Hover for IDs and world coordinates in cm.", 17, PAPER, 500, "end"),
           '<rect x="40" y="125" width="920" height="930" rx="14" fill="#0f202c"/>',
           f'<circle cx="{cx}" cy="{cy}" r="{zoom*radius}" fill="#10303a"/>',
           text(68, 165, "+X up   /   +Y right", 16, weight=600),
           text(68, 192, "10 m grid", 15, MUTED), text(932, 165, "50 m survey", 16, PAPER, 600, "end")]
    for tick in range(-4, 5):
        shift = tick*1000*zoom
        span = math.sqrt((zoom*radius)**2 - shift**2)
        ink = "#45636c" if not tick else "#1e424b"
        out += [line(cx+shift, cy-span, cx+shift, cy+span, ink),
                line(cx-span, cy+shift, cx+span, cy+shift, ink)]

    # Captured component positions are already in world space. Only instances need composition.
    colors = {"leaf": "#5fae91", "canopy": "#84d99d", "rock": "#8397a4", "sluice": "#efb779",
              "seam": "#72e4fa", "wheel": GOLD, "spill": "#ffae8b", "tree": LEAF}
    groups = {kind: [] for kind in colors}
    sites = {}
    for key, actor in sorted(actors.items()):
        for c in actor["components"]:
            mesh = c["mesh"].split(".")[-1]
            if "instances" in c:
                if mesh.startswith(("SM_FracturedOutcrop", "SM_BuriedSandstone", "Rock_", "SM_LaneBorderStones")):
                    kind = "rock"
                elif mesh in ("SM_HornbeamWhole", "SM_FirWhole"):
                    kind = "canopy"
                elif mesh in ("SM_RiverReeds_V6", "SM_BrookLily", "Grass", "Bush", "SM_ShieldFern",
                              "SM_HartsTongue", "SM_IvoryMeadow", "SM_DenTussock", "SM_VergeMeadow"):
                    kind = "leaf"
                else:
                    continue
                for slot, t in sorted(c["instances"].items()):
                    p = instance_point(c, t["positionCm"])
                    if distance(p) <= radius:
                        groups[kind].append((f"{key}.{c['name']}.{slot}   •   {mesh}", p))
            elif distance(c["positionCm"]) <= radius:
                kind = {"SM_ElderSpillway": "spill", "SM_MillwheelTimber": "wheel",
                        "SM_CurrentSeams": "seam", "SM_SchistSluice_A": "sluice", "SM_SchistSluice_B": "sluice"}.get(mesh)
                if kind:
                    groups[kind].append((key+"   •   "+actor["label"], c["positionCm"]))
                if mesh in ("SM_MillwheelTimber", "SM_ElderSpillway", "SM_SunkenSlate", "SM_BossBasin_V7"):
                    sites[mesh] = (key, c["positionCm"])
    for key, obj in sorted(doc["objects"].items()):
        p = obj["transform"]["positionCm"]
        if obj["script"] == "tree.break" and distance(p) <= radius:
            groups["tree"].append((key, p))
    for kind, items in groups.items():
        for label, pos in items:
            out.append(mark(kind, xy(pos), colors[kind], label, 1.35 if kind == "tree" else 1, pos))
    out += [mark("guardian", (cx, cy), GOLD, "river.guardian", 1.25, origin),
            text(cx, cy+52, "river.guardian", 17, PAPER, 650, "middle"),
            line(72, 1010, 72+1000*zoom, 1010, PAPER, 3), text(170, 1016, "10 m", 16)]

    def coords(p, y, color=PAPER):
        for x, n in zip((1292, 1383, 1475), p):
            out.append(text(x, y, f"{n:.1f}", 15, color, 550, "end"))

    out += [f'<rect x="980" y="125" width="520" height="{height-250}" rx="14" fill="#102631"/>',
            text(1004, 165, "World pivots", 22, weight=700),
            text(1475, 165, "cm", 16, MUTED, 500, "end")]
    for x, axis in zip((1292, 1383, 1475), "XYZ"):
        out.append(text(x, 202, axis, 14, MUTED, 650, "end"))
    out.append(text(1005, 234, "river.guardian", 17, GOLD, 650))
    coords(origin, 234)
    for i, (mesh, name) in enumerate((("SM_SunkenSlate", "Submerged shelf"), ("SM_BossBasin_V7", "Cobble basin"),
                                      ("SM_MillwheelTimber", "Water wheel"), ("SM_ElderSpillway", "Broken spillway"))):
        key, p = sites[mesh]
        y = 267+33*i
        out += [f'<g><title>{escape(key)}   •   {mesh}</title>', text(1005, y, name, 16, MUTED)]
        coords(p, y)
        out.append("</g>")
    out += [line(1004, 393, 1476, 393), text(1004, 432, "Editable props", 21, weight=700),
            text(1475, 432, len(props), 18, GOLD, 650, "end")]

    # Keep the cross at the exact pivot. Move its numbered callout into free space.
    busy = [xy(p) for _, p, _ in props]
    busy += [xy(p) for kind in ("wheel", "spill", "sluice", "seam", "canopy", "tree") for _, p in groups[kind]]

    def callout(x, y):
        angle = math.atan2(y-cy, x-cx)
        for r in (26, 43, 61, 80):
            for j in range(12):
                a = angle+j*math.pi/6
                u, v = x+r*math.cos(a), y+r*math.sin(a)
                if not 40 < math.hypot(u-cx, v-cy) < zoom*radius or (abs(u-cx) < 75 and 26 < v-cy < 70):
                    continue
                if all(math.hypot(u-s, v-t) >= 25 for s, t in busy):
                    return u, v
        return None

    for i, (key, p, mesh) in enumerate(props, 1):
        x, y = xy(p)
        label = callout(x, y)
        row = 442+36*i
        coords_cm = ", ".join(f"{v:.2f}" for v in p)
        title = f"{key}   •   {mesh}   •   {coords_cm} cm   •   {distance(p)/100:.2f} m from Guardian in XY"
        short = key if len(key) <= 28 else key[:17]+"…"+key[-10:]
        out += [f'<g class="spot" tabindex="0"><title>{escape(title)}</title>',
                f'<rect x="994" y="{row-23}" width="493" height="34" fill="transparent"/>',
                text(1025, row, i, 14, GOLD, 700, "end"), text(1036, row, short, 14, "currentColor", 600)]
        coords(p, row, "currentColor")
        if label:
            u, v = label
            busy.append(label)
            out += [line(x, y, u, v, "currentColor", 1.3),
                    f'<circle cx="{u:.2f}" cy="{v:.2f}" r="11" fill="currentColor"/>',
                    text(u, v+4, i, 12 if i < 100 else 9, INK, 700, "middle")]
        out += [f'<g transform="translate({x:.3f} {y:.3f})"><circle class="halo" r="16" opacity="0" '
                'stroke="currentColor" stroke-width="2" fill="none"/>',
                '<path d="M-5 0H5 M0 -5V5" stroke="#06141e" stroke-width="4.8"/>',
                '<path d="M-5 0H5 M0 -5V5" stroke="currentColor" stroke-width="2.3"/></g></g>']

    nearest = sorted((distance(c["positionCm"]), c["id"]) for c in doc["camps"])[:2]
    out += [line(1004, height-213, 1476, height-213),
            text(1004, height-183, "Closest camp anchors in XY", 15, MUTED, 600)]
    for i, (cm, name) in enumerate(nearest):
        out.append(text(1004+245*i, height-150, f"{name.title()}   {cm/100:.2f} m", 17, CAMP, 600))
    for x, kind, label in ((51, "leaf", "Foliage"), (220, "canopy", "Tree art"), (388, "rock", "Rock"),
                           (543, "tree", "Breakable tree"), (751, "sluice", "Sluice"), (905, "seam", "Seam"),
                           (1065, "wheel", "Wheel"), (1228, "spill", "Spillway")):
        out += [mark(kind, (x, height-80), colors[kind], size=1.6 if kind in ("leaf", "rock") else 1),
                text(x+23, height-74, f"{label}   {len(groups[kind])}")]
    out.append(text(40, height-30, "Crosses mark editable pivots. The survey edge only limits this view. "
                    "Verify mesh extents, passability, vision and objective access in play.", 16, MUTED))
    return "\n".join([*out, "</svg>", ""])


def canopy_instances(actors):
    """Use captured component slots, independent of instance order in a running game."""
    for actor, record in actors.items():
        for c in record["components"]:
            mesh = c["mesh"].split(".")[-1]
            if c["collision"] != "NO_COLLISION" or mesh not in (
                    "SM_HornbeamWhole", "SM_FirWhole", "Oak_Tripo", "Pine_Trellis"):
                continue
            for slot, t in c.get("instances", {}).items():
                yield f"{actor}.{c['name']}.{slot}", c, t, instance_point(c, t["positionCm"])


def canopy_report(doc, actors, query):
    """Find the nearest same-mesh pivot to a half-turn about world Z."""
    items = {key: (c, t, p) for key, c, t, p in canopy_instances(actors)}
    if query not in items:
        raise ValueError("Unknown canopy. Use a full ID such as Actor_30.HierarchicalInstancedStaticMesh.i00122.")
    component, _, (x, y, z) = items[query]
    target = (-x, -y, z)
    peer = min(((math.dist(target, p), key) for key, (c, _, p) in items.items()
                if key != query and c["mesh"] == component["mesh"]), default=None)
    trees = {k: v for k, v in doc["objects"].items() if v["script"] == "tree.break"}
    lines = [f"{component['mesh'].split('.')[-1]} | NO_COLLISION | XYZ in cm, pitch/yaw/roll in degrees"]

    def vector(v):
        return "(" + ", ".join(f"{n:z.5f}" for n in v) + ")"

    def describe(key):
        c, t, p = items[key]
        lines.extend([f"\n{key}", f"  Local  {t['positionCm']}  rotation {t['rotationDeg']}  scale {t['scale']}",
                      f"  World  {vector(p)}"])
        nearby = sorted((math.dist(p[:2], v["transform"]["positionCm"][:2]), k) for k, v in trees.items())
        for cm, k in nearby[:2]:
            lines.append(f"  Breakable  {cm:9.2f} cm XY  {k} / {trees[k]['actor']}")
        upright = all(v["rotationDeg"][0] == v["rotationDeg"][2] == 0 for v in (c, t))
        yaw = c["rotationDeg"][1] + t["rotationDeg"][1] if upright else None
        return yaw, [a*b for a, b in zip(c["scale"], t["scale"])]

    yaw, scale = describe(query)
    lines.append(f"\nHalf-turn target  {vector(target)}")
    if peer is None:
        lines.append("No other instance of this mesh.")
    else:
        distance, key = peer
        other_yaw, other_scale = describe(key)
        delta = [a-b for a, b in zip(items[key][2], target)]
        ds = [a-b for a, b in zip(other_scale, scale)]
        lines.append(f"\nNearest minus target  XYZ {vector(delta)}  scale {vector(ds)}")
        if yaw is None or other_yaw is None:
            lines.append("Tilted transform. Half-turn orientation unverified.")
        else:
            turn = math.remainder(other_yaw - yaw - 180, 360)
            # Drop transform roundoff before comparing inclusive limits.
            aligned = (round(distance, 9) <= .01 and round(abs(turn), 9) <= .001
                       and round(max(map(abs, ds)), 9) <= .0001)
            lines.append(f"Offset {distance:.5f} cm  yaw {turn:+z.5f} deg  |  {'Aligned' if aligned else 'Different'}")
            lines.append("Tolerances  0.01 cm in 3D, 0.001 deg in yaw, 0.0001 per scale axis")
    lines.append("Captured pivots only. The game can hide scenery at startup. Check placement and sight lines in play.")
    return "\n".join(lines)


def nearby_trees(doc, actors, xy):
    """Find both kinds of tree from an arbitrary world point, without a scene ID."""
    if not math.isfinite(math.hypot(*xy)):
        raise ValueError("Use two finite world coordinates in cm.")
    trees = [(k, v["actor"], v["transform"]["positionCm"])
             for k, v in doc["objects"].items() if v["script"] == "tree.break"]
    canopy = [(k, c["mesh"].split(".")[-1], p) for k, c, _, p in canopy_instances(actors)]
    lines = [f"World XY ({xy[0]:z.2f}, {xy[1]:z.2f}) cm | Offsets from query to pivot"]
    for label, group in (("Breakable records (tree.break)", trees), ("Decorative pivots (NO_COLLISION)", canopy)):
        lines.append(f"\n{label}")
        nearest = sorted((math.dist(xy, p[:2]), k, name, p) for k, name, p in group)[:2]
        if not nearest:
            lines.append("  None")
        for cm, key, name, p in nearest:
            dx, dy = p[0] - xy[0], p[1] - xy[1]
            lines.append(f"  {cm:9.2f} cm XY  dX {dx:+z.2f}  dY {dy:+z.2f}  {key} / {name}")
    lines.append("\nCheck visible crowns, movement clearance and tree availability in play.")
    return "\n".join(lines)


def tree_bound(key, obj, actors):
    # Rounded out from the largest horizontal vertex distance of each v47
    # collision hull at unit scale. The visible canopy and click disk differ.
    limits = {"Pine_Trellis": 405, "Oak_Tripo": 471}
    parts = actors[obj["actor"]]["components"]
    blockers = [p for p in parts if p["collision"] != "NO_COLLISION"]
    tf = obj["transform"]
    scale, sy, sz = tf["scale"]
    pitch, _, roll = tf["rotationDeg"]
    if (len(blockers) != 1 or blockers[0]["name"] != "Crown"
            or blockers[0]["collision"] != "QUERY_AND_PHYSICS"
            or not (scale == sy == sz and scale > 0) or pitch or roll):
        raise ValueError(f"{key} needs a new tree collision measurement.")
    part = blockers[0]
    mesh = part["mesh"].split(".")[-1]
    if mesh not in limits or any(part.get(k, tf[k]) != tf[k] for k in tf):
        raise ValueError(f"{key} has an unsupported tree proxy or transform.")
    return limits[mesh] * scale


def tree_pass(doc, actors, start, end, radius=HERO_RADIUS_CM, felled=()):
    """Flag possible contacts with standing trees along a straight XY sweep."""
    if len(start) != 2 or len(end) != 2 or not math.isfinite(math.dist(start, end)):
        raise ValueError("Use two finite world XY points in cm.")
    if not math.isfinite(radius) or radius < 0:
        raise ValueError("Use a finite nonnegative body radius in cm.")
    length = math.dist(start, end)
    trees = {k: obj for k, obj in doc["objects"].items() if obj["script"] == "tree.break"}
    removed = set(felled)
    if removed - trees.keys():
        raise ValueError("Unknown breakable tree ID. Use an ID such as tree.012.")

    checks = []
    for key in sorted(trees.keys() - removed):
        obj = trees[key]
        bound = tree_bound(key, obj, actors) + radius
        center = obj["transform"]["positionCm"][:2]
        spans = coverage_intervals((start, end), center, bound)
        if spans:
            lo, hi = spans[0]
            if length:
                unit = [(b-a)/length for a, b in zip(start, end)]
                along = sum((c-a)*d for a, c, d in zip(start, center, unit))
                foot = [a + min(length, max(0, along))*d for a, d in zip(start, unit)]
            else:
                foot = start
            closest = math.dist(foot, center)
            checks.append(dict(tree=key, fromCm=lo, toCm=hi, closestCm=closest, marginCm=closest-bound))
    checks.sort(key=lambda row: (row["fromCm"], row["toCm"], row["tree"]))
    return {"distanceCm": length, "bodyRadiusCm": radius, "felled": sorted(removed), "checks": checks,
            "scope": "Conservative tree bounds only. Test actual collisions and paths in play."}


def tree_report(doc, actors, homes, query):
    """Compare authored tree approaches, matching opposite pivots in XY only."""
    trees = {k: v for k, v in doc["objects"].items() if v["script"] == "tree.break"}
    selected = next((k for k, v in trees.items() if query in (k, v["actor"])), None)
    if selected is None:
        raise ValueError("Unknown tree. Use a tree.break ID or actor name, e.g. tree.001 or ArenaTree_1.")
    points = {k: v["transform"]["positionCm"] for k, v in trees.items()}
    by_xy = {(x, y): k for k, (x, y, _) in points.items()}
    if len(by_xy) != len(points):
        raise ValueError("Duplicate tree XY positions. Check the captured actors before pairing.")
    peers = {k: by_xy[-x, -y] for (x, y), k in by_xy.items() if (x or y) and (-x, -y) in by_xy}
    unpaired = sorted(points.keys() - peers.keys())
    scenery = {f"{key} ({c['mesh'].split('.')[-1]})": p for key, c, _, p in canopy_instances(actors)}
    camps = {c["id"]: c["positionCm"] for c in doc["camps"]}
    slots = {k: v["positionCm"] for k, v in homes["poses"].items()}
    props = {k: v["transform"]["positionCm"] for k, v in doc["environment"]["props"].items()}

    def xyz(p):
        return f"({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f})"

    lines = [f"{len(points)} tree.break records | {len(peers)//2} XY half-turn pairs | "
             f"Unpaired {', '.join(unpaired) or 'none'}",
             f"{len(scenery)} captured NO_COLLISION tree instances | XY distances and XYZ positions in cm"]
    for key in (selected, peers[selected]) if selected in peers else (selected,):
        origin = points[key]
        lines.append(f"\n{key} / {trees[key]['actor']}  {xyz(origin)}")
        parts = actors[trees[key]["actor"]]["components"]
        for part in parts:
            mesh = part["mesh"].split(".")[-1]
            if mesh in ("SM_HornbeamCrown", "SM_FirCrown"):
                lines.append(f"  Crown art  {mesh}")
        for label, group, count in (("Tree", points, 2), ("Scenery", scenery, 2), ("Prop", props, 1),
                                    ("Camp", camps, 1), ("Slot home", slots, 1)):
            nearest = sorted((math.dist(origin[:2], p[:2]), name) for name, p in group.items()
                             if group is not points or name != key)[:count]
            for cm, name in nearest:
                lines.append(f"  {label:<9} {cm:8.2f}  {xyz(group[name]):>31}  {name}")
    lines.append("\nPivots only. Check visibility, selection and movement before and after felling in play.")
    return "\n".join(lines)


def package_report(doc, actors, catalog, package):
    """Trace exact references in the two map documents. Never open a package path."""
    if package not in catalog["packages"]:
        raise ValueError("Unknown package. Use an exact key from packages in assets.json.")
    source = catalog["packages"][package]
    files = {}
    by_key = {}
    for key, asset in catalog["assets"].items():
        if asset.get("package") == package:
            name = asset["file"]
            files[name] = by_key[key] = {
                "key": key, "sha256": source["files"][name], "mapPaths": [], "sceneBindings": []
            }

    def visit(value, path):
        if isinstance(value, (dict, list)):
            items = value.items() if isinstance(value, dict) else enumerate(value)
            for part, child in items:
                visit(child, [*path, part])
        elif isinstance(value, str) and value in by_key:
            by_key[value]["mapPaths"].append(path)

    visit(doc, [])
    components = mesh_placements = slots = 0
    for actor, row in actors.items():
        for part in row["components"]:
            mesh = part["mesh"]
            materials = part["materials"]
            if mesh not in by_key and not any(key in by_key for key in materials):
                continue
            components += 1
            count = len(part["instances"]) if "instances" in part else 1
            binding = {"actor": actor, "component": part["name"], "placements": count}
            if mesh in by_key:
                by_key[mesh]["sceneBindings"].append({**binding, "role": "mesh"})
                mesh_placements += count
            for slot, key in enumerate(materials):
                if key in by_key:
                    by_key[key]["sceneBindings"].append({**binding, "role": "material", "slot": slot})
                    slots += 1

    return {
        "mapId": doc["mapId"], "revision": doc["revision"], "package": package, "cid": source["cid"],
        "directMapReferences": sum(len(f["mapPaths"]) for f in files.values()),
        "capturedComponents": components, "capturedMeshPlacements": mesh_placements,
        "capturedMaterialSlots": slots, "files": files,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("output", nargs="?", type=Path, help="New or empty directory outside the map repository")
    mode.add_argument("--check-homes", type=Path, metavar="FILE", help="Check observed world poses without writing files")
    mode.add_argument("--check-camp-pairs", action="store_true",
                      help="Compare opposite camp formations without writing files")
    mode.add_argument("--inspect-tree", metavar="ID", help="Inspect a tree and its opposite without writing files")
    mode.add_argument("--inspect-canopy", metavar="ID", help="Inspect a captured tree instance by full scene ID")
    mode.add_argument("--trees-near", nargs=2, type=float, metavar=("X", "Y"),
                      help="Find nearby breakable and decorative tree pivots in world XY cm")
    mode.add_argument("--tree-pass", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"),
                      help="Check a straight XY route against standing tree bounds in cm")
    parser.add_argument("--body-radius", type=float, metavar="CM", help="Tree pass body radius (default 34 cm)")
    parser.add_argument("--felled", action="append", metavar="ID", help="Exclude a cut tree from --tree-pass (repeatable)")
    mode.add_argument("--inspect-package", metavar="KEY", help="Print direct map and scene references as JSON")
    mode.add_argument("--shop-at", nargs=3, type=float, metavar=("X", "Y", "Z"),
                      help="Check Tidepost offers at a world position in cm")
    mode.add_argument("--shop-pass", nargs=6, type=float, metavar=("X0", "Y0", "Z0", "X1", "Y1", "Z1"),
                      help="Time Tidepost offers along a straight segment in world cm")
    mode.add_argument("--shop-access", action="store_true", help="Compare Tidepost approaches as JSON")
    mode.add_argument("--lane-coverage", action="store_true", help="Measure tower range along the three lane routes")
    args = parser.parse_args()
    if args.tree_pass is None and (args.body_radius is not None or args.felled):
        parser.error("--body-radius and --felled require --tree-pass.")
    api = runpy.run_path(str(ROOT / "validate.py"))
    try:
        api["validate"](ROOT)
        doc = json.loads((ROOT / "ashlar/map.json").read_bytes())
        shops = api["load"](ROOT / "ashlar/shops.json")["shops"]
        if args.shop_at is not None:
            print(json.dumps(shop_at(doc, shops, args.shop_at), indent=2))
            return
        if args.shop_pass is not None:
            report = shop_pass(doc, shops, args.shop_pass[:3], args.shop_pass[3:])
            print(json.dumps(report, indent=2, allow_nan=False))
            return
        if args.shop_access:
            print(json.dumps(shop_access(doc, shops), indent=2))
            return
        if args.lane_coverage:
            print(json.dumps(lane_coverage(doc, shops), indent=2, allow_nan=False))
            return
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, RecursionError) as error:
        parser.error(f"Map validation failed. {error}")
    if args.check_camp_pairs:
        differences = camp_pair_differences(doc)
        if differences:
            parser.exit(1, "The map is valid. Camp pairs differ after a half-turn.\n" + "\n".join(differences) + "\n")
        print("Both camp pairs align after a half-turn. Check terrain, vision and balance in play.")
        return
    homes = camp_homes(doc)
    if args.check_homes:
        try:
            path = args.check_homes.resolve()
            if path.is_relative_to(ROOT):
                parser.error("Keep captured poses outside the map repository.")
            sample = api["load"](path)
            check_homes(homes, sample, api)
        except (OSError, RecursionError, ValueError) as error:
            parser.error(str(error))
        print(f"All {len(homes['poses'])} {sample['phase']} poses are within 1 cm and 1 degree of home.")
        return

    actors = json.loads((ROOT / "ashlar/scene.json").read_bytes())["actors"]
    if args.tree_pass is not None:
        try:
            size = HERO_RADIUS_CM if args.body_radius is None else args.body_radius
            report = tree_pass(doc, actors, args.tree_pass[:2], args.tree_pass[2:], size, args.felled or ())
            print(json.dumps(report, indent=2, allow_nan=False))
        except (ValueError, OverflowError) as error:
            parser.error(str(error))
        return
    if args.inspect_package is not None:
        try:
            catalog = api["load"](ROOT / "assets.json")
            report = package_report(doc, actors, catalog, args.inspect_package)
        except (OSError, ValueError, RecursionError) as error:
            parser.error(str(error))
        print(json.dumps(report, indent=2, sort_keys=True))
        return
    if args.inspect_tree is not None or args.inspect_canopy is not None or args.trees_near is not None:
        try:
            if args.trees_near is not None:
                print(nearby_trees(doc, actors, args.trees_near))
            elif args.inspect_canopy is not None:
                print(canopy_report(doc, actors, args.inspect_canopy))
            else:
                print(tree_report(doc, actors, homes, args.inspect_tree))
        except ValueError as error:
            parser.error(str(error))
        return

    dest = args.output.resolve()
    if dest.is_relative_to(ROOT) or (dest.exists() and (not dest.is_dir() or any(dest.iterdir()))):
        parser.error("Choose a new or empty directory outside the map repository.")
    images = {"ashlar": render(doc, shops), "crossing": crossing(doc, actors),
              "sides": sides(doc, actors, shops), "camps": clearings(doc, actors), "bases": bases(doc, api),
              "towers": towers(doc), "lanes": lanes(doc, shops), "guardian": guardian(doc, actors)}
    dest.mkdir(parents=True, exist_ok=True)
    for name, image in images.items():
        path = dest / (name + ".svg")
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(image)
        print(path)
    path = dest / "camp-homes.json"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(homes, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(path)


if __name__ == "__main__":
    main()
