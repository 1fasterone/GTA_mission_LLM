"""Typed atom-route bindings for Unity generation (R2, S4).

An atom sequence in the schema runs only when a generated MonoBehaviour lowers
it, a scene object hosts that class, and a lifecycle phase starts it. This
module derives that route for every atom-carrying schema field: the class that
lowers the atoms, the scene object that hosts it, the phase and trigger that
start it, the scenes whose load reaches it, and the lowerer (provider) each
atom reaches. The record is persisted in ``schema.meta["atom_bindings"]``.

Derivation is a pure function of the schema state Step 6 renders, so the
generator and a saved-schema replay compute it with the same code at the same
point, and the generator places hosts from the record rather than from a second
opinion. The persisted record is the replay contract: a replay re-derives and
compares, and announces a version it cannot read or a drift from the saved
record instead of silently trusting either side.

Every atom NAME is a dynamic reference. It comes from schema data, not source,
so the static support audit cannot see it, and it is validated here per build
against the registry and the Unity lowerer table. Unity dispatches on the raw
name (``unity_atom_snippet``), so an alias, an unregistered name, a descriptive
atom with no lowerer or an atom excluded from Unity lowers to a ``// TODO``
comment. The record names each one rather than letting it read like code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import provider_contracts
from .atoms import ATOM_REGISTRY, get_atom
from .atoms.base import AtomInvocation
from .atoms.behavior_map import (TRIGGER_DEATH, TRIGGER_PLAYER_CONTACT, TRIGGER_SPAWN,
                                 behavior_loops, behavior_trigger)
from .unity_schema import EntitySpec, UnitySchema, is_embodied

BINDINGS_KEY = "atom_bindings"
FORMAT_VERSION = 1

GAME_SEQUENCER = "GameSequencer"
GAME_SEQUENCER_HOST = "_GameSequencer"
ENTITY_SPAWNER_HOST = "EntitySpawner.AddComponent"

# Scene object per UnityScript.attach_to, the same table scene.unity.j2 uses
# (`cs_hosts`) to place each custom script's MonoBehaviour.
CUSTOM_SCRIPT_HOSTS: dict[str, str] = {
    "camera": "Main Camera",
    "game_manager": "GameManager",
    "player": "Player",
    "systems": "_CustomScripts",
}

AtomStatus = Literal["lowered", "descriptive", "unsupported", "alias", "unregistered"]
Phase = Literal["start_coroutine_once", "start_coroutine_loop"]
# entity_spawn, player_contact and death are the entity route's three entry
# points (EntityBehavior.cs.j2, chosen by behavior_map.behavior_trigger).
Trigger = Literal["scene_load", "entity_spawn", "player_contact", "death"]

# behavior_map trigger -> the route's Trigger.
_ENTITY_TRIGGERS: dict[str, Trigger] = {
    TRIGGER_SPAWN: "entity_spawn",
    TRIGGER_PLAYER_CONTACT: "player_contact",
    TRIGGER_DEATH: "death",
}
# Reported on every death route: the class is added at spawn and waits for a
# call nothing in a generated project makes yet.
DEATH_DORMANT_FINDING = (
    "its sequence waits for OnDeath(), and nothing sends it: EntitySpawner "
    "attaches no health component to entity groups, so the sequence stays "
    "dormant (it no longer runs at spawn)")

_STATUS_WHY: dict[str, str] = {
    "descriptive": "is registered for Unity but has no Unity lowerer",
    "unsupported": "is registered but excluded from Unity (AtomDef.engines)",
    "alias": "is an alias; Unity dispatches on the canonical name only",
    "unregistered": "is not a registered atom",
}

# Hosts the scene template builds with nothing but a Transform and the class
# that lowers the route, so an atom that depends on its host provably reaches
# no gameplay object there. Custom-script hosts are not listed: another script
# on the same object may legitimately carry the component an atom reads.
EMPTY_HOSTS: frozenset[str] = frozenset({GAME_SEQUENCER_HOST})

# Host dependence is read from the C# the atom actually lowers to, with the
# same args generation passes, never from a hand-kept table.
_STRING_LITERAL = re.compile(r'@?"(?:\\.|[^"\\])*"')
_LINE_COMMENT = re.compile(r"//[^\n]*")
# `"<target>" == "Player" ? gameObject : GameObject.Find(...)` reaches the host
# only when the bound target literally equals the compared name.
_HOST_TERNARY = re.compile(r'"((?:\\.|[^"\\])*)" == "((?:\\.|[^"\\])*)" \? gameObject : ')
# A component the snippet adds itself is not one the host must already carry.
_SELF_PROVISIONED = re.compile(
    r"(?:GetComponent<(\w+)>\(\) \?\? )?gameObject\.AddComponent<\w+>\(\)")
_HOST_MEMBER = re.compile(
    r"(?<![\w.?])(transform|gameObject|GetComponents?(?:InChildren|InParent)?|"
    r"SendMessage(?:Upwards)?|BroadcastMessage)\b")
# A bare `Destroy(gameObject)` removes the host itself (`Despawn self`); one
# reached through another object (`_dgo`) or a component does not.
_DESTROY_HOST = re.compile(r"(?<![\w.?])Destroy\(\s*(?:this\s*\.\s*)?gameObject\s*\)")


def _code_only(code: str) -> str:
    """The snippet with string literals emptied and line comments dropped."""
    return _LINE_COMMENT.sub("", _STRING_LITERAL.sub('""', code))


def destroys_host(code: str) -> bool:
    """True when a lowered snippet destroys the GameObject it runs on."""
    return bool(_DESTROY_HOST.search(_code_only(code)))


def host_members(code: str) -> list[str]:
    """The host members a lowered snippet depends on (empty: host-independent).

    ``transform`` and ``gameObject`` are the host itself; a bare
    ``GetComponent*`` needs a component already on it; a bare ``SendMessage``
    needs a receiver on it. Members reached through another object
    (``_ft.transform``, ``Camera.main?.GetComponent``) are not the host's.
    """
    code = _HOST_TERNARY.sub(
        lambda match: "gameObject " if match.group(1) == match.group(2) else "", code)
    code = _SELF_PROVISIONED.sub("", code)
    return sorted(set(_HOST_MEMBER.findall(_code_only(code))))


class RuntimeProvider(BaseModel):
    """A scene contract a lowered atom's C# resolves at runtime (R3, S5).

    ``implementer`` is the composed class that implements ``contract`` in this
    build. None means nothing does: the atom still compiles, against the
    contract alone, and refuses at runtime with a named reason.
    """

    model_config = ConfigDict(extra="forbid")

    contract: str
    host: str
    implementer: Optional[str] = None


# Each contract a lowered snippet can resolve, keyed by the one call that
# resolves it. Read from the exact C# generation emits, like host_members.
_RUNTIME_CONTRACTS: dict[str, tuple[str, str]] = {
    call: (contract.contract, contract.host)
    for contract in provider_contracts.CONTRACTS
    for call in contract.atom_calls.values()
}
# What makes a build implement each contract, named when none does.
_CONTRACT_REMEDY: dict[str, str] = {
    contract.contract: contract.remedy for contract in provider_contracts.CONTRACTS
}


def runtime_provider(code: str,
                     implementers: Mapping[str, str]) -> Optional[RuntimeProvider]:
    """The runtime contract a lowered snippet resolves, or None."""
    stripped = _code_only(code)
    for call, (contract, host) in _RUNTIME_CONTRACTS.items():
        if call in stripped:
            return RuntimeProvider(contract=contract, host=host,
                                   implementer=implementers.get(contract))
    return None


class AtomBinding(BaseModel):
    """One atom invocation and the lowerer it reaches."""

    model_config = ConfigDict(extra="forbid")

    index: int
    atom: str
    status: AtomStatus
    provider: Optional[str] = None
    canonical: Optional[str] = None
    # Lowered atoms only: the host members its emitted C# depends on.
    host_members: list[str] = Field(default_factory=list)
    # Lowered atoms only (R3): the scene contract its C# resolves at runtime.
    runtime_provider: Optional[RuntimeProvider] = None
    # Lowered atoms only (R3): args an atom that declares no parameters was
    # given, and (R4) args a provider-lowered atom does not declare. Its
    # lowerer reads none of them, so they change nothing.
    ignored_args: list[str] = Field(default_factory=list)
    # Lowered atoms only: its emitted C# destroys the host it runs on
    # (`Despawn self` -> `Destroy(gameObject);`).
    destroys_host: bool = False
    # Lowered input atoms only: Input Manager names it reads that a generated
    # project does not define. Its lowerer emits an abstention comment in
    # place of the Input call, which would throw ArgumentException at runtime.
    undefined_inputs: list[str] = Field(default_factory=list)

    @property
    def host_dependent(self) -> bool:
        return bool(self.host_members)


class AtomRoute(BaseModel):
    """One atom-carrying schema field and the runtime route that starts it."""

    model_config = ConfigDict(extra="forbid")

    source: str
    host_class: str
    host: Optional[str]
    phase: Phase
    trigger: Trigger
    scenes: list[str]
    atoms: list[AtomBinding]
    finding: Optional[str] = None

    @property
    def attached(self) -> bool:
        return self.host is not None


class AtomBindings(BaseModel):
    """The versioned record persisted in ``schema.meta["atom_bindings"]``."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    backend: Literal["unity"] = "unity"
    routes: list[AtomRoute]

    def route(self, source: str) -> Optional[AtomRoute]:
        return next((route for route in self.routes if route.source == source), None)


