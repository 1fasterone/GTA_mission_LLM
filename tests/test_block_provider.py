"""R4 (S6): the Block atom and the held block input share one guard gate.

The seventh S6 behavior and the sixth contract: the guard lives in the block
section, so a controller with that ability implements IBlockProvider
(src/block_provider.py). Before R4 the held R key set `_isBlocking` and nothing
read it: no Health asked, so a block absorbed nothing. The block line also read
dodge's `_isDodging` whether or not dodge was there, so a controller with block
and no dodge or dash did not compile (CS0103, proven against main's templates
with Roslyn in every case tried). The public gate now owns the guard, and the
guard reaches damage: Health reads it through `ReadGuard`, which GameContext
points at the block provider on the same object.

Every schema and controller below is engineer-authored test data, never
Pipeline LLM output. Coverage is per controller variant: each variant whose
controller implements IBlockProvider renders the TryBlock gate, is checked
structurally and is compiled with Roslyn against the real Unity reference
assemblies (`component_api.unity_editor`); each variant that does not is shown
to emit no gate and to leave a Block atom with no implementer (a build
warning, a contract-only copy, a logged runtime refusal). The Roslyn tests skip
when the pinned SDK or the Editor install is absent; REQUIRE_COMPONENT_API /
REQUIRE_UNITY_REFERENCES turn those skips into failures, as in
tests/test_reload_provider.py.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from src import (
    block_provider,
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
from src.micro.health import HealthPipeline
from src.unity_compose import ComposedUnit, MicroComposer, Subsystem
from src.unity_generator import UnityProjectGenerator, _make_guid
from src.unity_schema import EntitySpec, UnitySchema
from tests.test_melee_provider import MELEE_VARIANTS, _method

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = f"BindProof/Assets/Scripts/{block_provider.SCRIPT}"
OTHER_MODULES = (firing_provider, grenade_provider, melee_provider, primary_attack_provider,
                 secondary_attack_provider)
OTHER_CONTRACT_PATHS = [f"BindProof/Assets/Scripts/{module.SCRIPT}" for module in OTHER_MODULES]
OTHER_CONTRACTS = tuple(module.CONTRACT for module in OTHER_MODULES)
ABILITIES = ["block"]
CONFIG = {
    "lm_studio":      {"base_url": "http://localhost:1234/v1", "model": "test"},
    "unity_pipeline": {
        "unity_output_dir":  str(REPO_ROOT / "output" / "unity"),
        "unity_template_dir": str(REPO_ROOT / "templates" / "unity"),
    },
}
GATE = "public BlockResult TryBlock(float seconds)"
ROUTINE = "private void RaiseGuard(float seconds)"
INPUT_LINE = "if (blockHeld) TryBlock(0f);"
INVALID_LINE = ("if (float.IsNaN(seconds) || float.IsInfinity(seconds) || seconds < 0f) "
                "return BlockResult.InvalidDuration;")
DODGING_LINE = "if (_isDodging) return BlockResult.Dodging;"
GUARD_PROPERTY = "public float GuardFraction => _isBlocking ? Mathf.Clamp01(blockReduction) : 0f;"
HELD = "(Time.time < _blockUntil || Time.frameCount - _lastBlockFrame <= 1);"
ABSORB_LINE = "amount *= 1f - Mathf.Clamp01(ReadGuard?.Invoke() ?? 0f);"
HEALTH_TEMPLATE = "templates/unity/micro/health/Health.cs.j2"
# The R4 queue after Block and Dodge: still registered with no lowerer.
STILL_DESCRIPTIVE = ("Grab", "Interact", "UseItem")
OTHER_PROVIDER_ATOMS = ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade", "MeleeAttack",
                        "PrimaryAttack", "SecondaryAttack", "Dodge")


def _schema_for(variant: str, abilities: list[str] | None = None,
                input_backend: str = "legacy", **fields) -> ControllerSchema:
    pipeline = ControllerPipeline(CONFIG)
    schema = ControllerSchema(
        name="Blocker", variant=variant, input_backend=input_backend,
        abilities=list(ABILITIES if abilities is None else abilities), **fields)
    return pipeline.default_fix(schema, variant)


# Variants whose rendered controller implements the block provider, read
# through the same predicate the controller micro and the atom bindings use.
BLOCK_VARIANTS = [v for v in VARIANTS
                  if provides_contract(provider_contracts.BLOCK, _schema_for(v).abilities, v)]
NON_BLOCK_VARIANTS = [v for v in VARIANTS if v not in BLOCK_VARIANTS]


def test_the_variant_split_is_the_reviewed_one():
    """The same split as every other provider: vehicles prune block, pointer
    prunes it too, and multi_mode renders another template."""
    assert BLOCK_VARIANTS == MELEE_VARIANTS == [
        "first_person", "third_person", "top_down",
        "2d_platformer", "2d_topdown", "2d_fighting", "platformer_2_5d",
        "flying", "swimming", "climbing", "aircraft", "fighting",
    ]
    assert NON_BLOCK_VARIANTS == [
        "vehicle_car", "vehicle_bike", "vehicle_hover", "pointer", "multi_mode",
    ]


def _write(tmp_path: Path, variant: str, **schema_args) -> tuple[ControllerSchema, Path]:
    schema = _schema_for(variant, **schema_args)
    ControllerPipeline(CONFIG).write_files(schema, variant, tmp_path)
    return schema, tmp_path / "Scripts"


def _controller(tmp_path: Path, variant: str = "fighting", **schema_args) -> str:
    _, scripts = _write(tmp_path, variant, **schema_args)
    return (scripts / "Blocker.cs").read_text(encoding="utf-8")


def _declaration(controller: str) -> str:
    return next(line for line in controller.splitlines()
                if line.startswith("public class Blocker"))


def _routine_calls(source: str) -> list[str]:
    return [line for line in source.splitlines()
            if "RaiseGuard(" in line and not line.lstrip().startswith(("//", "///"))
            and "void RaiseGuard(" not in line]


def _writes(source: str, field: str) -> list[str]:
    return [line.strip() for line in source.splitlines()
            if re.search(rf"\b{field}\s*=[^=>]", line)]


# ── the controller's one guard gate, per variant ──────────────────────────────

@pytest.mark.parametrize("variant", BLOCK_VARIANTS)
def test_held_block_input_and_block_atom_reach_one_gate(tmp_path, variant):
    _, scripts = _write(tmp_path, variant)
    controller = (scripts / "Blocker.cs").read_text(encoding="utf-8")

    declaration = _declaration(controller)
    assert "IBlockProvider" in declaration
    # A block-only controller carries no attack and implements no other contract.
    for other in OTHER_CONTRACTS:
        assert other not in declaration
    for module in OTHER_MODULES:
        assert not (scripts / module.SCRIPT).exists()
    # The held key asks the gate; it no longer sets the flag itself.
    assert controller.count(INPUT_LINE) == 1
    # The flag survives only as a read-only view of the gate's guard: nothing
    # assigns it. Without dodge, it reads no _isDodging (CS0103 before R4).
    assert controller.count(f"private bool  _isBlocking => {HELD}") == 1
    assert "_isDodging" not in controller
    assert _writes(controller, "_isBlocking") == []

    gate = _method(controller, GATE)
    order = [gate.index(token) for token in (
        INVALID_LINE, "RaiseGuard(seconds);", "return BlockResult.Raised;")]
    assert order == sorted(order)
    assert DODGING_LINE not in gate
    # Only the gate raises the guard, and only RaiseGuard writes it.
    calls = _routine_calls(controller)
    assert len(calls) == 1 and calls[0] in gate
    routine = _method(controller, ROUTINE)
    assert _writes(controller, "_blockUntil") == [
        "private float _blockUntil     = float.NegativeInfinity;",
        "_blockUntil     = Mathf.Max(_blockUntil, Time.time + seconds);"]
    assert _writes(controller, "_lastBlockFrame") == [
        "private int   _lastBlockFrame = -2;", "_lastBlockFrame = Time.frameCount;"]
    assert "Mathf.Max(_blockUntil, Time.time + seconds)" in routine
    assert controller.count(GUARD_PROPERTY) == 1
    assert controller.count("{") == controller.count("}")

    contract = (scripts / block_provider.SCRIPT).read_text(encoding="utf-8")
    assert "public interface IBlockProvider" in contract
    assert "BlockResult TryBlock(float seconds);" in contract
    assert "float GuardFraction { get; }" in contract
    assert "public static BlockResult BlockPlayer(float seconds)" in contract
    for result in ("Raised", "Dodging", "InvalidDuration", "NoProvider"):
        assert f"    {result}," in contract


@pytest.mark.parametrize("dodge", ["dodge", "dash"])
def test_the_guard_stays_down_mid_dodge(tmp_path, dodge):
    """With dodge (or dash, which shares its state) the gate refuses a raise
    mid-dodge, after the duration check, and a guard raised before the dodge
    is down while it lasts."""
    controller = _controller(tmp_path, "fighting", abilities=["block", dodge])
    assert controller.count(f"private bool  _isBlocking => !_isDodging && {HELD}") == 1
    gate = _method(controller, GATE)
    order = [gate.index(token) for token in (INVALID_LINE, DODGING_LINE, "RaiseGuard(seconds);")]
    assert order == sorted(order)


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_both_input_backends_raise_the_guard_through_the_gate(tmp_path, input_backend):
    controller = _controller(tmp_path, input_backend=input_backend)
    reads = {"legacy": "bool blockHeld = Input.GetKey(KeyCode.R);",
             "input_system": "bool blockHeld = kb != null && kb.rKey.isPressed;"}
    assert reads[input_backend] in controller
    assert controller.count(INPUT_LINE) == 1


def test_the_reserved_field_names_cover_the_block_section():
    reserved = ControllerPipeline._RESERVED_FIELD_NAMES
    for name in ("blockreduction", "_isblocking", "_blockuntil", "_lastblockframe",
                 "tryblock", "raiseguard", "guardfraction"):
        assert name in reserved
    assert "readguard" in HealthPipeline._RESERVED_FIELD_NAMES


def test_the_step_3_prompt_says_the_flag_is_read_only():
    """The schema prompt tells the Pipeline LLM which fighting fields its
    extra_* bodies may reference. It still names _isBlocking, which now only
    reads the gate's guard, and says so."""
    assert "_isBlocking (read-only: whether the guard is up)" in SCHEMA_PROMPT
    assert "For fighting: _isDodging (read-only: whether a dodge is under way)," in SCHEMA_PROMPT


