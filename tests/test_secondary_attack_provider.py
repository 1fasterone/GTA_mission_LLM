"""R4 (S6): the SecondaryAttack atom and the kick input share one gate.

The sixth S6 behavior and the fifth contract: the secondary attack lives in its
own secondary_attack section, so a controller with that ability implements
ISecondaryAttackProvider (src/secondary_attack_provider.py), not
IPrimaryAttackProvider or IMeleeProvider. Before R4 the K key counted the
cooldown down itself and called a private TrySecondaryAttack() that did not
refuse, so an atom calling it would have skipped the cooldown. The kick also
had the punch's pre-R4 defects, proven red in a real Editor on the base
templates (`I:\\UnityAcceptance\\SecondaryStrike_red_20261205_121145`, 21 of 24
failed): it stopped at the first collider in reach whether or not it took
damage (the floor, the attacker's own sword: 0 damage in all 9 3D variants),
and its overlap, centered 0.6 of its reach ahead with a full-reach radius,
struck an enemy 0.3 m behind the attacker in all 12 variants. The public gate
now owns the cooldown, and the kick strikes through the shared StrikeAhead:
the nearest damage receiver in front, never one wholly behind, never the
attacker.

Every schema and controller below is engineer-authored test data, never
Pipeline LLM output. Coverage is per controller variant: each variant whose
controller implements ISecondaryAttackProvider renders the TrySecondaryAttack
gate, is checked structurally and is compiled with Roslyn against the real
Unity reference assemblies (`component_api.unity_editor`); each variant that
does not is shown to emit no gate and to leave a SecondaryAttack atom with no
implementer (a build warning, a contract-only copy, a logged runtime refusal).
The Roslyn tests skip when the pinned SDK or the Editor install is absent;
REQUIRE_COMPONENT_API / REQUIRE_UNITY_REFERENCES turn those skips into
failures, as in tests/test_reload_provider.py.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from src import (
    firing_provider,
    grenade_provider,
    melee_provider,
    primary_attack_provider,
    provider_contracts,
    secondary_attack_provider,
)
from src.atom_bindings import BINDINGS_KEY, bind_atom, contract_implementers_for
from src.atoms import get_atom
from src.atoms.backends import unity
from src.atoms.backends.unity import unity_atom_snippet, unity_coroutine_body
from src.atoms.base import AtomInvocation
from src.micro.controller import (
    SCHEMA_PROMPT,
    VARIANTS,
    ControllerPipeline,
    ControllerSchema,
    controller_template,
    provides_contract,
)
from src.unity_compose import ComposedUnit
from src.unity_generator import UnityProjectGenerator, _make_guid
from src.unity_schema import EntitySpec, UnitySchema
from tests.test_melee_provider import (
    MELEE_VARIANTS,
    RECEIVER,
    RECEIVES,
    STRIKE,
    _method,
    assert_strike_ahead,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = f"BindProof/Assets/Scripts/{secondary_attack_provider.SCRIPT}"
OTHER_CONTRACT_PATHS = [f"BindProof/Assets/Scripts/{module.SCRIPT}"
                        for module in (firing_provider, grenade_provider, melee_provider,
                                       primary_attack_provider)]
OTHER_CONTRACTS = ("IFiringProvider", "IGrenadeProvider", "IMeleeProvider",
                   "IPrimaryAttackProvider")
ABILITIES = ["secondary_attack"]
CONFIG = {
    "lm_studio":      {"base_url": "http://localhost:1234/v1", "model": "test"},
    "unity_pipeline": {
        "unity_output_dir":  str(REPO_ROOT / "output" / "unity"),
        "unity_template_dir": str(REPO_ROOT / "templates" / "unity"),
    },
}
GATE = "public SecondaryAttackResult TrySecondaryAttack()"
ROUTINE = "private bool SecondaryStrike()"
INPUT_LINE = "if (kickDown) TrySecondaryAttack();"
COOLDOWN_LINE = ("if (Time.time < _lastSecondaryTime + secondaryCooldown) "
                 "return SecondaryAttackResult.CoolingDown;")
STRIKE_CALL = "return StrikeAhead(secondaryDamage, secondaryRange, secondaryRange * 0.6f);"
READ_ONLY_COOLDOWN = ("private float _secondaryCooldown => "
                      "Mathf.Max(0f, _lastSecondaryTime + secondaryCooldown - Time.time);")
# The R4 queue after SecondaryAttack, Block and Dodge: still registered with no lowerer.
STILL_DESCRIPTIVE = ("Grab", "Interact", "UseItem")


def _schema_for(variant: str, abilities: list[str] | None = None,
                input_backend: str = "legacy", **fields) -> ControllerSchema:
    pipeline = ControllerPipeline(CONFIG)
    schema = ControllerSchema(
        name="Kicker", variant=variant, input_backend=input_backend,
        abilities=list(ABILITIES if abilities is None else abilities), **fields)
    return pipeline.default_fix(schema, variant)


# Variants whose rendered controller implements the secondary-attack provider,
# read through the same predicate the controller micro and the atom bindings use.
SECONDARY_VARIANTS = [v for v in VARIANTS
                      if provides_contract(provider_contracts.SECONDARY_ATTACK,
                                           _schema_for(v).abilities, v)]
NON_SECONDARY_VARIANTS = [v for v in VARIANTS if v not in SECONDARY_VARIANTS]


def test_the_variant_split_is_the_reviewed_one():
    """The same split as the firing, grenade, melee and primary-attack
    providers: vehicles prune secondary_attack, pointer prunes it too, and
    multi_mode renders another template."""
    assert SECONDARY_VARIANTS == MELEE_VARIANTS == [
        "first_person", "third_person", "top_down",
        "2d_platformer", "2d_topdown", "2d_fighting", "platformer_2_5d",
        "flying", "swimming", "climbing", "aircraft", "fighting",
    ]
    assert NON_SECONDARY_VARIANTS == [
        "vehicle_car", "vehicle_bike", "vehicle_hover", "pointer", "multi_mode",
    ]


def _write(tmp_path: Path, variant: str, **schema_args) -> tuple[ControllerSchema, Path]:
    schema = _schema_for(variant, **schema_args)
    ControllerPipeline(CONFIG).write_files(schema, variant, tmp_path)
    return schema, tmp_path / "Scripts"


def _controller(tmp_path: Path, variant: str = "fighting", **schema_args) -> str:
    _, scripts = _write(tmp_path, variant, **schema_args)
    return (scripts / "Kicker.cs").read_text(encoding="utf-8")


def _declaration(controller: str) -> str:
    return next(line for line in controller.splitlines()
                if line.startswith("public class Kicker"))


def _routine_calls(source: str) -> list[str]:
    return [line for line in source.splitlines()
            if "SecondaryStrike()" in line and not line.lstrip().startswith("//")
            and "bool SecondaryStrike()" not in line]


# ── the controller's one secondary-attack gate, per variant ───────────────────

@pytest.mark.parametrize("variant", SECONDARY_VARIANTS)
def test_kick_input_and_secondary_attack_atom_reach_one_gate(tmp_path, variant):
    _, scripts = _write(tmp_path, variant)
    controller = (scripts / "Kicker.cs").read_text(encoding="utf-8")

    declaration = _declaration(controller)
    assert "ISecondaryAttackProvider" in declaration
    # A kick-only controller carries no gun, grenades, melee weapon or punch
    # and implements none of their contracts.
    for other in OTHER_CONTRACTS:
        assert other not in declaration
    for module in (firing_provider, grenade_provider, melee_provider, primary_attack_provider):
        assert not (scripts / module.SCRIPT).exists()
    # The kick input asks the gate; it no longer counts the cooldown itself.
    assert controller.count(INPUT_LINE) == 1
    # The countdown survives only as a read-only view of the gate's cooldown:
    # nothing assigns it.
    assert controller.count(READ_ONLY_COOLDOWN) == 1
    assert not re.search(r"\b_secondaryCooldown\s*[-+*/]?=(?![=>])", controller)

    gate = _method(controller, GATE)
    # The refusal comes first, then the one accepted path: restart the
    # cooldown, play the kick, strike.
    order = [gate.index(token) for token in (
        COOLDOWN_LINE, "_lastSecondaryTime = Time.time;",
        'SendMessage("PlayAction", "punch_heavy", SendMessageOptions.DontRequireReceiver);',
        "return SecondaryStrike() ? SecondaryAttackResult.Struck : SecondaryAttackResult.Missed;")]
    assert order == sorted(order)
    # Only the gate reaches the strike, plays the kick and restarts the
    # cooldown.
    calls = _routine_calls(controller)
    assert len(calls) == 1 and calls[0] in gate
    assert controller.count('"punch_heavy"') == 1
    assert [line.strip() for line in controller.splitlines()
            if re.search(r"\b_lastSecondaryTime\s*=[^=]", line)] == [
        "private float _lastSecondaryTime = float.NegativeInfinity;",
        "_lastSecondaryTime = Time.time;"]
    assert controller.count("{") == controller.count("}")

    contract = (scripts / secondary_attack_provider.SCRIPT).read_text(encoding="utf-8")
    assert "public interface ISecondaryAttackProvider" in contract
    assert "SecondaryAttackResult TrySecondaryAttack();" in contract
    assert "public static SecondaryAttackResult SecondaryAttackPlayer()" in contract
    for result in ("Struck", "Missed", "CoolingDown", "NoProvider"):
        assert f"    {result}," in contract


@pytest.mark.parametrize("variant", SECONDARY_VARIANTS)
def test_the_kick_is_the_shared_strike(tmp_path, variant):
    """Regression for the defects the red Editor run proved on the base
    templates: the kick broke after the first collider whatever it was, and
    struck a receiver within reach behind the attacker. The kick now strikes
    through StrikeAhead, the strike the melee swing and the punch share, with
    its own damage and reach and its overlap centered 0.6 of its reach ahead,
    as before R4."""
    controller = _controller(tmp_path, variant)
    assert _method(controller, ROUTINE).splitlines()[1:] == [
        "    {", f"        {STRIKE_CALL}", "    }"]
    assert_strike_ahead(controller, variant)
    # The receiver helpers render for the kick alone, with no swing or punch.
    for helper in (RECEIVER, RECEIVES):
        assert controller.count(helper) == 1
    for other in ("TryMeleeAttack", "MeleeStrike", "TryPrimaryAttack", "PrimaryStrike"):
        assert other not in controller


def test_a_kick_a_punch_and_a_swing_share_one_strike(tmp_path):
    """All three abilities on one controller: one StrikeAhead and one set of
    receiver helpers, each gate calling it with its own attack's numbers."""
    controller = _controller(tmp_path, "third_person",
                             abilities=["melee_attack", "primary_attack", "secondary_attack"])
    declaration = _declaration(controller)
    for contract in ("IMeleeProvider", "IPrimaryAttackProvider", "ISecondaryAttackProvider"):
        assert contract in declaration
    for member in (STRIKE, RECEIVER, RECEIVES,
                   "private static readonly Dictionary<System.Type, bool> _receivesDamage"):
        assert controller.count(member) == 1
    assert [line.strip() for line in controller.splitlines()
            if "StrikeAhead(" in line and STRIKE not in line] == [
        "return StrikeAhead(meleeDamage, meleeRange, meleeRange * 0.5f);",
        "return StrikeAhead(primaryDamage, primaryRange, primaryRange * 0.6f);",
        STRIKE_CALL]


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_both_input_backends_kick_through_the_gate(tmp_path, input_backend):
    controller = _controller(tmp_path, input_backend=input_backend)
    reads = {"legacy": "bool kickDown  = Input.GetKeyDown(KeyCode.K);",
             "input_system": "bool kickDown  = kb != null && kb.kKey.wasPressedThisFrame;"}
    assert reads[input_backend] in controller
    assert controller.count(INPUT_LINE) == 1


