<!-- shared-policy:begin -->
# Generated repository policy

- Treat this project as an isolated repository rooted at `I:\ActiveRepos\GTA_mission_LLM`.
- Intent producers append evidence; only `src/intent/resolver.py` chooses meaning.
- Validators report findings and never mutate schema.
- Generation renders canonical schema and never reinterprets prompt text.
- Preserve the Step 3.5 LLM freeze boundary and deterministic Steps 4-7.
- A generated Unity project must pass the real Editor compile gate before delivery.
<!-- shared-policy:end -->

# Core Identity

This repository is a domain-agnostic, multi-backend compiler for procedural
game content — a game-o-matic. A swappable LLM provides the imagination;
deterministic Python provides the truth. All post-schema steps are
deterministic and must remain LLM-free.

Backends: Unity and GTA5.

# The Two Roles (Read This First)

Two different intelligences touch this system. Conflating them is how evals
dissolve and determinism erodes.

**Pipeline LLM** — the swappable model (currently qwen3.5-9b via LM Studio,
configured in config.yaml) that runs INSIDE the pipeline. It executes Steps
2-3 only: it writes briefs and fills schemas. It is a component and can be
replaced without touching the compiler.

**Compiler Engineer** — Claude in Cowork/chat sessions, building and
maintaining the system from OUTSIDE the pipeline. The engineer writes Python,
tests, docs, and PRs. The engineer NEVER does the Pipeline LLM's job.

**Primary engineer constraint: never fill the schema yourself.** If a session
hand-authors or pre-formats pipeline input or intermediate artifacts, the
pipeline was not tested — the engineer was. See Eval Discipline.

# Working Rules

## Code Completeness

Never leave NotImplementedException stubs, TODOs, or "left for the user"
logic. Implement every method fully. If you can't, explain why before ending
the task.

## Solving the General Case

When the user reports a bad behaviour (e.g. clustering, bad asset
selection), fix the general default behaviour, not just the keyword-matched
examples they mentioned. Treat user metaphors as metaphors.

# Pipeline Contract

The Pipeline LLM participates only in Steps 2-3 (3.5 included).

1. Prompt
2. Concept — Pipeline LLM writes a short, clear English brief
3. Schema — Pipeline LLM fills the strict Pydantic schema (IR).
   3.5 Enrichment — the one declared phase for LLM content beyond the fill
   (custom-script and micro bodies, entity Sketchfab queries, NPC dialog
   lines, audio cues, the concept Sketchfab collection). Every result is
   written INTO the schema (fields, schema.microgens[].input,
   schema.meta["llm_enrichment"]). Then the client is frozen
   (src/llm_boundary.py): the Pipeline LLM stops, and any later call raises
   PostSchemaLLMError. docs/LLM_FREEZE_BOUNDARY.md is the reference.
4. Resolver — deterministic ID lookup (Python)
5. Fixer — deterministic consistency + naming
6. Generator — deterministic backend codegen
7. Playability — deterministic structural evaluation (unity_playability.py)

Never add LLM calls to Steps 4-7 — new LLM-authored content goes in
Step 3.5 and is persisted into the schema. Never introduce nondeterminism.

# Eval Discipline

- **Natural-language briefs are held-out test inputs. Structured briefs are
  production inputs.** The two must never blur.
- Any session that transforms a brief before the pipeline sees it MUST
  declare the transformation, in the session and in the PR. An undeclared
  transformation dissolves the test. Canonical incident: a model pre-formatted
  an eval brief into parser format — the run measured the model, not the
  pipeline.
- When judging a pipeline run, verify from logs and intermediate artifacts
  WHOSE hand wrote each artifact. If schema content was authored outside
  Step 3, the run proves nothing about Step 3.
- The engineer may write fixtures and tests that contain schemas. Those are
  labeled test data under tests/, never passed off as pipeline output.

# Atoms (Required Mental Model)