@pytest.mark.parametrize("authored", [
    "if (_isBlocking) Debug.Log(\"guarded\");",
    "if (comboReady) TryBlock(0.5f);",
    "if (GuardFraction > 0.5f) Debug.Log(\"braced\");",
    "if (Time.time < _blockUntil) Debug.Log(\"timed\");",
])
def test_authored_code_naming_the_guard_restores_its_ability(authored):
    schema = _schema_for("fighting", abilities=["jump"], update_extra=authored)
    assert "block" in schema.abilities


@pytest.mark.parametrize("variant", NON_BLOCK_VARIANTS)
def test_variants_without_a_block_controller_emit_no_gate(tmp_path, variant):
    schema, scripts = _write(tmp_path, variant)
    assert not provides_contract(provider_contracts.BLOCK, schema.abilities, variant)
    controller = (scripts / "Blocker.cs").read_text(encoding="utf-8")
    assert "TryBlock" not in controller
    assert "IBlockProvider" not in controller
    assert not (scripts / block_provider.SCRIPT).exists()
    assert ("block" not in schema.abilities
            or controller_template(variant) != "Controller.cs.j2")


# ── the guard reaches damage: Health and the GameContext bridge ───────────────

def test_health_absorbs_the_guard_before_anything_else_sees_the_hit():
    template = (REPO_ROOT / HEALTH_TEMPLATE).read_text(encoding="utf-8")
    assert template.count("    public System.Func<float> ReadGuard;") == 1
    body = template[template.index("public void TakeDamage(float amount)"):]
    order = [body.index(token) for token in (
        'amount /= Mathf.Max(0.01f, 1f + (ReadStat?.Invoke("armor") ?? 0f));',
        ABSORB_LINE,
        "if (float.IsNaN(amount) || float.IsInfinity(amount)) return;",
        "if (amount <= 0f || _current <= 0f) return;",
        "_lastHit = Time.time;")]
    assert order == sorted(order)