def gameplay_scenes(schema: UnitySchema) -> list[str]:
    """Scenes that host gameplay objects: the template's `"menu"` exclusion."""
    return [scene for scene in schema.scenes if "menu" not in scene.lower()]


def _provider(handler: object) -> str:
    module = getattr(handler, "__module__", "") or ""
    name = getattr(handler, "__qualname__", None) or getattr(handler, "__name__", "")
    path = module.replace(".", "/") + ".py" if module else "<unknown>"
    return f"{path}:{name}"


def _ignored_args(name: str, args: Mapping[str, object]) -> list[str]:
    """The args a lowered atom was given that its lowerer reads none of.

    An atom that declares no parameters reads none (R3). A provider-lowered
    atom reads only the parameters it declares (R4): Block's lowerer reads
    `duration` and nothing else, so a saved schema's retired
    `damage_reduction` is named here, never honoured or rewritten. Other
    lowerers are not claimed to read only their declared parameters.
    """
    definition = ATOM_REGISTRY.get(name)
    if definition is None:
        return []
    if not definition.params:
        return sorted(args)
    if provider_contracts.contract_for_atom(name) is None:
        return []
    declared = {param.name for param in definition.params}
    return sorted(arg for arg in args if arg not in declared)


def _ignored_args_reason(name: str) -> str:
    """Why `_ignored_args` named an atom's args, for the build warning."""
    definition = ATOM_REGISTRY.get(name)
    if definition is None or not definition.params:
        return "declares no parameters"
    return "declares only " + ", ".join(param.name for param in definition.params)


