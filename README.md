# Ember Coast | Ashlar

> [!IMPORTANT]
> **This repository is public. Never commit or push credentials.** Keep passwords, access tokens, private keys, webhook URLs and local configuration out of every commit. Use dummy values in examples. Check screenshots, logs, issues and pull requests before sharing them.

Ashlar is the only playable map in development. Improve it in place for both factions. The menu is a separate presentation scene. Historical layouts remain in Git for recovery.

Edit the world here. AreBelong adopts one reviewed Git commit for practice, Windows and the dedicated server. A newer map commit does not change a running match.

## Quick start

Use Python 3.11 or later. No Unreal installation, IPFS gateway or account is needed for layout review.

```sh
python -I -B validate.py
python -I -B preview.py ../map-preview
```

Open the generated SVGs in a browser. Use a new output directory for repeat previews.

- `ashlar.svg` shows the whole battlefield, camp formations, three open fords and four ward peaks. Hover over a gold chevron to read the peak's top center and radius.
- `crossing.svg` shows the mid ford, ward peak coordinates, prop centers and all four copies of each river shelf. Shelf circles represent input sizes. Unreal samples the ground and generates the actual silhouettes. The wider river view lists editable props within 40 m of center on each axis. Hover or focus a row to check its heading and the XY distance to the nearest captured canopy pivot. Use this spacing to plan camera checks. It does not measure visibility or collision.
- `sides.svg` compares both outer fords at the same scale. The green readout shows the XY distance from the ford center to the nearest edge of the Tidepost offer circle. A negative value puts the center inside the circle. White crosses mark editable props. Hover over a cross or focus its row to locate the pivot. The two lists show mesh, yaw and visual scale along X, Y and Z. Hover for the full transform. Dots and squares mark captured reed and shelf centers.
- `guardian.svg` shows the Millrace within 50 m of `river.guardian` in XY. Crosses mark editable prop pivots. Hover over a marker or focus its row to locate the prop. The survey includes captured wheel, sluice, stone and planting positions. Check mesh extents and access in play.
- `camps.svg` aligns all four formations to face up. Compare selection circles and slot headings with the leash and nearby scenery. The camp members follow their parent transform. Nearby scenery stays in world coordinates.
- `bases.svg` aligns both bases toward mid. Compare gate separation, seat spacing and distances between defenses using XY centers. Check each core against the midpoint between sanctuary and mid gate. Its circle shows collision independently of art scale. Hover over an opening for clearance on each side or the last column for outer tower coordinates.
- `towers.svg` rotates Azure half a turn over Ember to compare tower centers, spacing, visual scale and yaw offsets. Top pairs with bottom in this view. Opposing outer tower distances use the original positions on each named lane. Hover over a row for world coordinates or a gap for signed XY differences. Verify facing and attack coverage in play.
- `lanes.svg` follows all three roads between gates. Hover over a tower or tab to it to link its range circle to the straightened road and see where the enemy enters range.
- `camp-homes.json` gives the expected world position and facing for every camp slot.

Confirm terrain contact, visibility and paths in play.

## Before you contribute

Stage only the files you intend to share. Inspect `git diff --cached` before committing and `git log -p origin/main..HEAD` before pushing. Check every outgoing commit, including files deleted later. Keep private artwork, build output and machine-specific paths outside this checkout.

