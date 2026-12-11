"""Emit firing-provider sources into a disposable Unity acceptance project.

R3 (S5) proved the Shoot atom and the fire input share one gate; R4 (S6) proves
the Reload atom and the reload input share one gate, and the CycleWeapon atom
and the weapon-cycle input another, in every controller variant that
implements the firing provider, the ThrowGrenade atom and the grenade input
share the grenade provider's gate in every variant that implements that one,
the MeleeAttack atom and the melee input share the melee provider's gate in
every variant that implements that one, the PrimaryAttack atom and the punch
input share the primary-attack provider's gate in every variant that
implements that one, the SecondaryAttack atom and the kick input share the
secondary-attack provider's gate in every variant that implements that one,
the Block atom and the held block input share the block provider's gate in
every variant that implements that one, the guard reaching the Player's Health
through the GameContext bridge, and the Dodge atom and the dodge input share
the dodge provider's gate in every variant that implements that one, its
i-frames reaching the Player's Health through another GameContext bridge, and the Dash atom and the dash input
share the dash provider's gate in every variant that implements that one, its
i-frames reaching the same Health through a third.

Every C# file written here comes from a production emitter:

- three R3 controllers from ``MicroComposer.compose`` (one hitscan, one pooled
  ``projectile_3d``, one Slice 4 firearm);
- one R4 reload shooter per firing variant (``reload_variants()``), each from
  ``MicroComposer.compose`` with the same small one-weapon loadout;
- one R4 cycle shooter per firing variant (``cycle_variants()``), each from
  ``MicroComposer.compose`` with the same small two-weapon loadout and the
  ``cycle_weapon`` ability;
- one R4 grenade thrower per grenade variant (``grenade_variants()``), each
  from ``MicroComposer.compose`` with the ``throw_grenade`` ability alone (no
  gun), and the ``GrenadeProvider`` and ``GrenadeFuse`` it emits;
- one R4 melee attacker per melee variant (``melee_variants()``), each from
  ``MicroComposer.compose`` with the ``melee_attack`` ability alone, and the
  ``MeleeProvider`` it emits;
- one R4 puncher per primary-attack variant (``primary_variants()``), each from
  ``MicroComposer.compose`` with the ``primary_attack`` ability alone, and the
  ``PrimaryAttackProvider`` it emits;
- one R4 kicker per secondary-attack variant (``secondary_variants()``), each
  from ``MicroComposer.compose`` with the ``secondary_attack`` ability alone,
  and the ``SecondaryAttackProvider`` it emits;
- one R4 blocker per block variant (``block_variants()``), each from
  ``MicroComposer.compose`` with the ``block`` ability alone, the
  ``BlockProvider`` it emits, and one ``GuardDodger`` with ``block`` and
  ``dodge`` for the mid-dodge refusal;
- one R4 dasher per dash variant (``dash_variants()``), each from
  ``MicroComposer.compose`` with the ``dash`` ability alone, and the
  ``DashProvider`` it emits;
- one R4 dodger per dodge variant (``dodge_variants()``), each from
  ``MicroComposer.compose`` with the ``dodge`` ability alone, and the
  ``DodgeProvider`` it emits;
- the ``GuardHealth`` health micro and the ``GameContext`` whose "Block guard"
  bridge points each ``GuardHealth.ReadGuard`` at the block provider on its own
  object and whose "Dodge i-frames" bridge points each
  ``GuardHealth.ReadInvincible`` at the dodge provider on its own object, from
  one ``MicroComposer.compose`` of the ``GuardDodger`` and that health on the
  player target;
- the ``IInputReader`` interface the controllers read, copied verbatim from the
  real input micro's emission;
- ``IClimbingState``, rendered from the project generator's own template (the
  project generator, not the micro, emits it beside a climbing controller);
- the ``GameSequencer``, ``ArmoryBehavior``, ``ArsenalBehavior``,
  ``DepotBehavior``, ``DojoBehavior``, ``GymBehavior``, ``MatBehavior``,
  ``RampartBehavior``, ``FeintBehavior`` and ``CoinBehavior`` that
  ``UnityProjectGenerator`` renders for a schema whose
  ``atoms`` is ``[Shoot]``, whose ``Armory`` entity's ``atoms`` is ``[Reload,
  Despawn self]``, whose ``Arsenal`` entity's ``atoms`` is ``[CycleWeapon,
  Despawn self]``, whose ``Depot`` entity's ``atoms`` is ``[ThrowGrenade,
  Despawn self]``, whose ``Dojo`` entity's ``atoms`` is ``[MeleeAttack,
  Despawn self]``, whose ``Gym`` entity's ``atoms`` is ``[PrimaryAttack,
  Despawn self]``, whose ``Mat`` entity's ``atoms`` is ``[SecondaryAttack,
  Despawn self]``, whose ``Rampart`` entity's ``atoms`` is ``[Block 0.5 s,
  Despawn self]`` and whose ``Feint`` entity's ``atoms`` is ``[Dodge, Despawn
  self]`` (all spawn triggers), and whose ``Coin``
  entity's ``atoms`` is the canned ``collect`` sequence (a ``player_contact``
  trigger, ``behavior_map.behavior_trigger``).

The schemas are engineer-authored acceptance fixtures, never Pipeline LLM
output. Only the Play Mode tests (tests/unity_firing_provider/) are
hand-written.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from src import (  # noqa: E402
    block_provider,
    dash_provider,
    dodge_provider,
    firing_provider,
    grenade_provider,
    melee_provider,
    primary_attack_provider,
    provider_contracts,
    secondary_attack_provider,
)
from src.atoms.base import AtomInvocation  # noqa: E402
from src.atoms.behavior_map import (  # noqa: E402
    TRIGGER_PLAYER_CONTACT,
    TRIGGER_SPAWN,
    behavior_trigger,
    expand_behavior,
)
from src.intent.projectile import physical_projectile_contract_for  # noqa: E402
from src.micro.controller import (  # noqa: E402
    VARIANTS,
    ControllerPipeline,
    ControllerSchema,
    provides_contract,
)
from src.unity_compose import MicroComposer, Subsystem, subsystems_for  # noqa: E402
from src.unity_generator import UnityProjectGenerator, entity_behavior_class_name  # noqa: E402
from src.unity_schema import EntitySpec, UnitySchema  # noqa: E402

PROJECT = "FiringProviderAcceptance"
DESTINATION = Path("Assets") / "FiringProviderAcceptance"

# Small magazines so the Play Mode test walks every FireResult in a few
# seconds. fire_rate is a full second so every cadence assertion sits far from
# its boundary however long a batchmode frame takes; the test waits 1.1 s.
HITSCAN = Subsystem(kind="controller", variant="first_person", target="player",
                    name="HitscanShooter", options={
                        "input_backend": "legacy",
                        "abilities": ["shoot"],
                        "starting_reserve_ammo": 3,
                        "weapons": [{
                            "name": "Pistol", "damage": 10.0, "fire_rate": 1.0,
                            "magazine_size": 3, "reload_time": 0.3, "shoot_range": 50.0,
                            "delivery": "hitscan",
                        }],
                    })
BALLISTIC = Subsystem(kind="controller", variant="first_person", target="player",
                      name="BallisticShooter", options={
                          "input_backend": "legacy",
                          "abilities": ["shoot"],
                          "weapons": [{
                              "name": "Launcher", "damage": 10.0, "fire_rate": 0.05,
                              "magazine_size": 5, "reload_time": 0.3, "shoot_range": 50.0,
                              "delivery": "projectile_3d", "projectile_speed": 1.0,
                              "projectile_use_gravity": False, "projectile_lifetime": 30.0,
                              "projectile_pool_size": 1, "projectile_pool_growth": "fixed",
                          }],
                      })
INPUT = Subsystem(kind="input", variant="keyboard_mouse", target="systems",
                  name="InputReader")
# The Slice 4 firearm adapter, selected exactly as a fresh run selects it: the
# brief's closed fast_round contract handed through subsystems_for.
RIFLE_BRIEF = "An automatic rifle firing visible physical bullets."

# R4 (S6) reload shooters. Two rounds a magazine and three in reserve walk
# Started, AlreadyReloading, MagazineFull and NoReserveAmmo. fire_rate 0 keeps
# cadence out of the reload proof. reload_time is a full second, so a reload
# is still running after the two frames the atom host needs to start, however
# long a batchmode frame takes (Time.maximumDeltaTime caps one at 1/3 s); the
# test waits 1.3 s for it to finish.
RELOAD_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["shoot", "reload"],
    "starting_reserve_ammo": 3,
    "weapons": [{
        "name": "Sidearm", "damage": 10.0, "fire_rate": 0.0,
        "magazine_size": 2, "reload_time": 1.0, "shoot_range": 50.0,
        "delivery": "hitscan",
    }],
}
# R4 (S6) cycle shooters. Two weapons whose magazines differ (3 and 2) prove a
# switch returns the rounds the new magazine cannot hold to reserve. fire_rate
# 0 and reload_time 1.0 match the reload shooters: a reload is still running
# after the two frames the atom host needs, so the Reloading refusal is seen
# through both the atom and the gate. The single-weapon refusal is proven on
# each variant's reload shooter, whose loadout holds one weapon.
CYCLE_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["shoot", "cycle_weapon"],
    "starting_reserve_ammo": 4,
    "weapons": [
        {"name": "Sidearm", "damage": 10.0, "fire_rate": 0.0,
         "magazine_size": 3, "reload_time": 1.0, "shoot_range": 50.0,
         "delivery": "hitscan"},
        {"name": "Shotgun", "damage": 30.0, "fire_rate": 0.0,
         "magazine_size": 2, "reload_time": 1.0, "shoot_range": 20.0,
         "delivery": "hitscan"},
    ],
}
# R4 (S6) grenade throwers: the throw_grenade ability alone, so each proves the
# grenade contract stands without a gun. No prefab is assigned (none ever is),
# so every throw is the generated fallback grenade; the template defaults
# (three grenades, a 2 s fuse, 4 m blast, 60 damage) are what the test asserts.
GRENADE_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["throw_grenade"],
}
# R4 (S6) melee attackers: the melee_attack ability alone, so each proves the
# melee contract stands without a gun or grenades. The template defaults (25
# damage, 1.5 m reach, a 0.8 s cooldown) are what the test asserts.
MELEE_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["melee_attack"],
}
# R4 (S6) punchers: the primary_attack ability alone, so each proves the
# primary-attack contract stands without a gun, grenades or a melee weapon.
# The schema defaults (15 damage, 1.2 m reach, a 0.35 s cooldown) are what the
# test asserts.
PRIMARY_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["primary_attack"],
}
# R4 (S6) kickers: the secondary_attack ability alone, so each proves the
# secondary-attack contract stands without a gun, grenades, a melee weapon or
# a punch. The schema defaults (30 damage, 1.6 m reach, a 0.7 s cooldown) are
# what the test asserts.
SECONDARY_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["secondary_attack"],
}
# R4 (S6) blockers: the block ability alone, so each proves the block contract
# stands without any attack, and without dodge, whose _isDodging the pre-R4
# block line read whether or not dodge was there (CS0103 on main). The schema
# default (a 0.7 guard) is what the test asserts.
BLOCK_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["block"],
}
# The one blocker that can dodge, for the Dodging refusal: the guard stays down
# mid-dodge, whether it was raised before the dodge or asked for during it. Its
# composition also gives the acceptance GameContext both Health bridges.
GUARD_DODGER = "GuardDodger"
GUARD_DODGER_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["block", "dodge"],
}
# R4 (S6) dodgers: the dodge ability alone, so each proves the dodge contract
# stands without an attack or a guard. The schema defaults (12 m/s, a 1 s
# cooldown, 0.15 s of i-frames) and the template's 0.15 s window are what the
# test asserts.
DODGE_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["dodge"],
}
# The Player's Health the guard and the i-frames reach. No invulnerability
# window, so every hit the test deals counts; the schema's 100 HP otherwise.
# R4 (S6) dashers: the dash ability alone, so each proves the dash contract
# stands without a dodge, an attack or a guard. Same defaults as the dodgers.
DASH_OPTIONS = {
    "input_backend": "legacy",
    "abilities": ["dash"],
}
# The one dash-only controller composed beside the GuardDodger and GuardHealth
# so the acceptance GameContext also carries the "Dash i-frames" bridge (a
# controller with both abilities is wired by the dodge bridge alone).
GUARD_DASHER = "GuardDasher"
GUARD_HEALTH = Subsystem(kind="health", variant="simple", target="player",
                         name="GuardHealth", options={"invuln_time": 0.0})
# The entity whose atoms route hosts the lowered Block atom: the guard for
# half a second, then Despawn of itself, so EntityBehavior runs it once. The
# Block step lasts as long as the guard it raised, so the host outlives it.
BLOCK_ENTITY = "Rampart"
BLOCK_SECONDS = 0.5
BLOCK_ENTITY_ATOMS = [AtomInvocation(atom="Block", args={"duration": BLOCK_SECONDS}),
                      AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The entity whose atoms route hosts the lowered Dodge atom: one dodge, then
# Despawn of itself, so EntityBehavior runs it once. The Dodge step lasts as
# long as the dodge it started, so the host outlives it.
DODGE_ENTITY = "Feint"
DODGE_ENTITY_ATOMS = [AtomInvocation(atom="Dodge"),
                      AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The entity whose atoms route hosts the lowered Dash atom: one dash, then
# Despawn of itself, so EntityBehavior runs it once. The Dash step lasts as
# long as the dash it started, so the host outlives it.
DASH_ENTITY = "Sprint"
DASH_ENTITY_ATOMS = [AtomInvocation(atom="Dash"),
                     AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The entity whose atoms route hosts the lowered Reload atom. Its sequence
# ends in Despawn of itself, so EntityBehavior runs it exactly once; a
# sequence that does not end in Despawn loops (one pass per frame since #302),
# which would ask for a reload every frame. `self` is the host: EntitySpawner
# names a spawned instance "<group>_<i>", so the group name finds nothing.
RELOAD_ENTITY = "Armory"
RELOAD_ENTITY_ATOMS = [AtomInvocation(atom="Reload"),
                       AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The contact-collect entity: the canned `collect` sequence, exactly as
# expand_behaviors writes it, so it runs on Player contact and never at spawn.
# The entity whose atoms route hosts the lowered CycleWeapon atom, run once
# for the same reason as the Armory's.
CYCLE_ENTITY = "Arsenal"
CYCLE_ENTITY_ATOMS = [AtomInvocation(atom="CycleWeapon"),
                      AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The entity whose atoms route hosts the lowered ThrowGrenade atom, run once
# for the same reason as the Armory's.
GRENADE_ENTITY = "Depot"
GRENADE_ENTITY_ATOMS = [AtomInvocation(atom="ThrowGrenade"),
                        AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The entity whose atoms route hosts the lowered MeleeAttack atom, run once for
# the same reason as the Armory's.
MELEE_ENTITY = "Dojo"
MELEE_ENTITY_ATOMS = [AtomInvocation(atom="MeleeAttack"),
                      AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The entity whose atoms route hosts the lowered PrimaryAttack atom, run once
# for the same reason as the Armory's.
PRIMARY_ENTITY = "Gym"
PRIMARY_ENTITY_ATOMS = [AtomInvocation(atom="PrimaryAttack"),
                        AtomInvocation(atom="Despawn", args={"entity": "self"})]
# The entity whose atoms route hosts the lowered SecondaryAttack atom, run once
# for the same reason as the Armory's.
SECONDARY_ENTITY = "Mat"
SECONDARY_ENTITY_ATOMS = [AtomInvocation(atom="SecondaryAttack"),
                          AtomInvocation(atom="Despawn", args={"entity": "self"})]
CONTACT_ENTITY = "Coin"
CONTACT_ENTITY_ATOMS = expand_behavior("collect")

_INTERFACE = re.compile(r"^public interface IInputReader\s*\{.*?^\}", re.S | re.M)
_CONFIG = {
    "lm_studio": {"base_url": "http://localhost:1234/v1", "model": "acceptance"},
    "unity_pipeline": {"unity_template_dir": str(REPOSITORY_ROOT / "templates" / "unity")},
}


def _provider_variants(contract: provider_contracts.ProviderContract,
                       abilities: list[str]) -> list[str]:
    """Every controller variant whose rendered class implements ``contract``.

    Read through the same predicate the controller micro and the atom
    bindings use, after the same ``default_fix`` pruning, so a variant that
    starts (or stops) implementing the provider changes this list.
    """
    pipeline = ControllerPipeline(_CONFIG)
    variants = []
    for variant in VARIANTS:
        schema = pipeline.default_fix(
            ControllerSchema(name="Probe", variant=variant,
                             input_backend="legacy", abilities=list(abilities)),
            variant)
        if provides_contract(contract, schema.abilities, variant):
            variants.append(variant)
    return variants


def reload_variants() -> list[str]:
    """Every variant that implements the provider with the reload shooters' abilities."""
    return _provider_variants(provider_contracts.FIRING, RELOAD_OPTIONS["abilities"])


