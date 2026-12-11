# Atom/backend support, mechanic ownership and typed bindings (S0-S5)

The S0 support audit was integrated with main `c83646b240fb4222ac112777fee1761d656acca1`
after the #282 squash merge. S2 later made selected rendered C# source authoritative
for consumer-visible APIs. Its verbatim restore of Step 3.5 code now stops at
fragments Roslyn proves unable to compile: `src/unity_authored_reject.py`
rejects and records them, never rewrites them, so one bad fragment no longer
fails the whole Editor compile (`docs/REPO_DRIFT_REMEDIATION.md`, "S2
follow-up"). S3 adds structural mechanic connection and ownership
closure in [MECHANIC_OWNERSHIP.md](MECHANIC_OWNERSHIP.md). No gameplay
implementation, public vocabulary, or runtime owner is changed by S3.

## Branch readiness

Integration status checked November 4, 2026:

| PR | Work | Audit dependency | Disposition |
| --- | --- | --- | --- |
| #279 | Persist composed controller/micro selection | Required for later replay integration, not S0 inventory | Leave separate draft open |
| #280 | Complete Step 3 brief and beta startup | Independent of dispatch/ownership inventory | Leave separate draft open |
| #281 | Phase 0 authority and compilation infrastructure | Independent of S0; overlaps #282 | Leave separate draft open |
| #282 | Intent authority, registry pilot and infrastructure | Integrated prerequisite for current main | Merged as `c83646b`; shared-policy generation preserved |

PR #282 is merged. Its validated tree passed the real Unity Editor compile gate
(run `41793840269`); earlier missing-license reports are historical. Unity
credentials are configured. This S0 integration still requires its own Python,
generated-C# and Unity CI results; the earlier run is not evidence for this head.
The generated shared policy remains owned by
`docs/policies/shared-agent-guidance.md` and `tools/sync_agent_guidance.py`.
This slice does not change review requirements, protection, secrets or gates.

## Authority and meaning

Run from the repository root:

```sh
python -m src.atoms.support_audit --check
python -m src.atoms.ownership_audit --check
```

The command inspects actual atom definitions, aliases, backend dispatch tables,
all registered micro variants, and the standalone/composed call paths. It emits
no pipeline schema and invokes no LLM. The checked-in machine-readable result is
[atom_backend_inventory.json](atom_backend_inventory.json). CI runs the command
and the mutation tests in `tests/test_atom_support_audit.py`.

| Classification | Meaning | What it does not establish |
| --- | --- | --- |
| executable | Registered backend lowerer emits deterministic statements for the emission fixture | C# binding, correct host, physics timing, or runtime behavior |
| descriptive | Definition advertises this backend but no lowerer exists | Execution through a different template is not execution of this atom |
| unsupported | Backend excluded by AtomDef.engines | No inference from another backend's implementation |
| internal | Dispatch-only helper without a public AtomDef | Not new public vocabulary or proof of schema reachability |

`runtime_acceptance` is **unverified** throughout. This is a structural and
emission audit, not semantic compilation or Unity/GTA runtime acceptance. The
twelve bound emission cases under `tests/fixtures/` are engineer-authored synthetic
fixtures for guarded seams. All other public lowerers use AtomDef defaults.
They are never presented as real Pipeline LLM output or actual scene bindings.

## Observed baseline

| Backend | Executable lowerers | Descriptive gaps | Unsupported definitions | Dispatch-only helpers |
| --- | ---: | ---: | ---: | ---: |
| Unity | 80 | 16 | 0 | 0 |
| GTA5 | 26 | 0 | 70 | 0 |

The Unity gaps are AimDownSights, Ascend, Boost, Brake, Dash, Descend, Grab,
Interact, Nitro, OpenInventory, OpenMap, Pause, Pitch, RollPlane, Throttle and
UseItem, all baselined for S6. `fire` remains an alias of
canonical `Shoot`, which R3 lowered (see
"Shared firing provider" below). R4 lowered `Reload`, the first S6 behavior
(see "Shared reload gate" below), `CycleWeapon`, the second (see "Shared
weapon-cycle gate" below), `ThrowGrenade`, the third and the first on its
own contract (see "Shared grenade gate" below), `MeleeAttack`, the fourth,
on a third contract (see "Shared melee gate" below), `PrimaryAttack`, the
fifth, on a fourth contract and the melee swing's strike (see "Shared
primary-attack gate" below), `SecondaryAttack`, the sixth, on a fifth
contract and the same strike (see "Shared secondary-attack gate" below), and
`Block`, the seventh, on a sixth contract whose guard reaches the Player's
Health (see "Shared block gate" below), and `Dodge`, the eighth, on a seventh
contract whose i-frames reach the Player's Health (see "Shared dodge gate"
below), and `Dash`, the ninth, on an eighth contract that shares the dodge's
Q key, fields and i-frames bridge (see "Shared dash gate" below).

## R1 vocabulary decisions (S0 follow-up closed)

R1 closed all 16 `S0-followup-*` baseline entries. No entry was closed by
re-labelling: each one either got a single owner, a registration backed by a
real lowerer, or retirement.

**Identity policy: one owner per token.** A token is an atom's canonical name or
alias, compared case-insensitively. `src/atoms/__init__.py` builds the lookup
index with `_build_alias_index`, which raises at import when two atoms claim one
token. First-registered-wins, which made a lookup depend on module order, is
gone. The audit still reports any collision as an unreviewed identity conflict.

| Token | Owner | Dropped from | Why | Lookup change |
| --- | --- | --- | --- | --- |
| pause | Pause | Wait | Canonical name outranks an alias; matches the controller `pause` ability and the `Pause` input action | `pause` was Wait, now Pause |
| roll_evade | Dodge | Dash | Evade family (`dodge`, `evade`, `sidestep`); Dash keeps `dash`, `quick_step` | was Dash, now Dodge |
| thrust | Throttle | ApplyForce | The controller's Thrust section is throttle-driven; ApplyForce keeps `push`, `add_force` | none |
| kick | SecondaryAttack | ApplyImpulse | The fighting variant defines kick as secondary_attack; ApplyImpulse keeps `impulse`, `knockback` | none |
| look_at | CameraLookAt | LookAt (dialog) | Already the camera's; the NPC head-look keeps `npc_look_at`, `head_look` | none |

Unity code generation dispatches on the raw atom name (`_SNIPPETS.get`), never
through aliases, so no generated C# changes. Alias lookups feed
`atom_snippet()`, the mechanics playtest's category label and the CLI only.

**Dispatch-only helpers: registered.** SayLine, PlayDialogAudio, Gesture, LookAt
and EndDialog already had `AtomDef`s (`src/atoms/dialog.py`) and real Unity
lowerers, but were never added to `ALL_ATOMS`. They are now registered as
`engines=["unity"]` in a new `dialog` category. `dialog` is not in
`_SEQUENCE_ATOM_CATEGORIES`, so the Step 3 prompt vocabulary is unchanged; their
callers remain the npc_dialog micro and its companion sequence.
WireTriggerToEscortObjective joins its registered `wiring` siblings with the
same parameters `MicroComposer` already passes. No new token was invented: each
name existed with a lowerer before R1.

**Unregistered capability names: retired.** InitDialogSystem, BarkOnSight,
EnableNavMesh, SetAIBehavior, EnableParticles and EnablePostProcessing were
built by `capability_resolver` and folded into `schema.atoms`. None was
registered or had a lowerer, so each reached GameSequencer as a `// TODO`
comment that read like scene setup but did nothing. Registering them would have
invented public vocabulary with no executable meaning, so they were retired.
Nothing else consumes the `dialog`, `ai` and `vfx` capabilities either: micro
selection (`unity_compose.subsystems_for`) reads `capabilities.controller` alone,
so declaring them adds no dialogue, statemachine or trigger micro, and
`capabilities_to_active_microgens` is descriptive only. Wiring them into
selection would change generated projects and is left to a later slice. Each
declared one, with the params no lowerer consumes (`dialog.system`,
`dialog.bark_on_sight`, `ai.pathfinding`, `ai.behavior`, `ai.detection_range`,
`vfx.particles`, `vfx.post_processing`), is named in a Step 5 fix message rather
than emitted as placeholders. A saved schema that already holds one of these names still lowers
to the same `// TODO` comment on replay; schemas are never rewritten.

## Typed atom bindings (R2, S4)

`src/atom_bindings.py` derives, for every atom-carrying schema field, the route
that starts it, and persists the record in `schema.meta["atom_bindings"]`
(`version: 1`, `backend: "unity"`):

| Route source | Host class | Host | Phase | Trigger |
| --- | --- | --- | --- | --- |
| `atoms` | `GameSequencer` | `_GameSequencer`, every gameplay scene | `start_coroutine_once` | `scene_load` |
| `entities[<name>].atoms` | `<Name>Behavior` | `EntitySpawner.AddComponent`, scenes hosting the group | `start_coroutine_loop` unless the sequence despawns | `entity_spawn`, `player_contact` or `death` (below) |
| `scripts[<name>].atoms` | the custom script | its `attach_to` scene object | `start_coroutine_once` | `scene_load` |

Each atom in a route carries its provider: the Unity lowerer it reaches
(`src/atoms/backends/unity.py:_wait`), or a status saying why there is none.

- **Per-build reference validation.** Atom names in schema data are dynamic
  references the static audit cannot see. Unity dispatches on the raw name, so
  an alias (`delay`), an unregistered name, a descriptive atom with no lowerer
  or an atom excluded from Unity lowers to a `// TODO` comment. Each one is
  named as a warning (`alias`, `unregistered`, `descriptive`, `unsupported`);
  nothing is rewritten.
- **Host-relative atoms.** Each lowered atom records the host members its
  emitted C# depends on (`host_members`), read from the exact snippet generation
  emits: the host's `transform`, a bare `GetComponent*` it does not add itself,
  or a bare `SendMessage`. `_GameSequencer` carries only a Transform and the
  sequencer, so a host-relative atom there (`Teleport`, `MoveTo`, `SetModel`)
  provably changes no gameplay object and is warned, naming the remedy (author
  it in the target entity's atoms). Entity and custom-script hosts can carry
  what such an atom needs, so they record the evidence without a warning.
- **One source of truth.** `UnityProjectGenerator.generate` derives the record
  after entity-behavior reconciliation, script preparation and model resolution,
  then places hosts from it. The scene's `_GameSequencer` and the emitted
  `GameSequencer.cs` cannot disagree with what is recorded. A route with no host
  scene (a menu-only build) emits no sequencer and records why.
- **Entity behavior.** An entity's atoms render only into `<Name>Behavior`, so
  reconciliation sets `entity.behavior` to that class. A blank or foreign name
  used to leave the class emitted but never added at spawn.
- **Entity triggers.** `behavior_map.behavior_trigger` reads when a sequence
  starts from the atoms themselves. No schema field holds it. A sequence equal,
  atom by atom and arg by arg, to the canned `collect` or `pickup` sequence is
  `player_contact`: `Start()` makes the entity's own colliders triggers, and
  `OnTriggerEnter` (`OnTriggerEnter2D` for `2D`/`2d_topdown`) runs it once,
  latched, when a collider tagged `Player`, or one whose attached rigidbody is,
  enters. One equal to `die` is `death`: a latched `public void OnDeath()`, and
  no `Start`. EntitySpawner attaches no health component, so nothing sends
  `OnDeath` yet. Every death route carries that finding, and its sequence
  stays dormant instead of playing its death at spawn. Every other sequence is
  `entity_spawn`, started from `Start()` as before. `expand_behavior` matches
  whole words from an explicit word-form table, so `soldier`, `diesel` and
  `purchase` no longer select `die` or `chase`.
- **2D attachment.** An embodied `2D`/`2d_topdown` project places its groups
  through `PlaceRow2D`/`PlaceGroup2DTopDown`, which now add the group's
  behavior class after its `BoxCollider2D`, the same way `SpawnGroup` does.
  Before this, no 2D group ever got its behavior. Those builders still leave
  some groups out: the player, side-scroller `road`/`ground`, and `fx:`
  groups. `atom_bindings.spawner_2d_skip_reason` reports their routes as
  unattached, with the reason. A UI board (`locomotion='none'`) takes the
  generic `SpawnGroup` branch in every game type.
- **`self`.** Every `entity_ref` param that names a scene object reserves
  `self` (any case): the GameObject running the sequence. Each Unity scene
  lookup goes through one helper, `_subject_object`, so the token means the
  same thing in `Despawn`, `SetHealth`, `EquipWeapon`, `MoveToEntity`,
  `Follow`, `CameraLookAt` and `LookAt`. `SpawnEntity.entity_type` is a prefab
  key, not a scene object. `Despawn self` lowers to `Destroy(gameObject);`.
  `GameObject.Find("self")` matched nothing, and a group's own name does not
  match its spawned instances (`<group>_<i>`), so before this every canned
  `collect`/`pickup`/`die` despawn was a no-op. A guard test renders every
  lowerer with each `entity_ref` set to `self` and refuses any
  `Find("self")`. The GTA5 `_despawn` still ignores its `entity` arg and
  deletes the ped nearest the player.
- **`Despawn self` ends with no `yield break`.** `Destroy` is deferred to the
  end of the frame, and destroying the host stops its coroutines. So the
  sequence ends at its next frame yield, and nothing runs on a destroyed
  object. Same-frame atoms after it still run, as authored. A `yield break`
  would drop them silently and make each host's closing `yield return null;`
  unreachable. A Roslyn compile of the canned `collect`/`pickup`/`die`
  behaviors against the Unity reference assemblies asserts no CS0162.
- **Destroying a shared host.** `AtomBinding.destroys_host` records a lowered
  atom whose C# destroys the GameObject it runs on, read from the snippet
  (a bare `Destroy(gameObject)`). On an entity route, that is the canned
  despawn. On any scene-level host (`_GameSequencer`, or a custom script's
  `Main Camera`, `Player`, `GameManager` or `_CustomScripts`), it destroys an
  object the scene builds once and shares, every component on it included, so
  it is warned instead of the generic empty-host message. `destroys_host` is
  an additive optional field of `atom-bindings` v1. A saved record without it
  replays identically, except a route that despawns its host (any canned
  `collect`/`pickup`/`die` entity), which drifts once and is re-stamped.
- **Versioned replay.** Pipeline, `unity-validate` and `unity_eval.replay` all go
  through `generate()`. A saved record that matches is confirmed. One that drifts
  is reported route by route. One this compiler cannot read (another version, an
  unknown key) is announced. The schema's atom lists are canonical, so the record
  is re-stamped in each case and never trusted silently. Replaying a saved schema
  twice reproduces an equal record both times (`tests/test_atom_bindings.py`).

Scope limit: the record covers the three schema-data routes above. Wiring atoms
are compiler-selected, not schema data, and stay in `GameWiring`. No gameplay
moves onto a new phase here; S5/S6 add their own bindings before migrating.

## Shared firing provider (R3, S5)

`Shoot` and the controller's fire input now reach one gate, so ammunition,
fire-rate cadence and reload state have exactly one owner.

```mermaid
flowchart LR
  input[Controller.Update fire input] --> gate
  atom[Shoot atom in any route host] --> resolve[FiringProviders.FirePlayer]
  resolve --> gate[IFiringProvider.TryFire on the Player]
  gate -->|Reloading / EmptyMagazine / CoolingDown| refuse[FireResult, nothing spent]
  gate --> shot[TryShoot: hit-scan or pooled round]
  shot -->|pool empty| none[NoProjectile, nothing spent]
  shot --> fired[Fired: one round, cadence restarts]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `templates/unity/micro/controller/FiringProvider.cs.j2`, names in `src/firing_provider.py` | `FireResult`, `IFiringProvider`, `FiringProviders.FirePlayer()` (resolves the provider on the object tagged Player) |
| Implementer | `Controller.cs.j2` with the `shoot` ability (`provides_firing`) | `TryFire()` refuses in a fixed order (Reloading, EmptyMagazine, CoolingDown) and is the only caller of `TryShoot()`; only `TryShoot()` spends ammo or restarts cadence, and only after a round launched |
| Fire input | `Update`: `if (fireDown) TryFire();` | The input no longer carries its own copy of the gate |
| Lowerer | `src/atoms/backends/unity.py:_shoot` | Emits only `FiringProviders.FirePlayer()`; `NoProvider` is a logged error with its remedy, any other refusal a logged warning naming its `FireResult` |
| Typed binding | `AtomBinding.runtime_provider` (`src/atom_bindings.py`) | Records `{contract, host, implementer}` from the lowered C#. The implementer must sit where the resolver looks: only a shooting controller on the `player` target (`firing_provider.HOST_TARGET`, the units `scene.unity.j2` puts on the Player) counts. With no implementer the build warns. When no composed micro emitted the contract either (`contract_emitted`, one check per contract since R4), `generate()` emits it alone in `Assets/Scripts`, so the atom compiles and refuses at runtime without a duplicate type |

Decisions:

- **Shoot takes no parameters.** Its former `fire_rate`, `magazine` and
  `shoot_range` duplicated the weapon loadout (`ControllerSchema.weapons`).
  With one provider they could only be ignored or become a second owner, so
  they were retired. A saved schema that still passes them is named per build
  (`AtomBinding.ignored_args`: the atom "declares no parameters, so arg(s) …
  change nothing"); its args are never rewritten.
- **The first shot is never cooling down.** `_lastFireTime` starts at negative
  infinity. It used to start at 0, which refused every shot for one `fire_rate`
  after scene load, including a `GameSequencer` Shoot at its 0.1 s start delay.
- **One emitter at a time.** The controller micro writes `FiringProvider.cs`
  beside its implementer. `generate()` writes its contract-only copy only when
  a lowered atom needs the contract and `contract_implementers_for` finds no
  implementer. Both read `provides_firing`, so a project never carries two
  copies (CS0101).
- **Record format.** `runtime_provider` and `ignored_args` are additive
  optional fields of `atom-bindings` v1. An R2 record without them replays
  identically; one that lowered `Shoot` as descriptive drifts once and is
  re-stamped.

Evidence: `tests/test_firing_provider.py` (template gate, lowerer, binding,
both generator paths, replay, and a Roslyn compile of the emitted controller,
contract and lowered `Shoot` against the real Unity reference assemblies), the
ownership audit's `shared_firing_provider` route, and the Play Mode acceptance
(`tools/run_firing_provider_acceptance.ps1`, tests in
`tests/unity_firing_provider/`). The Play Mode test drives the provider
directly and through the generated `GameSequencer`. The fire input's call into
the gate is proven structurally: batchmode cannot drive hardware input.

Scope limit: the controller and projectile templates stay the runtime owners
(`protected_template_owners`). R3 shares their gate; it does not migrate them
(S6). Only the Player fires through the provider: entity `Shoot` atoms fire the
Player's weapon, because no other composed class implements the contract.

## Shared reload gate (R4, S6)

`Reload` is the first S6 behavior. It and the controller's reload input (R)
now reach one gate on the same provider, so reload state keeps one owner.

```mermaid
flowchart LR
  input[Controller.Update reload input] --> gate
  atom[Reload atom in any route host] --> resolve[FiringProviders.ReloadPlayer]
  resolve --> gate[IFiringProvider.TryReload on the Player]
  gate -->|AlreadyReloading / MagazineFull / NoReserveAmmo| refuse[ReloadResult, nothing moved]
  gate --> routine[ReloadRoutine: after the weapon's reload_time, reserve -> magazine]
  routine --> fire[TryFire refuses Reloading until it ends]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `FiringProvider.cs.j2`; `firing_provider.ATOM_CALLS` / `ATOM_GATES` | `ReloadResult`, `IFiringProvider.TryReload()`, `FiringProviders.ReloadPlayer()` on the same Player resolver as `FirePlayer()` |
| Implementer | `Controller.cs.j2` with the `shoot` ability | `TryReload()` refuses in a fixed order (AlreadyReloading, MagazineFull, NoReserveAmmo) and is the only caller of `ReloadRoutine()`; only the routine moves rounds |
| Reload input | `Update`: `if (reloadDown) TryReload();` | The input no longer inlines its own checks |
| Lowerer | `src/atoms/backends/unity.py:_reload` | Emits only `FiringProviders.ReloadPlayer()`; `NoProvider` is a logged error with its remedy, any other refusal a logged warning naming its `ReloadResult` |
| Typed binding | `AtomBinding.runtime_provider` | The same `{contract, host, implementer}` record and no-implementer warning as `Shoot` (`_RUNTIME_CONTRACTS` is built from `ATOM_CALLS`) |
| Ownership audit | `unity:AtomDef:Reload`, `shared_firing_provider` | Built by the same `_provider_connection` helper as `Shoot`. The seam requires the routine to be reached from exactly one call site, inside `TryReload()` |

Per-variant coverage. Twelve variants implement the provider: first_person,
third_person, top_down, 2d_platformer, 2d_topdown, 2d_fighting,
platformer_2_5d, flying, swimming, climbing, aircraft and fighting. Each is
rendered and checked structurally, compiled with Roslyn against the real Unity
reference assemblies with the lowered `Reload` and `Shoot`, and run in Play
Mode. Five do not implement it: the three vehicles prune `shoot`, and pointer
and multi_mode render other templates. For those, the tests prove there is no
gate, a build warning, and a contract-only copy, so the atom compiles and
refuses at runtime.

Decisions:

- **Reload takes no parameters.** Its former `reload_time` duplicated the
  weapon loadout's, exactly as `Shoot`'s params did. A saved schema that still
  passes it is named per build (`ignored_args`), never rewritten. `duration` is
  `instant`: the call returns at once and the provider owns the timing.
- **A reload with no reserve is refused.** The old input check started a
  reload whenever the magazine was not full. With an empty reserve that
  blocked firing for a full `reload_time` and refilled nothing. `TryReload()`
  now returns `NoReserveAmmo` and changes nothing.
- **The `reload` ability token renders nothing of its own**, as before R4:
  reload is part of the `shoot` section (a test pins identical output).
- **Incidental compile fix.** The per-variant Roslyn gate found that 2d_platformer
  and 2d_fighting read `jumpForce` without the jump ability that declares it
  (CS0103 on `main`). The 2D jump line is now gated like the field.

Evidence: `tests/test_reload_provider.py` (variant split, per-variant gate,
lowerer, binding, generation with and without an implementer, an entity route,
replay, the ownership seam and its mutations, per-variant Roslyn compiles), and
the Play Mode acceptance. `ReloadProviderPlayModeTests` runs every firing
variant through the lowered atom, hosted by the generated `ArmoryBehavior`
(`entities[Armory].atoms` = `[Reload, Despawn]`), and through the provider's
own gate.

The first acceptance run used `[Reload]` alone and exposed an
`EntityBehavior.cs.j2` defect: a looping sequence of only instant atoms
re-entered itself within one frame. #302 fixed it (one coroutine, a frame
yield per pass). The acceptance host ends in `Despawn` so it runs exactly once;
a looping host would reload every frame.

Scope limit: the controller stays template-owned (`protected_template_owners`)
until every S6 behavior is covered. R4 shares one more gate here; the remaining
baselined controller atoms are still descriptive (see the next section).

## Shared weapon-cycle gate (R4, S6)

`CycleWeapon` is the second S6 behavior. It and the controller's weapon-cycle
input (the scroll wheel) now reach one gate on the same provider, so the
selected weapon keeps one owner.

```mermaid
flowchart LR
  input[Controller.Update scroll input] -->|forward or back| gate
  atom[CycleWeapon atom in any route host] --> resolve[FiringProviders.CycleWeaponPlayer]
  resolve -->|forward| gate[IFiringProvider.TryCycleWeapon on the Player]
  gate -->|SingleWeapon / Reloading| refuse[CycleWeaponResult, nothing changed]
  gate --> routine[SwitchWeapon: next or previous entry, wrapping]
  routine --> ammo[rounds the new magazine cannot hold return to reserve]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `FiringProvider.cs.j2`; `firing_provider.ATOM_CALLS` / `ATOM_GATES` | `CycleWeaponResult`, `IFiringProvider.TryCycleWeapon(bool forward)`, `CurrentWeaponIndex`, `FiringProviders.CycleWeaponPlayer()` on the same Player resolver |
| Implementer | `Controller.cs.j2` with the `shoot` ability | `TryCycleWeapon()` refuses in a fixed order (SingleWeapon, Reloading) and is the only caller of `SwitchWeapon()`; only the routine writes `_weaponIndex` |
| Weapon-cycle input | `Update`, with the `cycle_weapon` ability: `if (scroll > 0f) TryCycleWeapon(forward: true);` and `forward: false` for scroll down | Both input backends read one `scroll` value; neither switches on its own |
| Lowerer | `src/atoms/backends/unity.py:_cycle_weapon` | Emits only `FiringProviders.CycleWeaponPlayer()` (the next weapon); `NoProvider` is a logged error with its remedy, any other refusal a logged warning naming its `CycleWeaponResult` |
| Typed binding | `AtomBinding.runtime_provider` | The same `{contract, host, implementer}` record and no-implementer warning as `Shoot` and `Reload` |
| Ownership audit | `unity:AtomDef:CycleWeapon`, `shared_firing_provider` | Built by the same `_provider_connection` helper. The seam requires both scroll lines to call the gate and `SwitchWeapon()` to be reached from exactly one call site, inside `TryCycleWeapon()` |

Per-variant coverage is the same split as `Reload`: the twelve firing variants
render the gate, compile with Roslyn against the real Unity reference
assemblies with a two-weapon loadout and the lowered `CycleWeapon`, `Reload`
and `Shoot`, and run in Play Mode. The vehicles prune both `shoot` and
`cycle_weapon`; pointer and multi_mode render other templates. For those five
the atom has no implementer: a build warning and a contract-only copy, so it
compiles and refuses at runtime.

Decisions:

- **The gate ships with `shoot`; the ability adds only the input.** Every
  `IFiringProvider` implementer must implement `TryCycleWeapon`, so the gate and
  `SwitchWeapon()` moved from the `cycle_weapon` section into the `shoot`
  section. Without the ability, a one-weapon loadout refuses `SingleWeapon`, and
  an authored multi-weapon loadout can be switched by the atom but not by the
  player. A test pins that `cycle_weapon` adds exactly the scroll input.
- **CycleWeapon takes no parameters.** Its former `weapon_count` duplicated the
  loadout (`ControllerSchema.weapons`), exactly as `Shoot`'s and `Reload`'s
  params did. A saved schema that still passes it is named per build
  (`ignored_args`), never rewritten. The atom always selected the next weapon
  (`next_weapon` is its alias); it gains no direction parameter, so no new
  vocabulary.
- **A one-weapon loadout is refused.** The old input "switched" to the same
  weapon and sent `OnWeaponChanged` every scroll tick. `TryCycleWeapon()` now
  returns `SingleWeapon` and changes nothing.
- **A reload finishes on the weapon it started on.** The old input switched
  mid-reload, so a reload timed by one weapon filled another's magazine.
  `TryCycleWeapon()` refuses `Reloading`, as `TryFire()` does.
- **A switch never destroys rounds.** The magazine is shared across the
  loadout. The old clamp to the new weapon's `magazine_size` discarded the
  excess. Those rounds now return to reserve.

Evidence: `tests/test_cycle_weapon_provider.py` (variant split, per-variant
gate, the ability's input-only diff, both input backends, lowerer, binding,
generation with and without an implementer, an entity route, replay and drift,
the ownership seam and its mutations, per-variant Roslyn compiles), and the Play
Mode acceptance. `CycleWeaponProviderPlayModeTests` runs every firing variant's
two-weapon shooter through the lowered atom, hosted by the generated
`ArsenalBehavior` (`entities[Arsenal].atoms` = `[CycleWeapon, Despawn self]`),
and through the provider's own gate. It walks Switched (with the returned
round), forward and backward wrap, and Reloading through both paths, then
SingleWeapon on the same variant's one-weapon reload shooter.

Scope limit: the controller stays template-owned (`protected_template_owners`)
until every S6 behavior is covered. The remaining baselined controller atoms
are still descriptive. Ammunition stays one shared magazine and reserve;
per-weapon magazines would be a loadout change, not part of this gate.

## Shared grenade gate (R4, S6)

`ThrowGrenade` is the third S6 behavior and the first outside the firing
provider. It and the controller's grenade input (G) reach one gate on a second
contract, `IGrenadeProvider`, so the grenade count keeps one owner. Before R4
the input spent a grenade and then returned when no `grenadePrefab` was
assigned. No generator ever assigns one, so a generated game threw nothing.

```mermaid
flowchart LR
  input[Controller.Update G input] --> gate
  atom[ThrowGrenade atom in any route host] --> resolve[GrenadeProviders.ThrowPlayer]
  resolve --> gate[IGrenadeProvider.TryThrowGrenade on the Player]
  gate -->|NoGrenades| refuse[GrenadeResult, nothing changed]
  gate --> launch[LaunchGrenade: assigned prefab, or BuildFallbackGrenade]
  launch --> fuse[GrenadeFuse: after fuseTime, TakeDamage to every body in blastRadius]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `GrenadeProvider.cs.j2`; `src/grenade_provider.py` | `GrenadeResult` (Thrown, NoProvider, NoGrenades), `IGrenadeProvider.TryThrowGrenade()`, `GrenadesLeft`, `GrenadeProviders.ThrowPlayer()` on the Player resolver |
| Registry | `src/provider_contracts.py` | `CONTRACTS = (FIRING, GRENADE)` at #324 (`MELEE` added since, see "Shared melee gate"): the controller micro, atom bindings, the generator's contract-only copy and the ownership audit loop over it instead of naming a contract. Duplicate atoms, calls or contract names fail at import |
| Implementer | `Controller.cs.j2` with the `throw_grenade` ability (`provides_contract`) | `TryThrowGrenade()` refuses NoGrenades, otherwise spends one and is the only caller of `LaunchGrenade()`. Only the gate decrements `_grenadesLeft` |
| Fallback grenade | `BuildFallbackGrenade()`; `GrenadeFuse.cs.j2` | With no prefab, a 0.25 m sphere with a `GrenadeFuse`. 2D variants swap the 3D collider for a `CircleCollider2D` and launch with a `Rigidbody2D` along the facing. The grenade ignores the thrower's colliders. The fuse syncs transforms, queries 3D and 2D colliders, sends `TakeDamage` once per damage receiver (the nearest object with a `TakeDamage` method, the collider's own or an ancestor's, so a root behind several child colliders is struck once; never the thrower) and removes the grenade |
| Grenade input | `Update`: `if (grenadeDown) TryThrowGrenade();` | Both input backends read G; the input does not check the count itself |
| Lowerer | `src/atoms/backends/unity.py:_throw_grenade` | Emits only `GrenadeProviders.ThrowPlayer()`; `NoProvider` is a logged error with its remedy, `NoGrenades` a logged warning |
| Typed binding | `AtomBinding.runtime_provider` | `{contract: IGrenadeProvider, host: Player, implementer}`. A shooting controller is not a grenade implementer: `ThrowGrenade` with a gun-only Player warns and gets a contract-only `GrenadeProvider.cs` |
| Ownership audit | `unity:AtomDef:ThrowGrenade`, `shared_grenade_provider` | Built by the same `_provider_connection` helper as the firing atoms, with its owner read from template classes implementing `IGrenadeProvider`. The seam also requires the fallback grenade and the fuse's `Detonate()` |

Per-variant coverage is the firing split again: the twelve variants that render
`Controller.cs.j2` keep `throw_grenade`. The vehicles and pointer prune it, and
multi_mode renders another template. For those five the atom has no
implementer: a build warning and a contract-only copy, so it compiles and
refuses at runtime.

Decisions:

- **A second contract, not a fourth firing gate.** Grenades are not part of the
  `shoot` section. A grenade-only controller must not need a gun, and a
  gun-only controller must not implement a grenade gate. Each contract follows
  the ability whose section owns its state.
- **ThrowGrenade takes no parameters.** `max_grenades` would be a second count
  and `throw_force` could only be ignored. A saved schema that passes them is
  named per build (`ignored_args`), never rewritten.
- **The fallback grenade is template-only.** Its fuse time (2 s), blast radius
  (4 m) and damage (60) are serialized controller fields, not schema fields. An
  assigned prefab is thrown as-is and gets no fuse.
- **`throwForce` became `grenadeThrowForce`.** The throw ability declares its
  own `throwForce`; a controller with both abilities declared it twice (CS0102).

Evidence: `tests/test_throw_grenade_provider.py` (88 tests: variant split,
per-variant gate and fallback, the fuse, both input backends, the CS0102
regression, both contracts on one controller, the registry, lowerer, binding,
generation with and without an implementer, a gun-only Player, an entity route,
replay and drift, the ownership seam and its mutations, per-variant Roslyn
compiles), and the Play Mode acceptance. `GrenadeProviderPlayModeTests` runs
every variant's grenade-only thrower through the lowered atom, hosted by the
generated `DepotBehavior` (`entities[Depot].atoms` = `[ThrowGrenade, Despawn
self]`), and through the gate. The atom's grenade is launched, detonates, deals
60 damage to a probe beside it and none to one far away. Two gate throws spend
the rest, then NoGrenades is refused through both paths with no grenade built.
The no-provider case covers no Player and a gun-only Player.

## Shared melee gate (R4, S6)

`MeleeAttack` is the fourth S6 behavior, on a third contract,
`IMeleeProvider`. It and the controller's melee input (V) reach one gate, so
the melee cooldown keeps one owner. Before R4 the input checked the cooldown
itself and called a private `TryMeleeAttack()` that did not refuse, so an atom
calling it would have skipped the cooldown. The strike also stopped at the
first collider in reach that was not the attacker's own object, receiver or
not, and the 2D overlap was centered on the attacker. Review of #326 found a
third: the overlap still reaches half a range behind the attacker, and a
receiver there was struck before one ahead. A failing Play Mode test proved
each before its fix (`docs/REPO_DRIFT_REMEDIATION.md`, "R4
progress: MeleeAttack").

```mermaid
flowchart LR
  input[Controller.Update V input] --> gate
  atom[MeleeAttack atom in any route host] --> resolve[MeleeProviders.MeleePlayer]
  resolve --> gate[IMeleeProvider.TryMeleeAttack on the Player]
  gate -->|CoolingDown| refuse[MeleeResult, nothing changed]
  gate --> strike[MeleeStrike: overlap ahead, along the facing in 2D]
  strike --> receiver[each collider's damage receiver; skip none, the attacker, and wholly behind]
  receiver -->|nearest| hit[TakeDamage once: Struck]
  receiver -->|none| miss[Missed, cooldown still restarted]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `MeleeProvider.cs.j2`; `src/melee_provider.py` | `MeleeResult` (Struck, Missed, CoolingDown, NoProvider), `IMeleeProvider.TryMeleeAttack()`, `MeleeProviders.MeleePlayer()` on the Player resolver |
| Registry | `src/provider_contracts.py` | `CONTRACTS = (FIRING, GRENADE, MELEE)`, mode `shared_melee_provider`. No consumer changed: the micro, bindings, generator and audit already loop over the registry |
| Implementer | `Controller.cs.j2` with the `melee_attack` ability (`provides_contract`) | `TryMeleeAttack()` refuses CoolingDown (`Time.time < _lastMeleeTime + meleeCooldown`), otherwise restarts the cooldown and is the only caller of `MeleeStrike()`. Only the gate writes `_lastMeleeTime` |
| Strike | `MeleeStrike()`, which calls `StrikeAhead(meleeDamage, meleeRange, meleeRange * 0.5f)` (shared with the punch since the PrimaryAttack step), `StrikeReceiver()`, `ReceivesDamage()` | Syncs transforms and overlaps ahead of the attacker (3D along `transform.forward`, 2D along `_facing` on 2d_fighting and +x elsewhere). A collider whose bounds lie wholly behind the attacker along that facing is skipped, though the overlap reaches it. Each collider's receiver is resolved by `GrenadeFuse`'s rule (the nearest object, itself or an ancestor, with a `TakeDamage` method); a collider with none is skipped, and the attacker is never struck in either direction of the hierarchy. The receiver whose collider bounds lie nearest the attacker gets `TakeDamage` once |
| Melee input | `Update`: `if (meleeDown) TryMeleeAttack();` | Both input backends read V; the input does not check the cooldown itself |
| Lowerer | `src/atoms/backends/unity.py:_melee_attack` | Emits only `MeleeProviders.MeleePlayer()`; `NoProvider` is a logged error with its remedy, `CoolingDown` a logged warning. `Struck` and `Missed` both swung and log nothing |
| Typed binding | `AtomBinding.runtime_provider` | `{contract: IMeleeProvider, host: Player, implementer}`. A shooting or grenade controller is not a melee implementer: `MeleeAttack` with such a Player warns and gets a contract-only `MeleeProvider.cs` |
| Ownership audit | `unity:AtomDef:MeleeAttack`, `shared_melee_provider` | Built by the same `_provider_connection` helper. The seam also requires the gate's cooldown refusal, the swing's `StrikeAhead` call, and the strike's `StrikeReceiver(c.gameObject)` lookup and its `if (inFront < 0f) continue;` skip (`_STRIKE_TOKENS`, shared with the punch) |

Per-variant coverage is the firing and grenade split again: the twelve variants
that render `Controller.cs.j2` keep `melee_attack`. The vehicles and pointer
prune it, and multi_mode renders another template. For those five the atom has
no implementer: a build warning and a contract-only copy, so it compiles and
refuses at runtime.

Decisions:

- **A third contract, not a firing or grenade gate.** Melee state lives in its
  own `melee_attack` section. A melee-only controller needs no gun or grenades.
- **The cooldown is a timestamp.** `_lastMeleeTime`, like the firing gate's
  `_lastFireTime`, replaces the `_meleeCooldown` countdown `Update` decremented,
  so the gate's cooldown runs out whether or not `Update` runs.
- **One target, the nearest receiver in front.** A melee swing strikes one
  body, as before; "nearest" is measured from the attacker to each receiver's
  collider bounds, among those not wholly behind the attacker. The test is a
  half-space on the bounds' farthest point along the facing, not a cone: the
  overlap's center and radius are unchanged from before R4. Receiver resolution is `GrenadeFuse`'s, copied into the controller as
  private helpers. A shared script would add a global type name beside
  LLM-authored classes; a test pins the two copies equal.
- **Missed is not a refusal.** It restarts the cooldown and the atom logs
  nothing, as a hitscan `Fired` that hits nothing logs nothing.
- **MeleeAttack takes no parameters.** `damage`, `range` and `cooldown` are
  the controller's serialized fields (25, 1.5 m, 0.8 s); a cooldown here would
  be a second one. A saved schema that passes them is named per build
  (`ignored_args`), never rewritten. Its duration is `instant`.

Evidence: `tests/test_melee_provider.py` (89 tests: variant split, per-variant
gate and strike, the receiver rule against `GrenadeFuse`'s, both input
backends, all three contracts on one controller, the registry, lowerer,
binding, retired args, generation with and without an implementer, gun-only
and grenade-only Players, an entity route, replay and drift, the ownership seam
and its mutations, per-variant Roslyn compiles), and the Play Mode acceptance.
`MeleeProviderPlayModeTests` runs every variant's melee-only attacker through
the lowered atom, hosted by the generated `DojoBehavior`
(`entities[Dojo].atoms` = `[MeleeAttack, Despawn self]`), and through the gate,
with a floor, a sword under the attacker, the attacker's own `TakeDamage`, a
near enemy, a rig and an enemy 0.5 m behind (in reach, and nearer than the
enemy ahead). Only the near enemy is struck,
CoolingDown is refused through the gate, the resolver and the atom, the rig's
root is struck once, a Missed swing logs nothing, and neither the attacker nor
the enemy behind is ever struck. The no-provider case covers no Player, a
gun-only Player and a grenade-only Player.

## Shared primary-attack gate (R4, S6)

`PrimaryAttack` is the fifth S6 behavior, on a fourth contract,
`IPrimaryAttackProvider`. It and the controller's punch input (J) reach one
gate, so the punch cooldown keeps one owner. Before R4 the input counted a
`_primaryCooldown` down itself and called a private `TryPrimaryAttack()` that
did not refuse, so an atom calling it would have skipped the cooldown. The
punch also kept the melee swing's pre-#326 strike: it stopped at the first
collider in reach that was not the attacker's own object, receiver or not, and
its overlap, centered 0.6 of its reach ahead with a full-reach radius, reached
0.48 m behind the attacker. A red Editor probe on main's templates proved both
(`docs/REPO_DRIFT_REMEDIATION.md`, "R4 progress: PrimaryAttack").

```mermaid
flowchart LR
  input[Controller.Update J input] --> gate
  atom[PrimaryAttack atom in any route host] --> resolve[PrimaryAttackProviders.PrimaryAttackPlayer]
  resolve --> gate[IPrimaryAttackProvider.TryPrimaryAttack on the Player]
  gate -->|CoolingDown| refuse[PrimaryAttackResult, nothing changed]
  gate --> play[PlayAction punch_light]
  play --> strike[PrimaryStrike -> StrikeAhead, the melee swing's strike]
  strike -->|nearest receiver in front| hit[TakeDamage once: Struck]
  strike -->|none| miss[Missed, cooldown still restarted]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `PrimaryAttackProvider.cs.j2`; `src/primary_attack_provider.py` | `PrimaryAttackResult` (Struck, Missed, CoolingDown, NoProvider), `IPrimaryAttackProvider.TryPrimaryAttack()`, `PrimaryAttackProviders.PrimaryAttackPlayer()` on the Player resolver |
| Registry | `src/provider_contracts.py` | `CONTRACTS = (FIRING, GRENADE, MELEE, PRIMARY_ATTACK)`, mode `shared_primary_attack_provider`. No consumer changed |
| Implementer | `Controller.cs.j2` with the `primary_attack` ability (`provides_contract`) | `TryPrimaryAttack()` refuses CoolingDown (`Time.time < _lastPrimaryTime + primaryCooldown`), otherwise restarts the cooldown, plays `punch_light` and is the only caller of `PrimaryStrike()`. Only the gate writes `_lastPrimaryTime`; `_primaryCooldown` is a read-only view of it |
| Strike | `PrimaryStrike()` -> `StrikeAhead(primaryDamage, primaryRange, primaryRange * 0.6f)` | The melee swing's strike, moved out of `MeleeStrike()` into one helper both gates call with their own damage, reach and overlap center (the punch keeps its 0.6 lead). The helper and the receiver helpers render when either ability is present, once (since the SecondaryAttack step the kick shares them too) |
| Punch input | `Update`: `if (punchDown) TryPrimaryAttack();` | Both input backends read J; the input does not count the cooldown itself |
| Lowerer | `src/atoms/backends/unity.py:_primary_attack` | Emits only `PrimaryAttackProviders.PrimaryAttackPlayer()`; `NoProvider` is a logged error with its remedy, `CoolingDown` a logged warning. `Struck` and `Missed` both punched and log nothing |
| Typed binding | `AtomBinding.runtime_provider` | `{contract: IPrimaryAttackProvider, host: Player, implementer}`. A melee, shooting or grenade controller is not a primary-attack implementer: `PrimaryAttack` with such a Player warns and gets a contract-only `PrimaryAttackProvider.cs` |
| Ownership audit | `unity:AtomDef:PrimaryAttack`, `shared_primary_attack_provider` | Built by the same `_provider_connection` helper. The seam requires the gate's cooldown refusal, the punch's `StrikeAhead` call and the shared `_STRIKE_TOKENS`, so a regressed strike costs the melee and primary routes their seams together |

Per-variant coverage is the firing, grenade and melee split again: the twelve
variants that render `Controller.cs.j2` keep `primary_attack`. The vehicles
and pointer prune it, and multi_mode renders another template. For those five
the atom has no implementer: a build warning and a contract-only copy, so it
compiles and refuses at runtime.

Decisions:

- **A fourth contract, not the melee gate.** The punch lives in its own
  `primary_attack` section with its own damage, reach and cooldown; a brawler
  that punches carries no melee weapon, and V and J stay two attacks.
- **One strike, shared.** The punch strikes exactly as the melee swing does,
  through `StrikeAhead`, rather than a second copy of #326's fix. The punch's
  overlap keeps its pre-R4 center (0.6 of its reach ahead) and the swing its
  own (0.5).
- **The cooldown is a timestamp; the countdown stays readable.**
  `_lastPrimaryTime` replaces the `_primaryCooldown` field that `Update`
  decremented. The controller micro's Step 3 schema prompt had named
  `_primaryCooldown` among the fields `extra_*` bodies may reference, so saved
  schemas may read it. It survives as a read-only property, the seconds until
  the gate accepts the next punch (0 when it would), so those reads compile
  and mean what they meant. A write no longer compiles (CS0200), so the gate
  stays the one place that restarts the cooldown. The prompt now says
  read-only (a prompt change, declared).
- **`punch_light` plays only on an accepted punch** (Struck or Missed), never
  on a refusal, as before R4 when the input checked the cooldown first.
- **PrimaryAttack takes no parameters.** `damage`, `range` and `cooldown` are
  the controller's serialized fields (15, 1.2 m, 0.35 s by default); a
  cooldown here would be a second one. A saved schema that passes them is
  named per build (`ignored_args`), never rewritten. Its duration is `instant`.

Evidence: `tests/test_primary_attack_provider.py` (96 tests: variant split,
per-variant gate and shared strike, one strike for a punch and a swing
together, both input backends, reserved names, the Step 3 prompt, ability
restoration from authored code, authored reads of `_primaryCooldown` compiling
and writes refused (Roslyn), the registry, lowerer, binding, retired args,
generation with and without an implementer, melee-, gun- and grenade-only
Players, an entity route, replay and drift, the ownership seam and its
mutations, inventories, per-variant Roslyn compiles), and the Play Mode
acceptance. `PrimaryAttackProviderPlayModeTests` runs every variant's
punch-only puncher through the lowered atom, hosted by the generated
`GymBehavior` (`entities[Gym].atoms` = `[PrimaryAttack, Despawn self]`), and
through the gate, with a floor, a sword under the puncher, the puncher's own
`TakeDamage`, a near enemy, a rig and an enemy 0.3 m behind (in reach, and
nearer than the enemy ahead). Only the near enemy is struck, CoolingDown is
refused through the gate, the resolver and the atom, the rig's root is struck
once, a Missed punch logs nothing, `punch_light` plays once per accepted punch
and never on a refusal, and neither the puncher nor the enemy behind is ever
struck. The no-provider case covers no Player, a melee-only Player and a
gun-only Player.

## Shared secondary-attack gate (R4, S6)

`SecondaryAttack` is the sixth S6 behavior, on a fifth contract,
`ISecondaryAttackProvider`. It and the controller's kick input (K) reach one
gate, so the kick cooldown keeps one owner. Before R4 the input counted a
`_secondaryCooldown` down itself and called a private `TrySecondaryAttack()`
that did not refuse, so an atom calling it would have skipped the cooldown.
The kick also kept the punch's pre-R4 strike: it stopped at the first collider
in reach that was not the attacker's own object, receiver or not, and its
overlap, centered 0.6 of its reach ahead with a full-reach radius, reached
0.64 m behind the attacker. A red Editor probe on the base templates proved
both (`docs/REPO_DRIFT_REMEDIATION.md`, "R4 progress: SecondaryAttack").

```mermaid
flowchart LR
  input[Controller.Update K input] --> gate
  atom[SecondaryAttack atom in any route host] --> resolve[SecondaryAttackProviders.SecondaryAttackPlayer]
  resolve --> gate[ISecondaryAttackProvider.TrySecondaryAttack on the Player]
  gate -->|CoolingDown| refuse[SecondaryAttackResult, nothing changed]
  gate --> play[PlayAction punch_heavy]
  play --> strike[SecondaryStrike -> StrikeAhead, the shared strike]
  strike -->|nearest receiver in front| hit[TakeDamage once: Struck]
  strike -->|none| miss[Missed, cooldown still restarted]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `SecondaryAttackProvider.cs.j2`; `src/secondary_attack_provider.py` | `SecondaryAttackResult` (Struck, Missed, CoolingDown, NoProvider), `ISecondaryAttackProvider.TrySecondaryAttack()`, `SecondaryAttackProviders.SecondaryAttackPlayer()` on the Player resolver |
| Registry | `src/provider_contracts.py` | `CONTRACTS = (FIRING, GRENADE, MELEE, PRIMARY_ATTACK, SECONDARY_ATTACK)`, mode `shared_secondary_attack_provider`. No consumer changed |
| Implementer | `Controller.cs.j2` with the `secondary_attack` ability (`provides_contract`) | `TrySecondaryAttack()` refuses CoolingDown (`Time.time < _lastSecondaryTime + secondaryCooldown`), otherwise restarts the cooldown, plays `punch_heavy` and is the only caller of `SecondaryStrike()`. Only the gate writes `_lastSecondaryTime`; `_secondaryCooldown` is a read-only view of it |
| Strike | `SecondaryStrike()` -> `StrikeAhead(secondaryDamage, secondaryRange, secondaryRange * 0.6f)` | The strike the melee swing and the punch already share, with the kick's own damage, reach and overlap center (its pre-R4 0.6 lead). `StrikeAhead` and the receiver helpers now render when any of `melee_attack`, `primary_attack` or `secondary_attack` is present, once |
| Kick input | `Update`: `if (kickDown) TrySecondaryAttack();` | Both input backends read K; the input does not count the cooldown itself |
| Lowerer | `src/atoms/backends/unity.py:_secondary_attack` | Emits only `SecondaryAttackProviders.SecondaryAttackPlayer()`; `NoProvider` is a logged error with its remedy, `CoolingDown` a logged warning. `Struck` and `Missed` both kicked and log nothing |
| Typed binding | `AtomBinding.runtime_provider` | `{contract: ISecondaryAttackProvider, host: Player, implementer}`. A punching, melee, shooting or grenade controller is not a secondary-attack implementer: `SecondaryAttack` with such a Player warns and gets a contract-only `SecondaryAttackProvider.cs` |
| Ownership audit | `unity:AtomDef:SecondaryAttack`, `shared_secondary_attack_provider` | Built by the same `_provider_connection` helper, through a seventh `_GATE_PROOFS` entry. The seam requires the gate's cooldown refusal, the kick's `StrikeAhead` call and the shared `_STRIKE_TOKENS`, so a regressed strike costs the melee, primary and secondary routes their seams together |

Per-variant coverage is the firing, grenade, melee and primary-attack split
again: the twelve variants that render `Controller.cs.j2` keep
`secondary_attack`. The vehicles and pointer prune it, and multi_mode renders
another template. For those five the atom has no implementer: a build warning
and a contract-only copy, so it compiles and refuses at runtime.

Decisions:

- **A fifth contract, not the punch's gate.** The kick lives in its own
  `secondary_attack` section with its own damage, reach and cooldown; a
  fighter may kick without punching, and J and K stay two attacks with two
  cooldowns.
- **One strike, shared.** The kick strikes through `StrikeAhead` like the
  swing and the punch, not a third copy of #326's fix. Its overlap keeps its
  pre-R4 center (0.6 of its reach ahead).
- **The cooldown is a timestamp; the countdown stays readable.**
  `_lastSecondaryTime` replaces the `_secondaryCooldown` field that `Update`
  decremented. The controller micro's Step 3 schema prompt names
  `_secondaryCooldown` among the fields `extra_*` bodies may reference, so
  saved schemas may read it. It survives as a read-only property, the seconds
  until the gate accepts the next kick (0 when it would), so those reads
  compile and mean what they meant. A write no longer compiles (CS0200). The
  prompt now says read-only (a prompt change, declared).
- **`punch_heavy` plays only on an accepted kick** (Struck or Missed), never
  on a refusal, as before R4 when the input checked the cooldown first.
- **SecondaryAttack takes no parameters.** `damage`, `range` and `cooldown`
  are the controller's serialized fields (30, 1.6 m, 0.7 s by default); a
  cooldown here would be a second one. A saved schema that passes them is
  named per build (`ignored_args`), never rewritten. Its duration is
  `instant`: the `duration_param` it declared had no `duration` param.

Evidence: `tests/test_secondary_attack_provider.py` (98 tests: variant split,
per-variant gate and shared strike, one strike for a kick, a punch and a swing
together, both input backends, reserved names, the Step 3 prompt, ability
restoration from authored code, authored reads of `_secondaryCooldown`
compiling and writes refused (Roslyn), the registry, lowerer, binding, retired
args, generation with and without an implementer, punch-, melee-, gun- and
grenade-only Players, an entity route, replay and drift, the ownership seam and
its mutations, inventories, per-variant Roslyn compiles), and the Play Mode
acceptance. `SecondaryAttackProviderPlayModeTests` runs every variant's
kick-only kicker through the lowered atom, hosted by the generated
`MatBehavior` (`entities[Mat].atoms` = `[SecondaryAttack, Despawn self]`), and
through the gate, with a floor, a sword under the kicker, the kicker's own
`TakeDamage`, a near enemy, a rig and an enemy 0.3 m behind (in reach, and
nearer than the enemy ahead). Only the near enemy is struck, CoolingDown is
refused through the gate, the resolver and the atom, the rig's root is struck
once, a Missed kick logs nothing, `punch_heavy` plays once per accepted kick
and never on a refusal, and neither the kicker nor the enemy behind is ever
struck. The no-provider case covers no Player, a punch-only Player and a
melee-only Player.

## Shared block gate (R4, S6)

`Block` is the seventh S6 behavior, on a sixth contract, `IBlockProvider`. It
and the controller's held block input (R) reach one gate, and the guard that
gate raises reaches damage. Before R4 the input set a private `_isBlocking`
flag that nothing read: `blockReduction` had no reader and Health had no
guard, so a block absorbed nothing. The flag's line also read dodge's
`_isDodging`, so a controller with block and neither dodge nor dash did not
compile (CS0103 in 12 of 12 variants on main; `docs/REPO_DRIFT_REMEDIATION.md`,
"R4 progress: Block").

```mermaid
flowchart LR
  input[Controller.Update held R input] -->|TryBlock 0| gate
  atom[Block atom in any route host] --> resolve["BlockProviders.BlockPlayer(duration)"]
  resolve --> gate[IBlockProvider.TryBlock on the Player]
  gate -->|InvalidDuration or Dodging| refuse[BlockResult, nothing raised]
  gate --> raise[RaiseGuard: _blockUntil, _lastBlockFrame]
  raise --> fraction[GuardFraction = blockReduction while up]
  context[GameContext bridge, per object] --> read[Health.ReadGuard]
  fraction --> read
  read --> damage[TakeDamage scales each hit by 1 - guard]
  resolve -->|Raised| wait[the atom's step waits duration]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `BlockProvider.cs.j2`; `src/block_provider.py` | `BlockResult` (Raised, Dodging, InvalidDuration, NoProvider), `IBlockProvider.TryBlock(float seconds)`, the read-only `GuardFraction`, `BlockProviders.BlockPlayer(float seconds)` on the Player resolver |
| Registry | `src/provider_contracts.py` | `CONTRACTS = (FIRING, GRENADE, MELEE, PRIMARY_ATTACK, SECONDARY_ATTACK, BLOCK)`, mode `shared_block_provider`. The one call with an argument: `atom_bindings.runtime_provider` matches its prefix, `BlockProviders.BlockPlayer(`. No consumer changed |
| Implementer | `Controller.cs.j2` with the `block` ability (`provides_contract`) | `TryBlock(seconds)` refuses InvalidDuration (NaN, infinite or negative), then Dodging (rendered only with dodge or dash), and is the only caller of `RaiseGuard(seconds)`, the only writer of `_blockUntil` and `_lastBlockFrame`. A raise holds the guard until `_blockUntil` and through the next frame; it never shortens one already up. `_isBlocking` is a read-only view, down mid-dodge |
| Block input | `Update`: `if (blockHeld) TryBlock(0f);` | Both input backends read R; a held key raises the guard each frame |
| Guard on damage | `Health.cs.j2`: `ReadGuard`; `MicroComposer._emit_context` | `TakeDamage` scales each hit by `1 - Clamp01(ReadGuard())` after the armor stat and before the hurt and invulnerability logic. GameContext points each Health on a blocker's target at the `IBlockProvider` on its own object; a blocker with no Health there is a `[compose.block]` warning |
| Lowerer | `src/atoms/backends/unity.py:_block` | Emits `BlockProviders.BlockPlayer(seconds)`, then `WaitForSeconds(seconds)` only when Raised; `NoProvider` is a logged error with its remedy, Dodging and InvalidDuration logged warnings. A non-number duration renders as `float.NaN`, refused by the gate |
| Typed binding | `AtomBinding.runtime_provider` | `{contract: IBlockProvider, host: Player, implementer}`. An attacking-only controller is not a block implementer: `Block` with such a Player warns and gets a contract-only `BlockProvider.cs`. A saved `damage_reduction` is named in `ignored_args` |
| Ownership audit | `unity:AtomDef:Block`, `shared_block_provider` | Built by the same `_provider_connection` helper, through an eighth `_GATE_PROOFS` entry. The seam requires the dodge refusal, the input's gate call, `GuardFraction`, Health's absorb line and the compose bridge, so a damage path that stops reading the guard loses the seam |

Per-variant coverage is the same split as every other provider: the twelve
variants that render `Controller.cs.j2` keep `block`. The vehicles and pointer
prune it, and multi_mode renders another template. For those five the atom has
no implementer: a build warning and a contract-only copy, so it compiles and
refuses at runtime.

Decisions:

- **A sixth contract.** The guard is not an attack: it has its own section, a
  duration rather than a cooldown, and a reader on the damage path. A fighter
  may block without any attack.
- **The guard reaches Health through a GameContext bridge.** Health is a
  separate micro and must not name the controller, so it reads a delegate
  (`ReadGuard`, on `ReadStat`'s pattern) that GameContext wires per object.
  An enemy's Health is never wired to the Player's guard.
- **`duration` replaces `damage_reduction`.** How much a block absorbs is the
  controller's serialized `blockReduction` (0.7 by default), the number the
  held key already used; a second fraction per atom would be a second owner.
  What the atom needs is how long to hold the guard: `duration` in seconds,
  default 1.0, 0 for one frame. Its duration is `duration_param`, and the step
  lasts as long as the guard when Raised.
- **The flag stays readable.** The Step 3 prompt names `_isBlocking`, so saved
  schemas may read it; reads compile, a write is CS0200. The prompt now says
  read-only (a prompt change, declared).
- **A refused raise never re-times.** An unparseable or non-finite duration is
  emitted as what it is and refused by the gate by name, never defaulted.

Evidence: `tests/test_block_provider.py` (103 tests: variant split,
per-variant gate and read-only flag, the dodge refusal with dodge and with
dash, both input backends, reserved names, the Step 3 prompt, ability
restoration, Health's absorb order, the compose bridge and its warning, the
registry, lowerer, invalid durations, binding, retired `damage_reduction`,
generation with and without an implementer, other-contract Players, an entity
route, replay and drift, the ownership seam and its mutations of the input,
the dodge refusal, Health and the bridge, inventories, per-variant Roslyn
compiles, and compiles of the bridge as composed), and the Play Mode
acceptance. `BlockProviderPlayModeTests` runs every variant's block-only
blocker with a `GuardHealth` and the generated `GameContext`: the bridge wires
the Player's Health and not a bystander's, a hit lands whole with the guard
down, `TryBlock(0f)` absorbs 7 of 10 on this actor only through the next frame,
invalid durations refuse, the generated `RampartBehavior`
(`entities[Rampart].atoms` = `[Block 0.5 s, Despawn self]`) raises the guard and
despawns only after it drops, and a shorter raise never cuts a longer one. A
block-and-dodge `GuardDodger` drops its guard mid-dodge and refuses Dodging
through the gate and the atom. The no-provider case covers no Player and a
kick-only Player, whose Health takes the hit whole.

## Shared dodge gate (R4, S6)

`Dodge` is the eighth S6 behavior, on a seventh contract, `IDodgeProvider`. It
and the controller's dodge input (Q) reach one gate, and the i-frames that gate
starts reach damage. Before R4 the input started a private `DodgeRoutine()`
behind a `_dashCooldownTimer` countdown. The routine set `_isInvincible`, and
nothing read it: `IsInvincible` had no caller and Health had no such check, so
a dodge refused no hit. A dodge-only aircraft also did not compile: the routine
moved a CharacterController by move input the aircraft does not declare
(CS0103 in 1 of 12 variants on main; `docs/REPO_DRIFT_REMEDIATION.md`,
"R4 progress: Dodge").

```mermaid
flowchart LR
  input[Controller.Update Q input] --> gate
  atom[Dodge atom in any route host] --> resolve["DodgeProviders.DodgePlayer()"]
  resolve --> gate[IDodgeProvider.TryDodge on the Player]
  gate -->|Dodging or CoolingDown| refuse[DodgeResult, nothing started]
  gate --> stamp[_lastDodgeTime, _dodgeUntil, _invincibleUntil]
  gate --> routine[DodgeRoutine moves the variant's own body]
  stamp --> invincible[IsInvincible while the i-frames run]
  context[GameContext bridge, per object] --> read[Health.ReadInvincible]
  invincible --> read
  read --> damage[TakeDamage refuses the whole hit]
  resolve -->|Started| wait[the atom's step waits while dodging]
```

| Piece | Where | What it guarantees |
| --- | --- | --- |
| Contract | `DodgeProvider.cs.j2`; `src/dodge_provider.py` | `DodgeResult` (Started, Dodging, CoolingDown, NoProvider), `IDodgeProvider.TryDodge()`, the read-only `IsDodging` and `IsInvincible`, `DodgeProviders.DodgePlayer()` and `DodgeProviders.PlayerDodging()` on the Player resolver |
| Registry | `src/provider_contracts.py` | `CONTRACTS = (FIRING, GRENADE, MELEE, PRIMARY_ATTACK, SECONDARY_ATTACK, BLOCK, DODGE)`, mode `shared_dodge_provider`. No consumer changed |
| Implementer | `Controller.cs.j2` with the `dodge` ability (`provides_contract`) | `TryDodge()` refuses Dodging, then CoolingDown, and is the only writer of `_lastDodgeTime`, `_dodgeUntil` (start + `max(dashDuration, dashIFrames)`) and `_invincibleUntil` (start + `dashIFrames`) and the only caller of `DodgeRoutine()`. `_isDodging` and `_isInvincible` are read-only views of the timestamps, so a stopped routine never leaves the actor invincible. The routine only moves the body: a `Rigidbody2D` in 2D by one `MovePosition` per physics step, the aircraft's dynamic `Rigidbody` by a sideways velocity toward its roll input, held on each physics step and then taken back off, a CharacterController elsewhere, per frame |
| Dodge input | `Update`: `if (dodgeDown) TryDodge();` | Both input backends read Q |
| I-frames on damage | `Health.cs.j2`: `ReadInvincible`; `MicroComposer._emit_context` | `TakeDamage` returns first while `ReadInvincible()` is true, before armor, the guard and the invulnerability window, so a refused hit spends nothing. GameContext points each Health on a dodger's target at the `IDodgeProvider` on its own object; a dodger with no Health there is a `[compose.dodge]` warning |
| Lowerer | `src/atoms/backends/unity.py:_dodge` | Emits `DodgeProviders.DodgePlayer()`, then `WaitWhile(DodgeProviders.PlayerDodging)` only when Started; `NoProvider` is a logged error with its remedy, Dodging and CoolingDown logged warnings |
| Typed binding | `AtomBinding.runtime_provider` | `{contract: IDodgeProvider, host: Player, implementer}`. A blocking, attacking or dash-only controller is not a dodge implementer: `Dodge` with such a Player warns and gets a contract-only `DodgeProvider.cs`. A saved `force`, `duration`, `cooldown` or `i_frames` is named in `ignored_args` |
| Ownership audit | `unity:AtomDef:Dodge`, `shared_dodge_provider` | Built by the same `_provider_connection` helper, through a ninth `_GATE_PROOFS` entry. The seam requires the cooldown refusal, the input's gate call, the i-frames stamp, the read-only `_isInvincible`, Health's refusal line and the compose bridge, so a damage path that stops reading the i-frames loses the seam |

Per-variant coverage is the same split as every other provider: the twelve
variants that render `Controller.cs.j2` keep `dodge`. The vehicles and pointer
prune it, and multi_mode renders another template. For those five the atom has
no implementer: a build warning and a contract-only copy, so it compiles and
refuses at runtime.

Decisions:

- **A seventh contract, dodge only.** `Dash` shares the dodge's Q key and its
  serialized `dash*` fields but is its own S6 step (see "Shared dash gate"):
  a controller with both renders only the dodge gate.
- **The i-frames reach Health through a GameContext bridge**, beside Block's
  `ReadGuard` and on the same pattern: Health reads a delegate
  (`ReadInvincible`) wired per object, and never names the controller.
- **All four params retired.** The controller's serialized `dashForce`,
  `dashDuration`, `dashCooldown` and `dashIFrames` own the numbers the Q key
  already used; a second set per atom would be a second owner. `Dodge` takes no
  parameters, and its duration is `until_complete`: the step lasts as long as
  the dodge when Started.
- **The i-frames are timestamps, not a routine's flags.** They last
  `dashIFrames` from the start. Before, they ended with the dodge
  (`max(dashDuration, dashIFrames)`), but nothing read them, so no shipped
  behaviour changes; with the defaults (0.15 s each) the two are equal.
- **The flags stay readable.** The Step 3 prompt names `_isDodging` and
  `_isInvincible`, so saved schemas may read them; reads compile, a write is
  CS0200. The prompt now says read-only (a prompt change, declared).
- **A Rigidbody dodges on the physics step.** Moved once per rendered frame, a
  Rigidbody keeps only the last `MovePosition` before each physics step, so
  above the physics rate a dodge covered less ground (main's 2D loop did this).
  The 2D bodies issue one `MovePosition` per step; the aircraft's body is
  dynamic, so its jink is a velocity the solver integrates, collisions
  included, rather than a position it is placed at.

Evidence: `tests/test_dodge_provider.py` (134 tests: variant split,
per-variant gate, timestamps and read-only flags, each variant's own body
move on its own clock (a Rigidbody on the physics step), the aircraft's roll input, both input
backends, reserved names, the Step 3 prompt, ability restoration, Health's
refusal order, the compose bridge and its warning, both bridges for a dodger
that blocks, the registry, lowerer, retired params, binding, generation with
and without an implementer, other-contract and dash Players, an entity route,
replay and drift, the ownership seam and its mutations of the input, the
cooldown, a writable flag, Health and the bridge, inventories, per-variant
Roslyn compiles, and compiles of the bridge as composed), and the Play Mode
acceptance. `DodgeProviderPlayModeTests` runs every variant's dodge-only
dodger with a `GuardHealth` and the generated `GameContext`: the bridge wires
the Player's Health and not a bystander's, a hit lands whole before the dodge,
the i-frames refuse hits on this actor only, the gate refuses Dodging, the body
moves, the cooldown refuses through the gate and the atom, and the generated
`FeintBehavior` (`entities[Feint].atoms` = `[Dodge, Despawn self]`) dodges and
despawns only once the dodge ends. Block's `GuardDodger` now dodges for real:
its i-frames refuse the hit whole and its guard returns once the dodge ends.
The no-provider case covers no Player and a block-only Player, whose Health
takes the hit whole.

## Shared dash gate (R4, S6)

`Dash` is the ninth S6 behavior, on an eighth contract, `IDashProvider`. Dash
and dodge are one body in `Controller.cs.j2`: the same Q key, the same
serialized `dash*` fields, the same three timestamps and the same i-frames
that reach Health. Before this step a dash-only controller (a) never read Q,
because the fighting-input block omitted `dash`, (b) set `_isInvincible` for
nothing to read, and (c) for the aircraft did not compile (CS0103: the routine
moved a CharacterController by move input the aircraft does not declare).

```mermaid
flowchart LR
  input["Q: if (dodgeDown) TryDash();"] --> gate
  atom["Dash atom"] --> resolve["DashProviders.DashPlayer()"] --> gate[IDashProvider.TryDash on the Player]
  gate -->|Dashing or CoolingDown| refuse[DashResult, nothing started]
  gate --> stamp[_lastDodgeTime, _dodgeUntil, _invincibleUntil]
  gate --> routine[DashRoutine moves the variant's own body]
  stamp --> health["Health.ReadInvincible via GameContext"]
```

| Layer | Where | What |
| --- | --- | --- |
| Contract | `DashProvider.cs.j2`; `src/dash_provider.py` | `DashResult` (Started, Dashing, CoolingDown, NoProvider), `IDashProvider` (`TryDash`, `IsDashing`, `IsInvincible`), `DashProviders` |
| Registry | `src/provider_contracts.py` | `DASH`, the eighth in `CONTRACTS`, mode `shared_dash_provider` |
| Implementer | `Controller.cs.j2` with the `dash` ability | Without `dodge`: `TryDash()` is the gate (refuses Dashing, then CoolingDown; stamps the window and i-frames; the only caller of `DashRoutine()`). With `dodge`: `TryDash()` answers through `TryDodge()`, so there is one gate and one cooldown |
| Dash input | `Update`: `if (dodgeDown) TryDash();` | Reads Q in both input backends, for a dash-only controller too |
| I-frames on damage | `MicroComposer._emit_context` | A "Dash i-frames" bridge for a dash-only controller; one with both is wired by the Dodge bridge alone |
| Lowerer | `src/atoms/backends/unity.py:_dash` | Emits `DashProviders.DashPlayer()`, then `WaitWhile(DashProviders.PlayerDashing)` only on Started |
| Ownership audit | `unity:AtomDef:Dash`, `shared_dash_provider` | Same `_provider_connection` helper; the gate proof also requires the dodge delegation |

Decisions (the user's, 2026-12-10): own provider with a shared gate; all four
params (`force`, `duration`, `cooldown`, `i_frames`) retired to `ignored_args`
(the controller's `dash*` fields own the numbers), duration `until_complete`.
A dash with no move input goes the way the body faces; a dodge steps back (the
shared routine body takes that as its one parameter). The dash-only aircraft
jinks its Rigidbody toward its roll input, as the dodge does.

Unverified: hardware Q input in Play Mode (batchmode cannot drive it; proven
structurally). Evidence: `tests/test_dash_provider.py`.

## Ownership and reachability

- Schema-level atoms lower into `GameSequencer.Start`, hosted by every gameplay
  scene's `_GameSequencer` object since R2 (`connected_and_owned`). The host is
  scene-local on purpose: `GameManager` is `DontDestroyOnLoad` and destroys a
  later scene's duplicate, which would take a sequencer on it down too.
- The representative behavior-map entity route resolves a behavior class, renders
  `EntityBehavior`, attaches through `EntitySpawner`, and loops its coroutine in
  place, yielding at least one frame per pass, unless the sequence ends in `Despawn`.
  S3 does not generalize that proof to a raw `EntitySpec.atoms` value whose behavior
  class was not deterministically selected. Custom-script atoms remain a separate
  generator path and do not replace micro gameplay.
- Unity wiring atoms are explicitly called by MicroComposer to emit subscriptions,
  Update bridges and event handlers into GameWiring. These are the existing
  executable composition seams, not a universal lifecycle binding system.
- Unity standalone `<Kind>DefaultBehavior` companions are retired (R2). No scene
  ever attached one, and the controller companion's looping Look/Move/Sprint/Jump
  would have fought the template-owned controller. `UnityMicroPipeline._after_write`
  makes no call, and the ownership audit proves that for every Unity micro.
  `MICROGEN_ATOM_MAP` remains descriptive data.
- GTA5 standalone companions run from a Script.Tick guard, optionally entering
  a yielding loop. This does not prove inclusion in the minigame skeleton.
- The inventory enumerates every registered Unity/GTA micro and all its variants.
  Controller (including pointer/multi_mode), board, rules and projectile gameplay
  remain template-owned. ModelPipeline is an asset pipeline, not a gameplay
  provider. R3 and R4 add no owner: `Shoot`, `Reload` and `CycleWeapon` reach
  the controller's own firing-provider gates (`shared_firing_provider`),
  `ThrowGrenade` its grenade-provider gate (`shared_grenade_provider`),
  `MeleeAttack` its melee-provider gate (`shared_melee_provider`),
  `PrimaryAttack` its primary-attack-provider gate
  (`shared_primary_attack_provider`), `SecondaryAttack` its
  secondary-attack-provider gate (`shared_secondary_attack_provider`),
  `Block` its block-provider gate (`shared_block_provider`), whose guard the
  Health micro reads through a GameContext bridge, `Dodge` its dodge-provider
  gate (`shared_dodge_provider`), whose i-frames the Health micro reads through
  a second bridge, `Dash` its dash-provider gate (`shared_dash_provider`),
  sharing the dodge's i-frames bridge, and movement, physics and avatar ownership are unchanged.

## Migration queue and compatibility

[The reviewed debt baseline](../lookups/atoms/support_baseline.json) gives every
missing lowerer, dispatch-only helper, unregistered reference and identity collision a reason and next
slice. It is a ratchet, not a second public API or implementation table.

| Follow-up | Required change before claiming completion |
| --- | --- |
| S0 vocabulary/alias review | Done in R1: one owner per token, dialog/escort helpers registered, six capability placeholders retired |
| S1–S2 | Done (#284, #285, `c239ac8`, R0): selected rendered C# APIs extracted with Roslyn, copied API tables removed. Authored fragments proven unable to compile are rejected and recorded by `unity_authored_reject` (rules 1-4), never restored or rewritten; rule 5 also rejects a Unity message whose body carries no code, which compiles but changes engine behaviour by being there |
| S3 | Structural representative closure implemented; preserve explicit unattached/missing-provider abstentions in `mechanic_ownership_inventory.json` |
| S4 | Done in R2: typed route bindings in `meta.atom_bindings` with versioned replay; GameSequencer attached; Unity companions retired; dynamic atom references checked per build |
| S5 | Done in R3: `Shoot` lowered through `IFiringProvider.TryFire`, the gate the fire input calls; ammo, cooldown, reload, pool and no-provider refusals tested |
| S6 | In progress (R4): `Reload` and `CycleWeapon` lowered through `IFiringProvider.TryReload` / `TryCycleWeapon`, `ThrowGrenade` through `IGrenadeProvider.TryThrowGrenade`, `MeleeAttack` through `IMeleeProvider.TryMeleeAttack`, `PrimaryAttack` through `IPrimaryAttackProvider.TryPrimaryAttack`, `SecondaryAttack` through `ISecondaryAttackProvider.TrySecondaryAttack`, `Block` through `IBlockProvider.TryBlock` (its guard read by Health) and `Dodge` through `IDodgeProvider.TryDodge` (its i-frames read by Health), in every variant that implements each; 16 controller atoms remain, one behavior per PR, with per-variant advancing tests |
| S7–S8 | Migrate legal board operations and rules progression through one owner |

The audit does not alter schemas, atom names, aliases, emitted C#, GUIDs or scene
identities. Reverting this slice removes the audit and its documentation/CI check;
there is no second active runtime implementation to disable.

## Updating the inventory

```sh
python -m src.atoms.support_audit --write
python -m src.atoms.support_audit --check
python -m pytest -q tests/test_atom_support_audit.py
python -m src.atoms.ownership_audit --write
python -m src.atoms.ownership_audit --check
python -m pytest -q tests/test_mechanic_ownership_audit.py
```

`--write` cannot approve new missing lowerers or identity conflicts. New debt,
unsupported backend handlers, duplicate definitions/aliases/dispatch keys,
comment-only or nondeterministic public lowerers, changed policy blocks and
unsupported runtime ownership claims fail. Closing a known gap requires removing
its stale baseline entry. Review the resulting inventory diff in the same PR.

Compilation and advancing runtime tests remain mandatory for later runtime
migrations. Missing tooling and skipped runtime tests remain **unverified**.
