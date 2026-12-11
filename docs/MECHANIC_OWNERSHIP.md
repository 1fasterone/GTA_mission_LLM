# Mechanic descriptor ownership audit (S3, R2, R3, R4)

S3 validates structural connection and ownership. It does not migrate gameplay,
add public atom vocabulary, or claim compile/runtime proof. R2 (S4) attached or
retired the two unattached routes, and persists per-build typed atom-route
bindings (see "Typed atom bindings" in `ATOM_BACKEND_SUPPORT.md`).

Run from the repository root:

```sh
python -m src.atoms.ownership_audit --write
python -m src.atoms.ownership_audit --check
python -m pytest -q tests/test_mechanic_ownership_audit.py
```

The derived report is
[mechanic_ownership_inventory.json](mechanic_ownership_inventory.json). It
inventories the current descriptor producer classes and traces a representative
set across schema atoms, entity attachment, Unity wiring, standalone companions,
and template-owned mechanics.

## Classifications

| State | Meaning |
| --- | --- |
| `connected_and_owned` | One provider, one owner, one generated host, and one invoked lifecycle/wiring seam are proven from source. |
| `connected_but_not_attached` | Source is emitted or lowerable, but generated attachment to a host/lifecycle is not proven. |
| `ambiguous_owner` | More than one candidate owner exists; the audit abstains and names every candidate plus the missing seam. |
| `missing_provider` | No declared provider exists; the existing debt entry supplies the later migration slice. |
| `retired` | The route was removed on purpose. No provider emits it, and `retired_by` names the source that proves it (R2). |

Unknown routes are errors, not defaults. A provider with no owner candidate raises
an `OwnershipEvidenceError`; a changed or incomplete report fails validation.
Since R2, `connected_but_not_attached` also fails validation: an emitted route
must be attached to a generated host or retired. Since R3, `missing_provider`
fails validation too: every representative route has a provider.

## Representative result

- `UnitySchema.atoms` lowers into `GameSequencer.cs`, which every gameplay scene
  hosts on its own `_GameSequencer` object (R2). The generator places that host
  from the typed binding it persists in `schema.meta.atom_bindings`
  (`src/atom_bindings.py`); this route is `connected_and_owned`.
- Behavior-map entity atoms resolve a behavior class, render `EntityBehavior`,
  attach through `EntitySpawner.AddComponent`, and enter its `Start` coroutine;
  this route is `connected_and_owned`.
- `WireInputToController` is selected by `MicroComposer`, lowered into
  `GameWiring`, attached on `_Systems`, and invoked from `Awake`; this route is
  `connected_and_owned`.
- `MICROGEN_ATOM_MAP["controller"]` used to emit `ControllerDefaultBehavior.cs`
  through standalone `_after_write`, which no generated scene ever attached. R2
  retired every Unity companion: `UnityMicroPipeline._after_write` makes no
  call, and the audit checks that structurally for every registered Unity micro.
  A hook that writes a companion again reopens the route and fails. This route
  is `retired`; `MICROGEN_ATOM_MAP` stays descriptive data.
- The composed controller descriptor still resolves through `REGISTRY` to
  `ControllerPipeline`, renders selected template source, and attaches to the
  generated Player host; template ownership remains unchanged.
- Unity `Shoot` lowers to `FiringProviders.FirePlayer()`, which calls
  `IFiringProvider.TryFire` on the Player: the same gate the controller's
  `Update` fire input calls (R3, S5). The audit proves each link from source
  (the lowered C#, the contract template, the controller's single `TryShoot()`
  call site, the micro that emits the contract, the Player tag) and reads the
  owner from the template class that implements the contract. Its mode is
  `shared_firing_provider` and the route is `connected_and_owned` by
  `ControllerPipeline`. A lowerer that bypasses the provider loses its seam and
  fails validation. A second implementer makes the owner ambiguous rather than
  picked. The controller/projectile templates remain the runtime owners.
- Unity `Reload` lowers to `FiringProviders.ReloadPlayer()`, which calls
  `IFiringProvider.TryReload` on the Player: the same gate the controller's
  `Update` reload input calls (R4, S6). Its route is built by the same
  `_provider_connection` helper as `Shoot` and is `connected_and_owned` by
  `ControllerPipeline`. The seam also requires `ReloadRoutine()` to be reached
  from exactly one call site, inside `TryReload()`: an auto-reload that starts
  the routine elsewhere, or a gate that no longer starts it, loses the seam.
- Unity `CycleWeapon` lowers to `FiringProviders.CycleWeaponPlayer()`, which
  calls `IFiringProvider.TryCycleWeapon(forward: true)` on the Player: the same
  gate the controller's `Update` weapon-cycle (scroll) input calls (R4, S6).
  Same helper, same owner. Its seam requires both scroll lines to call the gate
  and `SwitchWeapon()` to be reached from exactly one call site, inside
  `TryCycleWeapon()`: an input that switches directly loses the seam.
- Unity `ThrowGrenade` lowers to `GrenadeProviders.ThrowPlayer()`, which calls
  `IGrenadeProvider.TryThrowGrenade` on the Player: the same gate the
  controller's `Update` grenade (G) input calls (R4, S6). It is the first route
  on a second contract (`src/provider_contracts.py`), so its mode is
  `shared_grenade_provider` and its owner is read from the template classes
  that implement `IGrenadeProvider`, counted apart from the firing contract's.
  Same helper, same owner (`ControllerPipeline`). Its seam requires the input
  to call the gate, `LaunchGrenade()` to be reached from exactly one call site
  inside `TryThrowGrenade()`, and the fallback grenade and its fuse to exist:
  without them an unassigned prefab throws nothing.