def test_the_reserved_field_names_cover_the_secondary_section():
    reserved = ControllerPipeline._RESERVED_FIELD_NAMES
    for name in ("secondarydamage", "secondaryrange", "secondarycooldown",
                 "_lastsecondarytime", "_secondarycooldown", "trysecondaryattack",
                 "secondarystrike", "strikeahead", "strikereceiver", "receivesdamage",
                 "_receivesdamage"):
        assert name in reserved


def test_the_step_3_prompt_says_the_cooldown_is_read_only():
    """The schema prompt tells the Pipeline LLM which fighting fields its
    extra_* bodies may reference. It still names _secondaryCooldown, which now
    only reads the gate's cooldown, and says so, as it does for the punch."""
    assert ("_secondaryCooldown (read-only: seconds until the next kick is accepted)"
            in SCHEMA_PROMPT)
    assert ("_primaryCooldown (read-only: seconds until the next punch is accepted)"
            in SCHEMA_PROMPT)


@pytest.mark.parametrize("authored", [
    "if (Time.time > _lastSecondaryTime + 2f) Debug.Log(\"rested\");",
    "if (_secondaryCooldown <= 0f) Debug.Log(\"ready\");",
    "if (comboReady) TrySecondaryAttack();",
])
def test_authored_code_naming_the_kick_restores_its_ability(authored):
    """default_fix adds secondary_attack when authored code names its gate or
    the gate's timestamp, so the declarations the code relies on render."""
    schema = _schema_for("fighting", abilities=["jump"], update_extra=authored)
    assert "secondary_attack" in schema.abilities