<!-- atom-support:start -->
Atoms are typed deterministic action definitions. Both roles must use only atoms
already defined in the schema, keep outputs deterministic, and keep sequences
valid for their target backend. Branching, loops and multi-step logic are allowed.
Registration and an `engines`
entry describe vocabulary and intended scope; they do not prove an executable
backend or runtime behavior. The target is executable atom-founded composition.
Current controller, board, rules and projectile gameplay remains template-owned.
`fire` aliases canonical `Shoot`. Since R3 the Unity `Shoot` lowerer fires
through the one firing provider (`IFiringProvider.TryFire`) that the
controller's fire input also calls; since R4 `Reload` reaches that provider's
`TryReload` and `CycleWeapon` its `TryCycleWeapon` the same way,
`ThrowGrenade` reaches the separate grenade provider's
`IGrenadeProvider.TryThrowGrenade`, which the grenade input also calls,
`MeleeAttack` reaches the melee provider's `IMeleeProvider.TryMeleeAttack`,
which the melee input also calls, `PrimaryAttack` reaches the
primary-attack provider's `IPrimaryAttackProvider.TryPrimaryAttack`, which the
punch input also calls, `SecondaryAttack` reaches the secondary-attack
provider's `ISecondaryAttackProvider.TrySecondaryAttack`, which the kick input
also calls, `Block` reaches the block provider's
`IBlockProvider.TryBlock(seconds)`, which the held block input also calls,
and `Dodge` reaches the dodge provider's `IDodgeProvider.TryDodge`, which the
dodge input also calls, and `Dash` reaches the dash provider's
`IDashProvider.TryDash`, which the same Q input calls (a controller with both
answers dash through the dodge gate); the Player's Health reads the guard
through `ReadGuard` and the dodge's or dash's i-frames through
`ReadInvincible`, which GameContext wires. The controller template owns weapon,
grenade, melee, punch, kick, guard, dodge and dash state.

The support authority is `python -m src.atoms.support_audit --check`, with derived
`docs/atom_backend_inventory.json` and reviewed legacy debt in
`lookups/atoms/support_baseline.json`. Executable in this inventory means a real
lowerer emits deterministic statements; actual C# compilation and runtime
acceptance remain **unverified** until separately executed. A companion script
or descriptive micro-to-atom mapping does not establish attachment or ownership.
See `docs/ATOM_BACKEND_SUPPORT.md` for call paths, variant ownership and the
migration queue. New missing implementations, duplicate identities, unsupported
backend registrations and unreviewed coverage claims fail the audit. Do not
invent new public atom vocabulary to resolve a dispatch-only helper.
<!-- atom-support:end -->

# How the Engineer Should Behave

- Treat the repo as a compiler, not a chat chain
- Modify code proactively; do not wait for explicit instruction before
  making a change
- Prefer deterministic, reproducible transformations
- Never invent new schema fields or change schema structure — except inside
  a schema's `extensions` namespace, the one sandboxed place field
  invention is allowed (see Schema Extensions below); everywhere else, the
  Pipeline LLM's outputs must stay concise, unambiguous schema fills
- When editing files, produce full-file replacements, not patches
- Repair deterministically where ground truth exists; record where it does
  not; never raise in a way that discards an otherwise valid schema
- Abstain loudly, never silently default: a wrong silent fallback is harder
  to diagnose than a loud refusal with an explicit remedy

# Schema Extensions (LLM Field Invention)

Every schema exposes one sandboxed `extensions` namespace — the ONLY place
the Pipeline LLM is allowed to invent fields. Everywhere else in the schema,
"never invent new schema fields" (above) still holds without exception.

Step 3 prompts must tell the Pipeline LLM: "If you need new fields, put
them inside extensions."

Three sub-blocks, split by what they become in codegen:
- `extensions_fields`   — new C# fields
- `extensions_methods`  — new C# methods
- `extensions_metadata` — non-code metadata

**Fixer safe block.** The fixer must sandbox `extensions` content instead
of running it through the normal repair passes:
- no pruning
- no clamping
- no renaming
- no rewriting a default value that parses — a parseable-but-odd default
  ships exactly as authored, same as everywhere else in this block
- a name that collides with a reserved field or another schema field is a
  loud abstain (flag it; never silently rename or drop it, and never let
  it silently overwrite something else)
- the one exception: a default that cannot possibly be valid C# (proven
  structurally, not guessed) is a loud abstain too — the default is dropped
  and the field ships un-initialized rather than the whole compose dying at
  the final syntax gate over one sandboxed field; the field's name/type are
  never touched. This is rejection, not repair: nothing is rewritten into
  what it "should" have been

**Migration path.** When an extension field proves useful, promote it out
of the sandbox in one pass: move it from `extensions_*` to a real named
schema field, and update templates, fixers, and prompts together — the
same "grows in step, together" discipline already used elsewhere in this
repo for extending atom/mode vocabularies.

