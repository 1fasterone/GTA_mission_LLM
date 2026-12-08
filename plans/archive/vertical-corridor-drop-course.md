# VerticalCorridor: a real drop course and a realistic exit

Ticket: none yet. Source: the SkyDive Rings Challenge e2e (batch `skydive_rings`,
run 01, plus the replay in `I:\u\unity\_batches\skydive_rings\replay_fix`). The user
asked to fix the layout grouping errors and the player's unrealistic placement shown
in two Unity Scene-view screenshots.

Status: **awaiting approval**. No code has been written for this plan.

## What the screenshots show, traced to code

| Symptom | Root cause | Where |
| --- | --- | --- |
| A cluster of rings right next to the plane (replay) | The corridor is 4000 m tall (layout allows up to 12,000), but the schema clamps every y and `elevation` to ±2000. Reloading the saved schema moved 4 ring groups from 2200–3400 m onto the aircraft at 2000 m. | `src/unity_schema.py:276-299, 451-459`; `src/unity_layout_archetype.py:289-294` |
| Rings clumped by type | The corridor gives each GROUP one altitude and one scatter spot about 2 m wide: 14 StandardRings at y=861.8 in a ~5 × 4 m blob. There is no course: ring types are not interleaved and nothing descends ring by ring. | `src/unity_layout.py:1210-1267` |
| Player inside the aircraft | The player is placed `platform.group_radius + 0.6 + 1.5 = 3.3 m` from the aircraft's pivot. Step 5 sizes the aircraft as a 1.2 m primitive. The model it resolves to (`corsair.fbx`, 15.2 m, vehicle clamp 13.5 m, scale 2) renders about 27 m long. The Step 6 model-aware relayout only re-packs scatter/grid/ring/line groups, so the single aircraft and the player keep the wrong offset. | `src/unity_layout.py:1164-1199`; `src/unity_generator.py:2209-2245` |
| Clouds at 1000 m | The brief says 2500–3200 m and the sidecar captured it (`meta.spatial_facts`). The corridor only reads altitude from the entity's own words, which the fill left empty, so CloudBank fell to the 0.25 band slot. | `src/unity_layout_archetype.py:2038-2045` |
| A patchwork of tiny ground tiles | One terrain tile per group region (about 16 m each), including groups in the air. `_attach_regions` also appends every time it runs: 11 → 33 regions in the live run, 55 in the replay. | `src/unity_layout.py:1078-1097`; `src/micro/terrain.py:142` |
| Ring offsets of up to 1200 m | The course zone `ripple` amplitude 0.3 × H moves a whole group (StandardRing 1800 → 862 m). | `src/unity_layout.py:1245-1254` |

There is also a hidden ambiguity: `_authored_elevation` treats any non-zero
`elevation` as authored intent, and the layout writes `elevation` itself. A second
layout pass therefore reads its own earlier output as authored. That is how the
clamped 2000 m and the zoned 861.8 m survive a relayout.

## Phases

### Phase 1: Consistency (foundation, lowest risk)
Verified when: the frozen skydive schema round-trips through JSON with every altitude
intact, two `compute_layout` passes give byte-identical entities and regions, and a
relayout re-derives altitudes from evidence instead of from its own earlier output.
Files to touch: `src/unity_schema.py`, `src/unity_pathnorm.py`, `src/unity_sceneinput.py`,
`src/unity_layout.py`, `src/unity_layout_archetype.py`, tests.

#### Step 1.1: One vertical limit for schema and corridor (Size: S)
- Acceptance criteria:
  - `instance_positions[*][1]`, `path_points[*][1]` and `elevation` clamp to ±`MAX_ALTITUDE_M`
    (= `_CORRIDOR_HEIGHT_MAX`, 12,000). X/Z stay at ±2000.
  - One constant is defined once and imported by `unity_pathnorm` and `unity_sceneinput`
    (no mirrored literals).
  - A 4000 m corridor schema survives `model_dump_json` → `model_validate_json` unchanged.
- Verification command: `python -m pytest tests/test_drop_course.py -k "VerticalLimit" -q`
- Files likely touched: `src/unity_schema.py`, `src/unity_layout_archetype.py`, `src/unity_pathnorm.py`, `src/unity_sceneinput.py`
- Test seams: a new round-trip test in `TestVerticalCorridor`
- Blocked by: none

