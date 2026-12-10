"""R4 (S6): the Dodge atom and the dodge input share one dodge gate.

The eighth S6 behavior and the seventh contract: the dodge lives in the dodge
section, so a controller with that ability implements IDodgeProvider
(src/dodge_provider.py). Before R4 the Q key started a routine that set
`_isInvincible` and nothing read it: no Health asked, so a dodge refused no
hit. A dodge-only aircraft also did not compile: the routine moved a
CharacterController and read move input the aircraft does not declare
(CS0103, proven against main's templates with Roslyn: 1 of 12 variants). The
public gate now owns the dodge's cooldown, window and i-frames, and the
i-frames reach damage: Health reads them through `ReadInvincible`, which
GameContext points at the dodge provider on the same object.

Dash shares the dodge's key and state but is not migrated here: a controller
with dash and no dodge keeps the pre-R4 dash and implements no contract.

Every schema and controller below is engineer-authored test data, never
Pipeline LLM output. Coverage is per controller variant: each variant whose
controller implements IDodgeProvider renders the TryDodge gate, is checked
structurally and is compiled with Roslyn against the real Unity reference
assemblies (`component_api.unity_editor`); each variant that does not is shown
to emit no gate and to leave a Dodge atom with no implementer (a build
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
    dodge_provider,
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
CONTRACT_PATH = f"BindProof/Assets/Scripts/{dodge_provider.SCRIPT}"
OTHER_MODULES = (firing_provider, grenade_provider, melee_provider, primary_attack_provider,
                 secondary_attack_provider, block_provider)
OTHER_CONTRACT_PATHS = [f"BindProof/Assets/Scripts/{module.SCRIPT}" for module in OTHER_MODULES]
OTHER_CONTRACTS = tuple(module.CONTRACT for module in OTHER_MODULES)
ABILITIES = ["dodge"]
CONFIG = {
    "lm_studio":      {"base_url": "http://localhost:1234/v1", "model": "test"},
    "unity_pipeline": {
        "unity_output_dir":  str(REPO_ROOT / "output" / "unity"),
        "unity_template_dir": str(REPO_ROOT / "templates" / "unity"),
    },
}
GATE = "public DodgeResult TryDodge()"
ROUTINE = "private IEnumerator DodgeRoutine()"
INPUT_LINE = "if (dodgeDown) TryDodge();"
DODGING_LINE = "if (_isDodging) return DodgeResult.Dodging;"
COOLING_LINE = "if (Time.time < _lastDodgeTime + dashCooldown) return DodgeResult.CoolingDown;"
WINDOW_LINE = "_dodgeUntil      = Time.time + Mathf.Max(dashDuration, dashIFrames);"
I_FRAMES_LINE = "_invincibleUntil = Time.time + dashIFrames;"
DODGING_VIEW = "private bool  _isDodging => Time.time < _dodgeUntil;"
INVINCIBLE_VIEW = "private bool  _isInvincible => Time.time < _invincibleUntil;"
REFUSE_LINE = "if (ReadInvincible?.Invoke() == true) return;"
HEALTH_TEMPLATE = "templates/unity/micro/health/Health.cs.j2"
MOVE_CC = "if (_cc != null) _cc.Move(dir * dashForce * Time.deltaTime);"
MOVE_2D = ("if (_rb != null) _rb.MovePosition(_rb.position + dir2 * dashForce * "
           "Time.fixedDeltaTime);")
JINK_RB = ("if (_rb != null) _rb.linearVelocity += dir * (dashForce - "
           "Vector3.Dot(_rb.linearVelocity, dir));")
UNJINK_RB = ("if (_rb != null) _rb.linearVelocity += dir * (before - "
             "Vector3.Dot(_rb.linearVelocity, dir));")
PHYSICS_STEP = ("var step = new WaitForFixedUpdate();", "yield return step;",
                "elapsed += Time.fixedDeltaTime;")
# The R4 queue after Dodge: still registered with no lowerer.
STILL_DESCRIPTIVE = ("Dash", "Grab", "Interact", "UseItem")
OTHER_PROVIDER_ATOMS = ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade", "MeleeAttack",
                        "PrimaryAttack", "SecondaryAttack", "Block")


def _schema_for(variant: str, abilities: list[str] | None = None,
                input_backend: str = "legacy", **fields) -> ControllerSchema:
    pipeline = ControllerPipeline(CONFIG)
    schema = ControllerSchema(
        name="Dodger", variant=variant, input_backend=input_backend,
        abilities=list(ABILITIES if abilities is None else abilities), **fields)
    return pipeline.default_fix(schema, variant)


# Variants whose rendered controller implements the dodge provider, read
# through the same predicate the controller micro and the atom bindings use.
DODGE_VARIANTS = [v for v in VARIANTS
                  if provides_contract(provider_contracts.DODGE, _schema_for(v).abilities, v)]
NON_DODGE_VARIANTS = [v for v in VARIANTS if v not in DODGE_VARIANTS]


def test_the_variant_split_is_the_reviewed_one():
    """The same split as every other provider: vehicles prune dodge, pointer
    prunes it too, and multi_mode renders another template."""
    assert DODGE_VARIANTS == MELEE_VARIANTS == [
        "first_person", "third_person", "top_down",
        "2d_platformer", "2d_topdown", "2d_fighting", "platformer_2_5d",
        "flying", "swimming", "climbing", "aircraft", "fighting",
    ]
    assert NON_DODGE_VARIANTS == [
        "vehicle_car", "vehicle_bike", "vehicle_hover", "pointer", "multi_mode",
    ]


def _write(tmp_path: Path, variant: str, **schema_args) -> tuple[ControllerSchema, Path]:
    schema = _schema_for(variant, **schema_args)
    ControllerPipeline(CONFIG).write_files(schema, variant, tmp_path)
    return schema, tmp_path / "Scripts"


def _controller(tmp_path: Path, variant: str = "fighting", **schema_args) -> str:
    _, scripts = _write(tmp_path, variant, **schema_args)
    return (scripts / "Dodger.cs").read_text(encoding="utf-8")


def _declaration(controller: str) -> str:
    return next(line for line in controller.splitlines()
                if line.startswith("public class Dodger"))


def _routine_calls(source: str) -> list[str]:
    return [line for line in source.splitlines()
            if "DodgeRoutine()" in line and not line.lstrip().startswith(("//", "///"))
            and "IEnumerator DodgeRoutine()" not in line]


def _writes(source: str, field: str) -> list[str]:
    return [line.strip() for line in source.splitlines()
            if re.search(rf"\b{field}\s*=[^=>]", line)]


# ── the controller's one dodge gate, per variant ──────────────────────────────

@pytest.mark.parametrize("variant", DODGE_VARIANTS)
def test_dodge_input_and_dodge_atom_reach_one_gate(tmp_path, variant):
    _, scripts = _write(tmp_path, variant)
    controller = (scripts / "Dodger.cs").read_text(encoding="utf-8")

    declaration = _declaration(controller)
    assert "IDodgeProvider" in declaration
    # A dodge-only controller carries no attack or guard and implements no
    # other contract.
    for other in OTHER_CONTRACTS:
        assert other not in declaration
    for module in OTHER_MODULES:
        assert not (scripts / module.SCRIPT).exists()
    # The key asks the gate; it no longer checks a countdown and starts the
    # routine itself.
    assert controller.count(INPUT_LINE) == 1
    assert "_dashCooldownTimer" not in controller
    # Both flags survive only as read-only views of the gate's timestamps:
    # nothing assigns them.
    assert controller.count(DODGING_VIEW) == 1
    assert controller.count(INVINCIBLE_VIEW) == 1
    assert _writes(controller, "_isDodging") == []
    assert _writes(controller, "_isInvincible") == []

    gate = _method(controller, GATE)
    order = [gate.index(token) for token in (
        DODGING_LINE, COOLING_LINE, "_lastDodgeTime   = Time.time;", WINDOW_LINE,
        I_FRAMES_LINE, "StartCoroutine(DodgeRoutine());", "return DodgeResult.Started;")]
    assert order == sorted(order)
    # Only the gate starts the routine, and only the gate writes the dodge.
    calls = _routine_calls(controller)
    assert len(calls) == 1 and calls[0] in gate
    assert _writes(controller, "_lastDodgeTime") == [
        "private float _lastDodgeTime   = float.NegativeInfinity;", "_lastDodgeTime   = Time.time;"]
    assert _writes(controller, "_dodgeUntil") == [
        "private float _dodgeUntil      = float.NegativeInfinity;", WINDOW_LINE]
    assert _writes(controller, "_invincibleUntil") == [
        "private float _invincibleUntil = float.NegativeInfinity;", I_FRAMES_LINE]
    # The routine only moves the body: the window and the i-frames are the
    # gate's, so a stopped routine can never leave the actor invincible.
    routine = _method(controller, ROUTINE)
    for owned in ("_isDodging", "_isInvincible", "WaitForSeconds", "_dodgeUntil",
                  "_invincibleUntil", "_lastDodgeTime"):
        assert owned not in routine
    assert "public bool IsDodging => _isDodging;" in controller
    assert "public bool IsInvincible => _isInvincible;" in controller
    assert controller.count("{") == controller.count("}")

    contract = (scripts / dodge_provider.SCRIPT).read_text(encoding="utf-8")
    assert "public interface IDodgeProvider" in contract
    assert "DodgeResult TryDodge();" in contract
    assert "bool IsDodging { get; }" in contract
    assert "bool IsInvincible { get; }" in contract
    assert "public static DodgeResult DodgePlayer()" in contract
    assert "public static bool PlayerDodging()" in contract
    for result in ("Started", "Dodging", "CoolingDown", "NoProvider"):
        assert f"    {result}," in contract


@pytest.mark.parametrize("variant", DODGE_VARIANTS)
def test_the_dodge_routine_moves_each_variants_own_body(tmp_path, variant):
    """Regression for main's CS0103: the aircraft's routine moved a
    CharacterController and read move input the aircraft does not declare."""
    routine = _method(_controller(tmp_path, variant), ROUTINE)
    if variant.startswith("2d_"):
        expected, absent = MOVE_2D, (MOVE_CC, JINK_RB)
    elif variant == "aircraft":
        expected, absent = JINK_RB, (MOVE_CC, MOVE_2D, "_moveInput")
    else:
        expected, absent = MOVE_CC, (MOVE_2D, JINK_RB)
    assert routine.count(expected) == 1
    for line in absent:
        assert line not in routine
    assert routine.count("while (elapsed < dashDuration)") == 1


@pytest.mark.parametrize("variant", DODGE_VARIANTS)
def test_a_rigidbody_dodge_moves_on_the_physics_step(tmp_path, variant):
    """Regression for the #334 review: a Rigidbody moved once per rendered
    frame keeps only the last MovePosition before each physics step, so above
    the physics rate the dodge covered less ground. Rigidbody variants now
    move once per physics step, by the step's own time; a CharacterController
    still moves per frame."""
    routine = _method(_controller(tmp_path, variant), ROUTINE)
    if variant.startswith("2d_") or variant == "aircraft":
        for token in PHYSICS_STEP:
            assert routine.count(token) == 1, token
        assert "Time.deltaTime" not in routine
        assert "yield return null;" not in routine
        # Each step's move is issued before the step that carries it.
        move = MOVE_2D if variant.startswith("2d_") else JINK_RB
        assert routine.index(move) < routine.index("yield return step;")
    else:
        assert "WaitForFixedUpdate" not in routine
        assert "Time.fixedDeltaTime" not in routine
        assert routine.count("yield return null;") == 1
        assert routine.count("elapsed += Time.deltaTime;") == 1


def test_the_aircraft_dodge_is_a_velocity_on_its_dynamic_body(tmp_path):
    """The aircraft's Rigidbody is dynamic (the controller's Awake never makes
    it kinematic), so its jink is a velocity the solver integrates, not a
    MovePosition, and it is taken back off when the jink ends."""
    controller = _controller(tmp_path, "aircraft")
    assert "isKinematic" not in _method(controller, "private void Awake()")
    routine = _method(controller, ROUTINE)
    assert "MovePosition" not in routine
    assert "float before = _rb != null ? Vector3.Dot(_rb.linearVelocity, dir) : 0f;" in routine
    order = [routine.index(token) for token in (
        "float before =", JINK_RB, "yield return step;", UNJINK_RB)]
    assert order == sorted(order)
    assert routine.count(UNJINK_RB) == 1


def test_the_aircraft_dodge_jinks_toward_its_roll_input(tmp_path):
    controller = _controller(tmp_path, "aircraft")
    assert controller.count("    private float _rollInput;") == 1
    assert _writes(controller, "_rollInput") == ["_rollInput = rollInput;"]
    routine = _method(controller, ROUTINE)
    assert "Vector3 dir = _rollInput < 0f ? -transform.right : transform.right;" in routine


def test_an_aircraft_without_dodge_keeps_no_roll_input(tmp_path):
    controller = _controller(tmp_path, "aircraft", abilities=["block"])
    assert "_rollInput" not in controller
    assert "IDodgeProvider" not in controller


def test_the_window_and_the_i_frames_are_the_serialized_fields(tmp_path):
    """The controller's serialized fields are the only numbers a dodge reads;
    the schema's dodge_* fields fill them."""
    controller = _controller(tmp_path, dodge_force=14.0, dodge_cooldown=0.9, dodge_i_frames=0.3)
    for line in ("[SerializeField] private float dashForce    = 14.00f;",
                 "[SerializeField] private float dashDuration = 0.15f;",
                 "[SerializeField] private float dashCooldown = 0.90f;",
                 "[SerializeField] private float dashIFrames  = 0.30f;"):
        assert line in controller
    gate = _method(controller, GATE)
    assert WINDOW_LINE in gate and I_FRAMES_LINE in gate