def bind_atom(index: int, invocation: AtomInvocation,
              implementers: Optional[Mapping[str, str]] = None) -> AtomBinding:
    """Validate one dynamic atom reference against the registry and lowerers.

    ``implementers`` maps a runtime contract to the composed class that
    implements it in this build (``{"IFiringProvider": "PlayerController"}``).
    """
    from .atoms.backends.unity import _SNIPPETS, undefined_legacy_inputs

    name = invocation.atom
    handler = _SNIPPETS.get(name)
    definition = ATOM_REGISTRY.get(name)
    if handler is not None:
        args = dict(invocation.args or {})
        # The exact call unity_atom_snippet makes during generation.
        code = handler(dict(args))
        ignored = _ignored_args(name, args)
        return AtomBinding(index=index, atom=name, status="lowered",
                           provider=_provider(handler), host_members=host_members(code),
                           runtime_provider=runtime_provider(code, implementers or {}),
                           ignored_args=ignored, destroys_host=destroys_host(code),
                           undefined_inputs=undefined_legacy_inputs(name, args))
    if definition is not None:
        status: AtomStatus = "descriptive" if "unity" in definition.engines else "unsupported"
        return AtomBinding(index=index, atom=name, status=status)
    owner = get_atom(name)
    if owner is not None:
        return AtomBinding(index=index, atom=name, status="alias", canonical=owner.name)
    return AtomBinding(index=index, atom=name, status="unregistered")


def _bind_all(atoms: list[AtomInvocation],
              implementers: Mapping[str, str]) -> list[AtomBinding]:
    return [bind_atom(index, invocation, implementers)
            for index, invocation in enumerate(atoms)]