@pytest.mark.parametrize("variant", NON_SECONDARY_VARIANTS)
def test_variants_without_a_secondary_controller_emit_no_gate(tmp_path, variant):
    schema, scripts = _write(tmp_path, variant)
    assert not provides_contract(provider_contracts.SECONDARY_ATTACK, schema.abilities, variant)
    controller = (scripts / "Kicker.cs").read_text(encoding="utf-8")
    assert "TrySecondaryAttack" not in controller
    assert "ISecondaryAttackProvider" not in controller
    assert not (scripts / secondary_attack_provider.SCRIPT).exists()
    # Why: vehicles and pointer prune secondary_attack; multi_mode renders
    # another template.
    assert ("secondary_attack" not in schema.abilities
            or controller_template(variant) != "Controller.cs.j2")


# ── the provider contract registry ────────────────────────────────────────────

def test_secondary_attack_routes_through_its_own_contract():
    assert provider_contracts.CONTRACTS[4] is provider_contracts.SECONDARY_ATTACK
    assert (provider_contracts.contract_for_atom("SecondaryAttack")
            is provider_contracts.SECONDARY_ATTACK)
    assert (provider_contracts.contract_for_atom("PrimaryAttack")
            is provider_contracts.PRIMARY_ATTACK)
    assert provider_contracts.contract_for_atom("MeleeAttack") is provider_contracts.MELEE
    # The next behaviors in the R4 queue are not routed yet.
    for atom in STILL_DESCRIPTIVE:
        assert provider_contracts.contract_for_atom(atom) is None
    secondary = provider_contracts.SECONDARY_ATTACK
    assert (secondary.contract, secondary.host, secondary.host_target, secondary.ability) == (
        "ISecondaryAttackProvider", "Player", "player", "secondary_attack")
    assert secondary.atom_calls == {
        "SecondaryAttack": "SecondaryAttackProviders.SecondaryAttackPlayer()"}
    assert secondary.atom_gates == {"SecondaryAttack": "TrySecondaryAttack"}
    assert secondary.mode == "shared_secondary_attack_provider"
    assert (secondary.template, secondary.project_template, secondary.script) == (
        "SecondaryAttackProvider.cs.j2", "micro/controller/SecondaryAttackProvider.cs.j2",
        "SecondaryAttackProvider.cs")