def _compose(tmp_path: Path, subsystems: list[Subsystem]) -> Path:
    MicroComposer("BlockProof").compose(subsystems, tmp_path / "Assets")
    return tmp_path / "Assets" / "Micros"


BLOCKER = Subsystem(kind="controller", variant="fighting", target="player", name="Fighter",
                    options={"input_backend": "legacy", "abilities": ["block"]})
PLAYER_HEALTH = Subsystem(kind="health", variant="simple", target="player",
                          name="FighterHealth", options={"invuln_time": 0.0})
ENEMY_HEALTH = Subsystem(kind="health", variant="armor", target="enemy", name="EnemyHealth")


def _bridge(health_class: str) -> str:
    return (f"foreach (var __guarded in FindObjectsByType<{health_class}>"
            "(FindObjectsInactive.Include, FindObjectsSortMode.None))")


def test_game_context_wires_the_guard_to_the_health_on_the_blockers_target(tmp_path):
    micros = _compose(tmp_path, [BLOCKER, PLAYER_HEALTH, ENEMY_HEALTH])
    context = (micros / "context" / "Scripts" / "GameContext.cs").read_text(encoding="utf-8")
    assert "// Block guard -> FighterHealth.ReadGuard (micro -> micro, per actor)" in context
    assert context.count(_bridge("FighterHealth")) == 1
    assert "var __guard = __guarded.GetComponent<IBlockProvider>();" in context
    assert "if (__guard != null) __guarded.ReadGuard = () => __guard.GuardFraction;" in context
    # Paired per object, never through Get<T>()'s first match; the enemy's
    # Health shares no target with a blocker, so nothing wires it.
    assert "Get<Fighter>" not in context
    assert _bridge("EnemyHealth") not in context
    health = (micros / "health" / "Scripts" / "FighterHealth.cs").read_text(encoding="utf-8")
    assert ABSORB_LINE in health


def test_no_blocker_means_no_guard_bridge(tmp_path):
    kicker = Subsystem(kind="controller", variant="fighting", target="player", name="Fighter",
                       options={"input_backend": "legacy", "abilities": ["secondary_attack"]})
    micros = _compose(tmp_path, [kicker, PLAYER_HEALTH])
    context = (micros / "context" / "Scripts" / "GameContext.cs").read_text(encoding="utf-8")
    assert "Block guard" not in context
    assert "IBlockProvider" not in context


def test_a_blocker_with_no_health_on_its_target_is_reported(tmp_path, capsys):
    micros = _compose(tmp_path, [BLOCKER, ENEMY_HEALTH])
    context = (micros / "context" / "Scripts" / "GameContext.cs").read_text(encoding="utf-8")
    assert "Block guard" not in context
    out = " ".join(capsys.readouterr().out.split())
    assert ("[compose.block] Fighter raises a guard on target 'player', but no Health is "
            "composed there, so the guard absorbs nothing. Remedy: compose a health micro "
            "on target 'player'.") in out


# ── the provider contract registry ────────────────────────────────────────────