def cycle_variants() -> list[str]:
    """Every variant that implements the provider with the cycle shooters' abilities."""
    return _provider_variants(provider_contracts.FIRING, CYCLE_OPTIONS["abilities"])


def grenade_variants() -> list[str]:
    """Every variant that implements the grenade provider with the throwers' abilities."""
    return _provider_variants(provider_contracts.GRENADE, GRENADE_OPTIONS["abilities"])


def melee_variants() -> list[str]:
    """Every variant that implements the melee provider with the attackers' abilities."""
    return _provider_variants(provider_contracts.MELEE, MELEE_OPTIONS["abilities"])


def primary_variants() -> list[str]:
    """Every variant that implements the primary-attack provider with the punchers' abilities."""
    return _provider_variants(provider_contracts.PRIMARY_ATTACK, PRIMARY_OPTIONS["abilities"])


def secondary_variants() -> list[str]:
    """Every variant that implements the secondary-attack provider with the kickers' abilities."""
    return _provider_variants(provider_contracts.SECONDARY_ATTACK,
                              SECONDARY_OPTIONS["abilities"])


def block_variants() -> list[str]:
    """Every variant that implements the block provider with the blockers' abilities."""
    return _provider_variants(provider_contracts.BLOCK, BLOCK_OPTIONS["abilities"])