def test_a_secondary_attack_twin_is_refused_at_import(monkeypatch):
    twin = provider_contracts.SECONDARY_ATTACK._replace(contract="ITwinProvider")
    monkeypatch.setattr(provider_contracts, "CONTRACTS",
                        (*provider_contracts.CONTRACTS, twin))
    with pytest.raises(ValueError, match=r"duplicate atom \['SecondaryAttack'\]"):
        provider_contracts._check_unique()


def test_the_contract_names_module_imports_nothing():
    source = (REPO_ROOT / "src/secondary_attack_provider.py").read_text(encoding="utf-8")
    imports = [line for line in source.splitlines()
               if line.startswith(("import ", "from ")) and "__future__" not in line]
    assert imports == []


# ── the SecondaryAttack lowerer and its typed binding ─────────────────────────

def _secondary(**args) -> AtomInvocation:
    return AtomInvocation(atom="SecondaryAttack", args=args)


def test_secondary_attack_lowers_to_the_one_resolver_and_names_every_refusal():
    snippet = unity_atom_snippet("SecondaryAttack", {})
    assert snippet.startswith(
        f"var _secondary = {secondary_attack_provider.SECONDARY_ATTACK_CALL};")
    assert ('Debug.LogError("[atom.SecondaryAttack] no ISecondaryAttackProvider on the Player: '
            'compose a controller with the secondary_attack ability")') in snippet
    assert ('Debug.LogWarning("[atom.SecondaryAttack] the secondary attack provider refused '
            'the attack: " + _secondary)') in snippet
    # Struck and Missed both kicked; only a refusal warns.
    assert ("else if (_secondary != SecondaryAttackResult.Struck "
            "&& _secondary != SecondaryAttackResult.Missed)") in snippet
    # It owns no attack state of its own.
    for owned in ("secondaryDamage", "secondaryRange", "secondaryCooldown",
                  "_lastSecondaryTime", "OverlapSphere", "OverlapCircleAll", "TakeDamage",
                  "PlayAction"):
        assert owned not in snippet
    for alias in ("secondary_attack", "kick", "heavy_attack", "roundhouse"):
        assert get_atom(alias).name == "SecondaryAttack"
    definition = get_atom("SecondaryAttack")
    assert definition.params == []
    assert definition.duration == "instant"
    assert definition.engines == ["unity"]
    assert unity._SNIPPETS["SecondaryAttack"] is unity._secondary_attack


def test_two_kicks_in_one_sequence_do_not_redeclare_the_result():
    body = unity_coroutine_body([{"atom": "SecondaryAttack", "args": {}},
                                 {"atom": "SecondaryAttack", "args": {}}])
    # Each multi-line snippet is its own block, so `_secondary` is scoped (CS0128).
    assert body.count("{\n    var _secondary =") == 2


def test_a_punch_and_a_kick_in_one_sequence_keep_their_results_apart():
    body = unity_coroutine_body([{"atom": "PrimaryAttack", "args": {}},
                                 {"atom": "SecondaryAttack", "args": {}}])
    assert body.count("{\n    var _primary =") == 1
    assert body.count("{\n    var _secondary =") == 1


def test_secondary_attack_binding_records_its_runtime_provider():
    implemented = bind_atom(0, _secondary(), {secondary_attack_provider.CONTRACT: "Kicker"})
    assert implemented.status == "lowered"
    assert implemented.provider == "src/atoms/backends/unity.py:_secondary_attack"
    # Host-independent: it resolves the Player itself.
    assert implemented.host_members == []
    assert implemented.destroys_host is False
    assert implemented.runtime_provider is not None
    assert implemented.runtime_provider.model_dump() == {
        "contract": "ISecondaryAttackProvider", "host": "Player", "implementer": "Kicker"}

    # A firing, grenade, melee or primary-attack implementer is not a
    # secondary-attack implementer.
    for other in (firing_provider.CONTRACT, grenade_provider.CONTRACT,
                  melee_provider.CONTRACT, primary_attack_provider.CONTRACT):
        binding = bind_atom(0, _secondary(), {other: "Other"})
        assert binding.runtime_provider is not None
        assert binding.runtime_provider.implementer is None


