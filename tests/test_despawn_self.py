"""`self` names the host in every Unity scene lookup; a Despawn that destroys a
shared scene host is reported.

#309 lowered `Despawn self` to `Destroy(gameObject);` and taught SetHealth and
EquipWeapon the token. This file covers the rest of the general case:

- every `entity_ref` param that names a scene object resolves `self` through
  one helper, so no lowerer sends it to `GameObject.Find` (MoveToEntity,
  Follow, CameraLookAt and LookAt still did);
- `Despawn self` deliberately ends without `yield break`: Unity stops a
  destroyed host's coroutines itself, and a `yield break` costs CS0162 in every
  canned collect/pickup/die behavior (Roslyn, real Unity references);
- atom_bindings reports `Despawn self` on a scene-level host (the sequencer or
  a custom script's camera/player/game-manager/systems object), which destroys
  a shared object rather than a spawned entity.

Every schema below is engineer-authored test data, never Pipeline LLM output.
"""
from __future__ import annotations

import re

import pytest

from src.atom_bindings import (
    BINDINGS_KEY,
    CUSTOM_SCRIPT_HOSTS,
    ENTITY_SPAWNER_HOST,
    GAME_SEQUENCER_HOST,
    AtomBindings,
    derive_atom_bindings,
    destroys_host,
    host_members,
    stamp_atom_bindings,
)
from src.atoms import ATOM_REGISTRY
from src.atoms.backends import unity
from src.atoms.backends.unity import _SNIPPETS, unity_atom_snippet
from src.atoms.base import AtomInvocation
from src.atoms.behavior_map import _BEHAVIOR_MAP
from src.unity_generator import UnityProjectGenerator
from src.unity_schema import EntitySpec, UnitySchema, UnityScript

_TOKENS = ("self", "Self", "SELF", " self ")
_FIND_SELF = re.compile(r'Find\("\s*self\s*"\)', re.IGNORECASE)
_DESTROY_WARNING = "destroys its own host"
_EMPTY_HOST_WARNING = "is an empty scene object"


def _entity_refs(atom: str) -> list[str]:
    definition = ATOM_REGISTRY.get(atom)
    if definition is None:
        return []
    return [param.name for param in definition.params if param.type == "entity_ref"]


_LOOKUP_ATOMS = sorted(atom for atom in _SNIPPETS if _entity_refs(atom))


def _self_args(atom: str, token: str = "self") -> dict[str, str]:
    return {name: token for name in _entity_refs(atom)}


def _schema(**overrides) -> UnitySchema:
    fields = dict(project_name="SelfProof", game_type="3D", platform="PC",
                  render_pipeline="URP", scenes=["MainMenu", "Main"])
    fields.update(overrides)
    return UnitySchema(**fields)


def _warnings(schema: UnitySchema) -> tuple[UnityProjectGenerator, list[str]]:
    generator = UnityProjectGenerator("templates/unity")
    generator.generate(schema, {})
    return generator, generator.last_atom_binding_report.warnings


def _despawn_self() -> AtomInvocation:
    return AtomInvocation(atom="Despawn", args={"entity": "self"})


def _canned(behavior: str) -> list[AtomInvocation]:
    return [AtomInvocation(**a) for a in _BEHAVIOR_MAP[behavior]]


# ── lowering: one meaning for `self` in every scene lookup ────────────────────

def test_the_guard_covers_every_scene_lookup_atom():
    # The sweep below is derived from the registry, so it cannot silently
    # shrink below the atoms that look a scene object up by name today.
    assert {"Despawn", "SetHealth", "EquipWeapon", "MoveToEntity", "Follow",
            "CameraLookAt", "LookAt"} <= set(_LOOKUP_ATOMS)


@pytest.mark.parametrize("token", _TOKENS)
@pytest.mark.parametrize("atom", _LOOKUP_ATOMS)
def test_no_lowerer_looks_its_host_up_by_the_name_self(atom, token):
    # `duration` reaches LookAt's timed branch; every other atom ignores it.
    for extra in ({}, {"duration": 1.0}):
        code = unity_atom_snippet(atom, {**_self_args(atom, token), **extra})
        assert not _FIND_SELF.search(code), (atom, extra, code)


