"""R4 (S6): the MeleeAttack atom and the melee input share one gate.

The fourth S6 behavior and the third contract: melee state lives in its own
melee_attack section, so a controller with that ability implements
IMeleeProvider (src/melee_provider.py), not IFiringProvider or
IGrenadeProvider. Before R4 the V key checked the cooldown itself and called a
private strike that did not refuse, so an atom calling it would have skipped
the cooldown. The strike also stopped at the first collider in reach whether
or not it took damage (the floor, the attacker's own sword), and a 2D swing was
centered on the attacker, so it struck behind it. Review of #326 found the
next gap: the overlap, centered half a range ahead with a full-range radius,
still reached half a range behind the attacker in 2D and 3D, and "nearest"
preferred a receiver there. The public gate now owns the cooldown and strikes
the nearest damage receiver in front, never one wholly behind, never the
attacker.

Every schema and controller below is engineer-authored test data, never
Pipeline LLM output. Coverage is per controller variant: each variant whose
controller implements IMeleeProvider renders the TryMeleeAttack gate, is
checked structurally and is compiled with Roslyn against the real Unity
reference assemblies (`component_api.unity_editor`); each variant that does not
is shown to emit no gate and to leave a MeleeAttack atom with no implementer
(a build warning, a contract-only copy, a logged runtime refusal). The Roslyn
tests skip when the pinned SDK or the Editor install is absent;
REQUIRE_COMPONENT_API / REQUIRE_UNITY_REFERENCES turn those skips into
failures, as in tests/test_reload_provider.py.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from src import firing_provider, grenade_provider, melee_provider, provider_contracts
from src.atom_bindings import BINDINGS_KEY, bind_atom, contract_implementers_for
from src.atoms import get_atom
from src.atoms.backends import unity
from src.atoms.backends.unity import unity_atom_snippet, unity_coroutine_body
from src.atoms.base import AtomInvocation
from src.micro.controller import (
    VARIANTS,
    ControllerPipeline,
    ControllerSchema,
    controller_template,
    provides_contract,
)
from src.unity_compose import ComposedUnit
from src.unity_generator import UnityProjectGenerator, _make_guid
from src.unity_schema import EntitySpec, UnitySchema

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = f"BindProof/Assets/Scripts/{melee_provider.SCRIPT}"
FIRING_CONTRACT_PATH = f"BindProof/Assets/Scripts/{firing_provider.SCRIPT}"
GRENADE_CONTRACT_PATH = f"BindProof/Assets/Scripts/{grenade_provider.SCRIPT}"
ABILITIES = ["melee_attack"]
CONFIG = {
    "lm_studio":      {"base_url": "http://localhost:1234/v1", "model": "test"},
    "unity_pipeline": {
        "unity_output_dir":  str(REPO_ROOT / "output" / "unity"),
        "unity_template_dir": str(REPO_ROOT / "templates" / "unity"),
    },
}
GATE = "public MeleeResult TryMeleeAttack()"
ROUTINE = "private bool MeleeStrike()"
STRIKE = "private bool StrikeAhead(float damage, float reach, float centerAhead)"
RECEIVER = "private static GameObject StrikeReceiver(GameObject target)"
RECEIVES = "private static bool ReceivesDamage(System.Type type)"
INPUT_LINE = "if (meleeDown) TryMeleeAttack();"
COOLDOWN_LINE = "if (Time.time < _lastMeleeTime + meleeCooldown) return MeleeResult.CoolingDown;"


def _schema_for(variant: str, abilities: list[str] | None = None,
                input_backend: str = "legacy") -> ControllerSchema:
    pipeline = ControllerPipeline(CONFIG)
    schema = ControllerSchema(
        name="Attacker", variant=variant, input_backend=input_backend,
        abilities=list(ABILITIES if abilities is None else abilities))
    return pipeline.default_fix(schema, variant)


# Variants whose rendered controller implements the melee provider, read
# through the same predicate the controller micro and the atom bindings use.
MELEE_VARIANTS = [v for v in VARIANTS
                  if provides_contract(provider_contracts.MELEE, _schema_for(v).abilities, v)]
NON_MELEE_VARIANTS = [v for v in VARIANTS if v not in MELEE_VARIANTS]


def test_the_variant_split_is_the_reviewed_one():
    """The same split as the firing and grenade providers: vehicles prune
    melee_attack, pointer prunes it too, and multi_mode renders another
    template."""
    from tests.test_throw_grenade_provider import GRENADE_VARIANTS

    assert MELEE_VARIANTS == GRENADE_VARIANTS == [
        "first_person", "third_person", "top_down",
        "2d_platformer", "2d_topdown", "2d_fighting", "platformer_2_5d",
        "flying", "swimming", "climbing", "aircraft", "fighting",
    ]
    assert NON_MELEE_VARIANTS == [
        "vehicle_car", "vehicle_bike", "vehicle_hover", "pointer", "multi_mode",
    ]


def _write(tmp_path: Path, variant: str, **schema_args) -> tuple[ControllerSchema, Path]:
    schema = _schema_for(variant, **schema_args)
    ControllerPipeline(CONFIG).write_files(schema, variant, tmp_path)
    return schema, tmp_path / "Scripts"


def _controller(tmp_path: Path, variant: str = "third_person", **schema_args) -> str:
    _, scripts = _write(tmp_path, variant, **schema_args)
    return (scripts / "Attacker.cs").read_text(encoding="utf-8")


def _method(source: str, signature: str) -> str:
    start = source.index(signature)
    return source[start:source.index("\n    }\n", start) + len("\n    }\n")]


def _routine_calls(source: str) -> list[str]:
    return [line for line in source.splitlines()
            if "MeleeStrike()" in line and not line.lstrip().startswith("//")
            and "bool MeleeStrike()" not in line]


# ── the controller's one melee gate, per variant ──────────────────────────────

@pytest.mark.parametrize("variant", MELEE_VARIANTS)
def test_melee_input_and_melee_atom_reach_one_gate(tmp_path, variant):
    _, scripts = _write(tmp_path, variant)
    controller = (scripts / "Attacker.cs").read_text(encoding="utf-8")

    declaration = next(line for line in controller.splitlines()
                       if line.startswith("public class Attacker"))
    assert "IMeleeProvider" in declaration
    # A melee-only controller carries no gun or grenades and implements
    # neither of their contracts.
    assert "IFiringProvider" not in declaration and "IGrenadeProvider" not in declaration
    assert not (scripts / firing_provider.SCRIPT).exists()
    assert not (scripts / grenade_provider.SCRIPT).exists()
    # The melee input asks the gate; it no longer checks the cooldown itself.
    assert controller.count(INPUT_LINE) == 1
    assert "_meleeCooldown" not in controller

    gate = _method(controller, GATE)
    # The refusal comes first, then the one accepted path.
    order = [gate.index(token) for token in (
        COOLDOWN_LINE, "_lastMeleeTime = Time.time;",
        "return MeleeStrike() ? MeleeResult.Struck : MeleeResult.Missed;")]
    assert order == sorted(order)
    # Only the gate reaches the strike, and only the gate restarts the cooldown.
    calls = _routine_calls(controller)
    assert len(calls) == 1 and calls[0] in gate
    assert [line.strip() for line in controller.splitlines()
            if re.search(r"\b_lastMeleeTime\s*=[^=]", line)] == [
        "private float _lastMeleeTime = float.NegativeInfinity;",
        "_lastMeleeTime = Time.time;"]
    assert controller.count("{") == controller.count("}")

    contract = (scripts / melee_provider.SCRIPT).read_text(encoding="utf-8")
    assert "public interface IMeleeProvider" in contract
    assert "MeleeResult TryMeleeAttack();" in contract
    assert "public static MeleeResult MeleePlayer()" in contract
    for result in ("Struck", "Missed", "CoolingDown", "NoProvider"):
        assert f"    {result}," in contract


def assert_strike_ahead(controller: str, variant: str) -> None:
    """The one strike every melee-style gate shares (StrikeAhead): the
    nearest damage receiver ahead, struck once. tests/test_primary_attack_provider.py
    checks the punch against this too."""
    strike = _method(controller, STRIKE)
    assert controller.count(STRIKE) == 1
    assert "break;" not in strike
    assert "c.gameObject == gameObject" not in strike
    order = [strike.index(token) for token in (
        "GameObject receiver = StrikeReceiver(c.gameObject);",
        "if (receiver == null) continue;",
        "if (receiver.transform.IsChildOf(transform)",
        "|| transform.IsChildOf(receiver.transform)) continue;",
        "Vector3 offset = c.bounds.ClosestPoint(origin) - origin;",
        "Bounds box = c.bounds;",
        "float inFront = Vector3.Dot(box.center - origin, ahead)",
        "if (inFront < 0f) continue;",
        "if (offset.sqrMagnitude < nearest)",
        "if (target == null) return false;",
        'target.SendMessage("TakeDamage", damage, SendMessageOptions.DontRequireReceiver);',
        "return true;")]
    assert order == sorted(order)
    # One strike, one TakeDamage.
    assert strike.count('SendMessage("TakeDamage"') == 1
    two_d = variant.startswith("2d_")
    facing = "_facing" if variant == "2d_fighting" else "1f"
    # The half-space test is the box's farthest extent along the facing: a
    # collider straddling the attacker's plane is in front at any angle.
    for axis in ("x", "y", "z"):
        assert f"Mathf.Abs(ahead.{axis}) * box.extents.{axis}" in strike
    if two_d:
        assert f"Vector3 ahead = Vector3.right * {facing};" in strike
        assert "Physics2D.SyncTransforms();" in strike
        assert "Vector2 center = (Vector2)(origin + ahead * centerAhead);" in strike
        assert "Physics2D.OverlapCircleAll(center, reach);" in strike
        assert "OverlapCircleAll(transform.position" not in strike
        assert "offset.z = 0f;" in strike
    else:
        assert "Vector3 ahead = transform.forward;" in strike
        assert "Physics.SyncTransforms();" in strike
        assert "Physics.OverlapSphere(origin + ahead * centerAhead, reach);" in strike
        assert "offset.z = 0f;" not in strike


@pytest.mark.parametrize("variant", MELEE_VARIANTS)
def test_the_strike_reaches_the_nearest_receiver_ahead(tmp_path, variant):
    """Regression for the defects the red Play Mode runs proved: on main the
    strike broke after the first collider whatever it was, and a 2D swing was
    centered on the attacker; on #326's first commit a receiver within reach
    behind the attacker, in 2D or 3D, was struck before one ahead. Since the
    PrimaryAttack step the strike is StrikeAhead, shared with the punch; the
    swing keeps its own damage, reach and center, half its reach ahead."""
    controller = _controller(tmp_path, variant)
    assert _method(controller, ROUTINE).splitlines()[1:] == [
        "    {",
        "        return StrikeAhead(meleeDamage, meleeRange, meleeRange * 0.5f);",
        "    }"]
    assert_strike_ahead(controller, variant)


def test_the_strike_follows_the_grenade_fuses_receiver_rule(tmp_path):
    """The swing resolves each collider's damage receiver exactly as
    GrenadeFuse does (the #324 review fix): the nearest object, itself or an
    ancestor, with a TakeDamage method, found by name as SendMessage finds it."""
    controller = _controller(tmp_path)
    fuse = (REPO_ROOT / "templates/unity/micro/controller" / grenade_provider.FUSE_TEMPLATE
            ).read_text(encoding="utf-8")
    assert _method(controller, RECEIVES) == _method(fuse, RECEIVES)
    receiver = _method(controller, RECEIVER)
    fuse_receiver = _method(fuse, "private static GameObject DamageReceiver(GameObject target)")
    assert receiver.split("\n", 1)[1] == fuse_receiver.split("\n", 1)[1]
    assert ("private static readonly Dictionary<System.Type, bool> _receivesDamage =\n"
            "        new Dictionary<System.Type, bool>();") in controller
    assert "SendMessageUpwards(" not in controller


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_both_input_backends_swing_through_the_gate(tmp_path, input_backend):
    controller = _controller(tmp_path, input_backend=input_backend)
    reads = {"legacy": "bool meleeDown = Input.GetKeyDown(KeyCode.V);",
             "input_system": "bool meleeDown = kb != null && kb.vKey.wasPressedThisFrame;"}
    assert reads[input_backend] in controller
    assert controller.count(INPUT_LINE) == 1


def test_the_reserved_field_names_cover_the_melee_section():
    reserved = ControllerPipeline._RESERVED_FIELD_NAMES
    for name in ("meleedamage", "meleerange", "meleecooldown", "_lastmeleetime",
                 "trymeleeattack", "meleestrike", "strikeahead", "strikereceiver",
                 "receivesdamage", "_receivesdamage"):
        assert name in reserved
    # The countdown the gate replaced is gone from the template and the set.
    assert "_meleeCooldown" not in reserved


def test_a_gun_grenades_and_melee_implement_all_three_contracts(tmp_path):
    _, scripts = _write(tmp_path, "first_person",
                        abilities=["shoot", "throw_grenade", "melee_attack"])
    controller = (scripts / "Attacker.cs").read_text(encoding="utf-8")
    declaration = next(line for line in controller.splitlines()
                       if line.startswith("public class Attacker"))
    for contract in ("IFiringProvider", "IGrenadeProvider", "IMeleeProvider"):
        assert contract in declaration
    for script in (firing_provider.SCRIPT, grenade_provider.SCRIPT, melee_provider.SCRIPT):
        assert (scripts / script).exists()
    # Melee stays out of the other contracts.
    for script in (firing_provider.SCRIPT, grenade_provider.SCRIPT):
        assert "Melee" not in (scripts / script).read_text(encoding="utf-8")
    # The grenade fuse and the controller each declare their own receiver
    # helpers; neither collides with the other.
    assert (scripts / grenade_provider.FUSE_SCRIPT).exists()
    assert controller.count(RECEIVES) == 1


@pytest.mark.parametrize("variant", NON_MELEE_VARIANTS)
def test_variants_without_a_melee_controller_emit_no_gate(tmp_path, variant):
    schema, scripts = _write(tmp_path, variant)
    assert not provides_contract(provider_contracts.MELEE, schema.abilities, variant)
    controller = (scripts / "Attacker.cs").read_text(encoding="utf-8")
    assert "TryMeleeAttack" not in controller
    assert "IMeleeProvider" not in controller
    assert not (scripts / melee_provider.SCRIPT).exists()
    # Why: vehicles and pointer prune melee_attack; multi_mode renders
    # another template.
    assert ("melee_attack" not in schema.abilities
            or controller_template(variant) != "Controller.cs.j2")


# ── the provider contract registry ────────────────────────────────────────────

def test_melee_attack_routes_through_the_melee_contract_alone():
    assert provider_contracts.CONTRACTS[2] is provider_contracts.MELEE
    assert provider_contracts.contract_for_atom("MeleeAttack") is provider_contracts.MELEE
    assert provider_contracts.contract_for_atom("ThrowGrenade") is provider_contracts.GRENADE
    for atom in ("Shoot", "Reload", "CycleWeapon"):
        assert provider_contracts.contract_for_atom(atom) is provider_contracts.FIRING
    assert (provider_contracts.contract_for_atom("PrimaryAttack")
            is provider_contracts.PRIMARY_ATTACK)
    assert (provider_contracts.contract_for_atom("SecondaryAttack")
            is provider_contracts.SECONDARY_ATTACK)
    for atom in ("Grab", "Interact", "UseItem"):
        assert provider_contracts.contract_for_atom(atom) is None
    melee = provider_contracts.MELEE
    assert (melee.contract, melee.host, melee.host_target, melee.ability) == (
        "IMeleeProvider", "Player", "player", "melee_attack")
    assert melee.atom_calls == {"MeleeAttack": "MeleeProviders.MeleePlayer()"}
    assert melee.atom_gates == {"MeleeAttack": "TryMeleeAttack"}
    assert melee.mode == "shared_melee_provider"
    assert (melee.template, melee.project_template, melee.script) == (
        "MeleeProvider.cs.j2", "micro/controller/MeleeProvider.cs.j2", "MeleeProvider.cs")


def test_a_melee_twin_is_refused_at_import(monkeypatch):
    twin = provider_contracts.MELEE._replace(contract="ITwinProvider")
    monkeypatch.setattr(provider_contracts, "CONTRACTS",
                        (*provider_contracts.CONTRACTS, twin))
    with pytest.raises(ValueError, match=r"duplicate atom \['MeleeAttack'\]"):
        provider_contracts._check_unique()


def test_the_contract_names_module_imports_nothing():
    source = (REPO_ROOT / "src/melee_provider.py").read_text(encoding="utf-8")
    imports = [line for line in source.splitlines()
               if line.startswith(("import ", "from ")) and "__future__" not in line]
    assert imports == []


# ── the MeleeAttack lowerer and its typed binding ─────────────────────────────

def _melee(**args) -> AtomInvocation:
    return AtomInvocation(atom="MeleeAttack", args=args)


def test_melee_attack_lowers_to_the_one_resolver_and_names_every_refusal():
    snippet = unity_atom_snippet("MeleeAttack", {})
    assert snippet.startswith(f"var _melee = {melee_provider.MELEE_CALL};")
    assert ('Debug.LogError("[atom.MeleeAttack] no IMeleeProvider on the Player: '
            'compose a controller with the melee_attack ability")') in snippet
    assert ('Debug.LogWarning("[atom.MeleeAttack] the melee provider refused the '
            'attack: " + _melee)') in snippet
    # Struck and Missed both swung; only a refusal warns.
    assert "else if (_melee != MeleeResult.Struck && _melee != MeleeResult.Missed)" in snippet
    # It owns no melee state of its own.
    for owned in ("meleeDamage", "meleeRange", "meleeCooldown", "_lastMeleeTime",
                  "OverlapSphere", "OverlapCircleAll", "TakeDamage"):
        assert owned not in snippet
    for alias in ("melee_attack", "butt_stroke", "whip"):
        assert get_atom(alias).name == "MeleeAttack"
    definition = get_atom("MeleeAttack")
    assert definition.params == []
    assert definition.duration == "instant"
    assert definition.engines == ["unity"]
    assert unity._SNIPPETS["MeleeAttack"] is unity._melee_attack


def test_two_swings_in_one_sequence_do_not_redeclare_the_result():
    body = unity_coroutine_body([{"atom": "MeleeAttack", "args": {}},
                                 {"atom": "MeleeAttack", "args": {}}])
    # Each multi-line snippet is its own block, so `_melee` is scoped (CS0128).
    assert body.count("{\n    var _melee =") == 2


def test_melee_attack_binding_records_its_runtime_provider():
    implemented = bind_atom(0, _melee(), {melee_provider.CONTRACT: "Attacker"})
    assert implemented.status == "lowered"
    assert implemented.provider == "src/atoms/backends/unity.py:_melee_attack"
    # Host-independent: it resolves the Player itself.
    assert implemented.host_members == []
    assert implemented.destroys_host is False
    assert implemented.runtime_provider is not None
    assert implemented.runtime_provider.model_dump() == {
        "contract": "IMeleeProvider", "host": "Player", "implementer": "Attacker"}

    # A firing or grenade implementer is not a melee implementer.
    for other in (firing_provider.CONTRACT, grenade_provider.CONTRACT):
        binding = bind_atom(0, _melee(), {other: "Other"})
        assert binding.runtime_provider is not None
        assert binding.runtime_provider.implementer is None


def test_retired_melee_args_are_reported_not_honoured():
    binding = bind_atom(0, _melee(damage=99.0, range=4.0, cooldown=0.1))
    assert binding.ignored_args == ["cooldown", "damage", "range"]
    assert unity_atom_snippet("MeleeAttack", {"damage": 99.0}) == unity_atom_snippet(
        "MeleeAttack", {})

    generator, _ = _generate(_schema(atoms=[_melee(damage=99.0, range=4.0, cooldown=0.1)]))
    assert any("atoms[0] 'MeleeAttack' declares no parameters, so arg(s) cooldown, "
               "damage, range change nothing" in warning
               for warning in generator.last_atom_binding_report.warnings)


# ── generation, per variant ───────────────────────────────────────────────────

def _schema(**overrides) -> UnitySchema:
    fields = dict(project_name="BindProof", game_type="3D", platform="PC",
                  render_pipeline="URP", scenes=["MainMenu", "Main"])
    fields.update(overrides)
    return UnitySchema(**fields)


def _unit(variant: str, target: str = "player",
          abilities: list[str] | None = None) -> ComposedUnit:
    # ComposedUnit.abilities is the survived list (after default_fix).
    return ComposedUnit(kind="controller", variant=variant, class_name="Attacker",
                        guid=_make_guid("BindProof/Micros/controller/Attacker"),
                        target=target,
                        abilities=_schema_for(variant, abilities=abilities).abilities)


def _generate(schema: UnitySchema, units: list[ComposedUnit] | None = None
              ) -> tuple[UnityProjectGenerator, dict[str, str]]:
    generator = UnityProjectGenerator("templates/unity")
    return generator, generator.generate(schema, {}, composed_units=units)


def _binding(generator: UnityProjectGenerator, source: str = "atoms"):
    route = generator.last_atom_bindings.route(source)
    assert route is not None
    return next(binding for binding in route.atoms if binding.atom == "MeleeAttack")


@pytest.mark.parametrize("variant", MELEE_VARIANTS)
def test_melee_attack_binds_to_every_melee_variant(variant):
    assert contract_implementers_for([_unit(variant)]) == {melee_provider.CONTRACT: "Attacker"}
    generator, files = _generate(_schema(atoms=[_melee()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Attacker"
    assert melee_provider.MELEE_CALL in files["BindProof/Assets/Scripts/GameSequencer.cs"]
    # The controller micro emits the contract; a second copy would be CS0101.
    assert CONTRACT_PATH not in files
    assert not any("IMeleeProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


@pytest.mark.parametrize("variant", NON_MELEE_VARIANTS)
def test_melee_attack_without_a_melee_variant_compiles_against_the_contract_and_warns(variant):
    assert contract_implementers_for([_unit(variant)]) == {}
    generator, files = _generate(_schema(atoms=[_melee()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    assert CONTRACT_PATH in files and f"{CONTRACT_PATH}.meta" in files
    # Only the melee contract.
    assert FIRING_CONTRACT_PATH not in files and GRENADE_CONTRACT_PATH not in files
    warnings = generator.last_atom_binding_report.warnings
    assert any("atoms[0] 'MeleeAttack' resolves IMeleeProvider on the Player at runtime, "
               "but no composed class implements IMeleeProvider" in warning
               and melee_provider.REMEDY in warning for warning in warnings)


@pytest.mark.parametrize("abilities,implements", [
    (["shoot"], firing_provider.CONTRACT),
    (["throw_grenade"], grenade_provider.CONTRACT),
])
def test_a_gun_or_grenade_controller_is_not_the_melee_implementer(abilities, implements):
    """The contracts are separate: MeleeAttack warns and gets the melee
    contract alone; the other contract stays the micro's."""
    other = _unit("first_person", abilities=abilities)
    assert contract_implementers_for([other]) == {implements: "Attacker"}
    generator, files = _generate(_schema(atoms=[_melee()]), [other])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files
    assert FIRING_CONTRACT_PATH not in files and GRENADE_CONTRACT_PATH not in files
    assert any("no composed class implements IMeleeProvider" in warning
               for warning in generator.last_atom_binding_report.warnings)


def test_one_controller_with_every_ability_implements_every_contract():
    every = _unit("third_person", abilities=["shoot", "throw_grenade", "melee_attack"])
    assert contract_implementers_for([every]) == {
        firing_provider.CONTRACT: "Attacker", grenade_provider.CONTRACT: "Attacker",
        melee_provider.CONTRACT: "Attacker"}
    _, files = _generate(_schema(atoms=[_melee(), AtomInvocation(atom="ThrowGrenade"),
                                        AtomInvocation(atom="Reload")]), [every])
    for path in (CONTRACT_PATH, FIRING_CONTRACT_PATH, GRENADE_CONTRACT_PATH):
        assert path not in files


def test_a_melee_controller_off_the_player_is_not_the_implementer():
    off_player = _unit("first_person", target="systems")
    assert contract_implementers_for([off_player]) == {}
    generator, files = _generate(_schema(atoms=[_melee()]), [off_player])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    # The off-Player controller's micro already emits MeleeProvider.cs.
    assert CONTRACT_PATH not in files


def test_melee_attack_in_an_entity_route_resolves_the_same_provider():
    entity = EntitySpec(name="Dojo", kind="prop", count=1, atoms=[_melee()])
    generator, files = _generate(_schema(entities=[entity]), [_unit("first_person")])
    binding = _binding(generator, "entities[Dojo].atoms")
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Attacker"
    assert melee_provider.MELEE_CALL in files["BindProof/Assets/Scripts/DojoBehavior.cs"]


def test_replaying_a_melee_attack_schema_twice_reproduces_the_record():
    first = _schema(atoms=[_melee(), _melee()])
    _generate(first, [_unit("first_person")])
    saved = json.loads(first.model_dump_json())
    for _ in range(2):
        replayed = UnitySchema.model_validate(saved)
        generator, _ = _generate(replayed, [_unit("first_person")])
        assert any("replayed identically" in note
                   for note in generator.last_atom_binding_report.notes)
        assert replayed.meta[BINDINGS_KEY] == saved["meta"][BINDINGS_KEY]


def test_a_saved_descriptive_melee_attack_record_drifts_once_and_is_restamped():
    """A record stamped before R4 lowered MeleeAttack named it descriptive."""
    schema = _schema(atoms=[_melee()])
    _generate(schema, [_unit("first_person")])
    saved = json.loads(schema.model_dump_json())
    stale = saved["meta"][BINDINGS_KEY]["routes"][0]["atoms"][0]
    stale.update(status="descriptive", provider=None, runtime_provider=None)
    replayed = UnitySchema.model_validate(saved)
    generator, _ = _generate(replayed, [_unit("first_person")])
    report = generator.last_atom_binding_report
    assert any("replay drift" in note and "differs from this build for atoms;" in note
               for note in report.notes + report.warnings)
    restamped = replayed.meta[BINDINGS_KEY]["routes"][0]["atoms"][0]
    assert restamped["status"] == "lowered"
    assert restamped["runtime_provider"]["contract"] == "IMeleeProvider"
    assert restamped["runtime_provider"]["implementer"] == "Attacker"


# ── the ownership audit route ─────────────────────────────────────────────────

def _row(report: dict, descriptor: str) -> dict:
    return next(row for row in report["representative_connections"]
                if row["descriptor"] == descriptor)


def test_melee_attack_is_owned_by_the_one_melee_provider():
    from src.atoms.ownership_audit import CONNECTED_AND_OWNED, _source_ref, build_report

    row = _row(build_report(), "unity:AtomDef:MeleeAttack")
    assert row["classification"] == CONNECTED_AND_OWNED
    assert row["mode"] == "shared_melee_provider"
    assert row["provider"] == _source_ref(unity._SNIPPETS["MeleeAttack"])
    assert row["owner_candidates"] == ["ControllerPipeline"]
    assert row["generated_host"] == "Player"
    assert "MeleeProviders.MeleePlayer() -> Player IMeleeProvider.TryMeleeAttack" in (
        row["lifecycle_seam"])
    assert "melee input" in row["lifecycle_seam"]
    assert row["next_slice"] is None
    assert row["template_owner_preserved"] == "ControllerPipeline"


def test_a_melee_lowerer_that_bypasses_the_provider_loses_its_seam(monkeypatch):
    from src.atoms.ownership_audit import (
        CONNECTED_BUT_NOT_ATTACHED, build_report, validate_report)

    monkeypatch.setitem(unity._SNIPPETS, "MeleeAttack",
                        lambda _args: 'SendMessage("TryMeleeAttack");')
    reopened = build_report()
    row = _row(reopened, "unity:AtomDef:MeleeAttack")
    assert row["classification"] == CONNECTED_BUT_NOT_ATTACHED
    assert "does not call MeleeProviders.MeleePlayer()" in row["missing_seam"]
    assert any("emitted but unattached" in error for error in validate_report(reopened))
    # The other contracts' atoms are proven separately and stay owned.
    for atom in ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade"):
        assert _row(reopened, f"unity:AtomDef:{atom}")["missing_seam"] is None


def _mutated_seam(tmp_path: Path, monkeypatch, old: str, new: str):
    from src.atoms import ownership_audit
    from tests.test_throw_grenade_provider import _audit_root

    def mutate(text: str) -> str:
        assert old in text
        return text.replace(old, new)

    monkeypatch.setattr(ownership_audit, "ROOT", _audit_root(tmp_path, mutate))
    return ownership_audit._provider_seam("MeleeAttack")


def test_an_input_that_strikes_past_the_gate_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms import ownership_audit

    seam, gap, _ = _mutated_seam(tmp_path, monkeypatch, f"        {INPUT_LINE}\n",
                                 "        if (meleeDown) MeleeStrike();\n")
    assert seam is None
    assert gap is not None
    assert f"lacks {INPUT_LINE!r}" in gap
    assert "reaches MeleeStrike() from 2 call sites; only TryMeleeAttack() may" in gap
    # The other gates are untouched by that mutation.
    for atom in ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade"):
        assert ownership_audit._provider_seam(atom)[1] is None


def test_a_cooldown_kept_back_in_the_input_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 shape: the input checked the cooldown, the strike did not."""
    gap = _mutated_seam(tmp_path, monkeypatch, f"        {COOLDOWN_LINE}\n", "")[1]
    assert gap is not None and f"lacks {COOLDOWN_LINE!r}" in gap


def test_a_strike_without_the_receiver_rule_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 strike: any collider absorbed the swing."""
    gap = _mutated_seam(tmp_path, monkeypatch,
                        "GameObject receiver = StrikeReceiver(c.gameObject);",
                        "GameObject receiver = c.gameObject;")[1]
    assert gap is not None
    assert "lacks 'GameObject receiver = StrikeReceiver(c.gameObject);'" in gap


def test_a_strike_that_reaches_behind_loses_the_seam(tmp_path, monkeypatch):
    """#326's first commit: the overlap reached half a range behind the
    attacker, and nothing skipped a receiver there."""
    gap = _mutated_seam(tmp_path, monkeypatch, "if (inFront < 0f) continue;", "")[1]
    assert gap is not None
    assert "lacks 'if (inFront < 0f) continue;'" in gap


def test_report_rows_are_derived_not_copied():
    """The MeleeAttack row is built by the same helper as Shoot's, from live source."""
    from src.atoms.ownership_audit import build_report

    report = build_report()
    shoot = copy.deepcopy(_row(report, "unity:AtomDef:Shoot"))
    melee = copy.deepcopy(_row(report, "unity:AtomDef:MeleeAttack"))
    for row in (shoot, melee):
        for key in ("descriptor", "provider", "lifecycle_seam", "diagnostic", "provenance",
                    "mode"):
            row.pop(key)
    assert shoot == melee


def test_the_committed_inventories_carry_the_melee_attack_route():
    inventory = json.loads((REPO_ROOT / "docs/mechanic_ownership_inventory.json")
                           .read_text(encoding="utf-8"))
    row = _row(inventory, "unity:AtomDef:MeleeAttack")
    assert row["classification"] == "connected_and_owned"
    assert row["mode"] == "shared_melee_provider"
    support = json.loads((REPO_ROOT / "docs/atom_backend_inventory.json")
                         .read_text(encoding="utf-8"))
    assert support["summary"]["unity"] == {"descriptive": 16, "executable": 80}
    baseline = json.loads((REPO_ROOT / "lookups/atoms/support_baseline.json")
                          .read_text(encoding="utf-8"))
    for atom in ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade", "MeleeAttack",
                 "PrimaryAttack", "SecondaryAttack", "Block", "Dodge"):
        assert f"unity:{atom}" not in baseline["missing_lowerers"]
    remaining = [key for key, debt in baseline["missing_lowerers"].items()
                 if debt["next_slice"] == "S6"]
    assert len(remaining) == 16
    # The next behaviors in the R4 queue are still baselined.
    for atom in ("Grab", "Interact", "UseItem"):
        assert f"unity:{atom}" in remaining