def test_dash_without_dodge_keeps_the_pre_r4_dash(tmp_path):
    """Dash is its own step: without dodge it implements no contract and
    keeps its own countdown and routine."""
    schema, scripts = _write(tmp_path, "fighting", abilities=["dash", "primary_attack"])
    assert not provides_contract(provider_contracts.DODGE, schema.abilities, "fighting")
    controller = (scripts / "Dodger.cs").read_text(encoding="utf-8")
    assert "IDodgeProvider" not in controller
    assert "TryDodge" not in controller
    assert not (scripts / dodge_provider.SCRIPT).exists()
    assert "    private bool  _isDodging;" in controller
    assert "    private bool  _isInvincible;" in controller
    assert ("if (dodgeDown && _dashCooldownTimer <= 0f && !_isDodging) "
            "StartCoroutine(DashRoutine());") in controller


def test_dodge_with_dash_renders_only_the_gate(tmp_path):
    controller = _controller(tmp_path, abilities=["dodge", "dash"])
    assert "IDodgeProvider" in _declaration(controller)
    assert controller.count(INPUT_LINE) == 1
    assert "DashRoutine" not in controller
    assert "_dashCooldownTimer" not in controller


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_both_input_backends_dodge_through_the_gate(tmp_path, input_backend):
    controller = _controller(tmp_path, input_backend=input_backend)
    reads = {"legacy": "bool dodgeDown = Input.GetKeyDown(KeyCode.Q);",
             "input_system": "bool dodgeDown = kb != null && kb.qKey.wasPressedThisFrame;"}
    assert reads[input_backend] in controller
    assert controller.count(INPUT_LINE) == 1