def _entity_scenes(schema: UnitySchema, entity_name: str) -> list[str]:
    specs = {spec.name: spec for spec in schema.scene_specs}
    hosted = []
    for scene in gameplay_scenes(schema):
        spec = specs.get(scene)
        if spec is not None and spec.entities is not None and entity_name not in spec.entities:
            continue
        hosted.append(scene)
    return hosted


def spawner_2d_skip_reason(schema: UnitySchema, entity: EntitySpec,
                           model_path: str) -> Optional[str]:
    """Why EntitySpawner's 2D builder never places this group, or None.

    Mirrors ``templates/unity/EntitySpawner.cs.j2``. An embodied ``2D`` or
    ``2d_topdown`` project builds its world with ``BuildSideScroller2D`` /
    ``BuildTopDown2D`` (a UI board takes the generic ``SpawnGroup`` branch),
    and their loops leave some groups out: the player (placed by its own
    start helper), side-scroller road/ground (the builder draws its own
    ground) and ``fx:`` particle groups. A group left out never receives its
    behavior component, so its route is not attached. ``skip:`` groups are
    reported by the caller for every game type.
    """
    if schema.game_type not in ("2D", "2d_topdown") or not is_embodied(schema):
        return None
    if model_path.startswith("fx:"):
        return (f"the {schema.game_type} builder does not place fx: groups, so "
                "nothing adds its behavior")
    role = (entity.kind or "").lower()
    if schema.game_type == "2D" and role in ("player", "road", "ground"):
        return (f"the 2D side-scroller builder does not place kind={role!r} groups, "
                "so nothing adds its behavior")
    if schema.game_type == "2d_topdown" and (role == "player" or entity.tag == "Player"):
        return ("the 2d_topdown builder does not place the player group, so nothing "
                "adds its behavior")
    return None


def _contract_controllers(contract: provider_contracts.ProviderContract,
                          composed_units: Optional[list]) -> list:
    """Composed controllers whose rendered class implements ``contract``.

    Read after ``default_fix`` (``ComposedUnit.abilities`` is the survived
    list), through the same predicate the controller micro emits the contract
    with, so the record and the emitted files agree.
    """
    from .micro.controller import provides_contract

    return [unit for unit in composed_units or []
            if getattr(unit, "kind", "") == "controller"
            and provides_contract(contract,
                                  list(getattr(unit, "abilities", []) or []),
                                  str(getattr(unit, "variant", "")))]


def contract_implementers_for(composed_units: Optional[list] = None) -> dict[str, str]:
    """The composed class that implements each runtime contract on its host (R3, S5).

    A class implements a contract for the lowered C# only where that C#
    looks. Every resolver call (``FiringProviders.FirePlayer()``,
    ``GrenadeProviders.ThrowPlayer()`` and the rest of
    ``src/provider_contracts.py``) resolves the object tagged Player, which
    hosts exactly the units on the ``player`` target. A controller on another
    target is not the implementer, so the build warns instead of recording a
    provider the atom can never reach. The compose graph places at most one
    player controller per project.
    """
    implementers: dict[str, str] = {}
    for contract in provider_contracts.CONTRACTS:
        for unit in _contract_controllers(contract, composed_units):
            if getattr(unit, "target", "") == contract.host_target:
                implementers.setdefault(contract.contract, unit.class_name)
    return implementers


def contract_emitted(contract: provider_contracts.ProviderContract,
                     composed_units: Optional[list] = None) -> bool:
    """True when a composed controller micro already emits ``contract.script``.

    Independent of the target: the micro writes the contract beside any
    implementing class, so a second, contract-only copy would be a duplicate
    type (CS0101) even when that class sits off the Player.
    """
    return bool(_contract_controllers(contract, composed_units))


