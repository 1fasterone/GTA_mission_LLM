# Kit 1 — Arena Action (manifest draft)

Status: DRAFT (2026-12-11). Part of `docs/PLAYABLE_RESET_PLAN.md` (M1).
Nothing here is implemented. Dev briefs: `evals/playable/briefs/dev.json`.

## One-line definition

A third-person, on-foot player fights waves of chasing enemies inside a
bounded, dressed arena, collects pickups, and wins by clearing the waves or
surviving the timer; loses at zero health. A human can play it in 3-5 minutes
with a clear objective on screen.

## What the kit fixes (the LLM can never change these)

| Concern | Fixed decision | Existing building block to reuse |
|---|---|---|
| Locomotion | Third-person walk/run, jump optional, no vehicles | `micro/controller` (walk variant) |
| Camera | Third-person follow, collision-aware, fixed offset/FOV | `micro/camera` third-person variant via `CameraRig` |
| Avatar | Exactly one player, spawned at arena edge facing centre | player merge + `pick_player_entity` |
| World shape | One bounded `ArenaPlane`, walled, 40-80 m square | `unity_layout_archetype` ArenaPlane |
| Enemies | NavMesh chasers, melee range attack, die at 0 HP | `micro/ai` `chase_player` (add `fsm_guard` for elites), `micro/health` |
| Player attack | One ranged OR one melee weapon, per slot | `FiringProvider` / `MeleeProvider` (R3/R4, frozen as-is) |
| Waves | N waves, enemies spawn at arena rim, never inside player radius | `micro/spawner` |
| Pickups | Health + ammo/score, magnet radius, respawn off | `micro/inventory` / trigger |
| Rules | WIN = all waves cleared (or timer survived); LOSE = player HP 0 | `micro/rules`, `micro/objectives` |
| HUD | HP bar, wave counter, objective line, one-line controls hint | `micro/hud` |
| Briefing | Title card with objective sentence + controls, dismiss on key | `micro/rules` briefing |
| End screen | WIN/LOSE text + restart key | `micro/rules` |

## What the LLM fills (Step 3, a closed form)

Every field below is in the schema as a named kit slot. Out-of-range values
are reported by the kit validator as a finding (the value is left as authored);
the Step 5 fixer, the deterministic repair pass, then clamps it into range and
records the change. Nothing is clamped silently, and the validator never mutates.
Anything the LLM wants beyond this goes in `extensions` (sandboxed).

| Slot | Type / range | Example (dev_01 "zombie cats ... junkyard") |
|---|---|---|
| `title` | string <= 40 chars | "Junkyard Cat-pocalypse" |
| `objective_text` | one sentence | "Clear the junkyard of zombie cats." |
| `theme_id` | enum from kit theme list | `junkyard` |
| `enemy.name` / `enemy.role_noun` | string | "Zombie Cat" |
| `enemy.archetype` | enum: `grunt`, `fast`, `tank`, `ranged` | `fast` |
| `enemy.count_per_wave` | 3-20 | 8 |
| `enemy.hp` / `speed` / `damage` | tiers `low/med/high` -> kit numbers | `low / high / low` |
| `waves` | 1-5 | 3 |
| `boss` | none \| one elite enemy at last wave | none |
| `player.name` / `weapon` | enum: `ranged_light`, `ranged_heavy`, `melee_fast`, `melee_heavy`, `thrown` | `melee_fast` |
| `pickups` | list of `{kind: health\|ammo\|score, count 0-8}` | health 4 |
| `arena.size` | enum `small/med/large` (40/60/80 m) | med |
| `arena.dressing` | list of up to 4 prop kinds from the theme's shortlist, with density | crushed cars, barrels |
| `atmosphere` | time_of_day, fog, weather enums | dusk, light fog |
| `audio_mood` | enum | tense |

Not LLM slots (deterministic): positions, collision, nav bake, layer setup,
scripts, input bindings, numbers behind tiers, spawn timing.

## Themes and asset shortlists (the real constraint)

A theme is a hand-vetted bundle: ground material, wall/boundary style, 8-15
dressing props, skybox/lighting preset, 3-6 enemy models, 1 player model,
3 pickups, 2 weapons. The pipeline picks a theme, then ranks models within
the role's shortlist; it never globs the whole library.

Asset audit on 2026-12-11 (`lookups/unity/asset_catalog.json`, 2953 entries;
`Models/Sketchfab/`):

- Kenney packs contain almost no humanoid or creature models (6 `character`,
  mostly fish/space; 0 matches for zombie, robot, crab, monkey, gnome, cat,
  scarecrow). They supply props, structures, nature, vehicles, ships.
- `Models/Sketchfab/` has 72 characters, 9 enemies, 18 weapons, 12 pickups,
  187 props, 84 environment pieces. Quality and rigging are unvetted.