def test_the_reserved_field_names_cover_the_dodge_section():
    """Main reserved dodgeforce/dodgecooldown/dodgeiframes, names nothing
    declares; the serialized fields are dash*."""
    reserved = ControllerPipeline._RESERVED_FIELD_NAMES
    for name in ("dashforce", "dashduration", "dashcooldown", "dashiframes", "_dashcooldowntimer",
                 "_isdodging", "_isinvincible", "trydodge", "dodgeroutine", "_lastdodgetime",
                 "_dodgeuntil", "_invincibleuntil", "isdodging", "isinvincible", "_rollinput"):
        assert name in reserved
    assert "readinvincible" in HealthPipeline._RESERVED_FIELD_NAMES


def test_the_step_3_prompt_says_the_flags_are_read_only():
    """The schema prompt tells the Pipeline LLM which fighting fields its
    extra_* bodies may reference. It still names _isDodging and _isInvincible,
    which now only read the gate's timestamps, and says so."""
    assert "_isDodging (read-only: whether a dodge is under way)" in SCHEMA_PROMPT
    assert "_isInvincible (read-only: whether the dodge's i-frames are running)" in SCHEMA_PROMPT


@pytest.mark.parametrize("authored", [
    "if (_isDodging) Debug.Log(\"evading\");",
    "if (comboReady) TryDodge();",
    "if (Time.time < _invincibleUntil) Debug.Log(\"safe\");",
    "if (Time.time > _lastDodgeTime + 2f) Debug.Log(\"rested\");",
    "if (Time.time < _dodgeUntil) Debug.Log(\"moving\");",
])
def test_authored_code_naming_the_dodge_restores_its_ability(authored):
    schema = _schema_for("fighting", abilities=["jump"], update_extra=authored)
    assert "dodge" in schema.abilities