If a credential was exposed, revoke or rotate it immediately and alert the maintainers privately. Share the affected commit and path without repeating the secret. See [GitHub's guidance on exposed credentials](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

## What to edit

- [Ashlar](ashlar/map.json) is the only editable layout. Increment its revision once per proposed release. Keep object keys, slot IDs and actor bindings stable. No reformatting unrelated rows.
- Ashlar references [scene.json](ashlar/scene.json). This is a captured, read-only Unreal layer. It records existing level actors and their component transforms, meshes, material slots, collision modes and local foliage instances. Each instance has a stable slot within its captured component. Positions in the editable map take precedence over those in the baked layer. Re-exporting a level requires reviewing both the baked geometry and its navigation. Never regenerate the editable map from the level over an artist's changes.
- [The registry](assets.json) resolves the full Unreal asset key to a package and file. Look up the directory CID in packages, then use the file name within that directory. The hash is for the exact uncooked asset bytes. Each directory contains only the listed files, with their original basenames. The CID is local, not proof of public availability or redistribution rights. Engine primitives are built-ins. Procedural art such as the tower shell is generated by the game's native behavior, with catalog materials.
- Script IDs select behaviors reviewed and compiled into AreBelong. No remote scripts or executable downloads. All source assets, credentials, partner files, binaries and production configuration stay outside this repository.

### Trace a shared asset

Before proposing a mesh or material change, check where the map uses its package.
Run this command from the repository root with an exact key from `packages` in [assets.json](assets.json).

```sh
python -I -B preview.py --inspect-package AreBelongMOBA/MossOutcropV38
```

The command prints JSON without fetching assets or writing files. For example, the three captured outcrop components share one material across 145 mesh placements. Changing the finish can affect riverbanks and jungle camps together.

- Each file lists its registered SHA-256, Unreal key, editable `mapPaths` and captured `sceneBindings`. Follow each path from the root of `ashlar/map.json`. Strings are object keys and numbers are zero-based list indices.
- `capturedComponents` counts each matching component once per package. `capturedMeshPlacements` counts only meshes from that package. An ordinary mesh counts once and an empty instance group counts zero. `capturedMaterialSlots` counts each matching slot, including repeats. Avoid adding placement counts across material bindings.
- A file with no direct references can still be required by a material, native code or another asset. This report covers the two JSON documents only. Check the game before replacing or removing anything.

### Compare standalone scenery placements

Use `scenery.py --actors` to review a placement change for existing static scenery. Supply one or more mesh packages. For example, the Guardian's sluice stones and arched spillway come from two packages.

```sh
python -I -B scenery.py --actors AreBelongMOBA/MillraceV21 AreBelongMOBA/LowbankV274 --output ../bank.json
```

Keep only the actors you want to move in the generated `actors` table. Give each a complete world transform. Use absolute `positionCm` and `scale` in XYZ order and `rotationDeg` in pitch, yaw, roll order. Leave the capture identity untouched. Save the edited proposal outside the checkout and choose a new output path.

```sh
python -I -B scenery.py --plan ../bank.json --output ../bank-review.json
```

This version 2 review format covers untagged single-component static mesh actors with collision off, matching actor and component transforms, and no actor ID in the editable map. The mesh and ordered material slots stay fixed. The comparison includes their registered package records and both transforms. Apply a transform only once in a coordinated engine review. The actor and component describe the same world placement.

These files are for offline review. The game does not load them. Check ground contact, clearance, combat visibility and other uses of the actor before adoption. Preserve the original transform for rollback. Leave `scene.json` untouched.

### Compare standalone scenery replacements

Use `--replace-actors` for a version 3 review of mesh, material and world placement together. It uses the same actor eligibility rules as version 2 and requires a single material slot across all captured uses of each mesh.

```sh
python -I -B scenery.py --replace-actors AreBelongMOBA/SilverbrookV18 --output ../shelves.json
```

Keep only changed actor IDs in `actors`. Each row needs a full `mesh` key (`SM_`), one `material` key (`M_` or `MI_`) and a complete world `transform` with `positionCm`, `rotationDeg` and `scale` as above. Registered replacement meshes need a single slot in the capture. For new art, add only the referenced folders to `packages` with the registry's directory CID and file hashes. Leave the capture identity intact.

```sh
python -I -B scenery.py --plan ../shelves.json --output ../shelves-review.json
```

The comparison preserves actor IDs, component names and collision. Each `before` and `after` row contains the bindings and transform together. The plan includes package records for both states. Keep both files outside the checkout. The tool cannot inspect new mesh files. Verify the bytes and single material slot in Unreal before an engine trial.

### Compare road and water finishes

Create a version 4 proposal outside the checkout. Keep only the changed entries in `surfaces`. Each starts with the current [map override](#environment).

```sh
python -I -B scenery.py --surfaces --output ../finishes.json
```

Change `material` to a full `M_` asset key. Keep the surface name, actor, slot and capture identity intact. Existing materials follow the map's surface rules. To review new art privately, add the new folders to `packages` with their directory CIDs and file hashes. List any required textures as full `T_` keys in an optional `textures` array on the changed row. Textures may use separate folders. Every file in a proposed package needs a reference.

```sh
python -I -B scenery.py --plan ../finishes.json --output ../finishes-review.json
```

Compare `after` with `before`. Use `before` for rollback because the captured level can have an older default. The plan includes both sets of package records and lists any proposed texture dependencies separately from the map rows. This offline review leaves the map and its approved materials unchanged. Verify asset bytes, texture dependencies and the finish at gameplay zoom before coordinating adoption.

### Compare an instanced scenery replacement

Use [scenery.py](scenery.py) to prepare a reversible art review outside the checkout. It reads the validated capture and selects nonempty hierarchical instance groups with collision off, a static mesh and a single material slot.

```sh
python -I -B scenery.py --template AreBelongMOBA/MossOutcropV38 --output ../proposal.json
```

Edit the proposal. Keep only groups you intend to change. A new `mesh` or `material` affects the **whole group**. To adjust just one instance, keep those references and set `scales` to a table such as `{"i00002": [1.6, 1.7, 0.8]}`. Each row gives the absolute local XYZ scale for that captured index. Look up the original under the owner's named component in `ashlar/scene.json`. Positions and rotations stay fixed.

Use full Unreal keys for meshes (`SM_`) and materials (`M_` or `MI_`). For unregistered art, include a new folder under `packages` using the registry's CID and file hash format. Keep all proposals and plans outside the repository. Use a fresh output name each time.

```sh
python -I -B scenery.py --plan ../proposal.json --output ../comparison.json
```

The plan includes original and proposed bindings, changed scales in both directions and both sets of package records. Map, scene, registry and instance digests use sorted, compact JSON. A new capture requires a fresh proposal. The tool neither fetches assets nor changes the game. Check actual asset bytes, material slots, terrain, shadows and visibility on both sides before coordinating an engine trial. Verify the original groups and every ordered transform before applying a plan or rolling it back.

### Move individual scenery instances

For placement only, select one or more eligible groups by their full `Actor.Component` IDs. This version 5 review keeps the component, collision, mesh and material fixed.

```sh
python -I -B scenery.py --instances Actor_12.HierarchicalInstancedStaticMesh Actor_42.HierarchicalInstancedStaticMesh --output ../placements.json
```

Keep only changed slots within each entry in `groups`. Drop empty groups and preserve the capture identity. Each slot such as `i00002` needs its complete **component-local** transform. Set `positionCm` and `scale` in XYZ order and `rotationDeg` in pitch, yaw, roll order. No two slots in a group may share a pivot.

```sh
python -I -B scenery.py --plan ../placements.json --output ../placements-review.json
```

The plan lists changed slots in `before.instances` and `after.instances`. Each `instancesSha256` covers the entire group in that state. For world placement, compose the local transform with the captured `componentTransform` once. Verify slot order and ground contact in the engine before adoption. Keep both files outside the checkout.

## Editing units

World units are centimeters. X points up and Y points right on the overview. Rotations use pitch, yaw, roll in degrees. Scale is a three-axis visual value. Collision, selection and attack range are separate gameplay settings. The core origin is its capsule center above ground. The art sits at the capsule foot. Tower yaw offsets the lane-facing shell. Scale applies across all standing damage states. Changing the visual scale never resizes the collision body.

Use objects such as ember.core, azure.mid.outer and ember.bottom.ranged. Lane 0 is mid, 1 is bottom and 2 is top. Each gate has one shared lane center and separate melee and ranged transforms. The ranged partner is spawned by the server, so it has no baked actor name. Its XY and facing are authored. Both partners project to the ground. Each sanctuary supplies five local seat offsets from its protected center. The old level PlayerStart is not the five-player formation.

Each camp has a position, facing, leash, respawn time and relic. Members define a stable index, role, unit type, local position, local yaw, home rule, model and motion binding. The camp rotates its formation without scaling it. Spawn position is also home. Keep clearance for the large leader and smaller flankers.

### Compare the return to tower range

Run `python -I -B preview.py --lane-coverage` for the measurements behind `lanes.svg`. The three horizontal profiles use one scale with Ember on the left. Top and bottom exchange roles on the opposite team.

- Each tower covers the portions of the road within 1,400 cm of its center in XY. The preview clips every segment to that circle, including bends. `spansCm` lists closed intervals measured along the road from the Ember gate.
- `entryXYCm` is the first point reached from the enemy gate. `facingDeg` includes the visual yaw offset. `turnToEntryDeg` is the additional signed turn that would face the entry point. A positive turn rotates +X toward +Y. Turning or scaling the art leaves the range circle fixed.
- `outerGapCm` follows the road between opposing outer range edges. `retreatSeconds` runs from the halfway point of the road to each side's outer range at 650 cm/s. The midpoint is a fixed comparison point. Actual creep contact depends on movement and combat.
- `outerRangeGapsCm` measures straight from each outer range circle to the Tidepost offer circle. Negative values indicate overlap in plan view. Check offer height separately.

These v47 estimates omit blocking footprints, slopes, sight, tower locks and attack timing. Check the route and wave in play before changing defensive positions.

### Keep both sides of each gate clear

Leave at least **600 cm of straight passage** between the standing barracks. The melee footprint is a 760 cm square and the ranged footprint a 600 cm square. Turning either one changes how far its corners extend across the lane. Art scale leaves both footprints unchanged.

Keep each inner edge **more than 200 cm from the lane centerline**. That leaves room for a 50 cm radius sweep along paths up to 150 cm off center. Shifting the whole pair can pinch one side even when the total opening passes.

At the original orientation, centers 1,300 cm apart leave 620 cm clear. Moving both buildings 10 cm inward leaves exactly 600 cm. Moving both 11 cm inward leaves 598 cm and fails validation. Check the opening in `bases.svg` and test both attack and retreat in play.

### Find trees near a world position

Use `python -I -B preview.py --trees-near -8400 -1700` to start from a world XY position in centimeters. This example uses the Moss camp center. Replace both numbers to compare another point without editing the map or writing files.

The report lists the two nearest breakable tree records and the two nearest decorative canopy pivots. Distances ignore height. Signed offsets give the pivot position minus the query position on each world axis, in cm. Use an ID with `--inspect-tree` or `--inspect-canopy` for details. Verify actual crown coverage, movement and targetability in play.

### Check a route before and after cutting a tree

From the Moss camp, compare a straight line into the firs with its half-turn at Shale. Supply world XY endpoints in cm. Repeat `--felled` to exclude several trees. Each check starts from the saved map and leaves it unchanged.

```console
python -I -B preview.py --tree-pass -8400 -1700 -7900 -3500
python -I -B preview.py --tree-pass -8400 -1700 -7900 -3500 --felled tree.012
python -I -B preview.py --tree-pass 8400 1700 7900 3500 --body-radius 34
```

The first route flags `tree.012` and the mirrored route flags `tree.013`. The second skips the cut tree. Read `checks` in travel order. Each `fromCm` and `toCm` is a distance along the line where a possible contact starts or ends. `closestCm` measures the shortest distance from the line segment to the tree pivot. `marginCm` subtracts the combined tree and body radius. Zero counts as contact with the bound.

The v47 check uses the full height of the standing collision hull. Its furthest horizontal vertex rounds up to 405 cm for a fir and 471 cm for a hornbeam at unit scale. Multiply by the captured uniform scale and add the moving body's radius, 34 cm by default. Pass `--body-radius 0` for a point. In the 28 m surveys in `camps.svg`, hover or focus a green triangle to see the corresponding conservative radius for a hero.

These circles can flag space that is clear beside a tapered trunk. Decorative trees and click ranges do not enter the calculation. An empty list only clears the tested trees. Check the slope, other blockers, navigation, visibility and the actual cut in play. Recheck the bounds if the collision assets change.

### Inspect a breakable tree

Run `python -I -B preview.py --inspect-tree tree.001` to inspect a tree by ID or actor name (`ArenaTree_1`) without writing files. The report pairs exact opposite XY positions and lists unpaired records. The report identifies the captured crown art separately from the collision proxy. Compare distances to nearby breakable trees, captured noncolliding tree instances, editable props, camp anchors and slot homes. The nearest slot home may belong to a different camp from the nearest anchor. Measurements use horizontal distances and world XYZ in cm. Check which trees are visible and selectable in play, then test routes before and after felling.

### Inspect a decorative tree

Copy the full scenery ID from a tree report and run the following from the repository root.

```console
python -I -B preview.py --inspect-canopy Actor_30.HierarchicalInstancedStaticMesh.i00122
```

The report lists the captured local transform, world pivot and two nearest breakable trees. It finds the closest instance of the same mesh to the opposite position `(-X, -Y, Z)`. For upright trees, the alignment check allows 0.01 cm in 3D, 0.001° of yaw after a half-turn and 0.0001 per scale axis.

Use the full ID when discussing a change. The slot belongs to the read-only scene capture. At startup the game can hide individual trees to clear buildings. Check the actual crown, sight lines and movement in play before recommending a replacement.

### Visit the two Tideposts

Follow either outside lane to its bend. The gold stall symbol in `ashlar.svg` marks a neutral side shop. Both teams can approach either counter. The dashed circle shows where local offers apply. The beacon has no collision and grants no vision or protection.

| Item | Tidepost gold | Regular gold |
| --- | ---: | ---: |
| Emberleaf Tonic | 60 | 75 |
| Trail Lantern | 80 | 100 |

Test a position in world centimeters with `python -I -B preview.py --shop-at 13850 -15800 90`. Change the signs of X and Y for the opposite approach. A point must be within 650 cm horizontally and 250 cm vertically of the beacon. Both limits include the boundary. The command reports local offers only. It never spends gold or changes an inventory.

To check a moving hero, supply the starting XYZ followed by the ending XYZ in world centimeters.

```sh
python -I -B preview.py --shop-pass 13850 -15060 90 13850 -17660 90
```

This four-second pass crosses the northwest counter at 650 cm/s. The offer starts at 1 s and ends at 3 s. Reverse the signs of both X and Y at both ends to test the southeast counter. The command checks the entire straight 3D segment, including changes in height, between the two positions.

Each entry in `windows` gives the shop, prices, first and last eligible times and duration in travel order. Zero duration means a single touch or a stationary sample in range. An empty list means no contact. Use the times to compare movement and visual cues. Actual routes, server updates and the player's ability to buy still need in-game checks.

Run `python -I -B preview.py --shop-access` for both approaches as JSON. In `sides.svg`, the purple dashes follow the v47 lane routes between the authored gates. The shaded band carries the initial formation width along the route. Hover over the purple dot for the nearest turn. The short gold line starts at the closest point on the route, which can fall between turns, and ends at the offer radius (`entryXYCm`).

- **Spawn band gap** (`waveGapCm`) measures from the offer edge to the starting formation, 100 cm of lateral offset plus 65 cm of body radius. A negative gap means overlap. Moving creeps can spread farther even on a straight road.
- **Off lane** measures from the closest centerline point to the offer edge. When the point is inside the radius, the detour is zero and `entryXYCm` equals that point. Times assume 650 cm/s. A return retraces the same segment.
- **Outer approach** joins each tower center to the lane, follows it to that departure point and adds the one-way detour. The lead compares opponents on the same lane. `pairedOuterApproaches` compares opposite towers after a half-turn.

Matching approaches can still overlap the wave or miss the height limit. `offersAtSampleZ` tests each beacon XY at world Z 90 cm. These estimates omit terrain, collision, acceleration and pathfinding.

Edit `ashlar/shops.json` alongside `ashlar/map.json`. Keep their revision numbers equal. Each counter uses the position of its named beacon under `environment.props`. Turn the opposite placement 180 degrees around mid and keep prices and reach identical. Leave prices above resale and below ordinary cost. Confirm actual walking routes, ward limits and enemy vision in play.

The current game importer reads the scenery. Local checkout requires a matched game revision that consumes the additional shop file and enforces range, life state, inventory and gold on the server. Regular purchases and courier orders retain their normal prices.

### Inspect trees and lamps around a camp

In `camps.svg`, the inset below each formation shows pivots within 28 m of camp center. All four insets share a scale and face up relative to each camp. Blue numbers identify decorative trees. Green triangles mark breakable trees. Orange diamonds mark lamp bowls in both views.

Hover a blue marker or press Tab to focus its row. The line leads to the nearest resting slot in that camp. Rows are ordered by this horizontal distance, measured from pivot to slot center. Copy the full scene ID into `python -I -B preview.py --inspect-canopy ID` to inspect the captured transform. Check crown visibility and movement clearance in play.

Hover or focus a lamp row to link the bowl pivot to its nearest resting slot. The row shows the horizontal distance, both captured actor IDs and the sphere pivot’s height above the bowl pivot. The preview pairs a single bowl with a single sphere directly above it at the same world XY. Missing or ambiguous matches have no height reading. These are pivot measurements. Check the actual silhouettes and clearance in play.

### Compare opposite camps

Run `python -I -B preview.py --check-camp-pairs` to compare Moss with Shale and Cinder with Heather without writing files. After validation, the check rotates the first camp of each pair 180° around the map center. It compares world XYZ and facing for the anchors and matching slots, plus scale, unit type, index, role, leash and respawn time. Exit 0 means aligned, 1 reports differences in a valid map and 2 indicates invalid input. Art, biomes and rewards intentionally vary. Test visibility, routes and balance in play.

### Check camp returns

After moving or turning a camp, compare the actual actors at spawn and again after a pull beyond the leash. Wait for the pack to settle. A creature can reach its spot and still face the wrong way.

Keep both samples outside this public checkout. Use the structure in `camp-homes.json`. Set `phase` to `spawn` or `return` and record all twelve measured world poses under `poses`, keyed by camp and slot such as `moss.left`. Read the actor transform before any visual mesh offsets. Use XYZ in centimeters and yaw in degrees from −360 to 360. Save as UTF-8 JSON. The checker rejects the generated reference as a measurement.

```sh
python -I -B preview.py --check-homes ../observed-spawn.json
python -I -B preview.py --check-homes ../observed-return.json
```

The check reports slots more than 1 cm or 1 degree from the current map, using the shortest turn across ±180°. These tolerances are for reviewing settled poses. Record the tested build and map commit separately. Check the pull, return path and health recovery in play.

## Environment

In `environment.surfaces`, keep the actor and slot zero fixed. Choose a material by its full registry key and check the result in play at normal camera height.

| Surface | Package | Material |
| --- | --- | --- |
| Water | `CalderaStonesV1796_03` | `M_BerylChannel` or `M_Lagoon` |
| Road | `CalderaStrataV1841_03` | `M_BasaltWay` or `M_CoralWay` |

The water package also contains older paving materials. Use the road package for paving, even when the material names match.

The three `environment.riverCrossings` entries (`mid`, `nw`, `se`) use `river.ford` and a `centerCm` in world coordinates. Leave `environment.lanterns` empty. Turquoise ripples mark shallow water. The line through each center shows an open approach. Its width is symbolic. Check the full crossing and both banks in play.

Each `environment.wardPeaks` entry uses `ward.peak`. Its `positionCm` gives the top center in XYZ, including elevation. On the overview, a circle of radius 140 cm marks each position under the enlarged chevron. The mid pair watches the Moss and Shale approaches. The outer pair covers the Cinder and Heather trails. All four are outside the close views of the fords. Hover or tab through the four peak rows on `crossing.svg` to compare values with the overview.

Use `riverBeds` for nine mirrored shore groups. Along and across use the midlane diagonal. In `crossing.svg`, hover over a shelf row or focus it with Tab to highlight its four rock circles. Rise is the height above the sampled ground. The number below the plan gives the shortest XY distance from the mid ford center to a rock circle, negative inside the circle. The measurement excludes foliage, irregular stone edges and the waterline. Verify the actual silhouettes in play.

Add decorative objects by key under `environment.props`. Props neither block movement nor grant vision. Omit `material` to keep the mesh finish, as in the fern below. Only `UnderstoryV22` meshes accept the optional `M_ForestUnderstory` override at slot zero. Keep the built-in finish on `BridgeLanternsV2` meshes to avoid leaf cutouts on the lanterns.

```json
{
  "bank.fern.01": {
    "asset": "/Game/AreBelongMOBA/UnderstoryV22/SM_ShieldFern.SM_ShieldFern",
    "transform": {
      "positionCm": [930, 1700, 0],
      "rotationDeg": [0, 26, 0],
      "scale": [1, 1, 1]
    }
  }
}
```

## Handoff to the game team

Validate Ashlar and inspect the diff before proposing a commit. Supply the full commit, the Ashlar revision, changed object IDs and navigation or art risks. The game team adopts the reviewed commit with Tools/sync_map.py in the authoring project and verifies both native targets. A map branch can continue changing independently. Roll back to a compatible single-map commit and rebuild the player and server together. Historical two-map builds require their own matching game source.

Current bounds in validate.py protect the inherited shells. Changes to baked gates, trees, terrain, navigation, collision, unit classes, asset packages or approved behavior definitions require a coordinated game-side change. The map can be edited and checked independently. Rendering it still requires the matching private Unreal assets and gameplay code.