def test_block_routes_through_its_own_contract():
    assert provider_contracts.CONTRACTS[5] is provider_contracts.BLOCK
    assert provider_contracts.contract_for_atom("Block") is provider_contracts.BLOCK
    assert (provider_contracts.contract_for_atom("SecondaryAttack")
            is provider_contracts.SECONDARY_ATTACK)
    for atom in STILL_DESCRIPTIVE:
        assert provider_contracts.contract_for_atom(atom) is None
    block = provider_contracts.BLOCK
    assert (block.contract, block.host, block.host_target, block.ability) == (
        "IBlockProvider", "Player", "player", "block")
    # The one call that takes an argument: matched by its prefix.
    assert block.atom_calls == {"Block": "BlockProviders.BlockPlayer("}
    assert block.atom_gates == {"Block": "TryBlock"}
    assert block.mode == "shared_block_provider"
    assert (block.template, block.project_template, block.script) == (
        "BlockProvider.cs.j2", "micro/controller/BlockProvider.cs.j2", "BlockProvider.cs")


def test_a_block_twin_is_refused_at_import(monkeypatch):
    twin = provider_contracts.BLOCK._replace(contract="ITwinProvider")
    monkeypatch.setattr(provider_contracts, "CONTRACTS", (*provider_contracts.CONTRACTS, twin))
    with pytest.raises(ValueError, match=r"duplicate atom \['Block'\]"):
        provider_contracts._check_unique()


def test_the_contract_names_module_imports_nothing():
    source = (REPO_ROOT / "src/block_provider.py").read_text(encoding="utf-8")
    imports = [line for line in source.splitlines()
               if line.startswith(("import ", "from ")) and "__future__" not in line]
    assert imports == []


# ── the Block lowerer and its typed binding ───────────────────────────────────

def _block(**args) -> AtomInvocation:
    return AtomInvocation(atom="Block", args=args)


def test_block_lowers_to_the_one_resolver_and_names_every_refusal():
    snippet = unity_atom_snippet("Block", {"duration": 2.5})
    assert snippet.splitlines() == [
        "var _block = BlockProviders.BlockPlayer(2.5f);",
        "if (_block == BlockResult.Raised)",
        "    yield return new WaitForSeconds(2.5f);",
        "else if (_block == BlockResult.NoProvider)",
        '    Debug.LogError("[atom.Block] no IBlockProvider on the Player: '
        'compose a controller with the block ability");',
        "else",
        '    Debug.LogWarning("[atom.Block] the block provider refused the guard: " + _block);',
    ]
    # It owns no guard state of its own.
    for owned in ("blockReduction", "_blockUntil", "_isBlocking", "ReadGuard", "TakeDamage"):
        assert owned not in snippet
    for alias in ("block", "guard", "parry", "defend"):
        assert get_atom(alias).name == "Block"
    definition = get_atom("Block")
    assert [(p.name, p.type, p.default) for p in definition.params] == [("duration", "float", 1.0)]
    assert definition.duration == "duration_param"
    assert definition.engines == ["unity"]
    assert unity._SNIPPETS["Block"] is unity._block


def test_block_defaults_to_a_one_second_guard():
    assert unity_atom_snippet("Block", {}).splitlines()[0] == (
        "var _block = BlockProviders.BlockPlayer(1.0f);")


@pytest.mark.parametrize("duration,literal", [
    (float("nan"), "float.NaN"),
    (float("inf"), "float.PositiveInfinity"),
    (float("-inf"), "float.NegativeInfinity"),
    ("soon", "float.NaN"),
    (None, "float.NaN"),
    (-1, "-1.0f"),
    (0, "0.0f"),
])
def test_an_invalid_duration_is_refused_by_name_never_re_timed(duration, literal):
    """A duration that is not a finite, non-negative number of seconds renders
    as what it is, in C# that compiles, and the gate refuses it
    (InvalidDuration, a logged warning); 0 holds the guard through the next
    frame."""
    first = unity_atom_snippet("Block", {"duration": duration}).splitlines()[0]
    assert first == f"var _block = BlockProviders.BlockPlayer({literal});"


def test_two_blocks_in_one_sequence_do_not_redeclare_the_result():
    body = unity_coroutine_body([{"atom": "Block", "args": {}}, {"atom": "Block", "args": {}}])
    assert body.count("{\n    var _block =") == 2


def test_block_binding_records_its_runtime_provider():
    implemented = bind_atom(0, _block(duration=0.5), {block_provider.CONTRACT: "Blocker"})
    assert implemented.status == "lowered"
    assert implemented.provider == "src/atoms/backends/unity.py:_block"
    assert implemented.host_members == []
    assert implemented.destroys_host is False
    assert implemented.ignored_args == []
    assert implemented.runtime_provider is not None
    assert implemented.runtime_provider.model_dump() == {
        "contract": "IBlockProvider", "host": "Player", "implementer": "Blocker"}
    for other in OTHER_CONTRACTS:
        binding = bind_atom(0, _block(), {other: "Other"})
        assert binding.runtime_provider is not None
        assert binding.runtime_provider.implementer is None