@pytest.mark.parametrize("variant", NON_DODGE_VARIANTS)
def test_variants_without_a_dodge_controller_emit_no_gate(tmp_path, variant):
    schema, scripts = _write(tmp_path, variant)
    assert not provides_contract(provider_contracts.DODGE, schema.abilities, variant)
    controller = (scripts / "Dodger.cs").read_text(encoding="utf-8")
    assert "TryDodge" not in controller
    assert "IDodgeProvider" not in controller
    assert not (scripts / dodge_provider.SCRIPT).exists()
    assert ("dodge" not in schema.abilities
            or controller_template(variant) != "Controller.cs.j2")


# ── the i-frames reach damage: Health and the GameContext bridge ──────────────

def test_health_refuses_a_hit_during_i_frames_before_anything_else_sees_it():
    template = (REPO_ROOT / HEALTH_TEMPLATE).read_text(encoding="utf-8")
    assert template.count("    public System.Func<bool> ReadInvincible;") == 1
    body = template[template.index("public void TakeDamage(float amount)"):]
    order = [body.index(token) for token in (
        REFUSE_LINE,
        'amount /= Mathf.Max(0.01f, 1f + (ReadStat?.Invoke("armor") ?? 0f));',
        "amount *= 1f - Mathf.Clamp01(ReadGuard?.Invoke() ?? 0f);",
        "if (Time.time - _lastHit < invulnTime) return;",
        "_lastHit = Time.time;")]
    assert order == sorted(order)


def _compose(tmp_path: Path, subsystems: list[Subsystem]) -> Path:
    MicroComposer("DodgeProof").compose(subsystems, tmp_path / "Assets")
    return tmp_path / "Assets" / "Micros"


def _context(micros: Path) -> str:
    return (micros / "context" / "Scripts" / "GameContext.cs").read_text(encoding="utf-8")


DODGER = Subsystem(kind="controller", variant="fighting", target="player", name="Fighter",
                   options={"input_backend": "legacy", "abilities": ["dodge"]})
PLAYER_HEALTH = Subsystem(kind="health", variant="simple", target="player",
                          name="FighterHealth", options={"invuln_time": 0.0})
ENEMY_HEALTH = Subsystem(kind="health", variant="armor", target="enemy", name="EnemyHealth")


def _bridge(health_class: str) -> str:
    return (f"foreach (var __evader in FindObjectsByType<{health_class}>"
            "(FindObjectsInactive.Include, FindObjectsSortMode.None))")


def test_game_context_wires_the_i_frames_to_the_health_on_the_dodgers_target(tmp_path):
    micros = _compose(tmp_path, [DODGER, PLAYER_HEALTH, ENEMY_HEALTH])
    context = _context(micros)
    assert "// Dodge i-frames -> FighterHealth.ReadInvincible (micro -> micro, per actor)" in context
    assert context.count(_bridge("FighterHealth")) == 1
    assert "var __dodge = __evader.GetComponent<IDodgeProvider>();" in context
    assert "if (__dodge != null) __evader.ReadInvincible = () => __dodge.IsInvincible;" in context
    # Paired per object, never through Get<T>()'s first match; the enemy's
    # Health shares no target with a dodger, so nothing wires it.
    assert "Get<Fighter>" not in context
    assert _bridge("EnemyHealth") not in context
    # A dodger is no blocker: no guard bridge.
    assert "Block guard" not in context
    health = (micros / "health" / "Scripts" / "FighterHealth.cs").read_text(encoding="utf-8")
    assert REFUSE_LINE in health


@pytest.mark.parametrize("abilities", [["block"], ["dash", "primary_attack"]])
def test_no_dodger_means_no_i_frames_bridge(tmp_path, abilities):
    """A blocker is not a dodger, and neither is a dash controller: dash
    implements no contract yet."""
    other = Subsystem(kind="controller", variant="fighting", target="player", name="Fighter",
                      options={"input_backend": "legacy", "abilities": abilities})
    context = _context(_compose(tmp_path, [other, PLAYER_HEALTH]))
    assert "Dodge i-frames" not in context
    assert "IDodgeProvider" not in context


def test_a_dodger_with_no_health_on_its_target_is_reported(tmp_path, capsys):
    context = _context(_compose(tmp_path, [DODGER, ENEMY_HEALTH]))
    assert "Dodge i-frames" not in context
    out = " ".join(capsys.readouterr().out.split())
    assert ("[compose.dodge] Fighter dodges on target 'player', but no Health is composed "
            "there, so its i-frames refuse nothing. Remedy: compose a health micro on "
            "target 'player'.") in out


def test_a_dodger_that_blocks_gets_both_bridges(tmp_path):
    both = Subsystem(kind="controller", variant="fighting", target="player", name="Fighter",
                     options={"input_backend": "legacy", "abilities": ["block", "dodge"]})
    context = _context(_compose(tmp_path, [both, PLAYER_HEALTH]))
    assert "// Block guard -> FighterHealth.ReadGuard (micro -> micro, per actor)" in context
    assert "// Dodge i-frames -> FighterHealth.ReadInvincible (micro -> micro, per actor)" in context


# ── the provider contract registry ────────────────────────────────────────────

def test_dodge_routes_through_its_own_contract():
    assert provider_contracts.CONTRACTS[-1] is provider_contracts.DODGE
    assert provider_contracts.contract_for_atom("Dodge") is provider_contracts.DODGE
    assert provider_contracts.contract_for_atom("Block") is provider_contracts.BLOCK
    for atom in STILL_DESCRIPTIVE:
        assert provider_contracts.contract_for_atom(atom) is None
    dodge = provider_contracts.DODGE
    assert (dodge.contract, dodge.host, dodge.host_target, dodge.ability) == (
        "IDodgeProvider", "Player", "player", "dodge")
    assert dodge.atom_calls == {"Dodge": "DodgeProviders.DodgePlayer()"}
    assert dodge.atom_gates == {"Dodge": "TryDodge"}
    assert dodge.mode == "shared_dodge_provider"
    assert (dodge.template, dodge.project_template, dodge.script) == (
        "DodgeProvider.cs.j2", "micro/controller/DodgeProvider.cs.j2", "DodgeProvider.cs")