- Unity `MeleeAttack` lowers to `MeleeProviders.MeleePlayer()`, which calls
  `IMeleeProvider.TryMeleeAttack` on the Player: the same gate the
  controller's `Update` melee (V) input calls (R4, S6). It is the route on the
  third contract, so its mode is `shared_melee_provider` and its owner is read
  from the template classes that implement `IMeleeProvider`. Same helper, same
  owner (`ControllerPipeline`). Its seam requires the input to call the gate,
  the gate to refuse CoolingDown itself, `MeleeStrike()` to be reached from
  exactly one call site inside `TryMeleeAttack()` and to swing through the
  shared `StrikeAhead()`, and that strike to resolve each collider's damage
  receiver and skip one wholly behind the attacker: an input that checks the
  cooldown or strikes directly, or a strike that lets any collider absorb the
  swing or reaches behind the attacker, loses the seam.
- Unity `PrimaryAttack` lowers to `PrimaryAttackProviders.PrimaryAttackPlayer()`,
  which calls `IPrimaryAttackProvider.TryPrimaryAttack` on the Player: the same
  gate the controller's `Update` punch (J) input calls (R4, S6). It is the
  route on the fourth contract, so its mode is `shared_primary_attack_provider`
  and its owner is read from the template classes that implement
  `IPrimaryAttackProvider`. Same helper, same owner (`ControllerPipeline`). Its
  seam requires the input to call the gate, the gate to refuse CoolingDown
  itself, `PrimaryStrike()` to be reached from exactly one call site inside
  `TryPrimaryAttack()` and to punch through `StrikeAhead()`, and the melee
  seam's two strike tokens. A regression in the shared strike therefore costs
  both routes their seams.
- Unity `SecondaryAttack` lowers to
  `SecondaryAttackProviders.SecondaryAttackPlayer()`, which calls
  `ISecondaryAttackProvider.TrySecondaryAttack` on the Player: the same gate
  the controller's `Update` kick (K) input calls (R4, S6). It is the route on
  the fifth contract, so its mode is `shared_secondary_attack_provider` and its
  owner is read from the template classes that implement
  `ISecondaryAttackProvider`. Same helper, same owner (`ControllerPipeline`).
  Its seam requires the input to call the gate, the gate to refuse CoolingDown
  itself, `SecondaryStrike()` to be reached from exactly one call site inside
  `TrySecondaryAttack()` and to kick through `StrikeAhead()`, and the same two
  strike tokens. A regression in the shared strike therefore costs the melee,
  primary and secondary routes their seams together.
- Unity `Block` lowers to `BlockProviders.BlockPlayer(seconds)`, which calls
  `IBlockProvider.TryBlock(seconds)` on the Player: the same gate the
  controller's `Update` held block (R) input calls (R4, S6). It is the route
  on the sixth contract, so its mode is `shared_block_provider` and its owner
  is read from the template classes that implement `IBlockProvider`. Same
  helper, same owner (`ControllerPipeline`). Its call takes an argument, so the
  seam matches its prefix and shows it as `BlockPlayer(...)`. The seam requires
  the input to call the gate, the gate to refuse Dodging itself, `RaiseGuard()`
  to be reached from exactly one call site inside `TryBlock()`, the controller
  to expose `GuardFraction`, the Health template to scale each hit by
  `ReadGuard`, and `MicroComposer` to wire `ReadGuard` to the `IBlockProvider`
  on the Health's own object. A guard that no longer reaches damage loses the
  seam.
- Unity `Dash` lowers to `DashProviders.DashPlayer()`, which calls
  `IDashProvider.TryDash()` on the Player: the gate the controller's Q input
  calls (R4, S6). Mode `shared_dash_provider`, the eighth contract, built by the
  same helper. A controller with both abilities answers dash through the dodge
  gate, so the seam also requires that delegation.
- Unity `Dodge` lowers to `DodgeProviders.DodgePlayer()`, which calls
  `IDodgeProvider.TryDodge()` on the Player: the same gate the controller's
  `Update` dodge (Q) input calls (R4, S6). It is the route on the seventh
  contract, so its mode is `shared_dodge_provider` and its owner is read from
  the template classes that implement `IDodgeProvider`. Same helper, same owner
  (`ControllerPipeline`). The seam requires the input to call the gate, the
  gate to refuse CoolingDown itself and stamp the i-frames, `DodgeRoutine()` to
  be reached from exactly one call site inside `TryDodge()`, `_isInvincible` to
  be a read-only view of the i-frames, the Health template to refuse a hit
  while `ReadInvincible` reads true, and `MicroComposer` to wire
  `ReadInvincible` to the `IDodgeProvider` on the Health's own object. I-frames
  that no longer reach damage lose the seam.
- Each atom is proven separately, so breaking one route leaves the others
  owned.

## Authority boundary

The report is derived from Python AST/source locations, live registries, backend
dispatch, and generated templates. It does not inspect prompt prose and invokes no
LLM. Controller, board, rules, and projectile ownership remains template-owned and
runtime acceptance remains `unverified`.