def dodge_variants() -> list[str]:
    """Every variant that implements the dodge provider with the dodgers' abilities."""
    return _provider_variants(provider_contracts.DODGE, DODGE_OPTIONS["abilities"])


def dash_variants() -> list[str]:
    """Every variant that implements the dash provider with the dashers' abilities."""
    return _provider_variants(provider_contracts.DASH, DASH_OPTIONS["abilities"])


def _pascal(variant: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in variant.split("_"))


def reload_shooter_name(variant: str) -> str:
    """The class name of a variant's reload shooter (``2d_platformer`` -> ``Reload2dPlatformer``)."""
    return "Reload" + _pascal(variant)


def cycle_shooter_name(variant: str) -> str:
    """The class name of a variant's cycle shooter (``2d_platformer`` -> ``Cycle2dPlatformer``)."""
    return "Cycle" + _pascal(variant)


def grenade_shooter_name(variant: str) -> str:
    """The class name of a variant's grenade thrower (``2d_platformer`` -> ``Grenade2dPlatformer``)."""
    return "Grenade" + _pascal(variant)


def melee_attacker_name(variant: str) -> str:
    """The class name of a variant's melee attacker (``2d_platformer`` -> ``Melee2dPlatformer``)."""
    return "Melee" + _pascal(variant)