def test_a_dodge_twin_is_refused_at_import(monkeypatch):
    twin = provider_contracts.DODGE._replace(contract="ITwinProvider")
    monkeypatch.setattr(provider_contracts, "CONTRACTS", (*provider_contracts.CONTRACTS, twin))
    with pytest.raises(ValueError, match=r"duplicate atom \['Dodge'\]"):
        provider_contracts._check_unique()


def test_the_contract_names_module_imports_nothing():
    source = (REPO_ROOT / "src/dodge_provider.py").read_text(encoding="utf-8")
    imports = [line for line in source.splitlines()
               if line.startswith(("import ", "from ")) and "__future__" not in line]
    assert imports == []


# ── the Dodge lowerer and its typed binding ───────────────────────────────────

def _dodge(**args) -> AtomInvocation:
    return AtomInvocation(atom="Dodge", args=args)


def test_dodge_lowers_to_the_one_resolver_and_names_every_refusal():
    snippet = unity_atom_snippet("Dodge", {})
    assert snippet.splitlines() == [
        "var _dodge = DodgeProviders.DodgePlayer();",
        "if (_dodge == DodgeResult.Started)",
        "    yield return new WaitWhile(DodgeProviders.PlayerDodging);",
        "else if (_dodge == DodgeResult.NoProvider)",
        '    Debug.LogError("[atom.Dodge] no IDodgeProvider on the Player: '
        'compose a controller with the dodge ability");',
        "else",
        '    Debug.LogWarning("[atom.Dodge] the dodge provider refused the dodge: " + _dodge);',
    ]
    # It owns no dodge state of its own.
    for owned in ("dashForce", "dashCooldown", "dashIFrames", "_isDodging", "_isInvincible",
                  "ReadInvincible", "TakeDamage", "WaitForSeconds"):
        assert owned not in snippet
    for alias in ("dodge", "evade", "sidestep", "roll_evade"):
        assert get_atom(alias).name == "Dodge"
    definition = get_atom("Dodge")
    assert definition.params == []
    assert definition.duration == "until_complete"
    assert definition.engines == ["unity"]
    assert unity._SNIPPETS["Dodge"] is unity._dodge


def test_two_dodges_in_one_sequence_do_not_redeclare_the_result():
    body = unity_coroutine_body([{"atom": "Dodge", "args": {}}, {"atom": "Dodge", "args": {}}])
    assert body.count("{\n    var _dodge =") == 2


def test_dodge_binding_records_its_runtime_provider():
    implemented = bind_atom(0, _dodge(), {dodge_provider.CONTRACT: "Dodger"})
    assert implemented.status == "lowered"
    assert implemented.provider == "src/atoms/backends/unity.py:_dodge"
    assert implemented.host_members == []
    assert implemented.destroys_host is False
    assert implemented.ignored_args == []
    assert implemented.runtime_provider is not None
    assert implemented.runtime_provider.model_dump() == {
        "contract": "IDodgeProvider", "host": "Player", "implementer": "Dodger"}
    for other in OTHER_CONTRACTS:
        binding = bind_atom(0, _dodge(), {other: "Other"})
        assert binding.runtime_provider is not None
        assert binding.runtime_provider.implementer is None


@pytest.mark.parametrize("param,value", [
    ("force", 20.0), ("duration", 0.5), ("cooldown", 0.1), ("i_frames", 1.0)])
def test_each_retired_param_is_reported_not_honoured(param, value):
    """The controller's serialized fields own the dodge's numbers; a saved
    schema's per-atom value is named, never honoured or rewritten."""
    binding = bind_atom(0, _dodge(**{param: value}))
    assert binding.ignored_args == [param]
    assert unity_atom_snippet("Dodge", {param: value}) == unity_atom_snippet("Dodge", {})


def test_retired_params_are_named_in_the_build_warnings():
    generator, _ = _generate(_schema(atoms=[_dodge(force=20.0, cooldown=0.1)]))
    assert any("atoms[0] 'Dodge' declares no parameters, so arg(s) cooldown, force change "
               "nothing" in warning for warning in generator.last_atom_binding_report.warnings)


def test_dash_is_still_descriptive():
    assert "Dash" not in unity._SNIPPETS
    assert bind_atom(0, AtomInvocation(atom="Dash")).status == "descriptive"


# ── generation, per variant ───────────────────────────────────────────────────

def _schema(**overrides) -> UnitySchema:
    fields = dict(project_name="BindProof", game_type="3D", platform="PC",
                  render_pipeline="URP", scenes=["MainMenu", "Main"])
    fields.update(overrides)
    return UnitySchema(**fields)


def _unit(variant: str, target: str = "player",
          abilities: list[str] | None = None) -> ComposedUnit:
    return ComposedUnit(kind="controller", variant=variant, class_name="Dodger",
                        guid=_make_guid("BindProof/Micros/controller/Dodger"),
                        target=target,
                        abilities=_schema_for(variant, abilities=abilities).abilities)


def _generate(schema: UnitySchema, units: list[ComposedUnit] | None = None
              ) -> tuple[UnityProjectGenerator, dict[str, str]]:
    generator = UnityProjectGenerator("templates/unity")
    return generator, generator.generate(schema, {}, composed_units=units)


def _binding(generator: UnityProjectGenerator, source: str = "atoms"):
    route = generator.last_atom_bindings.route(source)
    assert route is not None
    return next(binding for binding in route.atoms if binding.atom == "Dodge")