# ── Roslyn against the real Unity reference assemblies, per variant ───────────

def _probe(atoms: list[dict]) -> str:
    return ("using System.Collections;\nusing UnityEngine;\n\n"
            "public class WeaponAtomProbe : MonoBehaviour\n{\n"
            "    private IEnumerator Start()\n    {\n"
            + "\n".join("        " + line for line in unity_coroutine_body(atoms).splitlines())
            + "\n        yield return null;\n    }\n}\n")


@pytest.fixture(scope="module")
def input_reader_sources(tmp_path_factory) -> dict[str, str]:
    from src.micro.input_actions import InputPipeline, InputSchema

    out = tmp_path_factory.mktemp("input")
    reader = InputPipeline(CONFIG)
    reader_schema = reader.default_fix(InputSchema(name="InputReader"), "keyboard_mouse")
    reader.write_files(reader_schema, "keyboard_mouse", out)
    return {f"Assets/Micros/input/Scripts/{path.name}": path.read_text(encoding="utf-8")
            for path in sorted((out / "Scripts").glob("*.cs"))}


def _compile_controller(tmp_path: Path, variant: str, input_reader_sources: dict[str, str],
                        atoms: list[dict], **schema_args) -> list[dict]:
    from tests.test_reload_provider import _compile

    _, scripts = _write(tmp_path, variant, **schema_args)
    sources = {f"Assets/Micros/controller/Scripts/{path.name}": path.read_text(encoding="utf-8")
               for path in sorted(scripts.glob("*.cs"))}
    sources.update(input_reader_sources)
    if variant == "climbing":
        # The project generator, not the micro, emits the climbing contract
        # the controller implements (UnityProjectGenerator, climbing_contract).
        sources["Assets/Scripts/IClimbingState.cs"] = UnityProjectGenerator(
            "templates/unity")._render("scripts/IClimbingState.cs.j2", {})
    sources["Assets/Scripts/WeaponAtomProbe.cs"] = _probe(atoms)
    check = _compile(sources)
    # The input micro's InputAction members need the Input System package
    # (unverified per R0, not findings). Everything R4 emits must bind cleanly.
    unverified = [error for error in check.errors
                  if error["path"].startswith("Assets/Micros/input/")
                  and error["code"] in {"CS0246", "CS0234"}]
    return [error for error in check.errors if error not in unverified]