def primary_puncher_name(variant: str) -> str:
    """The class name of a variant's puncher (``2d_platformer`` -> ``Punch2dPlatformer``)."""
    return "Punch" + _pascal(variant)


def secondary_kicker_name(variant: str) -> str:
    """The class name of a variant's kicker (``2d_platformer`` -> ``Kick2dPlatformer``)."""
    return "Kick" + _pascal(variant)


def dodge_dodger_name(variant: str) -> str:
    """The class name of a variant's dodger (``2d_platformer`` -> ``Dodge2dPlatformer``)."""
    return "Dodge" + _pascal(variant)


def dash_dasher_name(variant: str) -> str:
    """The class name of a variant's dasher (``2d_platformer`` -> ``Dash2dPlatformer``)."""
    return "Dash" + _pascal(variant)


def block_blocker_name(variant: str) -> str:
    """The class name of a variant's blocker (``2d_platformer`` -> ``Block2dPlatformer``)."""
    return "Block" + _pascal(variant)


def _reload_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=reload_shooter_name(variant), options=deepcopy(RELOAD_OPTIONS))


def _cycle_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=cycle_shooter_name(variant), options=deepcopy(CYCLE_OPTIONS))


def _grenade_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=grenade_shooter_name(variant), options=deepcopy(GRENADE_OPTIONS))