def test_the_retired_damage_reduction_is_reported_not_honoured():
    binding = bind_atom(0, _block(damage_reduction=0.95, duration=0.5))
    assert binding.ignored_args == ["damage_reduction"]
    assert unity_atom_snippet("Block", {"damage_reduction": 0.95, "duration": 0.5}) == (
        unity_atom_snippet("Block", {"duration": 0.5}))
    generator, _ = _generate(_schema(atoms=[_block(damage_reduction=0.95)]))
    assert any("atoms[0] 'Block' declares only duration, so arg(s) damage_reduction change "
               "nothing" in warning for warning in generator.last_atom_binding_report.warnings)


def test_other_lowerers_are_not_claimed_to_read_only_their_declared_params():
    """The R4 rule names undeclared args for provider-lowered atoms alone; a
    lowerer outside the contracts keeps its record unchanged."""
    assert bind_atom(0, AtomInvocation(atom="Wait", args={"seconds": 1, "extra": 2})
                     ).ignored_args == []


# ── generation, per variant ───────────────────────────────────────────────────

def _schema(**overrides) -> UnitySchema:
    fields = dict(project_name="BindProof", game_type="3D", platform="PC",
                  render_pipeline="URP", scenes=["MainMenu", "Main"])
    fields.update(overrides)
    return UnitySchema(**fields)


def _unit(variant: str, target: str = "player",
          abilities: list[str] | None = None) -> ComposedUnit:
    return ComposedUnit(kind="controller", variant=variant, class_name="Blocker",
                        guid=_make_guid("BindProof/Micros/controller/Blocker"),
                        target=target,
                        abilities=_schema_for(variant, abilities=abilities).abilities)


def _generate(schema: UnitySchema, units: list[ComposedUnit] | None = None
              ) -> tuple[UnityProjectGenerator, dict[str, str]]:
    generator = UnityProjectGenerator("templates/unity")
    return generator, generator.generate(schema, {}, composed_units=units)


def _binding(generator: UnityProjectGenerator, source: str = "atoms"):
    route = generator.last_atom_bindings.route(source)
    assert route is not None
    return next(binding for binding in route.atoms if binding.atom == "Block")