@pytest.mark.parametrize("atom, param, local, extra", [
    ("MoveToEntity", "entity", "_et", {}),
    ("Follow", "target", "_ft", {}),
    ("CameraLookAt", "target", "_ct", {}),
    ("LookAt", "target", "_laT", {}),
    ("LookAt", "target", "_laT", {"duration": 1.5}),
])
def test_scene_lookups_resolve_self_to_the_host_and_names_by_name(atom, param, local, extra):
    for token in _TOKENS:
        code = unity_atom_snippet(atom, {param: token, **extra})
        assert code.splitlines()[0] == f"var {local} = gameObject;"
        assert "GameObject.Find" not in code
    named = unity_atom_snippet(atom, {param: "Gate", **extra})
    assert named.splitlines()[0] == f'var {local} = GameObject.Find("Gate");'


def test_camera_look_at_self_reads_the_host_and_a_named_target_does_not():
    # host_members reads the emitted C#, so the binding record stays truthful.
    assert host_members(unity_atom_snippet("CameraLookAt", {"target": "Gate"})) == []
    assert host_members(unity_atom_snippet("CameraLookAt", {"target": "self"})) == ["gameObject"]


def test_only_despawn_self_destroys_its_host():
    destroying = sorted(atom for atom in _SNIPPETS
                        if destroys_host(unity_atom_snippet(atom, _self_args(atom))))
    assert destroying == ["Despawn"]
    assert not destroys_host(unity_atom_snippet("Despawn", {"entity": "Gate"}))
    # Text in a string literal or a comment is not code; another object is not
    # the host.
    assert not destroys_host('Debug.Log("Destroy(gameObject)"); // Destroy(gameObject)')
    assert not destroys_host("Destroy(_src, _clip.length + 0.1f);")
    assert not destroys_host("Destroy(other.gameObject);")
    assert destroys_host("Destroy(this.gameObject);")


# ── Despawn self: no `yield break`, no unreachable code (real Unity refs) ─────

def _unreachable(cs: str) -> list[dict]:
    from tests.test_reload_provider import _compile

    check = _compile({"Assets/Scripts/ProbeBehavior.cs": cs})
    assert check.accepted, check.errors
    return [d for d in check.report["diagnostics"] if d["code"] == "CS0162"]


@pytest.mark.parametrize("behavior", ["collect", "pickup", "die"])
def test_a_despawning_behavior_compiles_with_no_unreachable_code(behavior):
    from tests.test_entity_behavior_loop import _render_behavior

    assert unity_atom_snippet("Despawn", {"entity": "self"}) == "Destroy(gameObject);"
    assert _unreachable(_render_behavior(_canned(behavior))) == []


def test_a_yield_break_after_the_despawn_would_be_unreachable_code(monkeypatch):
    # Proves the assertion above can fail: the harness does report CS0162, and
    # the brief's `Destroy(gameObject); yield break;` would trigger it.
    from tests.test_entity_behavior_loop import _render_behavior

    monkeypatch.setitem(unity._SNIPPETS, "Despawn",
                        lambda args: "Destroy(gameObject);\nyield break;")
    assert _unreachable(_render_behavior(_canned("collect")))


def test_every_self_lookup_compiles_against_real_unity():
    from tests.test_entity_behavior_loop import _render_behavior

    atoms = [AtomInvocation(atom="MoveToEntity", args={"entity": "self"}),
             AtomInvocation(atom="Follow", args={"target": "self"}),
             AtomInvocation(atom="CameraLookAt", args={"target": "self"}),
             AtomInvocation(atom="LookAt", args={"target": "self"}),
             AtomInvocation(atom="LookAt", args={"target": "self", "duration": 0.5}),
             _despawn_self()]
    cs = _render_behavior(atoms)
    assert not _FIND_SELF.search(cs)
    assert _unreachable(cs) == []


# ── atom_bindings: a Despawn that destroys a shared scene host ────────────────

def test_despawn_self_on_the_sequencer_is_reported_as_destroying_it():
    generator, warnings = _warnings(_schema(atoms=[_despawn_self()]))
    route = generator.last_atom_bindings.route("atoms")
    assert route is not None and route.host == GAME_SEQUENCER_HOST
    assert route.atoms[0].destroys_host
    [warning] = [w for w in warnings if "atoms[0] 'Despawn'" in w]
    assert f"{_DESTROY_WARNING}, {GAME_SEQUENCER_HOST}," in warning
    assert "(GameSequencer included)" in warning
    assert "author it in the atoms of the entity it should remove" in warning
    # The specific warning replaces the generic empty-host one, never both.
    assert _EMPTY_HOST_WARNING not in warning


