# Repository drift remediation

Phase table (0-9) last reviewed: 2026-11-07. Mechanics realignment, the
slice tables and the remaining plan reviewed: 2026-12-02, on main `538b4d3`.

This table tracks implemented roadmap mechanisms. It does not mean every broad
roadmap exit criterion is universally proven. In particular, authority is
documented by domain rather than for every concrete module, and intent-ledger
diffs do not yet provide a per-write origin for every deterministic schema
mutation. See `docs/PHASE3_SCHEMA_AUTHORITY.md`.

| Roadmap phase | Implemented evidence |
| --- | --- |
| 0 Stabilization | protected-main policy, generated-C# workflow, real Unity workflow, RFC-0001 |
| 1 Observability | append-only intent ledger, six pipeline snapshots, prompt truncation warning/report |
| 2 Intent authority | claim producers, one resolver, explicit exclusion claims |
| 3 Schema-mutating sidecars | projectile intent moved to claims; schema materialization isolated; asset binding detached; direct and staged validators guarded |
| 4 Decomposition | seven named stage classes and single-execution registry; one resolver and reconciliation pass |
| 5 Consolidation | Compose Micros default, `PrimitiveProvider`, `AssetBinder` |
| 6 Mechanic registry | Fire, Projectile, and Health pilot registrations |
| 7 Evaluation | 30 prompt goldens in three cohorts and dated `eval_runs` history |
| 8 Hygiene | shared policy generator, restored installer, archived obsolete verification scripts |
| 9 Authority architecture | RFC enforcement in code, tests, CI, and execution provenance |

## Mechanics realignment status

Slices S0-S8 are defined in `docs/ATOM_BACKEND_SUPPORT.md` (migration queue).
Reviewed on main `538b4d3` (2026-12-02).

| Slice | State | Evidence |
| --- | --- | --- |
| S0 atom/backend support audit | Done | #283; `support_audit --check` passes (Unity 65 executable / 25 descriptive / 6 internal) |
| S0 vocabulary/alias review | Done (R1) | All 16 `S0-followup-*` entries closed; one owner per token, dialog/escort helpers registered, six capability placeholders retired (at R1: Unity 71 executable / 25 descriptive / 0 internal) |
| S1 Roslyn API extraction | Done | #284, #285 |
| S2 consumer cutover | Done; R0 closeout complete | `c239ac8`; R0 removed the surviving tables, binder and erasers (see R0). Follow-up: authored fragments Roslyn proves unable to compile are rejected and recorded, never restored (see "S2 follow-up") |
| S3 ownership closure | Done | #289; 3 `connected_and_owned`, 2 `connected_but_not_attached`, 1 `missing_provider` |
| Phase 3 schema authority | Done | #290 |
| Untouched-brief preflight | Done | #291 |
| S4 typed bindings | Done (R2) | `meta.atom_bindings` v1 (`src/atom_bindings.py`); ownership audit: 4 `connected_and_owned`, 1 `retired`, 1 `missing_provider`, 0 `connected_but_not_attached` |
| S5 shared firing provider | Done (R3) | `Shoot` lowered through `IFiringProvider.TryFire`; ownership audit: 5 `connected_and_owned`, 1 `retired`, 0 `missing_provider`; support audit at R3: Unity 72 executable / 24 descriptive; Play Mode acceptance passed (see R3) |
| S6 controller migration | In progress (R4) | `Reload` lowered through `IFiringProvider.TryReload` in all 12 firing variants (#307); #309 made `Despawn self` destroy its host and gated `EntityBehavior` by trigger, which finishes Reload's acceptance host and not the slice. `CycleWeapon` lowered through `IFiringProvider.TryCycleWeapon` in all 12 (#323, see "R4 progress: CycleWeapon"). `ThrowGrenade` lowered through a second contract, `IGrenadeProvider.TryThrowGrenade`, in all 12 (#324, see "R4 progress: ThrowGrenade"). `MeleeAttack` lowered through a third contract, `IMeleeProvider.TryMeleeAttack`, in all 12 (#326, see "R4 progress: MeleeAttack"). `PrimaryAttack` lowered through a fourth contract, `IPrimaryAttackProvider.TryPrimaryAttack`, in all 12, striking through the melee swing's shared `StrikeAhead` (#328, see "R4 progress: PrimaryAttack"). `SecondaryAttack` lowered through a fifth contract, `ISecondaryAttackProvider.TrySecondaryAttack`, in all 12, on the same `StrikeAhead` (#329, see "R4 progress: SecondaryAttack"). `Block` lowered through a sixth contract, `IBlockProvider.TryBlock`, in all 12, and its guard now reaches the Player's Health (#333, see "R4 progress: Block"). `Dodge` lowered through a seventh contract, `IDodgeProvider.TryDodge`, in all 12, and its i-frames now reach the Player's Health (#334, see "R4 progress: Dodge"). 16 baseline entries still name S6; controller stays in `protected_template_owners`. With Dodge: support audit Unity 80 executable / 16 descriptive, ownership audit 13 `connected_and_owned` / 1 `retired` |
| S7-S8 | Not started | Board and rules remain `protected_template_owners` |

Merged since the last review but not mechanics slices, so not in the table:
the completion-budget series (#310 Unity Step 3 fill, #311 GTA5/micro fills,
#314 Unity Step 2 concept and resumable `unity-batch`, #316 GTA5/micro
concepts, #315 Unity fill cap lowered to 15,000, #320 a cut-off at the model's loaded
context reported apart from one at the cap), whose measurements live in the
`src/llm_budgets.py` docstring and `docs/UNITY_BATCH.md`; #312 (Step 5
layout reserves instance bodies and chord-spaces rings; see
`docs/LAYOUT_ARCHETYPES.md`); #319 (the `unity-batch` lock tests compare the
pid the lock holder reports, not the Windows venv launcher's); and #322
(follows #309: `self` lowers to the host in every Unity scene lookup, and
`Despawn self` on a shared scene host is reported; see
`docs/ATOM_BACKEND_SUPPORT.md`). After #329: #330 (a briefed exit altitude
outranks a schema pull figure in the corridor height), #331 (the skydive
end-to-end run: drop-course layout, a just-exited spawn, and authored-code
checks that reach the Editor gate) and #332 (ArenaPlane regions, one per
group, through the provenance record); see `docs/LAYOUT_ARCHETYPES.md`.

## Remaining plan

```mermaid
flowchart LR
  R0[R0 S2 closeout] --> R1[R1 S0 vocabulary decisions]
  R0 --> R2[R2 S4 typed bindings]
  R1 --> R2
  R2 --> R3[R3 S5 shared firing provider]
  R3 --> R4[R4 S6 controller migration]
  R2 --> R5[R5 S7 board]
  R5 --> R6[R6 S8 rules]
  R4 --> R7[R7 Acceptance and doc refresh]
  R6 --> R7
```