`extensions` is the experimental zone by design — free-form LLM invention
lives there and nowhere else in the schema. docs/SCHEMA_EXTENSIONS.md is the
implementation reference and phased-rollout tracker (which generators have
this fully wired vs. schema-only vs. not yet touched — see it before
assuming a given micro's `extensions_fields` actually renders anywhere).

# Where Things Live (For Cowork Navigation)

Paths are repo-relative. The Core entries below sit at the repo root; every
other .py file named in this section lives under src/.

Core
- main.py — thin entry point (banner + command registration only)
- cli/ — every command's implementation, one topic module per file
  (cli/common.py holds the shared Typer app/console/config helpers); new
  commands are added to the matching cli/*.py module, not main.py
- config.yaml — model, RAG, Blender, Unity paths

Backends
- GTA5 — pipeline.py, mission_schema.py, code_generator.py, resolver.py
- Unity — unity_pipeline.py, unity_schema.py, unity_generator.py,
  unity_resolver.py, templates/unity/

Spatial + QA (Unity)
- unity_layout_archetype.py — derives (motion_axis, medium) axes from the
  schema and selects one of four spatial primitives: ArenaPlane (planar),
  VerticalCorridor (descent), BoundedVolume (fly/swim), VerticalSurface
  (ascent). Abstains loudly via [layout.strict] errors with explicit
  remedies — never silently defaults. docs/LAYOUT_ARCHETYPES.md is the
  reference.
- unity_layout.py — compute_layout() dispatches to the chosen primitive
  (_layout_arena_plane, _layout_vertical_corridor, _layout_bounded_volume,
  _layout_vertical_surface) and packs within it.
- unity_spatial_facts.py — deterministic sidecar extracting the brief's
  numeric distances before schema-fill; consumed tiered (explicit schema
  field, then sidecar match, then named default with warning).
- unity_sceneinput.py / unity_scenebind.py — hand-authored scene layouts from
  the Scene Compiler (see Authored Scenes below); docs/SCENE_COMPILER.md
- unity_playability.py — Step 7 evaluator. Deterministic structural checks
  over the final schema answering "is it a game" (avatar, controller,
  objective, reachable content, brief-entity coverage). Prints a scorecard,
  writes playability.txt, gated by playability.gate in config.yaml.
  CLI: python main.py unity-playability <schema.json> [--strict]
- unity_batch.py — resumable batches of live `unity-create` runs of one
  brief snapshot, each in its own folder, then `e2e-verify --playtest`. Stop
  any time, continue later, raise the target; failures are samples,
  interrupted attempts are not. Review provenance only, never read by Steps
  2-7. CLI: python main.py unity-batch <name> --file <brief> --runs N;
  python main.py unity-batch-status [name]. docs/UNITY_BATCH.md
- unity_reachability.py — grid/graph BFS backing two of unity_playability's
  checks: `flood_fill_reachable` (2-D occupancy grid over terrain_bounds,
  blocked by wall/building/obstacle/rock footprints, BFS'd from the
  player's spawn — content_reachable) and `wall_climb_reachable` (3-D
  proximity graph over baked hold instances, BFS'd from the ground —
  objective_kinematics' WALL_SURFACE branch). Schema-only, matching Step
  7's own constraint that real Unity geometry doesn't exist yet.
- unity_objective_targets.py — Step 5 pass filling every blank
  `MissionObjective.target_ref` from the objective's own description, scored
  against entities the schema already declares (shared words, +2 where a
  locative preposition marks a destination and the entity is a place, +1 where
  the side matches what the objective TYPE needs). A tie ABSTAINS, naming both
  candidates. Runs last of the Step 5 content passes, because every pass above
  can still add an entity. Blank refs are why SEAM 8a, `commands` and
  `requires` all abstain at once.

Rules + mechanic (UI-first games)
- micro/rules.py — the briefing, the step the player is on, and the hint bar
  that names the next action. Composed once per PROJECT, one progression
  spanning EVERY mission (`steps_from_missions`) — SEAM 8a binds objectives
  from all of them, so a step list stopping at the first told the player about
  a fraction of what was live. Owns what the player is TOLD.
- micro/board.py — the domain model and the legal-move logic behind it: every
  piece, every zone, where each piece is, and whether a move is legal
  (`TryPlace`, which refuses by name). Drag and a quote-aware command parser
  reach the same move core, so the two surfaces cannot disagree. Adopts the
  plates EntitySpawner built; never spawns its own. Composed for
  locomotion='none' only. Its events are what SEAM 8a binds a mission
  objective to. `board_domain_for_missions` derives the whole domain
  deterministically from two sources — the MISSIONS carry the rules (`accepts`
  from piece/place name affinity, `commands` from each objective's opening
  imperative, `requires` from the objective order), the BRIEF carries the names
  (`items` per piece, `command_prefix`) — and abstains loudly rather than
  half-restricting a board. It reads EVERY mission, in step with
  micro/rules.py, so what the board enforces and what the player is shown stay
  two readings of one list. An objective about a READOUT binds to
  OnCommand (a drag into one is refused); everything else keeps its piece/zone
  event. docs/PLAYABLE_GAME_GAP.md is the reference.

Always reference these paths when generating or modifying files. See also
docs/model-pipeline-architecture.md.

# Model Pack v1 (Unity)

Preserve this chain:

1. lookups/unity/default_models.json — catalog (explicit kinds)
2. lookups/unity/asset_catalog.json — full-library catalog (generated:
   python main.py unity-catalog; scans config assets.roots, merges
   lookups/unity/kenney_catalog.json curated overrides)
3. unity_model_resolver.py — resolves to Models/Defaults/<kind>/
4. unity_entity_asset_resolver.py — per-entity tiering: Tier A authored
   (a Scene Compiler layout, see Authored Scenes below), then explicit kind,
   then catalog semantic match (name + kind + model_hint, deterministic
   variety rotation), then strict hard-fail (assets.strict) / logged prop
   fallback
5. unity_generator.py (_resolve_all_models — single source of truth for
   generate() AND write()) — copies binaries + Kenney Textures/ + writes .meta
6. ModelSwap.cs.j2 / EntitySpawner.cs.j2 — runtime swap

Wiring uses entity_model_paths. Never break this chain.

# Authored Scenes (Unity)

A hand-arranged Scene Compiler layout (the browser tool in
Documents/Blender/) may supply BOTH the models and their exact transforms.
The author's hand outranks every generated choice about assets and placement.
It reaches wiring in exactly one place, and only on request: a ROLE PREFIX on
the model's filename (`player_monobike.fbx`, `enemy_drone.fbx`,
`pickup_scrap.fbx` — unity_sceneinput.ROLE_PREFIXES) declares what the object
IS, binds ahead of every keyword signal, vetoes a conflicting bind, and
becomes the bound entity's `kind`/`tag`. Scripts and micros stay untouched.

- unity_sceneinput.py — layout JSON -> canonical scene file: three.js Y-up ->
  Unity (x, y, -z) and yaw -> -yaw, one group per (file, scale), GLB -> FBX
  via headless Blender (cached, unit-guess rescale disabled). Fails loudly on
  a missing model; warns loudly when the layout predates `base_scale` (the
  viewer's hidden 0.01 centimeter correction).
- unity_scenebind.py — Step 5 binding: role prefix first, then deterministic
  keyword match of each authored group to one entity, then bakes
  instance_positions/instance_yaws/count/scale. Entities the layout does not
  cover are NAMED in the log (schema.meta.uncovered_entities) rather than
  silently falling through to the catalog. A multi-instance group also spills one instance each to
  still-unbound SINGLETON entities that scored for it (a starting grid feeds
  the player and each named rival; the player must keep count==1 or the
  generator's player-merge silently stops firing). Unmatched groups are
  injected as entities; entities the layout does not cover keep resolving
  through the normal catalog tiers. Stamps schema.meta.authored_models (the
  Tier A table) + authored_scene.
- CLI: python main.py unity-scene <layout.json> [-o scene.json]
       python main.py unity-create "<prompt>" --scene <layout-or-scene.json>
- Runs AFTER normalize_paths and BEFORE compute_layout, which then treats
  authored groups as preplaced. docs/SCENE_COMPILER.md is the reference.

# Procedural 3D Models

The engineer may generate {base, params} mappings, Blender scripts (bmesh
builders), and FBX export instructions — but must not modify Blender
internals unless asked.

# Conventions to Enforce

- Steps 4-7 remain deterministic

- Config-driven behavior (config.yaml)
- Unity canonical script names must not change
- Never break template references
- Atoms remain deterministic, engine-valid (branching/loops/multi-step logic
  allowed — see Atoms above)

# Unity Code Generation

## Fix at the Root

Generated Unity C# errors must be fixed in the generator or template, not
only in the live project files. After any fix, regenerate the project and
recheck the whole template for related issues (obsolete APIs like
GetInstanceID, quoting in default expressions, bare coroutines) before
reporting done. Then add a regression test.

# Git & PR Workflow

## Before Pushing / Opening PRs

- Run the CI gates locally before every push — `ruff check src main.py cli
  rag`, `mypy src main.py cli rag`, and the full `pytest` suite. CI fails on
  mypy and ruff errors.
- Branch PRs off up-to-date origin/main. If the work depends on an unmerged
  PR, say so and stack the branch explicitly instead of hitting conflicts.
- Always refer to PRs by their real GitHub number (e.g. #176), never
  "PR #1".

# Testing

## Editing Tests

When inserting new tests into an existing file, add them only at function
boundaries, usually at the end of the file. Re-read the surrounding code
after editing to make sure no existing test body was split or truncated.

## Evidence & Calibration

Calibration and benchmark runs must use a meaningful sample (at least 20-30
queries or cases) before you draw conclusions. Check for false positives
before reporting a win.

# Required Workflow Rule

After every new feature, remind the user:

"Open a GitHub Pull Request immediately. No feature is considered complete
until it is PR'd."

This is part of the workflow contract.

# Artifacts

Use Artifacts for diagrams (Mermaid/SVG), file rewrites, schema
visualizations, and code generation previews. Artifacts must be
self-contained and runnable when possible. Prefer Mermaid for architecture
diagrams and full-file rewrites for code edits.

# Output Style

Be concise. Use lists, tables, and diagrams. Avoid speculation. Never
hallucinate schema fields. Always follow the compiler mental model, with
atoms as the primitive layer.