@pytest.mark.parametrize("variant", MELEE_VARIANTS)
def test_each_melee_variant_and_the_melee_atom_compile_against_real_unity(
        tmp_path, variant, input_reader_sources):
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "MeleeAttack", "args": {}}, {"atom": "MeleeAttack", "args": {}}])
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["third_person", "2d_fighting"])
def test_every_provider_ability_together_compiles_against_real_unity(
        tmp_path, variant, input_reader_sources):
    """All three contracts on one controller, beside the fighting attacks: no
    member collides (the receiver helpers, the fuse, the cooldown fields)."""
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "MeleeAttack", "args": {}}, {"atom": "ThrowGrenade", "args": {}},
         {"atom": "Shoot", "args": {}}],
        abilities=["shoot", "throw_grenade", "melee_attack", "primary_attack",
                   "secondary_attack"])
    assert findings == [], (variant, findings)


def test_contract_only_melee_attack_atom_compiles_against_real_unity():
    from tests.test_reload_provider import _compile

    _, files = _generate(_schema(atoms=[_melee()]), [_unit("pointer")])
    check = _compile({
        "Assets/Scripts/GameSequencer.cs": files["BindProof/Assets/Scripts/GameSequencer.cs"],
        "Assets/Scripts/MeleeProvider.cs": files[CONTRACT_PATH],
    })
    assert check.accepted, check.errors