| Step | Slice | Scope | Exit criterion |
| --- | --- | --- | --- |
| R0 | S2 closeout | Remove the copied project API tables and every uncalled consumer built on them. Move the Step 3.5 correction checks (`_would_not_bind`, `_script_would_not_bind`) off the mutating template binder onto the extracted contract. Derive HUD setter availability (`hud_setters` / `_VARIANT_SETTERS`) from selected writer output. Replace the live generator collaborator erasers (invented namespace/stub/constructor/find filters, undeclared self-call/condition/foreach filters) with preserved source plus structured diagnostics. Decide `_MB_METHOD_ARITY` / `_MONO_INHERITED`: real Unity references or an explicit framework-only allowlist. | No copied project API table remains; S2 regression matrix and real Editor compile gate pass. |
| R1 | S0 vocabulary review | Decide the four identity collisions (pause/Pause, roll_evade, thrust, kick); register or retire the six dispatch-only dialog helpers and six unregistered capability names. | Every `S0-followup-*` baseline entry closed or carries a recorded decision. |
| R2 | S4 | Persist typed host/phase/trigger/provider bindings in schema meta with versioned replay. Attach or retire the two unattached routes (`GameSequencer`, `ControllerDefaultBehavior` companion). Validate dynamic atom references per build. | Ownership audit reports zero `connected_but_not_attached`; saved-schema replay reproduces bindings twice. |
| R3 | S5 | Unity `Shoot` lowerer through one firing provider shared by input and atom; ammo, cooldown and failure behavior proven. Rebase or retire `codex/projectile-slice4-firearm-adapter` here. | Zero `missing_provider`; Shoot leaves the baseline; advancing Editor runtime test. |
| R4 | S6 | Migrate the 24 baselined controller atoms (`Reload` done in #307 and #309, `CycleWeapon` in #323, `ThrowGrenade` in #324, `MeleeAttack` in #326, `PrimaryAttack` in #328, `SecondaryAttack` in #329, `Block` in #333, `Dodge` in #334, `Dash` in the next PR, 15 remain) one behavior per PR with per-variant advancing tests. `SecondaryAttack` took `PrimaryAttack`'s shape (its own contract on the shared `StrikeAhead`); `Block` took a sixth contract whose guard reaches Health through a GameContext bridge; `Dodge` took a seventh whose i-frames reach Health through a second bridge, and `Dash` (which shares its key and fields) took an eighth, answering through the dodge gate when both abilities are present; `Interact` (a second owner in the Interactable micro's own E-key handling) and `UseItem` (owned by the inventory micro) are deferred. Controller leaves `protected_template_owners` only when every variant is covered. | All S6 baseline entries closed. |
| R5 | S7 | Legal board operations (`TryPlace`, command parser) behind one atom-founded owner. | Board leaves `protected_template_owners`; SEAM 8a binds to the new owner. |
| R6 | S8 | Rules progression (`steps_from_missions`) behind the same single owner. | Rules leaves `protected_template_owners`. |
| R7 | Acceptance | Universal per-write schema mutation journal, or an explicitly documented scope limit; refresh this file and `ATOM_BACKEND_SUPPORT.md`; 20-30 case untouched-brief evaluation from a clean `unity-create-run-log/v2` run. | Exact clean-commit lineage plus Editor compile evidence. |

Every step branches from current `origin/main` and must pass ruff, mypy, full
pytest, `support_audit --check`, `ownership_audit --check`, generated C# and the
real Unity Editor compile gate. Runtime acceptance stays **unverified** until an
advancing Editor test exists for that slice.

Open decisions:

- `codex/recover-mechanics-playtest` (9 commits, September-October) applies
  deterministic schema and atom patches outside the resolver. Port it as
  resolver claims under the Phase 3 authority model, or archive it.
  **Still undecided on 2026-12-02** and not assigned to an R-step. The branch
  is 9 commits ahead of and 43 behind `main` (head `8bc1c91`, 2026-10-20;
  merge-base `2c6858a`, #263), so it predates Phase 3 (#290) and S2 (#292).
- ~~Framework member tables in R0~~ — decided: real Unity reference
  assemblies (`component_api.unity_editor`), both tables deleted. See R0.
- ~~R1 collision policy~~ — decided: one owner per token, enforced at import
  by `src/atoms/__init__._build_alias_index`. See `ATOM_BACKEND_SUPPORT.md`,
  "R1 vocabulary decisions".
- ~~`codex/projectile-slice4-firearm-adapter`~~ — ported onto the firing
  provider in its own PR (`codex/r3-firearm-adapter-port`, after #300). Its
  Slice 3 commit was superseded by #267, so only the firearm adapter
  (`293ee12`) was ported. Its reservation sits inside `TryShoot()`, past
  `TryFire()`, so the adapter changes how an accepted shot is presented, never
  whether it is accepted. See `docs/PROJECTILE_SLICE4_ACCEPTANCE.md`.

### R0 progress

First pass (branch `codex/r0-s2-closeout`):

- Removed `_COMPOSED_CLASS_API`, `_COMPOSED_METHOD_ARITY`,
  `_COMPOSED_CLASS_EVENTS`, `_ANIMATOR_DYNAMIC_MEMBER_RE` and the uncalled
  consumers built on them (`_make_composed_call_stripper`,
  `_sanitize_composed_component_calls`, `_sanitize_project_service_calls`,
  `_sanitize_field_typed_member_calls`, `_sanitize_param_typed_member_calls`,
  `_custom_script_api`, `sanitize_subsystem_composed_calls`). None had a
  production caller after `c239ac8`; only tests exercised them.
- Removed the other consumers S2 left uncalled: `_drop_unresolvable_types`,
  `_bind_script`, `sanitize_subsystem_invented_constructors`,
  `sanitize_subsystem_builtin_call_arity`, and the ignored `known_types`
  parameter of `unity_micro_code._apply` with its helper chain.
- Removed a duplicate `_PARAM_MODIFIERS` binding that silently shadowed the
  fuller set used by `_signature_type_names`; `readonly`/`scoped` parameter
  modifiers are now stripped as that function's own definition intended.
- Removed the custom-script repair helpers only `_bind_script` called
  (`lint_underscore_alias_references`, `required_usings_for`,
  `jagged_rank_corrections`, `correct_qualified_type`). Custom scripts get no
  missing-using insertion, jagged-rank fix or qualified-type correction; the
  Roslyn contract and Editor gate report those defects instead.
- `_script_would_not_bind` no longer hides a bare name whose underscored twin
  is declared. It assumed a rebinding pass that was unreachable, so the
  author was never told and the script shipped CS0103.
- Isolated the four token-less Sketchfab client tests from a developer
  `SKETCHFAB_API_TOKEN` (two had been passing only via a live network call).

Second pass (same branch) — the four remaining items:

| Item | Change |
| --- | --- |
| Framework table decision | Real Unity references. `src/unity_reference_profile.py` resolves `component_api.unity_editor` (+ optional `package_assemblies`) to the Editor's `UnityEngine*.dll` and .NET Standard 2.1; absence abstains loudly with a remedy. `_MB_METHOD_ARITY`, `_MONO_INHERITED`, `_KNOWN_SYMBOLS` deleted; the frozen `unity_api_surface` (+ `unity-api-surface` command, `lookups/unity/api_surface.json`) lost its only consumer and was removed. |
| Correction-check migration | `src/unity_authored_check.py`: a proposal is rendered by its production writer, overlaid on the selected baseline and compiled by the pinned Roslyn against the reference profile; only errors it INTRODUCES go back to the model, in compiler wording. `_would_not_bind` / `_script_would_not_bind` deleted. Package namespaces outside the profile are reported as unverified, not as corrections. No profile → no correction round, recorded. |
| Binder retirement | `bind_authored_code` and its helper chain (≈1,150 lines) removed from `harden_against_template`, which now only drops duplicate template members (CS0102/CS0111) and heals usings. The `engine` parameter it gated went with it. |
| Live collaborator erasers | Invented namespace/stub-usage/constructor/find filters, wrong-arity GetComponent strip, undeclared self-call/condition/foreach filters deleted. `normalize_custom_script` keeps only engine-fixed structural normalizers. Defects are recorded with source intact in `meta.component_api_final.script_source_check`. |
| Checker/Step 6 parity (review of #292) | The custom-script check had rebuilt Step 6's script rendering by hand and diverged five ways: lint only, a generator per script (duplicate stubs, CS0101), a known-type set missing micro template types, payload lists replacing Step 3's instead of appending, and no non-custom scripts or GameContext companions (false CS0103 on `GameManager`, CS0246 on `StatModifier`). It now calls Step 6's own `prepare_scripts`, `stub_known_types`, `script_render_context` and `render_project_scripts` on a deep copy after Step 5's `inject_boilerplate_scripts` and `drop_owned_scripts`, and lands a proposal with `_apply_script`. The final record counts only the shipped custom scripts' own diagnostics. A parity test pins the checker's Assets/Scripts render byte-identical to `generate()`. |
| HUD setter derivation | `MicroComposer.bind_component_contract` + `plan()` read HUD setters from the selected Roslyn contract (public methods of the rendered class). No contract → HUD seams abstain loudly. `_VARIANT_SETTERS` / `hud_setters` deleted; widget collision reads the variant-scoped template. Pipeline and replay bind the final contract before `plan()`. |

`micro_stress` now asserts preservation: a finding is an authored poison line
that did NOT reach the emitted source (it had reported every kind as FAIL since
S2, inverted).

Remaining, recorded rather than silently kept:

- `_reject_unbalanced_custom_bodies` (empties an unparseable body) and the
  invented-field-type stub emitter stay: both are structural, not collaborator
  judgements. The S2 table lists them; retiring them needs the syntax gate to
  carry the rejection instead.
- `_auto_declare_undeclared_scalars` still consults `_MB_COMMON_MEMBERS` /
  `_STATIC_CLASS_ALLOW` so it never declares `transform` as a float. It adds
  fields rather than erasing. Moving it onto Roslyn CS0103 sites was noted
  here as R2 work, but R2's scope (#299) did not include it, so it is still
  open and not yet assigned to a step.
- `_VARIANT_FIELDS` (HUD field collision) is still a per-variant table.

Exit criterion met: no copied project API table remains; framework
semantics come from real assemblies. ruff, mypy, full pytest and both audits
passed locally, and the real Unity Editor compile gate (`unity-validation.yml`,
the "Unity generated-project compile" check) passed in CI on #292 before it
merged.

### S2 follow-up: authored fragments proven unable to compile

S2 (`c239ac8`) restores every Step 3.5 channel verbatim after `default_fix`,
so Roslyn rather than a normalizer reports what is wrong with authored code.
The live `neon` batch (20 runs of `prompts/neon_fugitive.txt`) showed the cost:
0 of 20 passed, and every Editor compile error in its furthest-reaching runs
came from one authored fragment that could never compile. One bad fragment
stopped the Editor from compiling every other script.

`src/unity_authored_reject.py` now REJECTS such a fragment and never rewrites
one. `final_component_record` runs it first, for the pipeline and the
`unity-validate --compose` replay alike:

| Rule | Rejected when | Judge |
| --- | --- | --- |
| 1 | an `extra_usings` entry that names a type (CS0138), or a namespace the Unity reference profile does not declare and that is not a package namespace in `_KNOWN_NAMESPACES` (micros and custom scripts); a namespace outside that set which the profile resolves (`System.Text.RegularExpressions`) ships | Roslyn probe compile against the profile; without it nothing is rejected; `heal_missing_usings` re-adds what the code needs |
| 2 | a member that collides with the host class's own, an earlier authored one, or the class name | Roslyn's members of a probe render |
| 3 | a fragment that does not parse alone or spills out of its slot, and any fragment naming a member only a rejected one declared | Roslyn parse of the fragment in its shipping `_inject.j2` text |
| 4 | a micro or custom-script fragment the full project compilation proves does not bind | Roslyn against the Unity reference profile, diagnostic mapped to one fragment by line span |

What a missing package assembly could explain is never rejected: CS0012, and
CS0246/CS0234/CS0103 in a file importing a namespace the profile cannot resolve
(TMPro, UnityEngine.UI), naming one, or naming a type a Step 6 runtime file
outside the compilation declares. Those rows, and any error that maps to no
single fragment, are recorded under `authored_rejections.binding` and left for
the Editor gate.

Rejection is content-addressed. `Subsystem.options`, `schema.microgens[].input`
and `schema.scripts` keep the Pipeline LLM's text, and
`meta.component_api_final.authored_rejections` keeps each original with its
reason. Micros drop the fragment in `MicroComposer._resolve`. Custom scripts
drop it in Step 6's `prepare_scripts`, before any normalizer. The Step 3.5
correction oracle renders without a plan, so the model still sees raw errors.

Rule 1 is the only judge of a custom script's usings. Step 6's
`normalize_custom_script` used to drop every `using` outside
`_KNOWN_NAMESPACES`, so a script lost `System.Text.RegularExpressions` and
rule 4 then rejected its `Regex` code as unbound. It now only dedupes them, and
rule 1 judges the name Step 6 renders (`using X;` is judged as `X`). With the
profile, every off-set custom-script using in the saved neon schemas is still
rejected (`UnityEngine.AudioSource`/`Color`/`Physics` CS0138;
`UnityEngine.SaveLoad`/`ProBuilder`/`AddressableAssets` CS0234). Without the
profile none is dropped: the record's `unverified` names them all, and a schema
with no record (built without compose) gets the names from
`unjudged_script_usings` at Step 6. The Editor gate then judges them. Micros
were never affected: compose runs their `default_fix` with `extra_usings` empty
and restores the authored list verbatim. Only the standalone micro command
(`MicroPipeline.run`) still drops by allowlist.
R0's "invented collaborator ships with a recorded diagnostic" now applies only
to what rule 4 cannot prove.

Evidence: a deterministic replay (Steps 4-6, no LLM) of the saved neon run-12
schema, which is replayed Pipeline LLM output and not a new live run. Rules
1-3 cleared its 5 declaration errors. That exposed 21 binding errors they had
masked. Rule 4 rejected 17 fragments in 3 rounds (about 18 s) and the real
Unity 6000.1.4f1 Editor compiled the project with 0 errors. Its playtest still
fails on a runtime log error (an `OnAudioFilterRead` component on an object
with several AudioSources), which is outside this compile gate. Not covered:
an error provable only with package assemblies in the profile
(`component_api.package_assemblies`), such as run 08's
`Cinemachine.VirtualCamera`.

### R2 progress

Exit criterion met: the ownership audit reports zero
`connected_but_not_attached`, and a saved schema replayed twice reproduces its
atom bindings (`tests/test_atom_bindings.py`).

| Item | Change |
| --- | --- |
| Typed bindings | `src/atom_bindings.py` derives host class, host, phase, trigger, scenes and per-atom provider for `atoms`, `entities[*].atoms` and `scripts[*].atoms`, and persists `meta.atom_bindings` (`version: 1`). `generate()` derives the record, then places hosts from it. |
| Versioned replay | A matching saved record is confirmed; drift is named route by route; an unreadable version is announced. The record is re-stamped from the canonical schema each time, never trusted silently. Pipeline, `unity-validate` and `unity_eval.replay` print the report. |
| GameSequencer | Attached: each gameplay scene hosts a scene-local `_GameSequencer` (not `GameManager`, whose `DontDestroyOnLoad` duplicate-destroy would kill it). No host scene means no sequencer is emitted. |
| ControllerDefaultBehavior | Retired with every Unity companion. The audit proves the hook is call-free for each Unity micro; re-emitting fails as `connected_but_not_attached`, which validation now rejects. |
| Dynamic references | Each schema atom name is checked per build: `lowered`, `alias`, `descriptive`, `unsupported` or `unregistered`. Non-lowered names are warned as `// TODO` emitters, never rewritten. Lowered atoms record the host members their C# depends on; a host-relative atom on the empty `_GameSequencer` host is warned (review of #299). |
| Entity behavior | Atom-driven entities get `behavior = <Name>Behavior`, the only class their atoms render into; a blank or foreign name had left them unattached. |

Scope limit: compiler-selected wiring atoms stay in `GameWiring`; no gameplay
changes phase. Runtime acceptance stays **unverified**.

### R3 progress

Branch `codex/r3-s5-firing-provider`. Exit criterion met: zero
`missing_provider` (now a validation error), `unity:Shoot` left the baseline,
and an advancing Editor Play Mode test passes.

| Item | Change |
| --- | --- |
| One gate | `Controller.cs.j2` implements `IFiringProvider` with the `shoot` ability. `TryFire()` refuses Reloading, then EmptyMagazine, then CoolingDown, and is the only caller of `TryShoot()`. That now returns false when no round launched, which `TryFire()` reports as `NoProjectile` with nothing spent. `Update`'s fire input is `if (fireDown) TryFire();`. |
| Contract | `FiringProvider.cs.j2` (`FireResult`, `IFiringProvider`, `FiringProviders.FirePlayer()`), emitted by the controller micro beside its implementer. Shared names live in `src/firing_provider.py`. |
| Lowerer | `_shoot` emits only `FiringProviders.FirePlayer()`. `NoProvider` is a logged error naming the remedy; any other refusal is a logged warning naming its `FireResult`. Host-independent, so `_GameSequencer` may host it. |
| Typed binding | `AtomBinding.runtime_provider` `{contract, host, implementer}` is read from the lowered C#, with the implementer taken from the composed controller on the `player` target (`contract_implementers_for`, `provides_firing`). A shooting controller elsewhere is not the implementer (review of #300). No implementer: a build warning; if no micro emitted the contract either, a contract-only `Assets/Scripts/FiringProvider.cs` so the atom compiles and refuses at runtime. |
| Vocabulary | `Shoot` takes no parameters; `fire_rate` / `magazine` / `shoot_range` duplicated the weapon loadout. Args still passed are named per build (`ignored_args`), never rewritten. |
| Cadence fix | `_lastFireTime` starts at negative infinity, so the first shot is never "cooling down" (it used to refuse every shot for one `fire_rate` after load). |
| Ownership audit | `unity:AtomDef:Shoot` is `shared_firing_provider` / `connected_and_owned` by `ControllerPipeline`, proven link by link from source. A bypassing lowerer loses the seam; a second implementer is ambiguous. |

Evidence (local, this branch):

- `tests/test_firing_provider.py`: 19 tests. Two compile the emitted
  controller, contract and lowered `Shoot` with Roslyn against the real Unity
  6000.1.4f1 reference assemblies; Input System types in the input micro stay
  unverified, per R0.
- `tools/run_firing_provider_acceptance.ps1`: a clean Unity 6000.1.4f1 project
  compiled the emitted sources with 0 C# errors, and three Play Mode tests
  passed (`FIRING_PROVIDER_SHARED_GATE_PASS`, `FIRING_PROVIDER_POOL_PASS`,
  `FIRING_PROVIDER_NO_PROVIDER_PASS`). They drive the provider directly and
  through the generated `GameSequencer`. They cover ammo and cadence shared
  between the atom and the provider, the empty-magazine, reload and
  pool-exhausted refusals, and the logged no-provider error.

Not covered: hardware fire input in Play Mode (batchmode cannot drive it; the
`Update -> TryFire` call is proven structurally). The firearm presentation
adapter from `codex/projectile-slice4-firearm-adapter` was ported afterwards
in its own PR (see open decisions).

### R4 progress

Branch `codex/r4-s6-reload`, the first S6 behavior. `unity:Reload` left the
baseline (23 S6 entries remain). The controller stays in
`protected_template_owners` until every S6 behavior is covered.

| Item | Change |
| --- | --- |
| One gate | `Controller.cs.j2` gains `TryReload()` on `IFiringProvider`: it refuses AlreadyReloading, then MagazineFull, then NoReserveAmmo, and is the only caller of `ReloadRoutine()`. `Update`'s reload input is `if (reloadDown) TryReload();`. |
| Contract | `FiringProvider.cs.j2` adds `ReloadResult`, `TryReload()` and `FiringProviders.ReloadPlayer()`. `src/firing_provider.py` names each provider-lowered atom's call and gate (`ATOM_CALLS`, `ATOM_GATES`). |
| Lowerer | `_reload` emits only `FiringProviders.ReloadPlayer()`. `NoProvider` is a logged error; any other refusal is a logged warning naming its `ReloadResult`. |
| Vocabulary | `Reload` takes no parameters (`reload_time` duplicated the weapon loadout); passed args are named per build in `ignored_args`. `duration` is `instant`. |
| Behavior fix | A reload with no reserve ammunition is refused (`NoReserveAmmo`). The old input check started it anyway, which blocked firing for `reload_time` and refilled nothing. |
| Ownership audit | `_firing_seam(atom)` and `_firing_connection` prove each provider atom separately. `unity:AtomDef:Reload` is `shared_firing_provider` / `connected_and_owned`. The routine must be reached from one call site inside its gate. |
| Incidental compile fix | The per-variant Roslyn gate found CS0103 on `main`: 2d_platformer and 2d_fighting read `jumpForce` without the jump ability. The 2D jump line is now gated like the field (regression test in `tests/test_micro_generators.py`). |

Evidence (local, this branch):

- `tests/test_reload_provider.py`: 65 tests. Per variant: the gate in all 12
  firing variants, its absence plus the no-implementer warning and
  contract-only copy in all 5 others, and a Roslyn compile of each firing
  variant's controller with the lowered `Reload` and `Shoot`. The compile runs
  against the real Unity 6000.1.4f1 reference assemblies.
- `tools/run_firing_provider_acceptance.ps1`: a clean Unity 6000.1.4f1 project
  compiled the emitted sources with 0 C# errors, and all 19 Play Mode tests
  passed. That is 6 for R3 and Slice 4, plus 13 for R4:
  `RELOAD_PROVIDER_VARIANT_PASS` for each of the 12 firing variants, and
  `RELOAD_PROVIDER_NO_PROVIDER_PASS`. Each variant case runs the lowered atom
  through the generated `ArmoryBehavior` (`entities[Armory].atoms`) and calls
  the provider's gate directly. It walks MagazineFull, Started,
  AlreadyReloading (with fire refused as Reloading) and NoReserveAmmo, and
  checks the refill amounts.

Found and fixed separately: the first acceptance run, with `[Reload]` alone,
exposed `EntityBehavior.cs.j2` re-entering a looping sequence of instant atoms
within one frame. #302 fixed the template. The acceptance host keeps
`[Reload, Despawn]` so it runs exactly once.

Not covered: hardware reload input in Play Mode (batchmode cannot drive it;
the `Update -> TryReload` call is proven structurally).

### R4 completion (#309)

Same slice, after #302 and #307. It finishes the `Reload` behavior's acceptance
host; it does not close S6, and the support baseline is unchanged (23 entries).

| Item | Change |
| --- | --- |
| `Despawn self` | `self` (any case) is the reserved subject token and lowers to `Destroy(gameObject);`. It had lowered to `GameObject.Find("self")`, which matches nothing, so every canned `collect`/`pickup`/`die` sequence left its host standing. `SetHealth` and `EquipWeapon` honour `self` too. No new atom vocabulary. |
| Trigger gating | `EntityBehavior.cs.j2` ran every sequence from `Start()`, which a working `Despawn self` would have turned into deleting each pickup the frame it spawned. `behavior_map.behavior_trigger(atoms)` now derives the trigger from the atoms themselves, with no schema field: canned `collect`/`pickup` is `player_contact`, `die` is `death`, anything else is `spawn`. A `player_contact` host runs once, latched, when its collider or attached rigidbody is tagged `Player`; a `death` host waits for `OnDeath()`. |
| Behavior-name matching | `expand_behavior` matches whole tokens against a word-form table; "soldier", "diesel" and "purchase" no longer match `die` or `chase`. |
| 2D spawn paths | `PlaceRow2D` and `PlaceGroup2DTopDown` never added the behavior component, so no 2D group's behavior ran. Both do now; groups the 2D builders leave out are reported as unattached with the reason (`atom_bindings.spawner_2d_skip_reason`). |
| Bindings | `Trigger` gains `player_contact` and `death`. A `death` route stays attached and carries a loud finding: nothing sends `OnDeath` yet, so the sequence is dormant. |

Evidence (from #309, local): `tools/run_firing_provider_acceptance.ps1` on a
fresh Unity 6000.1.4f1 project compiled with 0 C# errors and passed 23 of 23
Play Mode tests. That is the earlier 19 plus four in
`EntityTriggerPlayModeTests.cs`: an untouched coin survives 30 frames, a
Player-tagged dynamic `Rigidbody` and a Player-tagged `CharacterController` each
destroy it, and an untagged mover does not. The 12 reload shooters now also
assert their Armory host is destroyed. Full `pytest` passed (5439, 0 failed).

Not covered: Play Mode acceptance does not cover 2D; no live E2E run had
reached codegen when #309 merged; nothing calls `OnDeath()` yet. A saved
schema's `meta.atom_bindings` for a collect/pickup/die entity reports drift
(`entity_spawn` to the new trigger) on replay, which is expected.

### R4 progress: CycleWeapon

#323, the second S6 behavior, on the same firing
provider as `Reload`. `unity:CycleWeapon` left the baseline (22 S6 entries
remain). The controller stays in `protected_template_owners`.

| Item | Change |
| --- | --- |
| One gate | `Controller.cs.j2` gains `TryCycleWeapon(bool forward)` on `IFiringProvider`: it refuses SingleWeapon, then Reloading, and is the only caller of `SwitchWeapon()`. The scroll input is `if (scroll > 0f) TryCycleWeapon(forward: true);` and `forward: false` for scroll down, in both input backends. |
| Placement | The gate and `SwitchWeapon()` moved from the `cycle_weapon` section into the `shoot` section, because every implementer must satisfy the interface. The `cycle_weapon` token now adds only the scroll input (a test pins the diff). |
| Contract | `FiringProvider.cs.j2` adds `CycleWeaponResult`, `TryCycleWeapon()`, `CurrentWeaponIndex` and `FiringProviders.CycleWeaponPlayer()`. `src/firing_provider.py` adds `CycleWeapon` to `ATOM_CALLS` / `ATOM_GATES`. |
| Lowerer | `_cycle_weapon` emits only `FiringProviders.CycleWeaponPlayer()`, the next weapon. `NoProvider` is a logged error; any other refusal is a logged warning naming its `CycleWeaponResult`. |
| Vocabulary | `CycleWeapon` takes no parameters (`weapon_count` duplicated the loadout); passed args are named per build in `ignored_args`. No direction param was added: the atom already meant "next" (`next_weapon`). |
| Behavior fixes | A one-weapon loadout is refused (`SingleWeapon`). Before, every scroll tick "switched" to the same weapon and sent `OnWeaponChanged`. A switch mid-reload is refused (`Reloading`). Before, a reload timed by one weapon filled another's magazine. Rounds above the new weapon's magazine return to reserve. Before, the clamp destroyed them. |
| Ownership audit | `unity:AtomDef:CycleWeapon` is `shared_firing_provider` / `connected_and_owned`, through a third `_FIRING_GATE_PROOFS` entry. No new proof code. |

Evidence (local, from #323):

- `tests/test_cycle_weapon_provider.py`: 67 tests. Per variant: the gate in
  all 12 firing variants, its absence plus the no-implementer warning and
  contract-only copy in all 5 others, and a Roslyn compile of each firing
  variant's two-weapon controller with the lowered `CycleWeapon` (twice),
  `Reload` and `Shoot`. The compile runs against the real Unity 6000.1.4f1
  reference assemblies.
- `tools/run_firing_provider_acceptance.ps1`: a clean Unity 6000.1.4f1 project
  (`FiringProvider_20261202_213003`) compiled the emitted sources with 0 C#
  errors, and all 36 Play Mode tests passed. That is the earlier 23 plus 13 for
  this step: `CYCLE_WEAPON_PROVIDER_VARIANT_PASS` for each of the 12 firing
  variants, and `CYCLE_WEAPON_PROVIDER_NO_PROVIDER_PASS`. Each variant case
  runs the lowered atom through the generated `ArsenalBehavior`
  (`entities[Arsenal].atoms` = `[CycleWeapon, Despawn self]`) and calls the
  gate directly. It walks Switched (one round back to reserve), forward and
  backward wrap, and Reloading through both paths. It then checks SingleWeapon
  on the same variant's one-weapon reload shooter.

Not covered: hardware scroll input in Play Mode (batchmode cannot drive it;
the `Update -> TryCycleWeapon` calls are proven structurally). No receiver of
`OnWeaponChanged` exists in the repo; the message is still sent, unchanged.

### R4 progress: ThrowGrenade

#324, the third S6 behavior and the first on its
own contract. `unity:ThrowGrenade` left the baseline (21 S6 entries remain).
The controller stays in `protected_template_owners`.

Before this step, G spent a grenade and then returned, because no generator
assigns `grenadePrefab`. Generated games threw nothing.

| Item | Change |
| --- | --- |
| Second contract | `IGrenadeProvider` (`GrenadeProvider.cs.j2`, `src/grenade_provider.py`): `GrenadeResult` (Thrown, NoProvider, NoGrenades), `TryThrowGrenade()`, `GrenadesLeft`, `GrenadeProviders.ThrowPlayer()`. Grenades are not part of the `shoot` section, so a grenade-only controller needs no gun and a gun-only one implements no grenade gate. |
| Contract registry | `src/provider_contracts.py` lists both contracts. The controller micro (`provides_contract`), `atom_bindings` (`contract_implementers_for`, `contract_emitted`), the generator's contract-only copy and the ownership audit loop over it. Duplicate atoms, calls or contract names fail at import. |
| One gate | `Controller.cs.j2` gains `TryThrowGrenade()`: it refuses NoGrenades, spends one, and is the only caller of `LaunchGrenade()`. The input is `if (grenadeDown) TryThrowGrenade();` in both input backends. |
| Fallback grenade | `BuildFallbackGrenade()` makes a small sphere carrying `GrenadeFuse` (`GrenadeFuse.cs.j2`, emitted beside the controller). 2D variants use `CircleCollider2D` and `Rigidbody2D` along the facing. The fuse damages every damage receiver in range once (`TakeDamage` on the nearest object, a 3D or 2D collider's own or an ancestor's, with that method), never the thrower. Fuse 2 s, radius 4 m, damage 60, as template-only serialized fields. |
| Lowerer | `_throw_grenade` emits only `GrenadeProviders.ThrowPlayer()`. `NoProvider` is a logged error; NoGrenades a logged warning. |
| Vocabulary | `ThrowGrenade` takes no parameters (`max_grenades` was a second count, `throw_force` could only be ignored); passed args are named per build in `ignored_args`. |
| Bug fix | The grenade force field is `grenadeThrowForce`. With the `throw` ability as well, both sections declared `throwForce` (CS0102). |
| Ownership audit | `unity:AtomDef:ThrowGrenade` is `shared_grenade_provider` / `connected_and_owned` by `ControllerPipeline`. The audit helpers were generalized and renamed: `_firing_seam`, `_firing_connection`, `_firing_owner_candidates`, `_FIRING_GATE_PROOFS` and `_FIRING_SHARED_TOKENS` are now `_provider_seam`, `_provider_connection`, `_provider_owner_candidates(contract)`, `_GATE_PROOFS` and `_shared_tokens(contract)`. The R3 and earlier R4 sections above name them as they were. |

Evidence (local, from #324):

- `tests/test_throw_grenade_provider.py`: 88 tests. Per variant: the gate and
  the fallback grenade in all 12 grenade variants, their absence plus the
  no-implementer warning and contract-only copy in all 5 others, and a Roslyn
  compile of each variant's controller with the lowered `ThrowGrenade` (twice).
  Plus a compile with `shoot`, `throw` and `throw_grenade` together (the CS0102
  regression). The compiles run against the real Unity 6000.1.4f1 reference
  assemblies.
- `tools/run_firing_provider_acceptance.ps1`: a clean Unity 6000.1.4f1 project
  (`FiringProvider_20261202_223002`) compiled the emitted sources with 0 C#
  errors, and all 49 Play Mode tests passed. That is the earlier 36 plus 13 for
  this step: `GRENADE_PROVIDER_VARIANT_PASS` for each of the 12 grenade-only
  throwers (each with `damage=60`), and `GRENADE_PROVIDER_NO_PROVIDER_PASS`.
  Each variant case runs the lowered atom through the generated `DepotBehavior`
  (`entities[Depot].atoms` = `[ThrowGrenade, Despawn self]`). It checks that the
  generated grenade is launched, detonates, and damages a probe riding beside
  it once for 60 and a far probe not at all. It then spends the rest through
  the gate and checks that NoGrenades is refused through both paths with no
  grenade built. The no-provider case refuses with no Player and with a
  gun-only Player.

Not covered: hardware G input in Play Mode (batchmode cannot drive it; the
`Update -> TryThrowGrenade` call is proven structurally). An assigned
`grenadePrefab` is thrown as before and gets no fuse; nothing generates one.

### R4 progress: MeleeAttack

#326 (branch `claude/r4-s6-melee-attack-b7a9b3`), the fourth S6 behavior, on a
third contract. `unity:MeleeAttack` left the baseline (20 S6 entries remain). The
controller stays in `protected_template_owners`.

Before this step, V checked the cooldown itself and called a private
`TryMeleeAttack()` that did not refuse, so an atom calling it would have
skipped the cooldown. The strike also had three defects, each proven by a
failing Play Mode test before its fix (see Evidence):

1. It stopped at the first collider in reach other than the attacker's own
   object, whether or not that collider took damage. The floor, or a collider
   on the attacker's own child, absorbed the swing.
2. The 2D overlap was centered on the attacker and ignored facing, so a 2D
   swing struck behind the attacker. The primary and secondary attacks already
   offset theirs along the facing.
3. Found in review of #326, after the first two were fixed: the overlap,
   centered half a range ahead with a full-range radius, still reaches half a
   range (0.75 m) behind the attacker, in 2D and 3D, and "nearest" is measured
   from the attacker. A receiver just behind was struck before one ahead.

| Item | Change |
| --- | --- |
| Third contract | `IMeleeProvider` (`MeleeProvider.cs.j2`, `src/melee_provider.py`): `MeleeResult` (Struck, Missed, CoolingDown, NoProvider), `TryMeleeAttack()`, `MeleeProviders.MeleePlayer()`. Melee state lives in its own `melee_attack` section, so a melee-only controller needs no gun or grenades. `provider_contracts.CONTRACTS` is now `(FIRING, GRENADE, MELEE)`; no consumer changed. |
| One gate | `Controller.cs.j2` makes `public MeleeResult TryMeleeAttack()` the gate: it refuses CoolingDown, restarts the cooldown, and is the only caller of `MeleeStrike()`. The input is `if (meleeDown) TryMeleeAttack();` in both input backends. |
| Cooldown | A timestamp, `_lastMeleeTime`, like the firing gate's `_lastFireTime`, replaces the `_meleeCooldown` countdown that `Update` decremented. The cooldown now runs out whether or not `Update` runs, so an atom asking a disabled controller is not refused forever. |
| Strike | `MeleeStrike()` strikes the nearest damage receiver in reach, once: each collider's receiver is resolved by the rule `GrenadeFuse` uses (the nearest object, itself or an ancestor, with a `TakeDamage` method). A collider with no receiver is skipped, and the attacker is never struck, in either direction of the hierarchy. "Nearest" is the collider bounds' closest point to the attacker. 2D variants center the overlap along the facing (`_facing` on 2d_fighting, +x elsewhere), as the primary and secondary attacks do. A collider lying wholly behind the attacker is skipped, though the overlap reaches it: its bounds' farthest point along the facing (3D `transform.forward`) must not be behind the attacker, so one straddling the attacker's plane still counts as in front. |
| Missed | A swing that reaches no receiver is `Missed`. It is not a refusal: it still restarts the cooldown, and the atom logs nothing for it, as a hitscan `Fired` that hits nothing logs nothing. |
| Lowerer | `_melee_attack` emits only `MeleeProviders.MeleePlayer()`. `NoProvider` is a logged error; CoolingDown is a logged warning. |
| Vocabulary | `MeleeAttack` takes no parameters (`damage`, `range` and `cooldown` are the controller's serialized fields; a cooldown here would be a second one). Passed args are named per build in `ignored_args`. Its duration is `instant`: the `duration_param` it declared had no `duration` param. |
| Ownership audit | `unity:AtomDef:MeleeAttack` is `shared_melee_provider` / `connected_and_owned` by `ControllerPipeline`, through a fifth `_GATE_PROOFS` entry. The seam also requires the gate's cooldown refusal, the strike's receiver lookup and its in-front skip. No new proof code. |

Evidence (local, this branch):

- Red, on main's templates: `I:\UnityAcceptance\MeleeStrike_red_20261204_150202`
  compiled the 12 melee-only controllers with 0 C# errors. A hand-written
  probe test called the private strike by reflection with a floor, a child
  "sword" collider and an enemy ahead: all 9 3D variants dealt 0 damage
  (defect 1). In 2D the overlap happened to list the enemy first, so the same
  case passed there. With only an enemy behind, all 3 2D variants struck it
  (defect 2). Result: 12 of 15 failed. The same file on this branch's
  templates (`MeleeStrike_green_20261204_151420`): 15 of 15 passed. It is
  scratch evidence, not committed; the committed Play Mode test covers both
  cases.
- Red for defect 3, on #326's first commit: the committed Play Mode test, with
  the enemy behind moved inside the overlap's reach (0.5 m behind) and nearer
  than the enemy ahead, ran in `FiringProvider_20261204_193751`: 0 C# errors,
  50 passed and 12 failed, every melee variant, 2D and 3D, failing with "struck
  an enemy within reach behind it". Green with the fix: see the acceptance run
  below.
- `tests/test_melee_provider.py`: 89 tests. Per variant: the gate and the
  strike in all 12 melee variants, their absence plus the no-implementer
  warning and contract-only copy in all 5 others, and a Roslyn compile of each
  variant's controller with the lowered `MeleeAttack` (twice). Plus a compile
  with all three contracts and the primary and secondary attacks together.
  The compiles run against the real Unity 6000.1.4f1 reference assemblies.
- `tools/run_firing_provider_acceptance.ps1`: a clean Unity 6000.1.4f1 project
  (`FiringProvider_20261204_194108`) compiled the emitted sources with 0 C#
  errors, and all 62 Play Mode tests passed. That is the earlier 49 plus 13 for
  this step: `MELEE_PROVIDER_VARIANT_PASS` for each of the 12 melee-only
  attackers (each with `damage=25 rigDamage=25`), and
  `MELEE_PROVIDER_NO_PROVIDER_PASS`. Each variant case puts a floor, a sword
  under the attacker, the attacker's own `TakeDamage`, a near enemy, a rig
  (`TakeDamage` on its root, two child colliders) and an enemy 0.5 m behind,
  in reach and nearer than the one ahead. It runs the lowered atom through the generated `DojoBehavior`
  (`entities[Dojo].atoms` = `[MeleeAttack, Despawn self]`), which strikes only
  the near enemy. It checks CoolingDown through the gate, the resolver and the
  atom (a logged warning). It then strikes the rig's root once, and checks a
  Missed swing that the atom does not log. The attacker and the enemy behind
  are never struck. On 2d_fighting, turning the fighter to -x moves the strike
  to that side, past a nearer enemy now 0.4 m behind it. The no-provider case refuses with no Player, a gun-only Player
  and a grenade-only Player.

Not covered: hardware V input in Play Mode (batchmode cannot drive it; the
`Update -> TryMeleeAttack` call is proven structurally). `PrimaryAttack` and `SecondaryAttack` still break on the first
collider; they are the next R4 behaviors. (`PrimaryAttack`: see the next
section.)

### R4 progress: PrimaryAttack

#328 (branch `claude/r4-s6-primary-attack`), the fifth S6 behavior, on a fourth
contract. `unity:PrimaryAttack` left the baseline (19 S6 entries remain). The
controller stays in `protected_template_owners`.

Before this step, J counted a `_primaryCooldown` down in `Update` and called a
private `TryPrimaryAttack()` that did not refuse, so an atom calling it would
have skipped the cooldown. The punch also kept the strike #326 fixed for the
melee swing, with two of its defects, each proven by a failing Editor probe on
main's templates (see Evidence):

1. It stopped at the first collider in reach other than the attacker's own
   object, whether or not that collider took damage. The floor, or a collider
   on the attacker's own child, absorbed the punch.
2. Its overlap, centered 0.6 of its reach ahead with a full-reach radius,
   reaches 0.4 of its reach (0.48 m) behind the attacker, and nothing skipped
   a receiver there.

| Item | Change |
| --- | --- |
| Fourth contract | `IPrimaryAttackProvider` (`PrimaryAttackProvider.cs.j2`, `src/primary_attack_provider.py`): `PrimaryAttackResult` (Struck, Missed, CoolingDown, NoProvider), `TryPrimaryAttack()`, `PrimaryAttackProviders.PrimaryAttackPlayer()`. The punch keeps its own `primary_attack` section, so a punch-only controller needs no gun, grenades or melee weapon. `provider_contracts.CONTRACTS` is now `(FIRING, GRENADE, MELEE, PRIMARY_ATTACK)`; no consumer changed. |
| One gate | `Controller.cs.j2` makes `public PrimaryAttackResult TryPrimaryAttack()` the gate: it refuses CoolingDown, restarts the cooldown, plays `punch_light`, and is the only caller of `PrimaryStrike()`. The input is `if (punchDown) TryPrimaryAttack();` in both input backends. |
| Cooldown | A timestamp, `_lastPrimaryTime`, like `_lastMeleeTime`, replaces the `_primaryCooldown` countdown field. `_primaryCooldown` survives as a read-only property (seconds until the gate accepts the next punch), because the Step 3 prompt advertised it: authored reads still compile, a write is CS0200. |
| One strike | `MeleeStrike()`'s body moved into `StrikeAhead(float damage, float reach, float centerAhead)`, which renders once when `melee_attack` or `primary_attack` is present, beside the receiver helpers. `MeleeStrike()` calls it with the swing's numbers (center 0.5 of its reach ahead, unchanged) and `PrimaryStrike()` with the punch's (center 0.6 ahead, unchanged). Both now reach the nearest damage receiver in front, skip colliders with no receiver and colliders wholly behind, and never strike the attacker. |
| Lowerer | `_primary_attack` emits only `PrimaryAttackProviders.PrimaryAttackPlayer()`. `NoProvider` is a logged error; CoolingDown is a logged warning; Struck and Missed log nothing. |
| Vocabulary | `PrimaryAttack` takes no parameters (`damage`, `range` and `cooldown` are the controller's serialized fields). Passed args are named per build in `ignored_args`. Its duration is `instant`: the `duration_param` it declared had no `duration` param. |
| Step 3 prompt | The controller micro's `SCHEMA_PROMPT` names `_primaryCooldown` as before, now marked read-only. The reserved names gain `_lastprimarytime`, `tryprimaryattack`, `primarystrike` and `strikeahead`, and authored code naming the gate, `_primaryCooldown` or `_lastPrimaryTime` restores the `primary_attack` ability. |
| Ownership audit | `unity:AtomDef:PrimaryAttack` is `shared_primary_attack_provider` / `connected_and_owned` by `ControllerPipeline`, through a sixth `_GATE_PROOFS` entry. The two strike tokens moved into `_STRIKE_TOKENS`, which both the melee and primary proofs require, and each proof also requires its own `StrikeAhead(...)` call. No new proof code. |

Evidence (local, this branch):

- Red, on main's templates: `I:\UnityAcceptance\PrimaryStrike_red_20261205_000747`
  compiled 12 punch-only controllers with 0 C# errors. A scratch probe test
  called the private `TryPrimaryAttack()` by reflection, exactly as J called
  it. With a floor, a sword under the attacker and an enemy 1 m ahead, all 9
  3D variants dealt 0 damage (defect 1); in 2D the overlap listed the enemy
  first, so those 3 passed. With only an enemy 0.3 m behind, all 12 variants
  struck it (defect 2). Result: 21 of 24 failed. The probe is scratch
  evidence, not committed; the committed Play Mode test covers both cases.
- `tests/test_primary_attack_provider.py`: 96 tests. Per variant: the gate and
  the shared strike in all 12 primary-attack variants, their absence plus the
  no-implementer warning and contract-only copy in all 5 others, and a Roslyn
  compile of each variant's controller with the lowered `PrimaryAttack`
  (twice). Plus a compile with all four contracts and the secondary attack
  together. The compiles run against the real Unity 6000.1.4f1 reference
  assemblies. `tests/test_melee_provider.py` now checks the swing through the
  same `StrikeAhead` assertions.
- Green, the same probe on this branch's templates:
  `I:\UnityAcceptance\PrimaryStrike_green_20261205_002916`, 0 C# errors,
  24 of 24 passed (the punch goes through the public gate).
- `tools/run_firing_provider_acceptance.ps1`:
  `I:\UnityAcceptance\FiringProvider_20261205_002609` compiled every
  shooter, thrower, melee attacker and the 12 punchers in a real Unity
  6000.1.4f1 Editor with 0 C# errors, and Play Mode passed 75 of 75: the
  earlier 62 plus 12 `PRIMARY_ATTACK_PROVIDER_VARIANT_PASS` (damage=15
  rigDamage=15: the `Gym` entity's lowered atom and the gate punch the near
  enemy past the floor, the sword and the attacker's own probe, strike a rig
  once, never the enemy behind, refuse CoolingDown through the gate, the
  resolver and the atom, and play `punch_light` only on accepted punches) and
  `PRIMARY_ATTACK_PROVIDER_NO_PROVIDER_PASS` (no Player, then a melee-only
  and a reload-only Player, each refuse NoProvider with the error).

Not covered: hardware J input in Play Mode (batchmode cannot drive it; the
`Update -> TryPrimaryAttack` call is proven structurally). `SecondaryAttack`
still breaks on the first collider; it is the next R4 behavior and can strike
through `StrikeAhead` the same way. (`SecondaryAttack`: see the next section.)

### R4 progress: SecondaryAttack

#329 (branch `claude/r4-s6-secondary-attack`), which strikes through #328's
`StrikeAhead`. The sixth S6 behavior, on a fifth contract.
`unity:SecondaryAttack` left the baseline (18 S6 entries remain). The
controller stays in `protected_template_owners`.

Before this step, K counted a `_secondaryCooldown` down in `Update` and called
a private `TrySecondaryAttack()` that did not refuse, so an atom calling it
would have skipped the cooldown. The kick also kept the pre-R4 strike, with
the same two defects #328 fixed for the punch, each proven by a failing
Editor probe on the base templates (#328's head, `7ad8906`; see Evidence):

1. It stopped at the first collider in reach other than the attacker's own
   object, whether or not that collider took damage. The floor, or a collider
   on the attacker's own child, absorbed the kick.
2. Its overlap, centered 0.6 of its reach ahead with a full-reach radius,
   reaches 0.4 of its reach (0.64 m) behind the attacker, and nothing skipped
   a receiver there.

| Item | Change |
| --- | --- |
| Fifth contract | `ISecondaryAttackProvider` (`SecondaryAttackProvider.cs.j2`, `src/secondary_attack_provider.py`): `SecondaryAttackResult` (Struck, Missed, CoolingDown, NoProvider), `TrySecondaryAttack()`, `SecondaryAttackProviders.SecondaryAttackPlayer()`. The kick keeps its own `secondary_attack` section, so a kick-only controller needs no gun, grenades, melee weapon or punch. `provider_contracts.CONTRACTS` is now `(FIRING, GRENADE, MELEE, PRIMARY_ATTACK, SECONDARY_ATTACK)`; no consumer changed. |
| One gate | `Controller.cs.j2` makes `public SecondaryAttackResult TrySecondaryAttack()` the gate: it refuses CoolingDown, restarts the cooldown, plays `punch_heavy`, and is the only caller of `SecondaryStrike()`. The input is `if (kickDown) TrySecondaryAttack();` in both input backends. |
| Cooldown | A timestamp, `_lastSecondaryTime`, like `_lastPrimaryTime`, replaces the `_secondaryCooldown` countdown field. `_secondaryCooldown` survives as a read-only property (seconds until the gate accepts the next kick), because the Step 3 prompt advertised it: authored reads still compile, a write is CS0200. |
| One strike | `SecondaryStrike()` calls `StrikeAhead(secondaryDamage, secondaryRange, secondaryRange * 0.6f)`: the kick's own numbers, its pre-R4 center (0.6 of its reach ahead) unchanged. `StrikeAhead` and the receiver helpers now render once when any of `melee_attack`, `primary_attack` or `secondary_attack` is present. |
| Lowerer | `_secondary_attack` emits only `SecondaryAttackProviders.SecondaryAttackPlayer()`. `NoProvider` is a logged error; CoolingDown is a logged warning; Struck and Missed log nothing. |
| Vocabulary | `SecondaryAttack` takes no parameters (`damage`, `range` and `cooldown` are the controller's serialized fields). Passed args are named per build in `ignored_args`. Its duration is `instant`: the `duration_param` it declared had no `duration` param. |
| Step 3 prompt | Declared prompt change: the controller micro's `SCHEMA_PROMPT` still names `_secondaryCooldown`, now marked read-only ("seconds until the next kick is accepted"), on its own line beside `_primaryCooldown`. The reserved names gain `_lastsecondarytime`, `trysecondaryattack` and `secondarystrike`, and authored code naming the gate, `_secondaryCooldown` or `_lastSecondaryTime` restores the `secondary_attack` ability. |
| Ownership audit | `unity:AtomDef:SecondaryAttack` is `shared_secondary_attack_provider` / `connected_and_owned` by `ControllerPipeline`, through a seventh `_GATE_PROOFS` entry that reuses `_STRIKE_TOKENS` and requires its own `StrikeAhead(...)` call. A regressed shared strike now costs the melee, primary and secondary seams together. No new proof code. |

Evidence (local, this branch):

- Red, on the base templates (an export of #328's head, `7ad8906`):
  `I:\UnityAcceptance\SecondaryStrike_red_20261205_121145` compiled 12
  kick-only controllers with 0 C# errors. A scratch probe test called the
  private `TrySecondaryAttack()` by reflection, exactly as K called it. With a
  floor, a sword under the attacker and an enemy 1 m ahead, all 9 3D variants
  dealt 0 damage (defect 1); in 2D the overlap listed the enemy first, so
  those 3 passed. With only an enemy 0.3 m behind, all 12 variants struck it
  for 30 (defect 2). Result: 21 of 24 failed. The probe is scratch evidence,
  not committed; the committed Play Mode test covers both cases.
- Green, the same probe on this branch's templates:
  `I:\UnityAcceptance\SecondaryStrike_green_20261205_121416`, 0 C# errors,
  24 of 24 passed (the kick goes through the public gate).
- `tests/test_secondary_attack_provider.py`: 98 tests. Per variant: the gate
  and the shared strike in all 12 secondary-attack variants, their absence
  plus the no-implementer warning and contract-only copy in all 5 others, and
  a Roslyn compile of each variant's controller with the lowered
  `SecondaryAttack` (twice). Plus one strike for a kick, a punch and a swing
  together, and a compile with all five contracts on one controller. The
  compiles run against the real Unity 6000.1.4f1 reference assemblies. The
  other provider suites now use `Block` as the still-descriptive example.
- `tools/run_firing_provider_acceptance.ps1`:
  `I:\UnityAcceptance\FiringProvider_20261205_121903` compiled every
  shooter, thrower, melee attacker, puncher and the 12 kickers in a real Unity
  6000.1.4f1 Editor with 0 C# errors, and Play Mode passed 88 of 88: the
  earlier 75 plus 12 `SECONDARY_ATTACK_PROVIDER_VARIANT_PASS` (damage=30
  rigDamage=30: the `Mat` entity's lowered atom and the gate kick the near
  enemy past the floor, the sword and the attacker's own probe, strike a rig
  once, never the enemy behind, refuse CoolingDown through the gate, the
  resolver and the atom, and play `punch_heavy` only on accepted kicks) and
  `SECONDARY_ATTACK_PROVIDER_NO_PROVIDER_PASS` (no Player, then a punch-only
  and a melee-only Player, each refuse NoProvider with the error).

Not covered: hardware K input in Play Mode (batchmode cannot drive it; the
`Update -> TrySecondaryAttack` call is proven structurally). (`Block`: see the
next section.)

### R4 progress: Block

#333 (branch `claude/r4-s6-block`). The seventh S6 behavior, on a sixth contract.
`unity:Block` left the baseline (17 S6 entries remain). The controller stays
in `protected_template_owners`.

Before this step, holding R set a private `_isBlocking` flag, and the block was
broken twice over on main (`3c4b3f4`; see Evidence):

1. A controller with `block` and neither `dodge` nor `dash` did not compile:
   the block line read dodge's `_isDodging`, which only the dodge section
   declares (CS0103).
2. Nothing read the flag. `blockReduction` was a serialized field with no
   reader, `IsBlocking` had no caller, and Health had no guard, so a raised
   block absorbed nothing.

The `Block` atom was descriptive: its `damage_reduction` param went nowhere.

| Item | Change |
| --- | --- |
| Sixth contract | `IBlockProvider` (`BlockProvider.cs.j2`, `src/block_provider.py`): `BlockResult` (Raised, Dodging, InvalidDuration, NoProvider), `TryBlock(float seconds)`, the read-only `GuardFraction`, and `BlockProviders.BlockPlayer(float seconds)` on the Player resolver. `provider_contracts.CONTRACTS` is now `(FIRING, GRENADE, MELEE, PRIMARY_ATTACK, SECONDARY_ATTACK, BLOCK)`. Block's is the one atom call that takes an argument, so the registry matches it by its prefix, `BlockProviders.BlockPlayer(`; no consumer changed. |
| One gate | `Controller.cs.j2` makes `public BlockResult TryBlock(float seconds)` the gate. It refuses InvalidDuration (NaN, infinite or negative), then Dodging (only when dodge or dash is present), and is the only caller of `RaiseGuard(seconds)`. The input is `if (blockHeld) TryBlock(0f);` in both input backends. |
| Guard | Two fields replace the flag: `_blockUntil` (a timed raise holds the guard until then) and `_lastBlockFrame` (any raise holds it through the next frame, so a held key keeps it up). Only `RaiseGuard` writes them, and a raise never shortens one already up. `_isBlocking` survives as a read-only property because the Step 3 prompt advertised it: authored reads still compile, a write is CS0200. It reads `_isDodging` only when the dodge section is there, which fixes defect 1. |
| Guard reaches damage | `GuardFraction` is `Clamp01(blockReduction)` while the guard is up, else 0. `Health.cs.j2` gains `public System.Func<float> ReadGuard`, and `TakeDamage` scales each hit by `1 - Clamp01(ReadGuard())` after the armor stat and before anything else sees it, so a full guard spends no hurt and no invulnerability window. `MicroComposer._emit_context` wires `ReadGuard` for every Health class on a blocker's target, per object (`GetComponent<IBlockProvider>()` on the Health's own object, never `Get<T>()`'s first match). A blocker with no Health on its target is a `[compose.block]` warning with its remedy. This fixes defect 2. |
| Lowerer | `_block` emits `BlockProviders.BlockPlayer(seconds)` and, only when the result is Raised, `WaitForSeconds(seconds)`, so the route's next step runs once the guard drops. NoProvider is a logged error with its remedy; Dodging and InvalidDuration are logged warnings. A duration that is not a number renders as `float.NaN`, so the gate refuses it by name rather than the lowerer re-timing it. |
| Vocabulary | `Block` takes one parameter, `duration` (float seconds, default 1.0; 0 holds the guard through the next frame), and its duration is `duration_param`. `damage_reduction` is retired: the fraction is the controller's serialized `blockReduction`. `ignored_args` now also names undeclared args on a provider-lowered atom, so a saved `damage_reduction` is reported per build ("declares only duration"), never honoured. |
| Step 3 prompt | Declared prompt change: the controller micro's `SCHEMA_PROMPT` still names `_isBlocking`, now marked "read-only: whether the guard is up", on its own line. The controller's reserved names gain `_blockuntil`, `_lastblockframe`, `tryblock`, `raiseguard` and `guardfraction`; Health's gain `readguard`. Authored code naming the gate, `GuardFraction`, `_blockUntil` or `_lastBlockFrame` restores the `block` ability. |
| Ownership audit | `unity:AtomDef:Block` is `shared_block_provider` / `connected_and_owned` by `ControllerPipeline`, through an eighth `_GATE_PROOFS` entry. Its seam requires the gate's dodge refusal, the input's gate call, `GuardFraction`, Health's absorb line and the compose bridge, so a Health or compose that stops reading the guard loses the seam. `_provider_seam` shows a prefix call as `BlockPlayer(...)`. |

Evidence (local, this branch):

- Red, defect 1, on main's templates (a worktree of `3c4b3f4`): a block-only
  controller compiled with Roslyn against the real Unity 6000.1.4f1 reference
  assemblies failed in 12 of 12 variants, each with CS0103 `_isDodging`. The
  same probe on this branch: 0 of 12 failed. The probe is scratch evidence; the
  committed suite compiles every variant.
- Red, defect 2, structural on main: the only references to `_isBlocking`,
  `blockReduction` and `IsBlocking` in templates and source are their
  declarations and the input's write, and `Health.cs.j2` names no guard.
- `tests/test_block_provider.py`: 103 tests. Per variant: the gate, the
  read-only flag, `RaiseGuard` as the only writer and the contract in all 12
  block variants; their absence plus the no-implementer warning and
  contract-only copy in all 5 others; and a Roslyn compile of each block-only
  variant with the lowered `Block` (a valid and a NaN duration). Plus the dodge
  refusal with dodge and with dash, both input backends, the Health absorb
  order, the compose bridge (player Health wired, enemy Health not, no blocker
  no bridge, the warning), ownership mutations of the input, the dodge
  refusal, Health and the bridge, and compiles with dodge, with all six
  contracts, of the contract-only atom, of an authored read (and a CS0200
  write) of `_isBlocking`, and of the blocker, Health and GameContext as
  composed. The other provider suites now use `Dodge` as the still-descriptive
  example.
- `tools/run_firing_provider_acceptance.ps1`:
  `I:\UnityAcceptance\FiringProvider_20261209_143445` compiled every shooter,
  thrower, melee attacker, puncher, kicker and the 12 blockers (plus a
  block-and-dodge `GuardDodger`) in a real Unity 6000.1.4f1 Editor with 0 C#
  errors, and Play Mode passed 102 of 102: the earlier 88 plus 12
  `BLOCK_PROVIDER_VARIANT_PASS` (guard=0.7 health=64 bystander=90: GameContext
  wires the Player's Health and not a bystander's; a hit lands whole with the
  guard down; `TryBlock(0f)` absorbs 7 of 10 on this actor only and holds
  through the next frame; NaN, infinite and negative durations refuse
  InvalidDuration; the `Rampart` entity's lowered atom raises the guard and its
  `Despawn self` runs only after 0.5 s; a longer raise is not shortened),
  `BLOCK_PROVIDER_DODGING_PASS` (mid-dodge the gate and the atom refuse
  Dodging, with the warning) and `BLOCK_PROVIDER_NO_PROVIDER_PASS` (no Player,
  then a kick-only Player, each refuse NoProvider with the error, and its
  Health takes the hit whole).

Not covered: hardware R input in Play Mode (batchmode cannot drive it; the
`Update -> TryBlock` call is proven structurally). (`Dodge`: see the next
section.)

### R4 progress: Dodge

#334 (branch `claude/r4-s6-dodge`). The eighth S6 behavior, on a seventh
contract. `unity:Dodge` left the baseline (16 S6 entries remain). The
controller stays in `protected_template_owners`.

Before this step, pressing Q started a private `DodgeRoutine()` behind a
`_dashCooldownTimer` countdown, and the dodge was broken twice over on main
(`7b95efb`; see Evidence):

1. A dodge-only aircraft did not compile: the routine moved a
   CharacterController (`_cc`) by move input (`_moveInput`), and the aircraft
   declares neither (CS0103, four times).
2. Nothing read the i-frames. The routine set `_isInvincible`, `IsInvincible`
   had no caller, and Health had no such check, so a dodge refused no hit.

The `Dodge` atom was descriptive: its `force`, `duration`, `cooldown` and
`i_frames` params went nowhere. The controller's reserved names listed
`dodgeforce`, `dodgecooldown` and `dodgeiframes`, which nothing declares; the
serialized fields are `dashForce`, `dashDuration`, `dashCooldown` and
`dashIFrames`.

| Item | Change |
| --- | --- |
| Seventh contract | `IDodgeProvider` (`DodgeProvider.cs.j2`, `src/dodge_provider.py`): `DodgeResult` (Started, Dodging, CoolingDown, NoProvider), `TryDodge()`, the read-only `IsDodging` and `IsInvincible`, and `DodgeProviders.DodgePlayer()` and `DodgeProviders.PlayerDodging()` on the Player resolver. `provider_contracts.CONTRACTS` is now `(FIRING, GRENADE, MELEE, PRIMARY_ATTACK, SECONDARY_ATTACK, BLOCK, DODGE)`; no consumer changed. |
| One gate | `Controller.cs.j2` makes `public DodgeResult TryDodge()` the gate. It refuses Dodging, then CoolingDown, stamps the dodge's start, window and i-frames, and is the only caller of `DodgeRoutine()`. The input is `if (dodgeDown) TryDodge();` in both input backends. |
| Window and i-frames | Three timestamps replace both flags and the countdown: `_lastDodgeTime` (the cooldown), `_dodgeUntil` (the dodge lasts `max(dashDuration, dashIFrames)`, as before) and `_invincibleUntil` (the i-frames last `dashIFrames` from the start; before, they ended with the dodge, but nothing read them). Only the gate writes them, so a stopped routine can never leave the actor invincible. `_isDodging` and `_isInvincible` survive as read-only properties because the Step 3 prompt advertised them: authored reads still compile, a write is CS0200. `DodgeRoutine()` only moves the body for `dashDuration`. |
| Body | Each variant moves its own body: the 2D variants their `Rigidbody2D` by one `MovePosition` per physics step; the aircraft its dynamic `Rigidbody` by a sideways velocity toward its roll input (a new `_rollInput`, set beside `_throttle`, only with dodge), held on each physics step and then taken back off; every other variant its CharacterController, per frame. This fixes defect 1. The physics step answers the #334 review: moved per rendered frame, a Rigidbody kept only the last `MovePosition` before each step, so above the physics rate the dodge (main's 2D loop included) covered less ground. |
| I-frames reach damage | `Health.cs.j2` gains `public System.Func<bool> ReadInvincible`, and `TakeDamage` returns at once while it reads true: before armor, the guard and the invulnerability window, so a refused hit spends nothing. `MicroComposer._emit_context` wires `ReadInvincible` for every Health class on a dodger's target, per object (`GetComponent<IDodgeProvider>()` on the Health's own object), beside Block's `ReadGuard` bridge. A dodger with no Health on its target is a `[compose.dodge]` warning with its remedy. This fixes defect 2. |
| Lowerer | `_dodge` emits `DodgeProviders.DodgePlayer()` and, only when the result is Started, `WaitWhile(DodgeProviders.PlayerDodging)`, so the route's next step runs once the dodge ends. NoProvider is a logged error with its remedy; Dodging and CoolingDown are logged warnings. |
| Vocabulary | `Dodge` takes no parameters: `force`, `duration`, `cooldown` and `i_frames` are retired, because the controller's serialized `dashForce`, `dashDuration`, `dashCooldown` and `dashIFrames` own the numbers. A saved arg is named per build in `ignored_args` ("declares no parameters"), never honoured. Its duration is `until_complete`. |
| Step 3 prompt | Declared prompt change: the controller micro's `SCHEMA_PROMPT` still names `_isDodging` and `_isInvincible`, now marked "read-only: whether a dodge is under way" and "read-only: whether the dodge's i-frames are running". The controller's reserved names gain the real `dash*` fields, `_dashcooldowntimer`, `trydodge`, `dodgeroutine`, the three timestamps, `isdodging`, `isinvincible` and `_rollinput`; Health's gain `readinvincible`. Authored code naming the gate or a timestamp restores the `dodge` ability. |
| Ownership audit | `unity:AtomDef:Dodge` is `shared_dodge_provider` / `connected_and_owned` by `ControllerPipeline`, through a ninth `_GATE_PROOFS` entry. Its seam requires the gate's cooldown refusal, the input's gate call, the i-frames stamp, the read-only `_isInvincible`, Health's refusal line and the compose bridge, so a Health or compose that stops reading the i-frames loses the seam. |

`Dash` shares the dodge's key and fields and is its own S6 step (see "R4
progress: Dash"). A controller with `dash` and no `dodge` got its own gate
there; a controller with both renders only the dodge gate.

Evidence (local, this branch):

- Red, defect 1, on main's templates (`7b95efb`): a dodge-only controller
  compiled with Roslyn against the real Unity 6000.1.4f1 reference assemblies
  failed in 1 of 12 variants, the aircraft, with CS0103 `_moveInput` (twice)
  and `_cc` (twice). The same probe on this branch: 0 of 12 failed, dodge
  alone or with block. The probe is scratch evidence; the committed suite
  compiles every variant.
- Red, defect 2, structural on main: only the dodge and dash routines name
  `_isInvincible` (they write it), `IsInvincible` has no caller, and
  `Health.cs.j2` names no invincibility.
- `tests/test_dodge_provider.py`: 134 tests. Per variant: the gate, the
  read-only flags, the gate as the only writer of the timestamps and the
  routine's only caller, each variant's own body move (a Rigidbody on the
  physics step, the aircraft by a velocity), and the contract in all
  12 dodge variants; their absence plus the no-implementer warning and
  contract-only copy in all 5 others; and a Roslyn compile of each dodge-only
  variant with the lowered `Dodge` (twice, once with a retired arg). Plus the
  pre-R4 dash without dodge, both input backends, the Health refusal order,
  the compose bridge (player Health wired, enemy Health not, a blocker or a
  dasher no bridge, the warning, both bridges for a dodger that blocks),
  ownership mutations of the input, the cooldown, a writable flag, Health and
  the bridge, and compiles with block, with all seven contracts, of the
  contract-only atom, of authored reads (and CS0200 writes) of both flags, and
  of the dodger, Health and GameContext as composed. The other provider suites
  now use `Grab` as the still-descriptive example.
- `tools/run_firing_provider_acceptance.ps1`:
  `I:\UnityAcceptance\FiringProvider_20261210_020558` compiled every
  shooter, thrower, melee attacker, puncher, kicker, blocker and the 12
  dodgers in a real Unity 6000.1.4f1 Editor with 0 C# errors, and Play Mode
  passed 115 of 115: the earlier 102 plus 12 `DODGE_PROVIDER_VARIANT_PASS`
  (results=Started,Dodging,CoolingDown moved=1.92 health=80 bystander=90, and
  moved=1.90 for the aircraft, whose body stays dynamic: GameContext wires the
  Player's Health and no guard, and not a bystander's; a hit lands whole before
  the dodge; mid-dodge the i-frames refuse hits on this actor only and the gate
  refuses Dodging; the body moves, and the aircraft's jink is taken back off;
  after the window a hit lands whole and the cooldown refuses through the gate
  and the atom, with the warning; after the cooldown the `Feint` entity's lowered atom dodges, its
  i-frames refuse a hit, and its `Despawn self` runs only once the dodge ends)
  and `DODGE_PROVIDER_NO_PROVIDER_PASS` (no Player, then a block-only Player,
  each refuse NoProvider with the error, and its Health takes the hit whole).
  Block's mid-dodge test now drives a real dodge through `TryDodge()`: the
  i-frames refuse the hit whole, the gate and the atom refuse Dodging, and the
  guard returns once the dodge ends.

Not covered: hardware Q input in Play Mode (batchmode cannot drive it; the
`Update -> TryDodge` call is proven structurally). Known defects, recorded and
not fixed here: the aircraft also reads Q as yaw-left, so a dodging aircraft
turns; a controller whose only fighting ability is `dash` never reads Q (the
fighting input block's condition omits it), and a dash-only aircraft still
fails CS0103 (both belong to the Dash step); G is both grab and the grenade
key. The fighting atoms `Dash` and `Grab` are still baselined for S6.

### R4 progress: Dash

The ninth S6 behavior, on an eighth contract, `IDashProvider`. `unity:Dash`
left the baseline (15 S6 entries remain). Decisions (the user's, 2026-12-10):
its own provider over a shared gate, and all four params retired.

Defects on main (`188da0d`), all in dash-only controllers: (1) the
fighting-input block's condition omitted `dash`, so Q was never read; (2) the
i-frames were set and never read; (3) the dash-only aircraft did not compile
(CS0103 `_moveInput`/`_cc`).

| Layer | What |
| --- | --- |
| Eighth contract | `IDashProvider` (`DashProvider.cs.j2`, `src/dash_provider.py`): `DashResult` (Started, Dashing, CoolingDown, NoProvider), `TryDash`, `IsDashing`, `IsInvincible`, `DashProviders`. |
| One gate | Dash-only: `TryDash()` refuses Dashing, then CoolingDown, stamps the same three timestamps as the dodge and is the only caller of `DashRoutine()`. With `dodge`: `TryDash()` maps `TryDodge()`'s result, so there is one gate and one cooldown. |
| Body | One shared template macro renders the movement body for both routines; only the no-input direction differs (a dash goes forward, a dodge steps back). The dash-only aircraft jinks its Rigidbody toward its roll input. |
| I-frames reach damage | A "Dash i-frames" GameContext bridge for a dash-only controller; a controller with both is wired by the Dodge bridge alone. |
| Vocabulary | `Dash` takes no parameters (`force`, `duration`, `cooldown`, `i_frames` retired to `ignored_args`); duration `until_complete`. |
| Ownership audit | `unity:AtomDef:Dash` is `shared_dash_provider` / `connected_and_owned`, through a tenth `_GATE_PROOFS` entry that also requires the dodge delegation. |

Evidence (local, this branch): `tests/test_dash_provider.py` plus the updated
`tests/test_dodge_provider.py`; support audit Unity 81 executable / 15
descriptive; ownership audit 14 connected_and_owned / 1 retired. Editor
acceptance: see the PR. Not covered: hardware Q input in Play Mode.
Fixed in review: an aircraft with dodge or dash no longer yaws left on Q (Q is
the dash key; yaw stays on E). Known, not fixed: G is both grab and the grenade key (the Grab step).

## Trace answer

For intent-controlled decisions in a generated schema, inspect
`meta.intent_ledger`:

1. `claims` names the value, source, confidence, and rationale.
2. `meta.intent_resolution.winners` names the canonical winner per field.
3. `snapshots` and `diffs` show when the schema changed.
4. `meta.mechanic_registry` maps enabled mechanics to runtime, generator,
   templates, and validators.
5. `meta.execution_report.warnings` exposes any prompt truncation.

This is the deterministic answer for resolver-owned intent. Other deterministic
compiler writes still require their stage-specific provenance until a universal
schema mutation journal exists.

Ledger checkpoints capture nested state by value. Registered claims, returned
resolutions and applied schema metadata have separate ownership, so later
asset binding can update the working schema without rewriting the evidence or
prior checkpoints. Ledger reports and diffs are detached exports; editing them
does not change recorded history. The persisted formats remain
`intent-ledger/v1` and `intent-resolution/v1`.
