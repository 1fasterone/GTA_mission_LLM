# Arena Action — asset audit of Models/Sketchfab (2026-12-13)

Method: headless Blender 5.1 imported every FBX in `enemy/`, `character/`,
`npc/`, `player/` (89 files, 86 unique) and counted armature bones, animation
actions, triangles and bounding-box size. Licences from
`lookups/unity/sketchfab_catalog.json`. Script and raw output were temporary
(scratchpad); rerun by importing each FBX and reading `bpy.data.armatures` and
`bpy.data.actions`.

## Headline

**0 of 86 models have a rig or any animation.** Every file is a static mesh.
Even `bob-bobalino-animated` and `low-poly-robot-arm-animated` import with
0 bones and 0 actions.

## Cause (in the converter, not the source models)

`src/blender/sketchfab_convert.py:126` and each model's `.convert.py` export
with `bake_anim=False`, and the export selects only the mesh objects
(`use_selection=True`), so armatures and actions are dropped at conversion.
The original glTF files were temp downloads and are gone, so the models must
be re-downloaded and re-converted to keep their rigs. (`src/blender/mcp_backend.py:581`
already has an animation-preserving export path.)

## Other findings

| Check | Result |
|---|---|
| Rig / animation | 0 / 86 |
| Licence | 79 CC-BY 4.0 (attribution required), 5 not in catalog, 2 unknown |
| Scale | Unreliable after conversion: e.g. `ogre-tf1` imports about 13 m wide, `low-poly-robot-arm-animated` about 0.02 m. A size-per-category correction exists but misfires on posed or T-pose models |
| Triangle count | Spans 2k to 60k+; some (e.g. `bob-bobalino`, ~60k) are heavy for a wave of 8-20 enemies |
| Category | Mixed: `character/` contains vehicles, weapons, a palm tree, a helmet, heads and a diorama; `enemy/` holds 4 vehicles and a dagger. Folder names cannot be trusted as roles |
| Coverage of dev-brief nouns | None for cat, crab, scarecrow, gnome, insect, skeleton-warrior, ghost pirate, monkey. Closest: robots (several), orc/goblin/troll/ogre/minotaur (fantasy humanoids), `crow`, `black-panther-mount`, `cyber-howler-beast-unit` |

## What this means for the kit

1. Nothing in the library can be an animated enemy today. Melee feedback
   (swing, hit reaction, death) would have to come from procedural motion on
   a static mesh (bob, squash, lean, flash, fall-over). That is viable for a
   first playable kit but looks crude.
2. A real fix needs a curated set of rigged and animated models that keep
   their skeleton through conversion.

## Recommended path

1. Fix the converter to keep the armature and actions (use the
   `mcp_backend.py` animation export), with a regression test that a rigged
   fixture round-trips with bones and actions.
2. Re-download a curated shortlist (owner's Sketchfab account), 10-15
   models: humanoid, quadruped, crawler, flyer, blob, each with idle, walk,
   attack and death clips (or a standard humanoid rig so one clip set
   retargets onto all of them). Filter on "animated" and "rigged", CC0 or
   CC-BY, under ~15k triangles.
3. Add an automated admission check (bones > 0, clips present, size in
   range, licence recorded) so a model enters the kit library only if it
   passes. Folder category is ignored; role is assigned in the kit manifest.
4. Meanwhile, build the kit with procedural motion on static meshes so
   gameplay, camera, layout and rules can be hand-played now.

## Suggested Sketchfab searches (for the owner)

Filters: Downloadable, Animated, Rigged, licence CC0 / CC-BY, under 15k tris.
Terms: `zombie`, `skeleton warrior`, `robot enemy`, `crab`, `giant spider`,
`cat` or `quadruped creature`, `scarecrow`, `gnome`, `monkey`, `ghost`,
`toy soldier`, `insect`, `slime`. Humanoid zombie/skeleton/robot models that
share a rig are most valuable: one animation set covers all.