def _melee_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=melee_attacker_name(variant), options=deepcopy(MELEE_OPTIONS))


def _primary_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=primary_puncher_name(variant), options=deepcopy(PRIMARY_OPTIONS))


def _secondary_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=secondary_kicker_name(variant), options=deepcopy(SECONDARY_OPTIONS))


def _block_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=block_blocker_name(variant), options=deepcopy(BLOCK_OPTIONS))


def _dodge_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=dodge_dodger_name(variant), options=deepcopy(DODGE_OPTIONS))


def _dash_subsystem(variant: str) -> Subsystem:
    return Subsystem(kind="controller", variant=variant, target="player",
                     name=dash_dasher_name(variant), options=deepcopy(DASH_OPTIONS))


def _guard_dasher_subsystem() -> Subsystem:
    return Subsystem(kind="controller", variant=dash_variants()[0], target="player",
                     name=GUARD_DASHER, options=deepcopy(DASH_OPTIONS))


def _guard_dodger_subsystem() -> Subsystem:
    return Subsystem(kind="controller", variant=block_variants()[0], target="player",
                     name=GUARD_DODGER, options=deepcopy(GUARD_DODGER_OPTIONS))


def _health_sources(staging: Path) -> dict[str, str]:
    """GuardHealth.cs and the GameContext.cs whose bridges wire its guard and its i-frames.

    Composed with the GuardDodger (block and dodge) on the player target,
    exactly as a run composes a fighter and its health, so the one GameContext
    carries both bridges. Each names the health class and a contract, never a
    controller class, so it serves every blocker and every dodger the tests put
    beside a GuardHealth, and wires nothing where the contract is absent.
    """
    MicroComposer(PROJECT).compose([_guard_dodger_subsystem(), _guard_dasher_subsystem(),
                                    GUARD_HEALTH], staging)
    micros = staging / "Micros"
    health = (micros / "health" / "Scripts" / f"{GUARD_HEALTH.name}.cs").read_text(encoding="utf-8")
    context = (micros / "context" / "Scripts" / "GameContext.cs").read_text(encoding="utf-8")
    guard = (f"var __guard = __guarded.GetComponent<{block_provider.CONTRACT}>();",
             f"__guarded.{block_provider.GUARD_READER} = () => "
             f"__guard.{block_provider.GUARD_PROPERTY};")
    i_frames = (f"var __dodge = __evader.GetComponent<{dodge_provider.CONTRACT}>();",
                f"__evader.{dodge_provider.INVINCIBLE_READER} = () => "
                f"__dodge.{dodge_provider.INVINCIBLE_PROPERTY};")
    dash_i_frames = (f"var __dash = __dasher.GetComponent<{dash_provider.CONTRACT}>();",
                     f"__dasher.{dash_provider.INVINCIBLE_READER} = () => "
                     f"__dash.{dash_provider.INVINCIBLE_PROPERTY};")
    if (context.count(f"FindObjectsByType<{GUARD_HEALTH.name}>") != 3
            or not all(line in context for line in (*guard, *i_frames, *dash_i_frames))):
        raise RuntimeError("the composed GameContext does not wire the guard and the i-frames "
                           "to GuardHealth")
    for declaration in (f"public System.Func<float> {block_provider.GUARD_READER};",
                        f"public System.Func<bool> {dodge_provider.INVINCIBLE_READER};"):
        if declaration not in health:
            raise RuntimeError(f"{GUARD_HEALTH.name} lacks {declaration}")
    return {f"{GUARD_HEALTH.name}.cs": health, "GameContext.cs": context}