@pytest.mark.parametrize("variant", DODGE_VARIANTS)
def test_dodge_binds_to_every_dodge_variant(variant):
    assert contract_implementers_for([_unit(variant)]) == {dodge_provider.CONTRACT: "Dodger"}
    generator, files = _generate(_schema(atoms=[_dodge()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Dodger"
    assert dodge_provider.DODGE_CALL in files["BindProof/Assets/Scripts/GameSequencer.cs"]
    assert CONTRACT_PATH not in files
    assert not any("IDodgeProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


@pytest.mark.parametrize("variant", NON_DODGE_VARIANTS)
def test_dodge_without_a_dodge_variant_compiles_against_the_contract_and_warns(variant):
    assert contract_implementers_for([_unit(variant)]) == {}
    generator, files = _generate(_schema(atoms=[_dodge()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    assert CONTRACT_PATH in files and f"{CONTRACT_PATH}.meta" in files
    for other in OTHER_CONTRACT_PATHS:
        assert other not in files
    warnings = generator.last_atom_binding_report.warnings
    assert any("atoms[0] 'Dodge' resolves IDodgeProvider on the Player at runtime, but no "
               "composed class implements IDodgeProvider" in warning
               and dodge_provider.REMEDY in warning for warning in warnings)


@pytest.mark.parametrize("abilities,implements", [
    (["shoot"], firing_provider.CONTRACT),
    (["throw_grenade"], grenade_provider.CONTRACT),
    (["melee_attack"], melee_provider.CONTRACT),
    (["primary_attack"], primary_attack_provider.CONTRACT),
    (["secondary_attack"], secondary_attack_provider.CONTRACT),
    (["block"], block_provider.CONTRACT),
])
def test_another_contracts_controller_is_not_the_dodge_implementer(abilities, implements):
    other = _unit("first_person", abilities=abilities)
    assert contract_implementers_for([other]) == {implements: "Dodger"}
    generator, files = _generate(_schema(atoms=[_dodge()]), [other])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files
    for path in OTHER_CONTRACT_PATHS:
        assert path not in files


def test_a_dash_controller_is_not_the_dodge_implementer():
    dasher = _unit("fighting", abilities=["dash", "primary_attack"])
    assert dodge_provider.CONTRACT not in contract_implementers_for([dasher])
    generator, files = _generate(_schema(atoms=[_dodge()]), [dasher])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files


def test_one_controller_with_every_ability_implements_every_contract():
    every = _unit("third_person",
                  abilities=["shoot", "throw_grenade", "melee_attack", "primary_attack",
                             "secondary_attack", "block", "dodge"])
    assert contract_implementers_for([every]) == {
        module.CONTRACT: "Dodger" for module in (*OTHER_MODULES, dodge_provider)}
    _, files = _generate(_schema(atoms=[_dodge(), AtomInvocation(atom="Block"),
                                        AtomInvocation(atom="Reload")]), [every])
    for path in (CONTRACT_PATH, *OTHER_CONTRACT_PATHS):
        assert path not in files


def test_a_dodge_controller_off_the_player_is_not_the_implementer():
    off_player = _unit("fighting", target="systems")
    assert contract_implementers_for([off_player]) == {}
    generator, files = _generate(_schema(atoms=[_dodge()]), [off_player])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH not in files


def test_dodge_in_an_entity_route_resolves_the_same_provider():
    entity = EntitySpec(name="Feint", kind="prop", count=1, atoms=[_dodge()])
    generator, files = _generate(_schema(entities=[entity]), [_unit("fighting")])
    binding = _binding(generator, "entities[Feint].atoms")
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Dodger"
    behavior = files["BindProof/Assets/Scripts/FeintBehavior.cs"]
    assert "DodgeProviders.DodgePlayer()" in behavior
    assert "yield return new WaitWhile(DodgeProviders.PlayerDodging);" in behavior


def test_replaying_a_dodge_schema_twice_reproduces_the_record():
    first = _schema(atoms=[_dodge(), _dodge(force=3.0)])
    _generate(first, [_unit("fighting")])
    saved = json.loads(first.model_dump_json())
    for _ in range(2):
        replayed = UnitySchema.model_validate(saved)
        generator, _ = _generate(replayed, [_unit("fighting")])
        assert any("replayed identically" in note
                   for note in generator.last_atom_binding_report.notes)
        assert replayed.meta[BINDINGS_KEY] == saved["meta"][BINDINGS_KEY]


def test_a_saved_descriptive_dodge_record_drifts_once_and_is_restamped():
    """A record stamped before R4 lowered Dodge named it descriptive."""
    schema = _schema(atoms=[_dodge()])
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
    assert restamped["runtime_provider"]["contract"] == "IDodgeProvider"


# ── the ownership audit route ─────────────────────────────────────────────────

def _row(report: dict, descriptor: str) -> dict:
    return next(row for row in report["representative_connections"]
                if row["descriptor"] == descriptor)


def test_dodge_is_owned_by_the_one_dodge_provider():
    from src.atoms.ownership_audit import CONNECTED_AND_OWNED, _source_ref, build_report

    row = _row(build_report(), "unity:AtomDef:Dodge")
    assert row["classification"] == CONNECTED_AND_OWNED
    assert row["mode"] == "shared_dodge_provider"
    assert row["provider"] == _source_ref(unity._SNIPPETS["Dodge"])
    assert row["owner_candidates"] == ["ControllerPipeline"]
    assert row["generated_host"] == "Player"
    assert ("DodgeProviders.DodgePlayer() -> Player IDodgeProvider.TryDodge"
            in row["lifecycle_seam"])
    assert "dodge input" in row["lifecycle_seam"]
    # The seam reaches damage, not just the flag.
    assert any(ref.startswith(HEALTH_TEMPLATE) for ref in row["provenance"])
    assert any(ref.startswith("src/unity_compose.py") for ref in row["provenance"])
    assert row["next_slice"] is None
    assert row["template_owner_preserved"] == "ControllerPipeline"


def test_a_dodge_lowerer_that_bypasses_the_provider_loses_its_seam(monkeypatch):
    from src.atoms.ownership_audit import CONNECTED_BUT_NOT_ATTACHED, build_report, validate_report

    monkeypatch.setitem(unity._SNIPPETS, "Dodge", lambda _args: 'SendMessage("TryDodge");')
    reopened = build_report()
    row = _row(reopened, "unity:AtomDef:Dodge")
    assert row["classification"] == CONNECTED_BUT_NOT_ATTACHED
    assert "does not call DodgeProviders.DodgePlayer()" in row["missing_seam"]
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
            for atom in ("Dodge", *OTHER_PROVIDER_ATOMS)}


def _only_dodge_lost(seams: dict, token: str) -> None:
    gap = seams["Dodge"][1]
    assert gap is not None and f"lacks {token!r}" in gap
    for atom in OTHER_PROVIDER_ATOMS:
        assert seams[atom][1] is None, atom


def test_an_input_that_dodges_past_the_gate_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 shape: the key starts the routine itself."""
    from src.atoms.ownership_audit import _CONTROLLER_TEMPLATE

    seams = _mutated_seams(tmp_path, monkeypatch, _CONTROLLER_TEMPLATE,
                           f"        {INPUT_LINE}\n",
                           "        if (dodgeDown) StartCoroutine(DodgeRoutine());\n")
    _only_dodge_lost(seams, INPUT_LINE)
    assert ("reaches DodgeRoutine() from 2 call sites; only TryDodge() may"
            in seams["Dodge"][1])


def test_a_gate_without_its_cooldown_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms.ownership_audit import _CONTROLLER_TEMPLATE

    seams = _mutated_seams(tmp_path, monkeypatch, _CONTROLLER_TEMPLATE,
                           f"        {COOLING_LINE}\n", "")
    _only_dodge_lost(seams, COOLING_LINE)


def test_a_writable_invincibility_flag_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 shape: a field any code may set, not the gate's window."""
    from src.atoms.ownership_audit import _CONTROLLER_TEMPLATE

    seams = _mutated_seams(tmp_path, monkeypatch, _CONTROLLER_TEMPLATE,
                           f"    {INVINCIBLE_VIEW}\n", "    private bool  _isInvincible;\n")
    _only_dodge_lost(seams, INVINCIBLE_VIEW)


def test_a_health_that_ignores_the_i_frames_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 shape: the i-frames run and nothing on the damage path
    reads them."""
    seams = _mutated_seams(tmp_path, monkeypatch, HEALTH_TEMPLATE, f"        {REFUSE_LINE}\n", "")
    _only_dodge_lost(seams, REFUSE_LINE)


def test_a_compose_that_wires_no_i_frames_loses_the_seam(tmp_path, monkeypatch):
    token = "__evader.GetComponent<{dodge_provider.CONTRACT}>()"
    seams = _mutated_seams(tmp_path, monkeypatch, "src/unity_compose.py",
                           token, "__evader.GetComponent<GameContext>()")
    _only_dodge_lost(seams, token)


def test_report_rows_are_derived_not_copied():
    from src.atoms.ownership_audit import build_report

    report = build_report()
    shoot = copy.deepcopy(_row(report, "unity:AtomDef:Shoot"))
    dodge = copy.deepcopy(_row(report, "unity:AtomDef:Dodge"))
    for row in (shoot, dodge):
        for key in ("descriptor", "provider", "lifecycle_seam", "diagnostic", "provenance",
                    "mode"):
            row.pop(key)
    assert shoot == dodge


def test_the_committed_inventories_carry_the_dodge_route():
    inventory = json.loads((REPO_ROOT / "docs/mechanic_ownership_inventory.json")
                           .read_text(encoding="utf-8"))
    row = _row(inventory, "unity:AtomDef:Dodge")
    assert row["classification"] == "connected_and_owned"
    assert row["mode"] == "shared_dodge_provider"
    assert inventory["summary"] == {"connected_and_owned": 13, "retired": 1}
    support = json.loads((REPO_ROOT / "docs/atom_backend_inventory.json")
                         .read_text(encoding="utf-8"))
    assert support["summary"]["unity"] == {"descriptive": 16, "executable": 80}
    baseline = json.loads((REPO_ROOT / "lookups/atoms/support_baseline.json")
                          .read_text(encoding="utf-8"))
    for atom in (*OTHER_PROVIDER_ATOMS, "Dodge"):
        assert f"unity:{atom}" not in baseline["missing_lowerers"]
    remaining = [key for key, debt in baseline["missing_lowerers"].items()
                 if debt["next_slice"] == "S6"]
    assert len(remaining) == 16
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


@pytest.mark.parametrize("variant", DODGE_VARIANTS)
def test_each_dodge_only_variant_and_the_dodge_atom_compile_against_real_unity(
        tmp_path, variant, input_reader_sources):
    """Regression for main's CS0103: a dodge-only aircraft moved a
    CharacterController and read move input it does not declare."""
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "Dodge", "args": {}}, {"atom": "Dodge", "args": {"force": 3.0}}])
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["fighting", "2d_fighting", "aircraft"])
def test_a_dodger_that_blocks_compiles_against_real_unity(tmp_path, variant,
                                                          input_reader_sources):
    findings = _compile_controller(tmp_path, variant, input_reader_sources,
                                   [{"atom": "Dodge", "args": {}}, {"atom": "Block", "args": {}}],
                                   abilities=["block", "dodge"])
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["third_person", "2d_fighting"])
def test_every_provider_ability_together_compiles_against_real_unity(
        tmp_path, variant, input_reader_sources):
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "Dodge", "args": {}}, {"atom": "Block", "args": {}},
         {"atom": "SecondaryAttack", "args": {}}, {"atom": "PrimaryAttack", "args": {}},
         {"atom": "MeleeAttack", "args": {}}, {"atom": "ThrowGrenade", "args": {}},
         {"atom": "Shoot", "args": {}}],
        abilities=["shoot", "throw_grenade", "melee_attack", "primary_attack",
                   "secondary_attack", "block", "dodge"])
    assert findings == [], (variant, findings)


def test_contract_only_dodge_atom_compiles_against_real_unity():
    from tests.test_reload_provider import _compile

    _, files = _generate(_schema(atoms=[_dodge()]), [_unit("pointer")])
    check = _compile({
        "Assets/Scripts/GameSequencer.cs": files["BindProof/Assets/Scripts/GameSequencer.cs"],
        "Assets/Scripts/DodgeProvider.cs": files[CONTRACT_PATH],
    })
    assert check.accepted, check.errors


def test_authored_code_still_reads_the_flags_and_cannot_write_them(tmp_path,
                                                                   input_reader_sources):
    """The Step 3 prompt advertised _isDodging and _isInvincible, so saved
    schemas may read them: a read still compiles. A write is CS0200, so the
    gate stays the one place that starts a dodge and its i-frames."""
    atoms = [{"atom": "Dodge", "args": {}}]
    reads = _compile_controller(tmp_path / "reads", "fighting", input_reader_sources, atoms,
                                update_extra='if (_isDodging || _isInvincible) Debug.Log("evading");')
    assert reads == []
    for flag in ("_isDodging", "_isInvincible"):
        writes = _compile_controller(tmp_path / flag, "fighting", input_reader_sources, atoms,
                                     update_extra=f"{flag} = true;")
        assert [error["code"] for error in writes] == ["CS0200"], flag


def test_the_i_frames_bridge_compiles_against_real_unity(tmp_path, input_reader_sources):
    """The dodger, the Health it shields and the GameContext that wires them,
    exactly as composed."""
    from tests.test_reload_provider import _compile

    micros = _compose(tmp_path, [DODGER, PLAYER_HEALTH, ENEMY_HEALTH])
    sources = dict(input_reader_sources)
    for kind in ("controller", "health", "context"):
        for path in sorted((micros / kind / "Scripts").glob("*.cs")):
            sources[f"Assets/Micros/{kind}/Scripts/{path.name}"] = path.read_text(encoding="utf-8")
    assert "Assets/Micros/context/Scripts/GameContext.cs" in sources
    assert _findings(_compile(sources)) == []


# ── the Editor acceptance covers every dodge variant ──────────────────────────

def test_play_mode_acceptance_names_every_dodge_variant():
    """The hand-written Play Mode test, the acceptance generator and this
    suite's variant split must name the same dodgers, so the advancing Editor
    proof cannot silently skip a variant."""
    from tools.generate_firing_provider_acceptance import (
        DODGE_ENTITY,
        DODGE_ENTITY_ATOMS,
        DODGE_OPTIONS,
        GUARD_DODGER_OPTIONS,
        GUARD_HEALTH,
        block_variants,
        dodge_dodger_name,
        dodge_variants,
    )

    assert dodge_variants() == DODGE_VARIANTS
    dodgers = [dodge_dodger_name(variant) for variant in DODGE_VARIANTS]
    assert len(set(dodgers)) == len(dodgers)
    # The dodge alone: no attack and no guard.
    assert DODGE_OPTIONS["abilities"] == ["dodge"]
    # The acceptance GameContext is composed from the block-and-dodge fighter,
    # so it carries both Health bridges.
    assert GUARD_DODGER_OPTIONS["abilities"] == ["block", "dodge"]
    assert (GUARD_HEALTH.kind, GUARD_HEALTH.target) == ("health", "player")
    assert DODGE_ENTITY == "Feint"
    assert [atom.atom for atom in DODGE_ENTITY_ATOMS] == ["Dodge", "Despawn"]
    assert DODGE_ENTITY_ATOMS[0].args == {}
    assert DODGE_ENTITY_ATOMS[-1].args == {"entity": "self"}
    # The other-contract refusal spawns the first variant's blocker.
    assert block_variants()[0] == DODGE_VARIANTS[0]

    test = (REPO_ROOT / "tests/unity_firing_provider/DodgeProviderPlayModeTests.cs"
            ).read_text(encoding="utf-8")
    listed = re.search(r"string\[\] Dodgers =\s*\{(.*?)\};", test, re.S)
    assert listed is not None
    assert re.findall(r'"(\w+)"', listed.group(1)) == dodgers
    assert "host.AddComponent<FeintBehavior>();" in test
    assert test.count("[UnityTest]") == 2
    # The numbers the test asserts are the schemas' and the template's.
    defaults = ControllerSchema(name="Defaults")
    assert f"Force = {defaults.dodge_force:g}f;" in test
    assert f"IFrames = {defaults.dodge_i_frames:g}f;" in test
    assert f"Cooldown = {defaults.dodge_cooldown:g}f;" in test
    template = (REPO_ROOT / "templates/unity/micro/controller/Controller.cs.j2"
                ).read_text(encoding="utf-8")
    window = re.search(r"private float dashDuration = ([\d.]+)f;", template)
    assert window is not None
    assert f"Window = {float(window.group(1)):g}f;" in test
    health_defaults = HealthPipeline(CONFIG).default_fix(
        HealthPipeline.schema_cls(name="GuardHealth", **GUARD_HEALTH.options), "simple")
    assert f"FullHealth = {health_defaults.max_health:g}f;" in test
    assert health_defaults.invuln_time == 0.0
    runner = (REPO_ROOT / "tools/run_firing_provider_acceptance.ps1").read_text(encoding="utf-8")
    assert '"DodgeProviderPlayModeTests.cs"' in runner
    test_filter = re.search(r'"-testFilter",\s*"([^"]+)"', runner)
    assert test_filter is not None
    assert "DodgeProviderPlayModeTests" in test_filter.group(1).split(";")
    assert "DODGE_PROVIDER_VARIANT_PASS dodger=$dodger " in runner
    assert '"DODGE_PROVIDER_NO_PROVIDER_PASS"' in runner
    assert "$dodgeDodgers.Count + 1" in runner