def derive_atom_bindings(
    schema: UnitySchema,
    entity_model_paths: Optional[Mapping[str, str]] = None,
    contract_implementers: Optional[Mapping[str, str]] = None,
) -> AtomBindings:
    """Derive every Unity atom route from the schema state Step 6 renders.

    Call it after the generator's entity-behavior reconciliation and script
    preparation, because both decide which class a route reaches. Pure and
    deterministic: the same schema yields an equal record every time.

    ``contract_implementers`` names, per runtime contract, the composed class
    that implements it (``contract_implementers_for``); a contract absent from
    it has no implementer in this build.
    """
    from .unity_generator import entity_behavior_class_name

    implementers = dict(contract_implementers or {})
    model_paths = entity_model_paths or {}
    scenes = gameplay_scenes(schema)
    routes: list[AtomRoute] = []

    if schema.atoms:
        routes.append(AtomRoute(
            source="atoms",
            host_class=GAME_SEQUENCER,
            host=GAME_SEQUENCER_HOST if scenes else None,
            phase="start_coroutine_once",
            trigger="scene_load",
            scenes=scenes,
            atoms=_bind_all(schema.atoms, implementers),
            finding=None if scenes else (
                "no gameplay scene to host GameSequencer (every scene is a menu); "
                "schema.atoms is not emitted"),
        ))

    for entity in schema.entities:
        if not entity.atoms:
            continue
        host_class = entity_behavior_class_name(entity.name)
        hosted = _entity_scenes(schema, entity.name)
        trigger = _ENTITY_TRIGGERS[behavior_trigger(entity.atoms)]
        unattached = None
        if entity.behavior != host_class:
            unattached = (f"entity.behavior is {entity.behavior!r}, so EntitySpawner never "
                          f"adds {host_class}")
        elif str(model_paths.get(entity.name, "")).startswith("skip:"):
            unattached = "the entity group is skipped at spawn, so nothing adds its behavior"
        elif skipped_2d := spawner_2d_skip_reason(
                schema, entity, str(model_paths.get(entity.name, ""))):
            unattached = skipped_2d
        elif not hosted:
            unattached = "no gameplay scene hosts this entity group"
        # A death route is attached (EntitySpawner adds the class) and still
        # never runs, so it keeps its host and carries the finding.
        finding = unattached or (DEATH_DORMANT_FINDING if trigger == "death" else None)
        routes.append(AtomRoute(
            source=f"entities[{entity.name}].atoms",
            host_class=host_class,
            host=None if unattached else ENTITY_SPAWNER_HOST,
            # EntityBehavior.cs.j2 loops Run() in place unless the sequence
            # despawns; its trigger picks the entry point that starts it.
            phase="start_coroutine_loop" if behavior_loops(entity.atoms) else "start_coroutine_once",
            trigger=trigger,
            scenes=[] if unattached else hosted,
            atoms=_bind_all(entity.atoms, implementers),
            finding=finding,
        ))

    for script in schema.scripts:
        if script.type != "custom" or not script.atoms:
            continue
        host = CUSTOM_SCRIPT_HOSTS.get(script.attach_to)
        finding = None
        if host is None:
            finding = f"attach_to {script.attach_to!r} names no scene host"
        elif not scenes:
            finding = "no gameplay scene hosts custom scripts"
        routes.append(AtomRoute(
            source=f"scripts[{script.name}].atoms",
            host_class=script.name,
            host=None if finding else host,
            phase="start_coroutine_once",
            trigger="scene_load",
            scenes=[] if finding else scenes,
            atoms=_bind_all(script.atoms, implementers),
            finding=finding,
        ))

    return AtomBindings(routes=routes)