def _firearm_subsystem() -> Subsystem:
    contract = physical_projectile_contract_for("3D", RIFLE_BRIEF)
    if contract is None or "firearm_presentation" not in contract:
        raise RuntimeError("the rifle brief selected no firearm presentation contract")
    controller = next(sub for sub in subsystems_for("3D", [], projectile_contract=contract)
                      if sub.kind == "controller")
    options = deepcopy(controller.options)
    # The one declared accommodation: this project carries no Input System
    # package, so the controller reads the legacy input backend.
    options["input_backend"] = "legacy"
    return Subsystem(kind="controller", variant=controller.variant, target="player",
                     name="FirearmShooter", options=options)


def _compose(subsystem: Subsystem, staging: Path) -> tuple[dict[str, str], list]:
    units = MicroComposer(PROJECT).compose([subsystem], staging)
    scripts = staging / "Micros" / subsystem.kind / "Scripts"
    return ({path.name: path.read_text(encoding="utf-8") for path in sorted(scripts.glob("*.cs"))},
            units)


def emit(project_path: Path) -> dict[str, str]:
    """Write the acceptance sources; return {relative path: source}."""
    written: dict[str, str] = {}
    shared: dict[str, str] = {}
    controller_units = []
    controllers = [HITSCAN, BALLISTIC, _firearm_subsystem(),
                   *(_reload_subsystem(variant) for variant in reload_variants()),
                   *(_cycle_subsystem(variant) for variant in cycle_variants()),
                   *(_grenade_subsystem(variant) for variant in grenade_variants()),
                   *(_melee_subsystem(variant) for variant in melee_variants()),
                   *(_primary_subsystem(variant) for variant in primary_variants()),
                   *(_secondary_subsystem(variant) for variant in secondary_variants()),
                   *(_block_subsystem(variant) for variant in block_variants()),
                   _guard_dodger_subsystem(),
                   *(_dodge_subsystem(variant) for variant in dodge_variants()),
                   *(_dash_subsystem(variant) for variant in dash_variants())]
    with tempfile.TemporaryDirectory(prefix="firing-provider-") as temp_dir:
        for index, subsystem in enumerate(controllers):
            sources, units = _compose(subsystem, Path(temp_dir) / f"c{index}" / "Assets")
            composed = [unit for unit in units if unit.kind == "controller"]
            if [unit.class_name for unit in composed] != [subsystem.name]:
                raise RuntimeError(f"{subsystem.name} composed as "
                                   f"{[unit.class_name for unit in composed]}")
            controller_units.extend(composed)
            for name, source in sources.items():
                if name == f"{subsystem.name}.cs":
                    written[name] = source
                elif shared.setdefault(name, source) != source:
                    # Every controller ships the same helpers; a divergence would
                    # mean the acceptance compiled one and not another.
                    raise RuntimeError(f"controllers emitted different {name}")
        reader, _ = _compose(INPUT, Path(temp_dir) / "input" / "Assets")
        written.update(_health_sources(Path(temp_dir) / "health" / "Assets"))

    written.update(shared)
    if firing_provider.SCRIPT not in written:
        raise RuntimeError("the shooting controllers emitted no firing contract")
    for script in (grenade_provider.SCRIPT, grenade_provider.FUSE_SCRIPT):
        if script not in written:
            raise RuntimeError(f"the grenade throwers emitted no {script}")
    if melee_provider.SCRIPT not in written:
        raise RuntimeError("the melee attackers emitted no melee contract")
    if primary_attack_provider.SCRIPT not in written:
        raise RuntimeError("the punchers emitted no primary-attack contract")
    if secondary_attack_provider.SCRIPT not in written:
        raise RuntimeError("the kickers emitted no secondary-attack contract")
    if block_provider.SCRIPT not in written:
        raise RuntimeError("the blockers emitted no block contract")
    if dodge_provider.SCRIPT not in written:
        raise RuntimeError("the dodgers emitted no dodge contract")
    if dash_provider.SCRIPT not in written:
        raise RuntimeError("the dashers emitted no dash contract")
    guard_dodger = next(unit for unit in controller_units if unit.class_name == GUARD_DODGER)
    if not {"block", "dodge"} <= set(guard_dodger.abilities):
        raise RuntimeError(f"{GUARD_DODGER} lost block or dodge: {guard_dodger.abilities}")
    interface = next((m.group(0) for source in reader.values()
                      if (m := _INTERFACE.search(source))), None)
    if interface is None:
        raise RuntimeError("the input micro emitted no IInputReader interface")
    written["IInputReader.cs"] = (
        "// Copied verbatim from the input micro's emission (InputReader.cs); the rest\n"
        "// of that file needs the Input System package this project does not carry.\n"
        + interface + "\n")

    generator = UnityProjectGenerator(str(REPOSITORY_ROOT / "templates" / "unity"))
    if "climbing" in reload_variants():
        # The project generator emits this contract beside a climbing
        # controller (its climbing_contract branch); the template takes no
        # context, so it is rendered directly from the generator's own env.
        written["IClimbingState.cs"] = generator._render("scripts/IClimbingState.cs.j2", {})

    schema = UnitySchema(project_name=PROJECT, game_type="3D", platform="PC",
                         render_pipeline="URP", scenes=["Main"],
                         atoms=[AtomInvocation(atom="Shoot")],
                         entities=[EntitySpec(name=RELOAD_ENTITY, kind="prop", count=1,
                                              atoms=list(RELOAD_ENTITY_ATOMS)),
                                   EntitySpec(name=CYCLE_ENTITY, kind="prop", count=1,
                                              atoms=list(CYCLE_ENTITY_ATOMS)),
                                   EntitySpec(name=GRENADE_ENTITY, kind="prop", count=1,
                                              atoms=list(GRENADE_ENTITY_ATOMS)),
                                   EntitySpec(name=MELEE_ENTITY, kind="prop", count=1,
                                              atoms=list(MELEE_ENTITY_ATOMS)),
                                   EntitySpec(name=PRIMARY_ENTITY, kind="prop", count=1,
                                              atoms=list(PRIMARY_ENTITY_ATOMS)),
                                   EntitySpec(name=SECONDARY_ENTITY, kind="prop", count=1,
                                              atoms=list(SECONDARY_ENTITY_ATOMS)),
                                   EntitySpec(name=BLOCK_ENTITY, kind="prop", count=1,
                                              atoms=list(BLOCK_ENTITY_ATOMS)),
                                   EntitySpec(name=DODGE_ENTITY, kind="prop", count=1,
                                              atoms=list(DODGE_ENTITY_ATOMS)),
                                   EntitySpec(name=DASH_ENTITY, kind="prop", count=1,
                                              atoms=list(DASH_ENTITY_ATOMS)),
                                   EntitySpec(name=CONTACT_ENTITY, kind="pickup", count=1,
                                              atoms=list(CONTACT_ENTITY_ATOMS))])
    # The hit-scan shooter implements the firing contract, the first grenade
    # thrower the grenade contract, the first melee attacker the melee
    # contract, the first puncher the primary-attack contract, the first kicker
    # the secondary-attack contract, the first blocker the block contract and
    # the first dodger the dodge contract and the first dasher the dash contract;
    # each atom binds to its own
    # contract's one.
    grenade_thrower = grenade_shooter_name(grenade_variants()[0])
    grenade_unit = next(unit for unit in controller_units
                        if unit.class_name == grenade_thrower)
    melee_attacker = melee_attacker_name(melee_variants()[0])
    melee_unit = next(unit for unit in controller_units
                      if unit.class_name == melee_attacker)
    puncher = primary_puncher_name(primary_variants()[0])
    primary_unit = next(unit for unit in controller_units if unit.class_name == puncher)
    kicker = secondary_kicker_name(secondary_variants()[0])
    secondary_unit = next(unit for unit in controller_units if unit.class_name == kicker)
    blocker = block_blocker_name(block_variants()[0])
    block_unit = next(unit for unit in controller_units if unit.class_name == blocker)
    dodger = dodge_dodger_name(dodge_variants()[0])
    dodge_unit = next(unit for unit in controller_units if unit.class_name == dodger)
    dasher = dash_dasher_name(dash_variants()[0])
    dash_unit = next(unit for unit in controller_units if unit.class_name == dasher)
    files = generator.generate(schema, {},
                               composed_units=[controller_units[0], grenade_unit, melee_unit,
                                               primary_unit, secondary_unit, block_unit,
                                               dodge_unit, dash_unit])
    for source, atom, implementer in (
            ("atoms", "Shoot", HITSCAN.name),
            (f"entities[{RELOAD_ENTITY}].atoms", "Reload", HITSCAN.name),
            (f"entities[{CYCLE_ENTITY}].atoms", "CycleWeapon", HITSCAN.name),
            (f"entities[{GRENADE_ENTITY}].atoms", "ThrowGrenade", grenade_thrower),
            (f"entities[{MELEE_ENTITY}].atoms", "MeleeAttack", melee_attacker),
            (f"entities[{PRIMARY_ENTITY}].atoms", "PrimaryAttack", puncher),
            (f"entities[{SECONDARY_ENTITY}].atoms", "SecondaryAttack", kicker),
            (f"entities[{BLOCK_ENTITY}].atoms", "Block", blocker),
            (f"entities[{DODGE_ENTITY}].atoms", "Dodge", dodger),
            (f"entities[{DASH_ENTITY}].atoms", "Dash", dasher)):
        route = generator.last_atom_bindings.route(source)
        binding = route.atoms[0] if route is not None and route.atoms else None
        if (binding is None or binding.atom != atom or binding.runtime_provider is None
                or binding.runtime_provider.implementer != implementer):
            raise RuntimeError(f"{atom} did not bind to {implementer}: {binding!r}")
    for contract in provider_contracts.CONTRACTS:
        if f"{PROJECT}/Assets/Scripts/{contract.script}" in files:
            raise RuntimeError(f"a contract-only {contract.script} was emitted beside "
                               "an implementer")
    written["GameSequencer.cs"] = files[f"{PROJECT}/Assets/Scripts/GameSequencer.cs"]
    for entity, atoms, atom in ((RELOAD_ENTITY, RELOAD_ENTITY_ATOMS, "Reload"),
                                (CYCLE_ENTITY, CYCLE_ENTITY_ATOMS, "CycleWeapon"),
                                (GRENADE_ENTITY, GRENADE_ENTITY_ATOMS, "ThrowGrenade"),
                                (MELEE_ENTITY, MELEE_ENTITY_ATOMS, "MeleeAttack"),
                                (PRIMARY_ENTITY, PRIMARY_ENTITY_ATOMS, "PrimaryAttack"),
                                (SECONDARY_ENTITY, SECONDARY_ENTITY_ATOMS, "SecondaryAttack"),
                                (BLOCK_ENTITY, BLOCK_ENTITY_ATOMS, "Block"),
                                (DODGE_ENTITY, DODGE_ENTITY_ATOMS, "Dodge"),
                                (DASH_ENTITY, DASH_ENTITY_ATOMS, "Dash")):
        behavior = entity_behavior_class_name(entity)
        behavior_source = files[f"{PROJECT}/Assets/Scripts/{behavior}.cs"]
        contract = provider_contracts.contract_for_atom(atom)
        if contract is None or contract.atom_calls[atom] not in behavior_source:
            raise RuntimeError(f"{behavior} does not lower {atom} through the provider")
        # Start() starts the sequence once. A loop (`while (true)` since #302)
        # or a second StartCoroutine(Run()) would repeat it; the acceptance
        # needs one run.
        if (behavior_source.count("StartCoroutine(Run())") != 1
                or "while (true)" in behavior_source):
            raise RuntimeError(f"{behavior} repeats its sequence; the acceptance needs one run")
        if (behavior_trigger(atoms) != TRIGGER_SPAWN
                or "private void Start() => StartCoroutine(Run());" not in behavior_source
                or "Destroy(gameObject);" not in behavior_source):
            raise RuntimeError(f"{behavior} does not run once at spawn and despawn its host")
        written[f"{behavior}.cs"] = behavior_source
    contact = entity_behavior_class_name(CONTACT_ENTITY)
    contact_source = files[f"{PROJECT}/Assets/Scripts/{contact}.cs"]
    route = generator.last_atom_bindings.route(f"entities[{CONTACT_ENTITY}].atoms")
    if (behavior_trigger(CONTACT_ENTITY_ATOMS) != TRIGGER_PLAYER_CONTACT
            or route is None or route.trigger != "player_contact"
            or "private void OnTriggerEnter(Collider other)" not in contact_source
            or "=> StartCoroutine(Run())" in contact_source
            or contact_source.count("StartCoroutine(Run())") != 1
            or "Destroy(gameObject);" not in contact_source):
        raise RuntimeError(f"{contact} does not run once on Player contact")
    written[f"{contact}.cs"] = contact_source

    destination = project_path / DESTINATION
    destination.mkdir(parents=True, exist_ok=True)
    for name, source in sorted(written.items()):
        (destination / name).write_text(source, encoding="utf-8")
    return {str(DESTINATION / name).replace("\\", "/"): source
            for name, source in sorted(written.items())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_path", type=Path)
    args = parser.parse_args()
    written = emit(args.project_path)
    print("firing_provider_sources=" + ",".join(sorted(written)))
    # The runner requires one RELOAD_PROVIDER_VARIANT_PASS per reload shooter,
    # one CYCLE_WEAPON_PROVIDER_VARIANT_PASS per cycle shooter, one
    # GRENADE_PROVIDER_VARIANT_PASS per grenade thrower, one
    # MELEE_PROVIDER_VARIANT_PASS per melee attacker, one
    # PRIMARY_ATTACK_PROVIDER_VARIANT_PASS per puncher, one
    # SECONDARY_ATTACK_PROVIDER_VARIANT_PASS per kicker, one
    # BLOCK_PROVIDER_VARIANT_PASS per blocker and one DODGE_PROVIDER_VARIANT_PASS
    # per dodger and one DASH_PROVIDER_VARIANT_PASS per dasher named here.
    print("reload_shooters=" + ",".join(reload_shooter_name(v) for v in reload_variants()))
    print("cycle_shooters=" + ",".join(cycle_shooter_name(v) for v in cycle_variants()))
    print("grenade_shooters=" + ",".join(grenade_shooter_name(v) for v in grenade_variants()))
    print("melee_attackers=" + ",".join(melee_attacker_name(v) for v in melee_variants()))
    print("primary_punchers=" + ",".join(primary_puncher_name(v) for v in primary_variants()))
    print("secondary_kickers=" + ",".join(secondary_kicker_name(v)
                                          for v in secondary_variants()))
    print("block_blockers=" + ",".join(block_blocker_name(v) for v in block_variants()))
    print("dodge_dodgers=" + ",".join(dodge_dodger_name(v) for v in dodge_variants()))
    print("dash_dashers=" + ",".join(dash_dasher_name(v) for v in dash_variants()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