@pytest.mark.parametrize("variant", BLOCK_VARIANTS)
def test_block_binds_to_every_block_variant(variant):
    assert contract_implementers_for([_unit(variant)]) == {block_provider.CONTRACT: "Blocker"}
    generator, files = _generate(_schema(atoms=[_block()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Blocker"
    assert block_provider.BLOCK_CALL in files["BindProof/Assets/Scripts/GameSequencer.cs"]
    assert CONTRACT_PATH not in files
    assert not any("IBlockProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


@pytest.mark.parametrize("variant", NON_BLOCK_VARIANTS)
def test_block_without_a_block_variant_compiles_against_the_contract_and_warns(variant):
    assert contract_implementers_for([_unit(variant)]) == {}
    generator, files = _generate(_schema(atoms=[_block()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    assert CONTRACT_PATH in files and f"{CONTRACT_PATH}.meta" in files
    for other in OTHER_CONTRACT_PATHS:
        assert other not in files
    warnings = generator.last_atom_binding_report.warnings
    assert any("atoms[0] 'Block' resolves IBlockProvider on the Player at runtime, but no "
               "composed class implements IBlockProvider" in warning
               and block_provider.REMEDY in warning for warning in warnings)


@pytest.mark.parametrize("abilities,implements", [
    (["shoot"], firing_provider.CONTRACT),
    (["throw_grenade"], grenade_provider.CONTRACT),
    (["melee_attack"], melee_provider.CONTRACT),
    (["primary_attack"], primary_attack_provider.CONTRACT),
    (["secondary_attack"], secondary_attack_provider.CONTRACT),
])
def test_another_contracts_controller_is_not_the_block_implementer(abilities, implements):
    other = _unit("first_person", abilities=abilities)
    assert contract_implementers_for([other]) == {implements: "Blocker"}
    generator, files = _generate(_schema(atoms=[_block()]), [other])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files
    for path in OTHER_CONTRACT_PATHS:
        assert path not in files


def test_one_controller_with_every_ability_implements_every_contract():
    every = _unit("third_person",
                  abilities=["shoot", "throw_grenade", "melee_attack", "primary_attack",
                             "secondary_attack", "block"])
    assert contract_implementers_for([every]) == {
        module.CONTRACT: "Blocker" for module in (*OTHER_MODULES, block_provider)}
    _, files = _generate(_schema(atoms=[_block(), AtomInvocation(atom="SecondaryAttack"),
                                        AtomInvocation(atom="Reload")]), [every])
    for path in (CONTRACT_PATH, *OTHER_CONTRACT_PATHS):
        assert path not in files


def test_a_block_controller_off_the_player_is_not_the_implementer():
    off_player = _unit("fighting", target="systems")
    assert contract_implementers_for([off_player]) == {}
    generator, files = _generate(_schema(atoms=[_block()]), [off_player])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH not in files


def test_block_in_an_entity_route_resolves_the_same_provider():
    entity = EntitySpec(name="Rampart", kind="prop", count=1, atoms=[_block(duration=0.5)])
    generator, files = _generate(_schema(entities=[entity]), [_unit("fighting")])
    binding = _binding(generator, "entities[Rampart].atoms")
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Blocker"
    behavior = files["BindProof/Assets/Scripts/RampartBehavior.cs"]
    assert "BlockProviders.BlockPlayer(0.5f)" in behavior
    assert "yield return new WaitForSeconds(0.5f);" in behavior


def test_replaying_a_block_schema_twice_reproduces_the_record():
    first = _schema(atoms=[_block(duration=0.5), _block()])
    _generate(first, [_unit("fighting")])
    saved = json.loads(first.model_dump_json())
    for _ in range(2):
        replayed = UnitySchema.model_validate(saved)
        generator, _ = _generate(replayed, [_unit("fighting")])
        assert any("replayed identically" in note
                   for note in generator.last_atom_binding_report.notes)
        assert replayed.meta[BINDINGS_KEY] == saved["meta"][BINDINGS_KEY]


def test_a_saved_descriptive_block_record_drifts_once_and_is_restamped():
    """A record stamped before R4 lowered Block named it descriptive."""
    schema = _schema(atoms=[_block()])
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
    assert restamped["runtime_provider"]["contract"] == "IBlockProvider"


# ── the ownership audit route ─────────────────────────────────────────────────

def _row(report: dict, descriptor: str) -> dict:
    return next(row for row in report["representative_connections"]
                if row["descriptor"] == descriptor)


def test_block_is_owned_by_the_one_block_provider():
    from src.atoms.ownership_audit import CONNECTED_AND_OWNED, _source_ref, build_report

    row = _row(build_report(), "unity:AtomDef:Block")
    assert row["classification"] == CONNECTED_AND_OWNED
    assert row["mode"] == "shared_block_provider"
    assert row["provider"] == _source_ref(unity._SNIPPETS["Block"])
    assert row["owner_candidates"] == ["ControllerPipeline"]
    assert row["generated_host"] == "Player"
    assert ("BlockProviders.BlockPlayer(...) -> Player IBlockProvider.TryBlock"
            in row["lifecycle_seam"])
    assert "block input" in row["lifecycle_seam"]
    # The seam reaches damage, not just the flag.
    assert any(ref.startswith(HEALTH_TEMPLATE) for ref in row["provenance"])
    assert any(ref.startswith("src/unity_compose.py") for ref in row["provenance"])
    assert row["next_slice"] is None
    assert row["template_owner_preserved"] == "ControllerPipeline"


def test_a_block_lowerer_that_bypasses_the_provider_loses_its_seam(monkeypatch):
    from src.atoms.ownership_audit import CONNECTED_BUT_NOT_ATTACHED, build_report, validate_report

    monkeypatch.setitem(unity._SNIPPETS, "Block", lambda _args: 'SendMessage("TryBlock", 1f);')
    reopened = build_report()
    row = _row(reopened, "unity:AtomDef:Block")
    assert row["classification"] == CONNECTED_BUT_NOT_ATTACHED
    assert "does not call BlockProviders.BlockPlayer(" in row["missing_seam"]
    assert any("emitted but unattached" in error for error in validate_report(reopened))
    for atom in OTHER_PROVIDER_ATOMS:
        assert _row(reopened, f"unity:AtomDef:{atom}")["missing_seam"] is None


def _audit_root(tmp_path: Path, relative_to_mutate: str, old: str, new: str) -> Path:
    """A copy of every file the provider proofs read, with one file mutated."""
    from src.atoms import ownership_audit

    read = {relative for proof in ownership_audit._GATE_PROOFS.values()
            for relative, _ in proof.tokens}
    read |= {relative for contract in provider_contracts.CONTRACTS
             for relative, _ in ownership_audit._shared_tokens(contract)}
    read.add(ownership_audit._CONTROLLER_TEMPLATE)
    assert relative_to_mutate in read
    for relative in sorted(read):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (REPO_ROOT / relative).read_text(encoding="utf-8")
        if relative == relative_to_mutate:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        target.write_text(text, encoding="utf-8")
    return tmp_path


def _mutated_seams(tmp_path: Path, monkeypatch, relative: str, old: str, new: str):
    from src.atoms import ownership_audit

    monkeypatch.setattr(ownership_audit, "ROOT", _audit_root(tmp_path, relative, old, new))
    return {atom: ownership_audit._provider_seam(atom)
            for atom in ("Block", *OTHER_PROVIDER_ATOMS)}


def _only_block_lost(seams: dict, token: str) -> None:
    gap = seams["Block"][1]
    assert gap is not None and f"lacks {token!r}" in gap
    for atom in OTHER_PROVIDER_ATOMS:
        assert seams[atom][1] is None, atom


def test_an_input_that_raises_past_the_gate_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms.ownership_audit import _CONTROLLER_TEMPLATE

    seams = _mutated_seams(tmp_path, monkeypatch, _CONTROLLER_TEMPLATE,
                           f"        {INPUT_LINE}\n", "        if (blockHeld) RaiseGuard(0f);\n")
    _only_block_lost(seams, INPUT_LINE)
    assert ("reaches RaiseGuard( from 2 call sites; only TryBlock() may"
            in seams["Block"][1])


def test_a_dodge_that_no_longer_refuses_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms.ownership_audit import _CONTROLLER_TEMPLATE

    seams = _mutated_seams(tmp_path, monkeypatch, _CONTROLLER_TEMPLATE,
                           f"        {DODGING_LINE}\n", "")
    _only_block_lost(seams, DODGING_LINE)


def test_a_health_that_ignores_the_guard_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 shape: the guard is raised and nothing on the damage path
    reads it."""
    seams = _mutated_seams(tmp_path, monkeypatch, HEALTH_TEMPLATE, f"        {ABSORB_LINE}\n", "")
    _only_block_lost(seams, ABSORB_LINE)


def test_a_compose_that_wires_no_guard_loses_the_seam(tmp_path, monkeypatch):
    token = "__guarded.GetComponent<{block_provider.CONTRACT}>()"
    seams = _mutated_seams(tmp_path, monkeypatch, "src/unity_compose.py",
                           token, "__guarded.GetComponent<GameContext>()")
    _only_block_lost(seams, token)


def test_report_rows_are_derived_not_copied():
    from src.atoms.ownership_audit import build_report

    report = build_report()
    shoot = copy.deepcopy(_row(report, "unity:AtomDef:Shoot"))
    block = copy.deepcopy(_row(report, "unity:AtomDef:Block"))
    for row in (shoot, block):
        for key in ("descriptor", "provider", "lifecycle_seam", "diagnostic", "provenance",
                    "mode"):
            row.pop(key)
    assert shoot == block


def test_the_committed_inventories_carry_the_block_route():
    inventory = json.loads((REPO_ROOT / "docs/mechanic_ownership_inventory.json")
                           .read_text(encoding="utf-8"))
    row = _row(inventory, "unity:AtomDef:Block")
    assert row["classification"] == "connected_and_owned"
    assert row["mode"] == "shared_block_provider"
    assert inventory["summary"] == {"connected_and_owned": 14, "retired": 1}
    support = json.loads((REPO_ROOT / "docs/atom_backend_inventory.json")
                         .read_text(encoding="utf-8"))
    assert support["summary"]["unity"] == {"descriptive": 15, "executable": 81}
    baseline = json.loads((REPO_ROOT / "lookups/atoms/support_baseline.json")
                          .read_text(encoding="utf-8"))
    for atom in (*OTHER_PROVIDER_ATOMS, "Block"):
        assert f"unity:{atom}" not in baseline["missing_lowerers"]
    remaining = [key for key, debt in baseline["missing_lowerers"].items()
                 if debt["next_slice"] == "S6"]
    assert len(remaining) == 15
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


def _findings(check) -> list[dict]:
    # The input micro's InputAction members need the Input System package
    # (unverified per R0, not findings). Everything R4 emits must bind cleanly.
    return [error for error in check.errors
            if not (error["path"].startswith("Assets/Micros/input/")
                    and error["code"] in {"CS0246", "CS0234"})]


def _compile_controller(tmp_path: Path, variant: str, input_reader_sources: dict[str, str],
                        atoms: list[dict], **schema_args) -> list[dict]:
    from tests.test_reload_provider import _compile

    _, scripts = _write(tmp_path, variant, **schema_args)
    sources = {f"Assets/Micros/controller/Scripts/{path.name}": path.read_text(encoding="utf-8")
               for path in sorted(scripts.glob("*.cs"))}
    sources.update(input_reader_sources)
    if variant == "climbing":
        sources["Assets/Scripts/IClimbingState.cs"] = UnityProjectGenerator(
            "templates/unity")._render("scripts/IClimbingState.cs.j2", {})
    sources["Assets/Scripts/WeaponAtomProbe.cs"] = _probe(atoms)
    return _findings(_compile(sources))


@pytest.mark.parametrize("variant", BLOCK_VARIANTS)
def test_each_block_only_variant_and_the_block_atom_compile_against_real_unity(
        tmp_path, variant, input_reader_sources):
    """Regression for main's CS0103: a block-only controller read dodge's
    _isDodging."""
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "Block", "args": {"duration": 0.5}},
         {"atom": "Block", "args": {"duration": float("nan")}}])
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["fighting", "2d_fighting"])
def test_a_blocker_that_dodges_compiles_against_real_unity(tmp_path, variant,
                                                           input_reader_sources):
    findings = _compile_controller(tmp_path, variant, input_reader_sources,
                                   [{"atom": "Block", "args": {}}],
                                   abilities=["block", "dodge"])
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["third_person", "2d_fighting"])
def test_every_provider_ability_together_compiles_against_real_unity(
        tmp_path, variant, input_reader_sources):
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "Block", "args": {}}, {"atom": "SecondaryAttack", "args": {}},
         {"atom": "PrimaryAttack", "args": {}}, {"atom": "MeleeAttack", "args": {}},
         {"atom": "ThrowGrenade", "args": {}}, {"atom": "Shoot", "args": {}}],
        abilities=["shoot", "throw_grenade", "melee_attack", "primary_attack",
                   "secondary_attack", "block", "dodge"])
    assert findings == [], (variant, findings)


def test_contract_only_block_atom_compiles_against_real_unity():
    from tests.test_reload_provider import _compile

    _, files = _generate(_schema(atoms=[_block()]), [_unit("pointer")])
    check = _compile({
        "Assets/Scripts/GameSequencer.cs": files["BindProof/Assets/Scripts/GameSequencer.cs"],
        "Assets/Scripts/BlockProvider.cs": files[CONTRACT_PATH],
    })
    assert check.accepted, check.errors


def test_authored_code_still_reads_the_flag_and_cannot_write_it(tmp_path, input_reader_sources):
    """The Step 3 prompt advertised _isBlocking, so saved schemas may read it:
    a read still compiles. A write is CS0200, so the gate stays the one place
    that raises the guard."""
    atoms = [{"atom": "Block", "args": {}}]
    reads = _compile_controller(tmp_path / "reads", "fighting", input_reader_sources, atoms,
                                update_extra='if (_isBlocking) Debug.Log("guarded");')
    assert reads == []
    writes = _compile_controller(tmp_path / "writes", "fighting", input_reader_sources, atoms,
                                 update_extra="_isBlocking = true;")
    assert [error["code"] for error in writes] == ["CS0200"]


def test_the_guard_bridge_compiles_against_real_unity(tmp_path, input_reader_sources):
    """The blocker, the Health it guards and the GameContext that wires them,
    exactly as composed."""
    from tests.test_reload_provider import _compile

    micros = _compose(tmp_path, [BLOCKER, PLAYER_HEALTH, ENEMY_HEALTH])
    sources = dict(input_reader_sources)
    for kind in ("controller", "health", "context"):
        for path in sorted((micros / kind / "Scripts").glob("*.cs")):
            sources[f"Assets/Micros/{kind}/Scripts/{path.name}"] = path.read_text(encoding="utf-8")
    assert "Assets/Micros/context/Scripts/GameContext.cs" in sources
    assert _findings(_compile(sources)) == []


# ── the Editor acceptance covers every block variant ──────────────────────────

def test_play_mode_acceptance_names_every_block_variant():
    """The hand-written Play Mode test, the acceptance generator and this
    suite's variant split must name the same blockers, so the advancing Editor
    proof cannot silently skip a variant."""
    from tools.generate_firing_provider_acceptance import (
        BLOCK_ENTITY,
        BLOCK_ENTITY_ATOMS,
        BLOCK_OPTIONS,
        BLOCK_SECONDS,
        GUARD_DODGER,
        GUARD_DODGER_OPTIONS,
        GUARD_HEALTH,
        block_blocker_name,
        block_variants,
        secondary_variants,
    )

    assert block_variants() == BLOCK_VARIANTS
    blockers = [block_blocker_name(variant) for variant in BLOCK_VARIANTS]
    assert len(set(blockers)) == len(blockers)
    # The block alone: no attack, and no dodge, which main's block line read.
    assert BLOCK_OPTIONS["abilities"] == ["block"]
    assert GUARD_DODGER_OPTIONS["abilities"] == ["block", "dodge"]
    assert (GUARD_HEALTH.kind, GUARD_HEALTH.target) == ("health", "player")
    assert BLOCK_ENTITY == "Rampart"
    assert [atom.atom for atom in BLOCK_ENTITY_ATOMS] == ["Block", "Despawn"]
    assert BLOCK_ENTITY_ATOMS[0].args == {"duration": BLOCK_SECONDS}
    assert BLOCK_ENTITY_ATOMS[-1].args == {"entity": "self"}
    # The other-contract refusal spawns the first variant's kicker.
    assert secondary_variants()[0] == BLOCK_VARIANTS[0]

    test = (REPO_ROOT / "tests/unity_firing_provider/BlockProviderPlayModeTests.cs"
            ).read_text(encoding="utf-8")
    listed = re.search(r"string\[\] Blockers =\s*\{(.*?)\};", test, re.S)
    assert listed is not None
    assert re.findall(r'"(\w+)"', listed.group(1)) == blockers
    assert "host.AddComponent<RampartBehavior>();" in test
    assert f'SpawnPlayer("{GUARD_DODGER}")' in test
    assert test.count("[UnityTest]") == 3
    # The numbers the test asserts are the schemas' and the generator's.
    defaults = ControllerSchema(name="Defaults")
    assert f"Guard = {defaults.block_reduction:g}f;" in test
    assert f"BlockSeconds = {BLOCK_SECONDS:g}f;" in test
    health_defaults = HealthPipeline(CONFIG).default_fix(
        HealthPipeline.schema_cls(name="GuardHealth", **GUARD_HEALTH.options), "simple")
    assert f"FullHealth = {health_defaults.max_health:g}f;" in test
    assert health_defaults.invuln_time == 0.0
    runner = (REPO_ROOT / "tools/run_firing_provider_acceptance.ps1").read_text(encoding="utf-8")
    assert '"BlockProviderPlayModeTests.cs"' in runner
    test_filter = re.search(r'"-testFilter",\s*"([^"]+)"', runner)
    assert test_filter is not None
    assert "BlockProviderPlayModeTests" in test_filter.group(1).split(";")
    assert "BLOCK_PROVIDER_VARIANT_PASS blocker=$blocker " in runner
    assert '"BLOCK_PROVIDER_NO_PROVIDER_PASS", "BLOCK_PROVIDER_DODGING_PASS"' in runner
    assert "$blockBlockers.Count + 2" in runner