def test_retired_secondary_attack_args_are_reported_not_honoured():
    binding = bind_atom(0, _secondary(damage=99.0, range=4.0, cooldown=0.1))
    assert binding.ignored_args == ["cooldown", "damage", "range"]
    assert unity_atom_snippet("SecondaryAttack", {"damage": 99.0}) == unity_atom_snippet(
        "SecondaryAttack", {})

    generator, _ = _generate(_schema(atoms=[_secondary(damage=99.0, range=4.0, cooldown=0.1)]))
    assert any("atoms[0] 'SecondaryAttack' declares no parameters, so arg(s) cooldown, "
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
    return ComposedUnit(kind="controller", variant=variant, class_name="Kicker",
                        guid=_make_guid("BindProof/Micros/controller/Kicker"),
                        target=target,
                        abilities=_schema_for(variant, abilities=abilities).abilities)


def _generate(schema: UnitySchema, units: list[ComposedUnit] | None = None
              ) -> tuple[UnityProjectGenerator, dict[str, str]]:
    generator = UnityProjectGenerator("templates/unity")
    return generator, generator.generate(schema, {}, composed_units=units)


def _binding(generator: UnityProjectGenerator, source: str = "atoms"):
    route = generator.last_atom_bindings.route(source)
    assert route is not None
    return next(binding for binding in route.atoms if binding.atom == "SecondaryAttack")


@pytest.mark.parametrize("variant", SECONDARY_VARIANTS)
def test_secondary_attack_binds_to_every_secondary_variant(variant):
    assert contract_implementers_for([_unit(variant)]) == {
        secondary_attack_provider.CONTRACT: "Kicker"}
    generator, files = _generate(_schema(atoms=[_secondary()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Kicker"
    assert (secondary_attack_provider.SECONDARY_ATTACK_CALL
            in files["BindProof/Assets/Scripts/GameSequencer.cs"])
    # The controller micro emits the contract; a second copy would be CS0101.
    assert CONTRACT_PATH not in files
    assert not any("ISecondaryAttackProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


@pytest.mark.parametrize("variant", NON_SECONDARY_VARIANTS)
def test_secondary_attack_without_a_secondary_variant_compiles_against_the_contract_and_warns(
        variant):
    assert contract_implementers_for([_unit(variant)]) == {}
    generator, files = _generate(_schema(atoms=[_secondary()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    assert CONTRACT_PATH in files and f"{CONTRACT_PATH}.meta" in files
    # Only the secondary-attack contract.
    for other in OTHER_CONTRACT_PATHS:
        assert other not in files
    warnings = generator.last_atom_binding_report.warnings
    assert any("atoms[0] 'SecondaryAttack' resolves ISecondaryAttackProvider on the Player at "
               "runtime, but no composed class implements ISecondaryAttackProvider" in warning
               and secondary_attack_provider.REMEDY in warning for warning in warnings)


@pytest.mark.parametrize("abilities,implements", [
    (["shoot"], firing_provider.CONTRACT),
    (["throw_grenade"], grenade_provider.CONTRACT),
    (["melee_attack"], melee_provider.CONTRACT),
    (["primary_attack"], primary_attack_provider.CONTRACT),
])
def test_another_contracts_controller_is_not_the_secondary_implementer(abilities, implements):
    """The contracts are separate: SecondaryAttack warns and gets its own
    contract alone; the other contract stays the micro's. A punch or a melee
    swing is not a kick, though all three strike the same way."""
    other = _unit("first_person", abilities=abilities)
    assert contract_implementers_for([other]) == {implements: "Kicker"}
    generator, files = _generate(_schema(atoms=[_secondary()]), [other])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files
    for path in OTHER_CONTRACT_PATHS:
        assert path not in files
    assert any("no composed class implements ISecondaryAttackProvider" in warning
               for warning in generator.last_atom_binding_report.warnings)


def test_one_controller_with_every_ability_implements_every_contract():
    every = _unit("third_person",
                  abilities=["shoot", "throw_grenade", "melee_attack", "primary_attack",
                             "secondary_attack"])
    assert contract_implementers_for([every]) == {
        firing_provider.CONTRACT: "Kicker", grenade_provider.CONTRACT: "Kicker",
        melee_provider.CONTRACT: "Kicker", primary_attack_provider.CONTRACT: "Kicker",
        secondary_attack_provider.CONTRACT: "Kicker"}
    _, files = _generate(_schema(atoms=[_secondary(), AtomInvocation(atom="PrimaryAttack"),
                                        AtomInvocation(atom="MeleeAttack"),
                                        AtomInvocation(atom="ThrowGrenade"),
                                        AtomInvocation(atom="Reload")]), [every])
    for path in (CONTRACT_PATH, *OTHER_CONTRACT_PATHS):
        assert path not in files


def test_a_secondary_controller_off_the_player_is_not_the_implementer():
    off_player = _unit("fighting", target="systems")
    assert contract_implementers_for([off_player]) == {}
    generator, files = _generate(_schema(atoms=[_secondary()]), [off_player])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    # The off-Player controller's micro already emits SecondaryAttackProvider.cs.
    assert CONTRACT_PATH not in files


def test_secondary_attack_in_an_entity_route_resolves_the_same_provider():
    entity = EntitySpec(name="Mat", kind="prop", count=1, atoms=[_secondary()])
    generator, files = _generate(_schema(entities=[entity]), [_unit("fighting")])
    binding = _binding(generator, "entities[Mat].atoms")
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Kicker"
    assert (secondary_attack_provider.SECONDARY_ATTACK_CALL
            in files["BindProof/Assets/Scripts/MatBehavior.cs"])


def test_replaying_a_secondary_attack_schema_twice_reproduces_the_record():
    first = _schema(atoms=[_secondary(), _secondary()])
    _generate(first, [_unit("fighting")])
    saved = json.loads(first.model_dump_json())
    for _ in range(2):
        replayed = UnitySchema.model_validate(saved)
        generator, _ = _generate(replayed, [_unit("fighting")])
        assert any("replayed identically" in note
                   for note in generator.last_atom_binding_report.notes)
        assert replayed.meta[BINDINGS_KEY] == saved["meta"][BINDINGS_KEY]


def test_a_saved_descriptive_secondary_attack_record_drifts_once_and_is_restamped():
    """A record stamped before R4 lowered SecondaryAttack named it descriptive."""
    schema = _schema(atoms=[_secondary()])
    _generate(schema, [_unit("fighting")])
    saved = json.loads(schema.model_dump_json())
    stale = saved["meta"][BINDINGS_KEY]["routes"][0]["atoms"][0]
    stale.update(status="descriptive", provider=None, runtime_provider=None)
    replayed = UnitySchema.model_validate(saved)
    generator, _ = _generate(replayed, [_unit("fighting")])
    report = generator.last_atom_binding_report
    assert any("replay drift" in note and "differs from this build for atoms;" in note
               for note in report.notes + report.warnings)
    restamped = replayed.meta[BINDINGS_KEY]["routes"][0]["atoms"][0]
    assert restamped["status"] == "lowered"
    assert restamped["runtime_provider"]["contract"] == "ISecondaryAttackProvider"
    assert restamped["runtime_provider"]["implementer"] == "Kicker"


# ── the ownership audit route ─────────────────────────────────────────────────

def _row(report: dict, descriptor: str) -> dict:
    return next(row for row in report["representative_connections"]
                if row["descriptor"] == descriptor)


OTHER_PROVIDER_ATOMS = ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade", "MeleeAttack",
                        "PrimaryAttack")


def test_secondary_attack_is_owned_by_the_one_secondary_attack_provider():
    from src.atoms.ownership_audit import CONNECTED_AND_OWNED, _source_ref, build_report

    row = _row(build_report(), "unity:AtomDef:SecondaryAttack")
    assert row["classification"] == CONNECTED_AND_OWNED
    assert row["mode"] == "shared_secondary_attack_provider"
    assert row["provider"] == _source_ref(unity._SNIPPETS["SecondaryAttack"])
    assert row["owner_candidates"] == ["ControllerPipeline"]
    assert row["generated_host"] == "Player"
    assert ("SecondaryAttackProviders.SecondaryAttackPlayer() -> Player "
            "ISecondaryAttackProvider.TrySecondaryAttack") in row["lifecycle_seam"]
    assert "kick input" in row["lifecycle_seam"]
    assert row["next_slice"] is None
    assert row["template_owner_preserved"] == "ControllerPipeline"


def test_a_secondary_attack_lowerer_that_bypasses_the_provider_loses_its_seam(monkeypatch):
    from src.atoms.ownership_audit import (
        CONNECTED_BUT_NOT_ATTACHED, build_report, validate_report)

    monkeypatch.setitem(unity._SNIPPETS, "SecondaryAttack",
                        lambda _args: 'SendMessage("TrySecondaryAttack");')
    reopened = build_report()
    row = _row(reopened, "unity:AtomDef:SecondaryAttack")
    assert row["classification"] == CONNECTED_BUT_NOT_ATTACHED
    assert ("does not call SecondaryAttackProviders.SecondaryAttackPlayer()"
            in row["missing_seam"])
    assert any("emitted but unattached" in error for error in validate_report(reopened))
    # The other contracts' atoms are proven separately and stay owned.
    for atom in OTHER_PROVIDER_ATOMS:
        assert _row(reopened, f"unity:AtomDef:{atom}")["missing_seam"] is None


def _mutated_seams(tmp_path: Path, monkeypatch, old: str, new: str):
    """{atom: seam} for SecondaryAttack and the two strikes it shares, with
    the controller mutated."""
    from src.atoms import ownership_audit
    from tests.test_throw_grenade_provider import _audit_root

    def mutate(text: str) -> str:
        assert text.count(old) == 1
        return text.replace(old, new)

    monkeypatch.setattr(ownership_audit, "ROOT", _audit_root(tmp_path, mutate))
    return {atom: ownership_audit._provider_seam(atom)
            for atom in ("SecondaryAttack", "PrimaryAttack", "MeleeAttack")}


def test_an_input_that_strikes_past_the_gate_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms import ownership_audit

    seams = _mutated_seams(tmp_path, monkeypatch, f"        {INPUT_LINE}\n",
                           "        if (kickDown) SecondaryStrike();\n")
    seam, gap, _ = seams["SecondaryAttack"]
    assert seam is None
    assert gap is not None
    assert f"lacks {INPUT_LINE!r}" in gap
    assert "reaches SecondaryStrike() from 2 call sites; only TrySecondaryAttack() may" in gap
    # The other gates are untouched by that mutation.
    for atom in OTHER_PROVIDER_ATOMS:
        assert ownership_audit._provider_seam(atom)[1] is None


def test_a_cooldown_kept_back_in_the_input_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 shape: the input counted the cooldown, the kick did not."""
    seams = _mutated_seams(tmp_path, monkeypatch, f"        {COOLDOWN_LINE}\n", "")
    gap = seams["SecondaryAttack"][1]
    assert gap is not None and f"lacks {COOLDOWN_LINE!r}" in gap
    assert seams["PrimaryAttack"][1] is None and seams["MeleeAttack"][1] is None


def test_a_kick_off_the_shared_strike_loses_the_seam(tmp_path, monkeypatch):
    """A kick with a strike of its own again: the receiver rule and the
    in-front skip no longer cover it."""
    seams = _mutated_seams(tmp_path, monkeypatch, STRIKE_CALL, "return false;")
    gap = seams["SecondaryAttack"][1]
    assert gap is not None and f"lacks {STRIKE_CALL!r}" in gap
    assert seams["PrimaryAttack"][1] is None and seams["MeleeAttack"][1] is None


@pytest.mark.parametrize("old,new", [
    # The pre-R4 strike: any collider absorbed the kick.
    ("GameObject receiver = StrikeReceiver(c.gameObject);",
     "GameObject receiver = c.gameObject;"),
    # The pre-R4 overlap: it reached behind the attacker, and nothing skipped
    # a receiver there.
    ("if (inFront < 0f) continue;", ""),
])
def test_a_shared_strike_that_regresses_loses_all_three_seams(tmp_path, monkeypatch, old, new):
    seams = _mutated_seams(tmp_path, monkeypatch, old, new)
    for atom, (_, gap, _) in seams.items():
        assert gap is not None and f"lacks {old!r}" in gap, atom


def test_report_rows_are_derived_not_copied():
    """The SecondaryAttack row is built by the same helper as Shoot's, from live source."""
    from src.atoms.ownership_audit import build_report

    report = build_report()
    shoot = copy.deepcopy(_row(report, "unity:AtomDef:Shoot"))
    secondary = copy.deepcopy(_row(report, "unity:AtomDef:SecondaryAttack"))
    for row in (shoot, secondary):
        for key in ("descriptor", "provider", "lifecycle_seam", "diagnostic", "provenance",
                    "mode"):
            row.pop(key)
    assert shoot == secondary


def test_the_committed_inventories_carry_the_secondary_attack_route():
    inventory = json.loads((REPO_ROOT / "docs/mechanic_ownership_inventory.json")
                           .read_text(encoding="utf-8"))
    row = _row(inventory, "unity:AtomDef:SecondaryAttack")
    assert row["classification"] == "connected_and_owned"
    assert row["mode"] == "shared_secondary_attack_provider"
    assert inventory["summary"] == {"connected_and_owned": 14, "retired": 1}
    support = json.loads((REPO_ROOT / "docs/atom_backend_inventory.json")
                         .read_text(encoding="utf-8"))
    assert support["summary"]["unity"] == {"descriptive": 15, "executable": 81}
    baseline = json.loads((REPO_ROOT / "lookups/atoms/support_baseline.json")
                          .read_text(encoding="utf-8"))
    for atom in (*OTHER_PROVIDER_ATOMS, "SecondaryAttack"):
        assert f"unity:{atom}" not in baseline["missing_lowerers"]
    remaining = [key for key, debt in baseline["missing_lowerers"].items()
                 if debt["next_slice"] == "S6"]
    assert len(remaining) == 15
    # The next behaviors in the R4 queue are still baselined.
    for atom in STILL_DESCRIPTIVE:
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


@pytest.mark.parametrize("variant", SECONDARY_VARIANTS)
def test_each_secondary_variant_and_the_secondary_atom_compile_against_real_unity(
        tmp_path, variant, input_reader_sources):
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "SecondaryAttack", "args": {}}, {"atom": "SecondaryAttack", "args": {}}])
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["third_person", "2d_fighting"])
def test_every_provider_ability_together_compiles_against_real_unity(
        tmp_path, variant, input_reader_sources):
    """All five contracts on one controller: one shared strike for the swing,
    the punch and the kick, no member collides."""
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "SecondaryAttack", "args": {}}, {"atom": "PrimaryAttack", "args": {}},
         {"atom": "MeleeAttack", "args": {}}, {"atom": "ThrowGrenade", "args": {}},
         {"atom": "Shoot", "args": {}}],
        abilities=["shoot", "throw_grenade", "melee_attack", "primary_attack",
                   "secondary_attack"])
    assert findings == [], (variant, findings)