@pytest.mark.parametrize("attach_to", sorted(CUSTOM_SCRIPT_HOSTS))
def test_despawn_self_on_a_custom_script_host_is_reported(attach_to):
    script = UnityScript(name="Vanish", type="custom", description="vanish",
                         attach_to=attach_to, atoms=[_despawn_self()])
    scripts = [script]
    if attach_to == "player":
        # The generator re-homes a player-attached custom script to systems
        # unless the schema has a player script for it to sit beside.
        scripts.append(UnityScript(name="PlayerController", type="player",
                                   description="moves the player"))
    generator, warnings = _warnings(_schema(scripts=scripts))
    host = CUSTOM_SCRIPT_HOSTS[attach_to]
    route = generator.last_atom_bindings.route("scripts[Vanish].atoms")
    assert route is not None and route.host == host and route.atoms[0].destroys_host
    [warning] = [w for w in warnings if "scripts[Vanish].atoms[0]" in w]
    assert f"{_DESTROY_WARNING}, {host}," in warning
    assert "(Vanish included)" in warning


@pytest.mark.parametrize("behavior", ["collect", "pickup", "die"])
def test_an_entity_despawning_itself_is_not_reported(behavior):
    coin = EntitySpec(name="Coin", kind="prop", count=3, atoms=_canned(behavior))
    generator, warnings = _warnings(_schema(entities=[coin]))
    route = generator.last_atom_bindings.route("entities[Coin].atoms")
    assert route is not None and route.host == ENTITY_SPAWNER_HOST
    assert route.atoms[-1].atom == "Despawn" and route.atoms[-1].destroys_host
    assert not any(_DESTROY_WARNING in w for w in warnings)


def test_despawn_by_name_on_the_sequencer_is_not_reported():
    generator, warnings = _warnings(_schema(
        atoms=[AtomInvocation(atom="Despawn", args={"entity": "Gate"})]))
    binding = generator.last_atom_bindings.route("atoms").atoms[0]
    assert not binding.destroys_host and not binding.host_dependent
    assert not any("atoms[0] 'Despawn'" in w for w in warnings)


def test_other_self_atoms_on_the_sequencer_keep_the_empty_host_warning():
    generator, warnings = _warnings(_schema(atoms=[
        AtomInvocation(atom="SetHealth", args={"entity": "self", "value": 5}),
        AtomInvocation(atom="CameraLookAt", args={"target": "self"})]))
    for index, atom in enumerate(("SetHealth", "CameraLookAt")):
        [warning] = [w for w in warnings if f"atoms[{index}] '{atom}'" in w]
        assert _EMPTY_HOST_WARNING in warning and _DESTROY_WARNING not in warning


def test_an_unattached_sequencer_is_not_reported_as_destroying():
    generator, warnings = _warnings(_schema(scenes=["MainMenu"], atoms=[_despawn_self()]))
    route = generator.last_atom_bindings.route("atoms")
    assert route is not None and route.host is None
    assert not any(_DESTROY_WARNING in w for w in warnings)


# ── record format: `destroys_host` is additive ────────────────────────────────

def _without_destroys_host(record: AtomBindings) -> dict:
    saved = record.model_dump(mode="json")
    for route in saved["routes"]:
        for binding in route["atoms"]:
            binding.pop("destroys_host")
    return saved


def test_a_saved_record_without_the_field_replays_identically():
    schema = _schema(atoms=[AtomInvocation(atom="Wait", args={"seconds": 1.0}),
                            AtomInvocation(atom="Despawn", args={"entity": "Gate"})])
    record = derive_atom_bindings(schema)
    schema.meta = {BINDINGS_KEY: _without_destroys_host(record)}
    report = stamp_atom_bindings(schema, record)
    assert any("replayed identically" in note for note in report.notes)
    assert not any("replay drift" in w for w in report.warnings)


def test_a_saved_record_that_despawns_its_host_drifts_once():
    schema = _schema(atoms=[_despawn_self()])
    record = derive_atom_bindings(schema)
    schema.meta = {BINDINGS_KEY: _without_destroys_host(record)}
    report = stamp_atom_bindings(schema, record)
    assert any("replay drift" in w and "atoms" in w for w in report.warnings)
    # Re-stamped: the next replay is identical.
    again = stamp_atom_bindings(schema, record)
    assert any("replayed identically" in note for note in again.notes)