#### Step 1.2: Layout regions are replaced, not appended (Size: S)
- Acceptance criteria:
  - `_attach_regions` replaces the regions it owns (one per laid-out group, by name) and keeps
    regions other passes wrote (the racetrack's).
  - `compute_layout` run twice gives the same region list.
- Verification command: `python -m pytest tests/test_unity_layout_archetype.py -k "idempotent" -q` and `python -m pytest tests/test_drop_course.py -k "LayoutRegions" -q`
- Files likely touched: `src/unity_layout.py`
- Test seams: extend `test_corridor_layout_is_idempotent` to compare `world_spec.regions`; one racetrack test that keeps its own region
- Blocked by: none

#### Step 1.3: The layout's own elevation is not authored intent (Size: S)
- Acceptance criteria:
  - Every primitive records what it wrote in `schema.meta["layout_elevations"]` (`{group: y}`).
    `_authored_elevation` ignores a value equal to that record.
  - An elevation that Step 3 authored still wins over everything.
  - The ArenaPlane baseline (`tests/fixtures/arenaplane_baseline.json`) stays byte-identical.
- Verification command: `python -m pytest tests/test_drop_course.py -k "ElevationProvenance" -q` and `python -m pytest tests/test_unity_layout_archetype.py tests/test_unity_spatial*.py -q`
- Files likely touched: `src/unity_layout.py`
- Test seams: clear positions after a layout pass, re-run, and assert the altitudes re-derive
- Blocked by: none

### Phase 2: The drop course (the grouping fix, highest risk)
Verified when: the skydive fixture lays all 30 rings as one descending course, each ring at its
own altitude, ring types interleaved, every step within the glide budget, and scenery
spread through its band instead of piled at one spot.
Files to touch: `src/unity_layout.py`, `src/unity_layout_archetype.py`, `src/unity_spatial_validation.py`,
`src/unity_playability.py`, `docs/LAYOUT_ARCHETYPES.md`, tests.

#### Step 2.1: Course geometry and its reach rule (Size: S)
- Acceptance criteria:
  - The pure function `_drop_course(n, top_y, floor_y, glide_ratio)` returns n points that fall
    strictly from top to floor, with sideways steps at golden-angle bearings. The steps stay
    within about 1.07 × step of the drop axis, and each yaw faces the direction of travel.
  - `_verify_drop_course` raises when any step's horizontal offset exceeds `glide_ratio` ×
    its vertical drop (the same pattern as `_verify_hold_chain`).
  - The glide ratio comes from `schema.meta` (`glide_ratio`) when set, otherwise from a named
    default `_DEFAULT_GLIDE_RATIO = 0.5`.
- Verification command: `python -m pytest tests/test_unity_layout_archetype.py -k "DropCourseGeometry" -q` (in `tests/test_drop_course.py`)
- Files likely touched: `src/unity_layout.py`
- Test seams: new `TestDropCourse` (pure function: determinism, monotonic descent, reach invariant, bounded weave)
- Blocked by: none

#### Step 2.2: Ring gates ride the course, interleaved (Size: M)
- Acceptance criteria:
  - In a corridor, every `is_route_gate_entity` group (all 5 ring groups here) is merged into one
    course. The merge sorts by ideal position (k + 0.5) / n_g and breaks ties by `_band_order`.
    A finish gate takes the last slot. 3 checkpoints land near 1/6, 1/2 and 5/6 of the course.
  - The course spans the existing band [`_CORRIDOR_BAND_FLOOR`, `_CORRIDOR_BAND_TOP`] × H.
    No two gate instances share an altitude.
  - Each gate group writes `instance_positions` and `instance_yaws`, with `origin_offset` and
    `group_radius` measured from those points. Provenance lists the course: count, span, and
    the largest step against the budget.
- Verification command: `python -m pytest tests/test_drop_course.py -k "RingCourse" -q`
- Files likely touched: `src/unity_layout.py`
- Test seams: `TestVerticalCorridor` on `_skydive_schema()` plus the new skydive fixture (Step 4.1)
- Blocked by: 1.3, 2.1

#### Step 2.3: Scenery spreads through its band around the course (Size: M)
- Acceptance criteria:
  - A `scenery_distributed` group in a corridor (clouds, updrafts) gives each instance its own
    altitude, spread evenly across the group's band, and its own bearing around the course line.
    Clearance is at least the gate body radius plus the instance's own body radius. The band is
    the group's altitude hint or brief band when there is one (2.4), otherwise the whole course span.
  - Formation groups (squads, enemy divers) keep today's one-anchor placement.
  - Course zones keep shaping scenery only. The ring course ignores them, and the provenance log says so.
- Verification command: `python -m pytest tests/test_drop_course.py -k "ScenerySpread" -q`
- Files likely touched: `src/unity_layout.py`
- Test seams: `TestVerticalCorridor`, with the amended `test_groups_are_parked_beside_the_fall_line_not_on_it` (see Decision log)
- Blocked by: 2.2

#### Step 2.4: Brief altitude bands reach scenery (Size: S) — only if Q4 = yes
- Acceptance criteria:
  - `entity_altitude_band(entity, facts)` matches sidecar facts whose referent names the entity
    (CamelCase split, simple plural). Two facts from one sentence form a band (CloudBank → 2500–3200).
  - Priority: authored elevation, then the entity's own words, then a brief fact, then the course span.
  - A false-positive sweep over at least 20 briefs in `prompts/` shows no entity picking up a
    figure that belongs to another referent. Results go in the PR.
- Verification command: `python -m pytest tests/test_unity_layout_archetype.py -k "AltitudeBand" -q` (in `tests/test_drop_course.py`)
- Files likely touched: `src/unity_layout_archetype.py`, `src/unity_spatial_facts.py` (read-only helper reuse)
- Test seams: unit tests on the skydive facts plus negatives ("above the cloud layer" must not pin CloudBank to 4000)
- Blocked by: 2.3

#### Step 2.5: Checks measure the course in 3-D (Size: S)
- Acceptance criteria:
  - The `group_footprints` preflight measures 3-D distance between instances, so rings stacked
    hundreds of metres apart are not reported as overlapping. Ground games are unchanged, since y is equal there.
  - The Step 7 `objective_kinematics` check for VerticalCorridor/air also runs `_verify_drop_course`
    on the gate sequence (the same function the layout uses, as the wall check reuses `_reach_distance`).
- Verification command: `python -m pytest tests/test_drop_course.py -k "CourseChecks" -q` and `python -m pytest tests/test_unity_playability.py tests/test_unity_spatial*.py -q`
- Files likely touched: `src/unity_spatial_validation.py`, `src/unity_playability.py`
- Test seams: one failing-course schema (a step too wide) that Step 7 must flag
- Blocked by: 2.2

### Phase 3: Realistic exit
Verified when: on the skydive fixture with measured footprints, the player spawns outside the
aircraft's rendered footprint, in the just-exited pose (Q3), and the first ring lies ahead of
them on the jump-run heading.
Files to touch: `src/unity_layout.py`, `src/unity_generator.py`, tests.

#### Step 3.1: The exit platform is sized from its real model (Size: M)
- Acceptance criteria:
  - The generator's model-aware relayout also re-derives the corridor exit platform and the
    attached player when the platform has a measured footprint. Clamp and scale are applied the
    way the spawner applies them (`min(1, clamp / maxDim) × scale`). Tier A authored groups are never touched.
  - For the run's aircraft (15.18 m, clamp 13.5, scale 2), the player sits more than 13.5 m from its pivot.
- Verification command: `python -m pytest tests/test_drop_course.py -k "ExitPose" -q`
- Files likely touched: `src/unity_generator.py` (`_model_aware_relayout`), `src/unity_layout.py`
- Test seams: `_model_aware_relayout` with a footprint dict (no Unity needed)
- Blocked by: 1.3

#### Step 3.2: Just-exited spawn pose (Size: S) — pose per Q3
- Acceptance criteria:
  - The platform gets a jump-run heading (`instance_yaws`). The player spawns aft of the platform's
    measured extent along that heading, below its base, clear of its collider, facing the heading.
  - The first course slot lies below the player, within the glide budget from the spawn.
    (As built: slot 0 is straight under the spawn; the weave starts from there.)
  - `test_player_spawn_is_attached_to_the_platform` is amended so "adjacent" is measured from the
    platform's body edge, not its centre.
- Verification command: `python -m pytest tests/test_unity_layout_archetype.py -k "ExitPlatform" -q`
- Files likely touched: `src/unity_layout.py`
- Test seams: `TestExitPlatform`
- Blocked by: 3.1, 2.2

#### Step 3.3: One ground region under the corridor (Size: S) — only if Q5 = yes
- Acceptance criteria:
  - A corridor emits one ground region (the terrain plane) sized to cover the course footprint
    plus the landing zone, instead of one region per airborne group.
  - The terrain bake writes one tile under the drop. Other archetypes are unchanged.
- Verification command: `python -m pytest tests/test_unity_layout_archetype.py -k "ground_plane or Corridor" -q` and `python -m pytest tests/test_drop_course.py -k "CorridorGround" -q`
- Files likely touched: `src/unity_layout.py`
- Test seams: `test_ground_plane_still_covers_the_corridor_footprint`
- Blocked by: 1.2

### Phase 4: Proof
Verified when: all local CI gates are green and one fresh live run shows the course, the cloud
layer and the exit pose in the saved schema and in the Unity scene.

#### Step 4.1: Labeled skydive fixture (Size: S)
- Acceptance criteria:
  - `tests/fixtures/skydive_rings_pre_layout.schema.json` is the live run's schema with every
    layout output stripped (positions, yaws, offsets, radii, elevations, regions, layout meta).
    It is labeled in `tests/fixtures/README.md` as engineer-derived test data, not pipeline output.
  - Golden assertions: 30 distinct ring altitudes, interleaved types, CloudBank inside its band,
    player outside the aircraft footprint, regions == groups.
- Verification command: `python -m pytest tests/test_drop_course.py -q`
- Blocked by: 2.2, 3.2

#### Step 4.2: Gates and one live run (Size: S)
- Acceptance criteria:
  - `ruff check src main.py cli rag`, `mypy src main.py cli rag` and the full `pytest` (~20 min) are green.
  - One fresh run: `python main.py unity-batch skydive_rings_v2 --file prompts/skydive_rings_challenge_structured.txt --runs 1`.
    This is a declared transformation of the original brief (sha256 357ca02cb1a9), the same as run 01.
    The run shows compile OK and a playtest no worse than run 01's replay (13 / 1 / 4).
  - `python main.py unity-batch-status skydive_rings_v2` result and the layout log lines are quoted in the PR.
- Blocked by: all steps above

## Decision log
| Decision | Chosen option | Why |
| --- | --- | --- |
| Where rings go in a corridor | One interleaved course, not per-type bands (Q2) | The brief asks for "a course of 30 rings hung through the whole drop"; per-group banding is the clumping bug |
| Reuse vs new vocabulary | `is_route_gate_entity` as is | It already classifies all 5 ring groups (via "gate" in the fill's model hints) |
| Glide budget source | Named default 0.5 plus a `schema.meta` override | Same pattern as `_reach_distance`. The composed `flying` controller (60 m/s, no gravity) reaches anything, so the layout must not assume today's controller |
| Weave shape | Golden-angle bearings, constant step | Deterministic, bounded near the drop axis (Σ e^{ikφ} ≤ 1/sin(φ/2)), and turns sharply each ring |
| `test_groups_are_parked_beside_the_fall_line_not_on_it` | Amend: gates sit ON the course; scenery and formations stay clear of it | The old assertion encodes the opposite of a ring course |
| Course zones | Shape scenery only; the course ignores them, logged | A 0.3 × H ripple moved rings up to 1200 m and would reorder a sequential course |
| Elevation provenance | `meta.layout_elevations` record | No other way to tell the layout's own output from a Step 3 authored value on relayout |
| Brief band attribution | The entity's phrase must come before the first figure in the referent window | The first sweep gave "Cloud" 2500–4000 from "aircraft at 4000 m, above the cloud layer" |
| Corridor relayout scope | The generator clears every non-authored corridor group's positions and re-lays the whole corridor | Corridor groups are placed relative to each other (spawn aft of the measured platform; course from the spawn) |
| Preflight distance | 3-D only for a group that spans altitudes; flat groups keep XZ | Stacked rings hundreds of metres apart are not overlaps; ground games unchanged |
| Semantic schema hash | `layout_regions`, `layout_elevations`, `drop_course` join `_GENERATED_META_FIELDS` (`src/unity_spatial_identity.py`) | Mid-flight: the full suite showed 9 failures ("world layout hash does not match the schema"); they are layout output, like `layout_archetype` |

## Not yet specified
- Phase 2 (resolved): every step has the same horizontal length, so no step is near-vertical; each
  gate faces the next one (atan2(dx, dz)) and the last gate keeps the yaw of the step that reached it.
- Phase 3 (resolved): the jump-run heading is the named constant `_JUMP_RUN_HEADING` (0°, +Z),
  written to the platform's `instance_yaws`; the spawner applies its own `modelForwardIsX` correction.
- Phase 3 (left as is): Step 7's `_STANDABLE_KINDS` vehicle exemption at spawn stays. The spawn is now
  clear of the platform, so the exemption is not exercised here; removing it is out of scope.

## Always / Never
- Always: deterministic, idempotent layout; Tier A authored transforms win; ArenaPlane baseline byte-identical;
  every new default is a named constant with a provenance message; loud abstain over silent default.
- Never: model resolution changes (rings → gate/road-corner/stone models, clouds → fence blocks,
  landing target → banner); ring pitch (the schema has yaw only); controller physics (the `flying`
  variant hovers with no gravity, terminal velocity or canopy); aircraft motion; PlayerWeapon removal
  (fixed on `fix/playtest-blockers-skydive`); the LandingTarget undefined-tag error; any LLM call in Steps 4-7.

## Progress
| Phase | Status |
| --- | --- |
| 1 Consistency | done (2026-12-07) |
| 2 Drop course | done (2026-12-07); sweep: 64 briefs, 7 with facts, 444 checks, 0 false scenery bands |
| 3 Realistic exit | done (2026-12-07) |
| 4 Proof | 4.1 done (fixture + 49 tests in `tests/test_drop_course.py`); 4.2: ruff + mypy green; full pytest 6400 passed / 11 failed → 9 fixed by the hash exclusion, 2 by regenerating the ownership inventory (line numbers only); rerun 6413 passed, 7 skipped, 0 failed; live run `skydive_rings_v2` 2026-12-07: unity-create exit 0, playability 97 (verify 96), syntax gate 53 scripts clean; 30 rings at 30 altitudes interleaved, checkpoints 753/512/271 m, steepest step 0.40 of 0.5, Skydiver 15.5 m aft of the measured aircraft and 3 m below its deck, CloudBank 8 altitudes, one `DropZoneGround` region. Editor compile gate: first attempt blocked by an expired Unity licence; re-run 2026-12-08 compiled and FAILED with 3 authored-code errors unrelated to layout (`using Cinemachine;` in PlayerController.cs and PauseMenu.cs against Cinemachine 3.1.7, whose namespace is `Unity.Cinemachine`; Waypoint.cs field of undeclared type `RingCourseSystem`), so playtest skipped. H=1000 m, not 4000: Step 3 kept only the pull altitude, and `_schema_height` tier 1 took it (pre-existing rule; proposed as a separate task), so the brief's 2500–3200 m cloud band fell outside the drop and CloudBank used the course span |

## Execution record (2026-12-08)
- **Shipped:** all four phases on `fix/playtest-blockers-skydive`, in one PR with the playtest-blocker fixes it was stacked on.
- **Deviations from the plan:**
  - Step 3.2: the first course slot is straight under the spawn, not forward of it; the weave starts there.
  - Mid-flight: the layout's three bookkeeping meta keys broke the spatial semantic hash (9 suite failures); they joined `_GENERATED_META_FIELDS`.
  - Corridor height: the live run built a 1000 m drop from Step 3's pull altitude. Fixed separately in #330 (a briefed exit altitude outranks a schema pull figure), outside this plan.
  - The live re-verify then failed the Editor compile on 3 authored-code errors outside layout. Fixed on the same branch: rule 1 rejects a package namespace the pinned major lacks (`using Cinemachine;` under Cinemachine 3.1.7), and package assemblies are harvested (`unity-reference-assemblies`) so rule 4 proves a CS0246 in files that import UnityEngine.UI.
- **Verification evidence:**
  - `tests/test_drop_course.py` 49 passed; full suite 6413 passed / 0 failed before the authored-code fixes.
  - Live `skydive_rings_v2` run 01: 30 rings at 30 altitudes interleaved, checkpoints 753/512/271 m, steepest step 0.40 of glide 0.5, Skydiver 15.5 m aft of the measured aircraft, one `DropZoneGround` region, playability 97.
  - Deterministic replay of that run's frozen schema (`unity-validate --compose`, no LLM) into `runs/01_regen`: Editor compile clean (0 errors), playtest 13 passed / 0 failed / 4 skipped.