def test_contract_only_secondary_attack_atom_compiles_against_real_unity():
    from tests.test_reload_provider import _compile

    _, files = _generate(_schema(atoms=[_secondary()]), [_unit("pointer")])
    check = _compile({
        "Assets/Scripts/GameSequencer.cs": files["BindProof/Assets/Scripts/GameSequencer.cs"],
        "Assets/Scripts/SecondaryAttackProvider.cs": files[CONTRACT_PATH],
    })
    assert check.accepted, check.errors


def test_authored_code_still_reads_the_cooldown_and_cannot_write_it(
        tmp_path, input_reader_sources):
    """The Step 3 prompt advertised _secondaryCooldown, so saved schemas may
    read it: a read still compiles. A write is CS0200, so the gate stays the
    one place that restarts the cooldown."""
    atoms = [{"atom": "SecondaryAttack", "args": {}}]
    reads = _compile_controller(
        tmp_path / "reads", "fighting", input_reader_sources, atoms,
        update_extra='if (_secondaryCooldown <= 0f) Debug.Log("ready");')
    assert reads == []
    writes = _compile_controller(
        tmp_path / "writes", "fighting", input_reader_sources, atoms,
        update_extra="_secondaryCooldown = 0f;")
    assert [error["code"] for error in writes] == ["CS0200"]