Consequence: the dev briefs (cats, robots, crabs, scarecrows, ghost pirates,
insects, gnomes, skeletons, monkeys, toys) cannot all be matched by name
from today's library. The kit must handle this explicitly:

1. **Role fidelity over noun fidelity.** An enemy is "a hostile creature
   standing in for X". The shortlist provides generic enemy bodies
   (humanoid, quadruped, crawler, flyer, blob) with per-theme tint/scale/
   accessories. Name, HUD text and briefing carry the noun.
2. **Report the gap.** A concept-fidelity ledger records each brief noun as
   `matched` (model), `approximated` (stand-in body + tint) or `unmatched`.
   The run's score shows these counts; nothing is claimed matched silently.
3. **Asset work is a prerequisite, not a bonus.** M1 needs 5-6 vetted enemy
   bodies (rigged, animated walk/attack/die, correct scale and pivot) and 3-4
   themes. Sourcing path: curate from Sketchfab folder first; generate later.

## Layout (deterministic, kit-owned)

```
        N wall
  +-----------------+
  | rim spawn arcs  |   enemies appear on rim arcs >= 12 m from player
  |   dressing      |   props in 3 rings: cover (5-10 m), mid, edge
  |   cover blocks  |   >= 4 cover blocks inside the fight space
  |     (centre)    |   nothing blocks the 3 m spawn-clear disc at player
  |   pickups       |   pickups 8-20 m from player start, spread by angle
  |  player start S |
  +-----------------+
```

Acceptance for layout: no overlaps, every pickup reachable on the nav grid,
player starts inside the arena facing the centre, the camera sees the arena
centre at t=0.

## Numbers (starting values; tuned by hand-play in M1)

| Tier | enemy hp | speed (m/s) | damage / hit | player hp |
|---|---|---|---|---|
| low | 30 | 2.5 | 5 | - |
| med | 60 | 3.5 | 10 | 100 |
| high | 120 | 4.5 | 15 | - |

Player move speed 6, enemy attack cooldown 1.0 s, wave interval 5 s, win
requires all spawned enemies dead. Player i-frames 0.5 s after a hit.

## Kit acceptance (gates M1)

Kit instance built with **no LLM** from a fixed parameter file must pass the
eight criteria in `PLAYABLE_RESET_PLAN.md`, plus:

- Owner plays 5 minutes and can state the objective and how to win.
- Scripted bot (move toward nearest enemy, attack) reaches WIN within 3 min
  on `med` tiers; a stand-still bot reaches LOSE within 2 min.
- 60 s run: zero console errors, steady frame time in Editor.

## Kit validator findings (reported, never mutating)

`kit.slot_out_of_range`, `kit.theme_unknown`, `kit.asset_unmatched`,
`kit.asset_approximated`, `kit.brief_no_kit` (loud abstain, names the nearest
kit and the difference). Validators report; only the resolver chooses.
Repair is not the validator's job: the Step 5 fixer clamps out-of-range slots and
records each change as `kit.slot_clamped`, so the authored value stays visible in
the ledger.

## Work breakdown

1. Asset curation: 5-6 enemy bodies, 1 player model, 2 weapons, 3 themes.
2. Kit manifest schema (`kits/arena_action/manifest.json`) + validator.
3. Kit composer: manifest + params -> existing micros with fixed config;
   no new atoms, no new public vocabulary.
4. Fixed parameter file for the hand-play instance (no LLM).
5. Extend playtest: scripted bots, t=0/10 s/end screenshots, WIN/LOSE reach.
6. Hand-play, tune numbers, owner sign-off.
7. Step 2/3 prompts constrained to the slot form (M2).

## Owner decisions (2026-12-13)

1. Assets: the owner may expand the library (more Kenney-style packs or a new
   Sketchfab collection covering the dev briefs). Engineer's scoping: one
   curated, rigged, animated library per body type (humanoid, quadruped,
   crawler, flyer, blob) plus noun-specific models only where a good one
   exists. Each model is vetted for walk/attack/death animation, scale,
   pivot, and a CC0/CC-BY licence; attribution goes in
   THIRD_PARTY_NOTICES.md. Stand-in bodies stay as the fallback, with the
   fidelity ledger reporting `approximated` honestly.
2. Starter themes APPROVED: junkyard, neon garage, jungle ruin.
3. Default player weapon APPROVED: `melee_fast`. `ranged_light` stays a slot
   but is built only after melee passes kit acceptance.

## Melee definition of done (feedback is part of the kit, not polish)

- Visible swing (animation or swept arc) on attack input, with a cooldown.
- Reach arc hit check (default 2 m, 90 degrees), one hit per enemy per swing.
- On hit: enemy flash + knockback + hit sound; on kill: death animation and
  despawn after 1.5 s.
- Player takes damage with a screen flash and i-frames.
- Playtest bot can assert hit registration (enemy HP delta per swing).