# ── the Editor acceptance covers every melee variant ──────────────────────────

def test_play_mode_acceptance_names_every_melee_variant():
    """The hand-written Play Mode test, the acceptance generator and this
    suite's variant split must name the same attackers, so the advancing
    Editor proof cannot silently skip a variant."""
    from tools.generate_firing_provider_acceptance import (
        MELEE_ENTITY,
        MELEE_ENTITY_ATOMS,
        MELEE_OPTIONS,
        grenade_variants,
        melee_attacker_name,
        melee_variants,
        reload_variants,
    )

    assert melee_variants() == MELEE_VARIANTS
    attackers = [melee_attacker_name(variant) for variant in MELEE_VARIANTS]
    assert len(set(attackers)) == len(attackers)
    # Melee alone: the attackers prove the contract stands without a gun or
    # grenades.
    assert MELEE_OPTIONS["abilities"] == ["melee_attack"]
    assert MELEE_ENTITY == "Dojo"
    assert [atom.atom for atom in MELEE_ENTITY_ATOMS] == ["MeleeAttack", "Despawn"]
    assert MELEE_ENTITY_ATOMS[-1].args == {"entity": "self"}
    # The other-contract refusals spawn the first variant's reload shooter and
    # grenade thrower.
    assert reload_variants()[0] == grenade_variants()[0] == MELEE_VARIANTS[0]

    test = (REPO_ROOT / "tests/unity_firing_provider/MeleeProviderPlayModeTests.cs"
            ).read_text(encoding="utf-8")
    block = re.search(r"string\[\] Attackers =\s*\{(.*?)\};", test, re.S)
    assert block is not None
    assert re.findall(r'"(\w+)"', block.group(1)) == attackers
    assert "host.AddComponent<DojoBehavior>();" in test
    assert test.count("[UnityTest]") == 2
    # The defaults the test asserts are the template's.
    template = (REPO_ROOT / "templates/unity/micro/controller/Controller.cs.j2"
                ).read_text(encoding="utf-8")
    for constant, field in (("MeleeDamage = 25f;", "meleeDamage   = 25f;"),
                            ("MeleeCooldown = 0.8f;", "meleeCooldown = 0.8f;")):
        assert constant in test and field in template
    # The cases the red run proved on main are kept: a floor and the
    # attacker's own sword in reach, an enemy behind, a rig, and the attacker's
    # own Health.
    for case in ('Solid("Floor"', 'Solid("Sword"', 'MakeProbe("BehindEnemy"',
                 'MakeRig("RigEnemy"', "attacker.gameObject.AddComponent<MeleeDamageProbe>()"):
        assert case in test
    runner = (REPO_ROOT / "tools/run_firing_provider_acceptance.ps1").read_text(encoding="utf-8")
    assert '"MeleeProviderPlayModeTests.cs"' in runner
    test_filter = re.search(r'"-testFilter",\s*"([^"]+)"', runner)
    assert test_filter is not None
    assert "MeleeProviderPlayModeTests" in test_filter.group(1).split(";")
    assert "MELEE_PROVIDER_VARIANT_PASS attacker=$attacker " in runner
    assert '"MELEE_PROVIDER_NO_PROVIDER_PASS"' in runner
    assert "$meleeAttackers.Count + 1" in runner