# ── the Editor acceptance covers every secondary variant ──────────────────────

def test_play_mode_acceptance_names_every_secondary_variant():
    """The hand-written Play Mode test, the acceptance generator and this
    suite's variant split must name the same kickers, so the advancing Editor
    proof cannot silently skip a variant."""
    from tools.generate_firing_provider_acceptance import (
        SECONDARY_ENTITY,
        SECONDARY_ENTITY_ATOMS,
        SECONDARY_OPTIONS,
        primary_variants,
        secondary_kicker_name,
        secondary_variants,
    )

    assert secondary_variants() == SECONDARY_VARIANTS
    kickers = [secondary_kicker_name(variant) for variant in SECONDARY_VARIANTS]
    assert len(set(kickers)) == len(kickers)
    # The kick alone: the kickers prove the contract stands without a gun,
    # grenades, a melee weapon or a punch.
    assert SECONDARY_OPTIONS["abilities"] == ["secondary_attack"]
    assert SECONDARY_ENTITY == "Mat"
    assert [atom.atom for atom in SECONDARY_ENTITY_ATOMS] == ["SecondaryAttack", "Despawn"]
    assert SECONDARY_ENTITY_ATOMS[-1].args == {"entity": "self"}
    # The other-contract refusals spawn the first variant's puncher.
    assert primary_variants()[0] == SECONDARY_VARIANTS[0]

    test = (REPO_ROOT / "tests/unity_firing_provider/SecondaryAttackProviderPlayModeTests.cs"
            ).read_text(encoding="utf-8")
    block = re.search(r"string\[\] Kickers =\s*\{(.*?)\};", test, re.S)
    assert block is not None
    assert re.findall(r'"(\w+)"', block.group(1)) == kickers
    assert "host.AddComponent<MatBehavior>();" in test
    assert test.count("[UnityTest]") == 2
    # The defaults the test asserts are the schema's, rendered into the template.
    defaults = ControllerSchema(name="Defaults")
    template = (REPO_ROOT / "templates/unity/micro/controller/Controller.cs.j2"
                ).read_text(encoding="utf-8")
    assert f"SecondaryDamage = {defaults.secondary_damage:g}f;" in test
    assert f"SecondaryCooldown = {defaults.secondary_cooldown:g}f;" in test
    for field in ("secondaryDamage", "secondaryCooldown"):
        assert f"private float {field}" in template
    # The cases the red run proved on the base templates are kept: a floor and
    # the attacker's own sword in reach, an enemy behind, a rig, and the
    # attacker's own Health.
    for case in ('Solid("Floor"', 'Solid("Sword"', 'MakeProbe("BehindEnemy"',
                 'MakeRig("RigEnemy"', "kicker.gameObject.AddComponent<KickDamageProbe>()"):
        assert case in test
    runner = (REPO_ROOT / "tools/run_firing_provider_acceptance.ps1").read_text(encoding="utf-8")
    assert '"SecondaryAttackProviderPlayModeTests.cs"' in runner
    test_filter = re.search(r'"-testFilter",\s*"([^"]+)"', runner)
    assert test_filter is not None
    assert "SecondaryAttackProviderPlayModeTests" in test_filter.group(1).split(";")
    assert "SECONDARY_ATTACK_PROVIDER_VARIANT_PASS kicker=$kicker " in runner
    assert '"SECONDARY_ATTACK_PROVIDER_NO_PROVIDER_PASS"' in runner
    assert "$secondaryKickers.Count + 1" in runner