def _route_messages(record: AtomBindings) -> list[str]:
    messages: list[str] = []
    for route in record.routes:
        if route.finding:
            messages.append(f"atom bindings: {route.source} does not run — {route.finding}")
        for binding in route.atoms:
            if binding.status == "lowered":
                if binding.destroys_host and route.host not in (None, ENTITY_SPAWNER_HOST):
                    # A spawned entity instance despawning itself is the canned
                    # collect/pickup/die ending. A scene-level host is built
                    # once by the scene template and shared, so nothing
                    # re-creates it.
                    messages.append(
                        f"atom bindings: {route.source}[{binding.index}] {binding.atom!r} "
                        f"destroys its own host, {route.host}, a scene object built once "
                        f"and shared, not a spawned entity: every component on it goes "
                        f"too ({route.host_class} included), and the rest of the "
                        "sequence stops at its next frame yield; author it in the atoms "
                        "of the entity it should remove")
                elif binding.host_dependent and route.host in EMPTY_HOSTS:
                    messages.append(
                        f"atom bindings: {route.source}[{binding.index}] {binding.atom!r} "
                        f"acts on its own host ({', '.join(binding.host_members)}), but "
                        f"{route.host} is an empty scene object (a Transform and "
                        f"{route.host_class}), so it changes no gameplay object; author "
                        "it in the target entity's atoms instead")
                provider = binding.runtime_provider
                if provider is not None and provider.implementer is None:
                    messages.append(
                        f"atom bindings: {route.source}[{binding.index}] {binding.atom!r} "
                        f"resolves {provider.contract} on the {provider.host} at runtime, "
                        f"but no composed class implements {provider.contract} in this "
                        "build; it compiles against the contract alone and refuses every "
                        f"call at runtime (a logged error); {_CONTRACT_REMEDY[provider.contract]}")
                if binding.ignored_args:
                    messages.append(
                        f"atom bindings: {route.source}[{binding.index}] {binding.atom!r} "
                        f"{_ignored_args_reason(binding.atom)}, so arg(s) "
                        f"{', '.join(binding.ignored_args)} change nothing in the "
                        "emitted C#")
                if binding.undefined_inputs:
                    from .atoms.backends.unity import LEGACY_INPUT_AXES
                    messages.append(
                        f"atom bindings: {route.source}[{binding.index}] {binding.atom!r} "
                        f"reads input {', '.join(map(repr, binding.undefined_inputs))}, "
                        "which this project's Input Manager does not define, so it is "
                        "not lowered (Input would throw ArgumentException at runtime); "
                        "name one of Unity's default axes instead: "
                        f"{', '.join(sorted(LEGACY_INPUT_AXES))}")
                continue
            why = _STATUS_WHY[binding.status]
            if binding.canonical:
                why += f" ({binding.canonical!r})"
            messages.append(
                f"atom bindings: {route.source}[{binding.index}] {binding.atom!r} {why}; "
                "it lowers to a // TODO comment and nothing runs")
    return messages


def _saved_record(meta: Mapping[str, object]) -> tuple[Optional[AtomBindings], Optional[str]]:
    if BINDINGS_KEY not in meta:
        return None, None
    raw = meta[BINDINGS_KEY]
    version = raw.get("version") if isinstance(raw, dict) else None
    try:
        return AtomBindings.model_validate(raw), None
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first.get("loc", ())) or "<record>"
        return None, (
            f"atom bindings: saved record is not replayable by this compiler "
            f"(version {version!r}, expected {FORMAT_VERSION}; {location}: "
            f"{first.get('msg', 'invalid')}); re-derived from the schema")


@dataclass(frozen=True)
class BindingReport:
    """What one stamp found: informational notes and loud warnings."""

    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def stamp_atom_bindings(schema: UnitySchema, record: AtomBindings) -> BindingReport:
    """Persist ``record`` and report what a replay of the saved one found.

    The schema's own atom lists are canonical. A saved record that disagrees
    is reported route by route and replaced; an unreadable one is announced
    and replaced. Neither is trusted silently, and neither aborts the build.
    """
    meta = schema.meta if isinstance(schema.meta, dict) else {}
    saved, unreadable = _saved_record(meta)
    report = BindingReport()
    if unreadable:
        report.warnings.append(unreadable)
    elif saved is not None:
        if saved == record:
            report.notes.append(
                f"atom bindings: saved record replayed identically ({len(record.routes)} route(s))")
        else:
            before = {route.source: route for route in saved.routes}
            after = {route.source: route for route in record.routes}
            changed = sorted(source for source in before.keys() | after.keys()
                             if before.get(source) != after.get(source))
            report.warnings.append(
                "atom bindings: replay drift — the saved record differs from this build "
                f"for {', '.join(changed)}; the schema's atoms are canonical, re-stamped")
    else:
        attached = sum(route.attached for route in record.routes)
        report.notes.append(
            f"atom bindings: stamped {len(record.routes)} route(s), {attached} attached")
    report.warnings.extend(_route_messages(record))
    meta[BINDINGS_KEY] = record.model_dump(mode="json")
    schema.meta = meta
    return report


def saved_atom_bindings(schema: UnitySchema) -> Optional[AtomBindings]:
    """The persisted record, validated; None when there is none to read."""
    meta = schema.meta if isinstance(schema.meta, dict) else {}
    record, _ = _saved_record(meta)
    return record
