"""R4 (S6): the Dash atom and the dash input share one dash gate.

The ninth S6 behavior and the eighth contract. Dash lives in the same section
as the dodge (one key, Q; the serialized dash* fields; the same i-frames), so
a controller with the "dash" ability implements IDashProvider
(src/dash_provider.py). Before R4 the Q key started a routine that set
`_isInvincible` and nothing read it, a controller whose only fighting ability
was dash never read Q at all, and a dash-only aircraft did not compile
(CS0103: the routine moved a CharacterController and read move input the
aircraft does not declare). The public gate now owns the dash's cooldown,
window and i-frames, and the i-frames reach damage through the same
`ReadInvincible` bridge the dodge uses.

A controller with BOTH abilities renders the dodge gate only: `TryDash()`
answers through `TryDodge()`, so there is one gate and one cooldown.

Every schema and controller below is engineer-authored test data, never
Pipeline LLM output. The Roslyn tests skip when the pinned SDK or the Editor
install is absent; REQUIRE_COMPONENT_API / REQUIRE_UNITY_REFERENCES turn those
skips into failures, as in tests/test_reload_provider.py.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from src import dash_provider, dodge_provider, provider_contracts
from src.atom_bindings import bind_atom, contract_implementers_for
from src.atoms import get_atom
from src.atoms.backends import unity
from src.atoms.backends.unity import unity_atom_snippet, unity_coroutine_body
from src.atoms.base import AtomInvocation
from src.micro.controller import (
    SCHEMA_PROMPT,
    VARIANTS,
    ControllerPipeline,
    provides_contract,
)
from src.unity_compose import Subsystem
from tests.test_dodge_provider import (
    CONTRACT_PATH as DODGE_CONTRACT_PATH,
)
from tests.test_dodge_provider import (
    ENEMY_HEALTH,
    PLAYER_HEALTH,
    REPO_ROOT,
    _compose,
    _context,
    _declaration,
    _generate,
    _row,
    _schema,
    _schema_for,
    _unit,
    _write,
    _writes,
)
from tests.test_melee_provider import _method

ABILITIES = ["dash"]
CONTRACT_PATH = f"BindProof/Assets/Scripts/{dash_provider.SCRIPT}"
GATE = "public DashResult TryDash()"
ROUTINE = "private IEnumerator DashRoutine()"
INPUT_LINE = "if (dodgeDown) TryDash();"
DASHING_LINE = "if (_isDodging) return DashResult.Dashing;"
COOLING_LINE = "if (Time.time < _lastDodgeTime + dashCooldown) return DashResult.CoolingDown;"
WINDOW_LINE = "_dodgeUntil      = Time.time + Mathf.Max(dashDuration, dashIFrames);"
I_FRAMES_LINE = "_invincibleUntil = Time.time + dashIFrames;"
DASHING_VIEW = "private bool  _isDodging => Time.time < _dodgeUntil;"
INVINCIBLE_VIEW = "private bool  _isInvincible => Time.time < _invincibleUntil;"
MOVE_CC = "if (_cc != null) _cc.Move(dir * dashForce * Time.deltaTime);"
MOVE_2D = ("if (_rb != null) _rb.MovePosition(_rb.position + dir2 * dashForce * "
           "Time.fixedDeltaTime);")
JINK_RB = ("if (_rb != null) _rb.linearVelocity += dir * (dashForce - "
           "Vector3.Dot(_rb.linearVelocity, dir));")
# Dash with no move input goes the way the body faces; a dodge steps back.
DASH_IDLE = "if (dir.sqrMagnitude < 0.01f) dir = transform.forward;"
DODGE_IDLE = "if (dir.sqrMagnitude < 0.01f) dir = -transform.forward;"
STILL_DESCRIPTIVE = ("Grab", "Interact", "UseItem")
OTHER_PROVIDER_ATOMS = ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade", "MeleeAttack",
                        "PrimaryAttack", "SecondaryAttack", "Block", "Dodge")

DASH_VARIANTS = [v for v in VARIANTS
                 if provides_contract(provider_contracts.DASH, _schema_for(v, ABILITIES).abilities, v)]
NON_DASH_VARIANTS = [v for v in VARIANTS if v not in DASH_VARIANTS]


def _controller(tmp_path: Path, variant: str = "fighting", **schema_args) -> str:
    schema_args.setdefault("abilities", list(ABILITIES))
    _, scripts = _write(tmp_path, variant, **schema_args)
    return (scripts / "Dodger.cs").read_text(encoding="utf-8")


def _routine_calls(source: str) -> list[str]:
    return [line for line in source.splitlines()
            if "DashRoutine()" in line and not line.lstrip().startswith(("//", "///"))
            and "IEnumerator DashRoutine()" not in line]


def _dash(**args) -> AtomInvocation:
    return AtomInvocation(atom="Dash", args=args)


def test_the_variant_split_is_the_reviewed_one():
    """The same split as the dodge: vehicles prune dash, pointer prunes it
    too, and multi_mode renders another template."""
    assert DASH_VARIANTS == [
        "first_person", "third_person", "top_down",
        "2d_platformer", "2d_topdown", "2d_fighting", "platformer_2_5d",
        "flying", "swimming", "climbing", "aircraft", "fighting",
    ]
    assert NON_DASH_VARIANTS == [
        "vehicle_car", "vehicle_bike", "vehicle_hover", "pointer", "multi_mode",
    ]


# ── the controller's one dash gate, per variant ───────────────────────────────

@pytest.mark.parametrize("variant", DASH_VARIANTS)
def test_dash_input_and_dash_atom_reach_one_gate(tmp_path, variant):
    _, scripts = _write(tmp_path, variant, abilities=list(ABILITIES))
    controller = (scripts / "Dodger.cs").read_text(encoding="utf-8")

    declaration = _declaration(controller)
    assert "IDashProvider" in declaration
    assert "IDodgeProvider" not in declaration
    assert not (scripts / dodge_provider.SCRIPT).exists()
    # The key asks the gate (it never read Q before, for a dash-only
    # controller), and no countdown or routine start survives beside it.
    assert controller.count(INPUT_LINE) == 1
    assert "bool dodgeDown" in controller
    assert "_dashCooldownTimer" not in controller
    assert "TryDodge" not in controller
    # Both flags are read-only views of the gate's timestamps.
    assert controller.count(DASHING_VIEW) == 1
    assert controller.count(INVINCIBLE_VIEW) == 1
    assert _writes(controller, "_isDodging") == []
    assert _writes(controller, "_isInvincible") == []
    assert "public bool IsDashing => _isDodging;" in controller
    assert "public bool IsInvincible => _isInvincible;" in controller

    gate = _method(controller, GATE)
    order = [gate.index(token) for token in (
        DASHING_LINE, COOLING_LINE, "_lastDodgeTime   = Time.time;", WINDOW_LINE,
        I_FRAMES_LINE, "StartCoroutine(DashRoutine());", "return DashResult.Started;")]
    assert order == sorted(order)
    calls = _routine_calls(controller)
    assert len(calls) == 1 and calls[0] in gate
    assert ROUTINE in controller


MOVES = {"first_person": MOVE_CC, "third_person": MOVE_CC, "top_down": MOVE_CC,
         "2d_platformer": MOVE_2D, "2d_topdown": MOVE_2D, "2d_fighting": MOVE_2D,
         "platformer_2_5d": MOVE_CC, "flying": MOVE_CC, "swimming": MOVE_CC,
         "climbing": MOVE_CC, "aircraft": JINK_RB, "fighting": MOVE_CC}


@pytest.mark.parametrize("variant", DASH_VARIANTS)
def test_the_dash_routine_moves_each_variants_own_body(tmp_path, variant):
    controller = _controller(tmp_path, variant)
    routine = _method(controller, ROUTINE)
    assert MOVES[variant] in routine
    assert routine.count("while (elapsed < dashDuration)") == 1
    # The routine no longer owns the window or the i-frames.
    for gone in ("_isDodging", "_isInvincible", "WaitForSeconds", "_invincibleUntil"):
        assert gone not in routine


@pytest.mark.parametrize("variant", ["fighting", "third_person", "first_person"])
def test_a_dash_with_no_input_goes_forward_a_dodge_steps_back(tmp_path, variant):
    dash = _method(_controller(tmp_path / "dash", variant), ROUTINE)
    assert DASH_IDLE in dash and DODGE_IDLE not in dash
    dodge = _method(_controller(tmp_path / "dodge", variant, abilities=["dodge"]),
                    "private IEnumerator DodgeRoutine()")
    assert DODGE_IDLE in dodge and DASH_IDLE not in dodge


def test_the_dash_only_aircraft_jinks_its_rigidbody_toward_its_roll_input(tmp_path):
    """Regression for main's CS0103: the dash-only aircraft moved a
    CharacterController and read move input it does not declare."""
    controller = _controller(tmp_path, "aircraft")
    routine = _method(controller, ROUTINE)
    assert "_moveInput" not in routine and "_cc" not in routine
    assert "Vector3 dir = _rollInput < 0f ? -transform.right : transform.right;" in routine
    assert "private float _rollInput;" in controller
    assert "_rollInput = rollInput;" in controller


def test_the_window_and_the_i_frames_are_the_serialized_fields(tmp_path):
    controller = _controller(tmp_path, dodge_force=14.0, dodge_cooldown=0.9, dodge_i_frames=0.3)
    for line in ("[SerializeField] private float dashForce    = 14.00f;",
                 "[SerializeField] private float dashDuration = 0.15f;",
                 "[SerializeField] private float dashCooldown = 0.90f;",
                 "[SerializeField] private float dashIFrames  = 0.30f;"):
        assert line in controller


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_both_input_backends_dash_through_the_gate(tmp_path, input_backend):
    controller = _controller(tmp_path, input_backend=input_backend)
    reads = {"legacy": "bool dodgeDown = Input.GetKeyDown(KeyCode.Q);",
             "input_system": "bool dodgeDown = kb != null && kb.qKey.wasPressedThisFrame;"}
    assert reads[input_backend] in controller
    assert controller.count(INPUT_LINE) == 1


def test_a_controller_whose_only_fighting_ability_is_dash_reads_q(tmp_path):
    """Regression: the fighting-input block omitted dash, so a dash-only
    controller never read Q and its dash could not be started by hand."""
    controller = _controller(tmp_path, "third_person", abilities=["dash", "jump"])
    assert "bool dodgeDown = Input.GetKeyDown(KeyCode.Q);" in controller
    assert INPUT_LINE in controller


# ── dash with dodge: one gate ─────────────────────────────────────────────────

def test_dash_with_dodge_answers_through_the_dodge_gate(tmp_path):
    controller = _controller(tmp_path, abilities=["dodge", "dash"])
    declaration = _declaration(controller)
    assert "IDodgeProvider" in declaration and "IDashProvider" in declaration
    # One input, one routine, one cooldown: the dodge's.
    assert controller.count("if (dodgeDown) TryDodge();") == 1
    assert INPUT_LINE not in controller
    assert "DashRoutine" not in controller
    assert controller.count("StartCoroutine(") >= 1
    delegate = _method(controller, GATE)
    for token in ("switch (TryDodge())", "DodgeResult.Started:     return DashResult.Started;",
                  "DodgeResult.Dodging:     return DashResult.Dashing;",
                  "DodgeResult.CoolingDown: return DashResult.CoolingDown;"):
        assert token in delegate
    assert "public bool IsDashing => _isDodging;" in controller
    assert "public bool IsDodging => _isDodging;" in controller


def test_dash_and_dodge_share_one_set_of_timestamps(tmp_path):
    controller = _controller(tmp_path, abilities=["dodge", "dash"])
    assert controller.count("private float _lastDodgeTime") == 1
    assert controller.count("private float _invincibleUntil") == 1
    assert controller.count(DASHING_VIEW) == 1


# ── reserved names and the Step 3 prompt ──────────────────────────────────────

def test_the_reserved_field_names_cover_the_dash_section():
    reserved = ControllerPipeline._RESERVED_FIELD_NAMES
    for name in ("trydash", "dashroutine", "isdashing", "dashforce", "dashcooldown",
                 "_lastdodgetime", "_dodgeuntil", "_invincibleuntil"):
        assert name in reserved


def test_the_step_3_prompt_keeps_the_flags_read_only():
    assert "_isDodging (read-only: whether a dodge is under way)" in SCHEMA_PROMPT
    assert "_isInvincible (read-only: whether the dodge's i-frames are running)" in SCHEMA_PROMPT


@pytest.mark.parametrize("authored", [
    "if (comboReady) TryDash();",
    "if (_isDodging) Debug.Log(\"dashing\");",
    "if (Time.time < _invincibleUntil) Debug.Log(\"safe\");",
])
def test_authored_code_naming_the_dash_restores_its_ability(authored):
    schema = _schema_for("fighting", abilities=["jump"], update_extra=authored)
    assert "dash" in schema.abilities or "dodge" in schema.abilities


@pytest.mark.parametrize("variant", NON_DASH_VARIANTS)
def test_variants_without_a_dash_controller_emit_no_gate(tmp_path, variant):
    schema, scripts = _write(tmp_path, variant, abilities=list(ABILITIES))
    assert not provides_contract(provider_contracts.DASH, schema.abilities, variant)
    controller = (scripts / "Dodger.cs").read_text(encoding="utf-8")
    assert "TryDash" not in controller
    assert "IDashProvider" not in controller
    assert not (scripts / dash_provider.SCRIPT).exists()


# ── the i-frames reach damage: the GameContext bridge ─────────────────────────

DASHER = Subsystem(kind="controller", variant="fighting", target="player", name="Fighter",
                   options={"input_backend": "legacy", "abilities": ["dash"]})
BOTH = Subsystem(kind="controller", variant="fighting", target="player", name="Fighter",
                 options={"input_backend": "legacy", "abilities": ["dodge", "dash"]})


def _bridge(health_class: str) -> str:
    return (f"foreach (var __dasher in FindObjectsByType<{health_class}>"
            "(FindObjectsInactive.Include, FindObjectsSortMode.None))")


def test_game_context_wires_the_dashs_i_frames_to_the_health_on_its_target(tmp_path):
    context = _context(_compose(tmp_path, [DASHER, PLAYER_HEALTH, ENEMY_HEALTH]))
    assert "// Dash i-frames -> FighterHealth.ReadInvincible (micro -> micro, per actor)" in context
    assert context.count(_bridge("FighterHealth")) == 1
    assert "var __dash = __dasher.GetComponent<IDashProvider>();" in context
    assert "if (__dash != null) __dasher.ReadInvincible = () => __dash.IsInvincible;" in context
    # Paired per object: the enemy's Health shares no target with the dasher,
    # and a dasher is no dodger.
    assert _bridge("EnemyHealth") not in context
    assert "Dodge i-frames" not in context


def test_a_controller_with_both_is_wired_once_through_the_dodge_bridge(tmp_path):
    context = _context(_compose(tmp_path, [BOTH, PLAYER_HEALTH]))
    assert "Dodge i-frames -> FighterHealth.ReadInvincible" in context
    assert "Dash i-frames" not in context
    assert context.count("ReadInvincible = ") == 1


def test_a_dasher_with_no_health_on_its_target_is_reported(tmp_path, capsys):
    context = _context(_compose(tmp_path, [DASHER, ENEMY_HEALTH]))
    assert "Dash i-frames" not in context
    assert "[compose.dash] Fighter dashes on target 'player', but no Health" in capsys.readouterr().out


# ── the provider contract registry ────────────────────────────────────────────

def test_dash_routes_through_its_own_contract():
    assert provider_contracts.CONTRACTS[-1] is provider_contracts.DASH
    assert provider_contracts.contract_for_atom("Dash") is provider_contracts.DASH
    assert provider_contracts.contract_for_atom("Dodge") is provider_contracts.DODGE
    for atom in STILL_DESCRIPTIVE:
        assert provider_contracts.contract_for_atom(atom) is None
    dash = provider_contracts.DASH
    assert (dash.contract, dash.host, dash.host_target, dash.ability) == (
        "IDashProvider", "Player", "player", "dash")
    assert dash.atom_calls == {"Dash": "DashProviders.DashPlayer()"}
    assert dash.atom_gates == {"Dash": "TryDash"}
    assert dash.mode == "shared_dash_provider"
    assert (dash.template, dash.project_template, dash.script) == (
        "DashProvider.cs.j2", "micro/controller/DashProvider.cs.j2", "DashProvider.cs")


def test_a_dash_twin_is_refused_at_import(monkeypatch):
    twin = provider_contracts.DASH._replace(contract="ITwinProvider")
    monkeypatch.setattr(provider_contracts, "CONTRACTS", (*provider_contracts.CONTRACTS, twin))
    with pytest.raises(ValueError, match=r"duplicate atom \['Dash'\]"):
        provider_contracts._check_unique()


def test_the_contract_names_module_imports_nothing():
    source = (REPO_ROOT / "src/dash_provider.py").read_text(encoding="utf-8")
    imports = [line for line in source.splitlines()
               if line.startswith(("import ", "from ")) and "__future__" not in line]
    assert imports == []


# ── the atom ──────────────────────────────────────────────────────────────────

def test_dash_lowers_to_the_one_resolver_and_names_every_refusal():
    snippet = unity_atom_snippet("Dash", {})
    assert snippet.splitlines() == [
        "var _dash = DashProviders.DashPlayer();",
        "if (_dash == DashResult.Started)",
        "    yield return new WaitWhile(DashProviders.PlayerDashing);",
        "else if (_dash == DashResult.NoProvider)",
        '    Debug.LogError("[atom.Dash] no IDashProvider on the Player: '
        'compose a controller with the dash ability");',
        "else",
        '    Debug.LogWarning("[atom.Dash] the dash provider refused the dash: " + _dash);',
    ]
    for owned in ("dashForce", "dashCooldown", "dashIFrames", "_isDodging", "_isInvincible",
                  "ReadInvincible", "TakeDamage", "WaitForSeconds"):
        assert owned not in snippet
    for alias in ("dash", "quick_step"):
        assert get_atom(alias).name == "Dash"
    definition = get_atom("Dash")
    assert definition.params == []
    assert definition.duration == "until_complete"
    assert definition.engines == ["unity"]
    assert unity._SNIPPETS["Dash"] is unity._dash


def test_two_dashes_in_one_sequence_do_not_redeclare_the_result():
    body = unity_coroutine_body([{"atom": "Dash", "args": {}}, {"atom": "Dash", "args": {}}])
    assert body.count("{\n    var _dash =") == 2


def test_dash_binding_records_its_runtime_provider():
    implemented = bind_atom(0, _dash(), {dash_provider.CONTRACT: "Dodger"})
    assert implemented.status == "lowered"
    assert implemented.provider == "src/atoms/backends/unity.py:_dash"
    assert implemented.ignored_args == []
    assert implemented.runtime_provider is not None
    assert implemented.runtime_provider.model_dump() == {
        "contract": "IDashProvider", "host": "Player", "implementer": "Dodger"}
    # Another contract's implementer is not this one's.
    other = bind_atom(0, _dash(), {dodge_provider.CONTRACT: "Dodger"})
    assert other.runtime_provider is not None
    assert other.runtime_provider.implementer is None


@pytest.mark.parametrize("param,value", [
    ("force", 20.0), ("duration", 0.5), ("cooldown", 0.1), ("i_frames", 1.0)])
def test_each_retired_param_is_reported_not_honoured(param, value):
    binding = bind_atom(0, _dash(**{param: value}))
    assert binding.ignored_args == [param]
    assert unity_atom_snippet("Dash", {param: value}) == unity_atom_snippet("Dash", {})


# ── generation, per variant ───────────────────────────────────────────────────

def _binding(generator):
    route = generator.last_atom_bindings.route("atoms")
    assert route is not None
    return next(binding for binding in route.atoms if binding.atom == "Dash")


@pytest.mark.parametrize("variant", DASH_VARIANTS)
def test_dash_binds_to_every_dash_variant(variant):
    unit = _unit(variant, abilities=list(ABILITIES))
    assert contract_implementers_for([unit]) == {dash_provider.CONTRACT: "Dodger"}
    generator, files = _generate(_schema(atoms=[_dash()]), [unit])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Dodger"
    assert dash_provider.DASH_CALL in files["BindProof/Assets/Scripts/GameSequencer.cs"]
    assert CONTRACT_PATH not in files
    assert not any("IDashProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


@pytest.mark.parametrize("variant", NON_DASH_VARIANTS)
def test_dash_without_a_dash_variant_compiles_against_the_contract_and_warns(variant):
    unit = _unit(variant, abilities=list(ABILITIES))
    assert contract_implementers_for([unit]) == {}
    generator, files = _generate(_schema(atoms=[_dash()]), [unit])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files and f"{CONTRACT_PATH}.meta" in files
    assert DODGE_CONTRACT_PATH not in files
    assert any("atoms[0] 'Dash' resolves IDashProvider on the Player at runtime, but no"
               in warning for warning in generator.last_atom_binding_report.warnings)


def test_a_dodge_only_controller_is_not_the_dash_implementer():
    dodger = _unit("fighting", abilities=["dodge"])
    assert dash_provider.CONTRACT not in contract_implementers_for([dodger])
    generator, files = _generate(_schema(atoms=[_dash()]), [dodger])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files


def test_a_controller_with_dash_and_dodge_implements_both_contracts():
    both = _unit("fighting", abilities=["dodge", "dash"])
    assert contract_implementers_for([both]) == {
        dodge_provider.CONTRACT: "Dodger", dash_provider.CONTRACT: "Dodger"}
    _, files = _generate(_schema(atoms=[_dash(), AtomInvocation(atom="Dodge")]), [both])
    assert CONTRACT_PATH not in files and DODGE_CONTRACT_PATH not in files


def test_a_dash_controller_off_the_player_is_not_the_implementer():
    off_player = _unit("fighting", target="systems", abilities=list(ABILITIES))
    assert contract_implementers_for([off_player]) == {}
    generator, files = _generate(_schema(atoms=[_dash()]), [off_player])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH not in files


def test_replaying_a_dash_schema_twice_reproduces_the_record():
    def record():
        generator, files = _generate(_schema(atoms=[_dash()]),
                                     [_unit("fighting", abilities=list(ABILITIES))])
        return _binding(generator).model_dump(), files["BindProof/Assets/Scripts/GameSequencer.cs"]
    assert record() == record()


# ── ownership: the route is derived, not copied ───────────────────────────────

def test_dash_is_owned_by_the_one_dash_provider():
    from src.atoms.ownership_audit import build_report, validate_report

    report = build_report()
    row = _row(report, "unity:AtomDef:Dash")
    assert row["classification"] == "connected_and_owned"
    assert row["mode"] == "shared_dash_provider"
    assert row["missing_seam"] is None
    assert validate_report(report) == []
    for atom in OTHER_PROVIDER_ATOMS:
        assert _row(report, f"unity:AtomDef:{atom}")["missing_seam"] is None


def test_a_dash_lowerer_that_bypasses_the_provider_loses_its_seam(monkeypatch):
    from src.atoms.ownership_audit import CONNECTED_BUT_NOT_ATTACHED, build_report

    monkeypatch.setitem(unity._SNIPPETS, "Dash", lambda _args: 'SendMessage("TryDash");')
    row = _row(build_report(), "unity:AtomDef:Dash")
    assert row["classification"] == CONNECTED_BUT_NOT_ATTACHED
    assert "does not call DashProviders.DashPlayer()" in row["missing_seam"]


def _mutated_dash_seam(tmp_path, monkeypatch, relative: str, old: str, new: str):
    from src.atoms import ownership_audit

    read = {path for proof in ownership_audit._GATE_PROOFS.values() for path, _ in proof.tokens}
    read |= {path for contract in provider_contracts.CONTRACTS
             for path, _ in ownership_audit._shared_tokens(contract)}
    read.add(ownership_audit._CONTROLLER_TEMPLATE)
    assert relative in read
    for path in sorted(read):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (REPO_ROOT / path).read_text(encoding="utf-8")
        if path == relative:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        target.write_text(text, encoding="utf-8")
    monkeypatch.setattr(ownership_audit, "ROOT", tmp_path)
    return ownership_audit._provider_seam("Dash"), ownership_audit._provider_seam("Dodge")


@pytest.mark.parametrize("old,new", [
    (INPUT_LINE, "if (dodgeDown) StartCoroutine(DashRoutine());"),
    (COOLING_LINE, ""),
    ("switch (TryDodge())", "switch (TryDodge() )"),
])
def test_a_broken_dash_gate_loses_only_the_dash_seam(tmp_path, monkeypatch, old, new):
    dash, dodge = _mutated_dash_seam(
        tmp_path, monkeypatch, "templates/unity/micro/controller/Controller.cs.j2", old, new)
    assert dash[1] is not None
    assert dodge[1] is None


def test_the_committed_inventories_carry_the_dash_route():
    import json

    inventory = json.loads((REPO_ROOT / "docs/mechanic_ownership_inventory.json")
                           .read_text(encoding="utf-8"))
    row = _row(inventory, "unity:AtomDef:Dash")
    assert row["classification"] == "connected_and_owned"
    assert row["mode"] == "shared_dash_provider"
    baseline = json.loads((REPO_ROOT / "lookups/atoms/support_baseline.json")
                          .read_text(encoding="utf-8"))
    assert "unity:Dash" not in baseline["missing_lowerers"]


# ── real Unity compile ────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def input_reader_sources(tmp_path_factory) -> dict[str, str]:
    from tests.test_dodge_provider import input_reader_sources as fixture

    return fixture.__wrapped__(tmp_path_factory)


@pytest.mark.parametrize("variant", DASH_VARIANTS)
def test_each_dash_only_variant_and_the_dash_atom_compile_against_real_unity(
        tmp_path, variant, input_reader_sources):
    from tests.test_dodge_provider import _compile_controller

    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "Dash", "args": {}}, {"atom": "Dash", "args": {"force": 3.0}}],
        abilities=list(ABILITIES))
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["fighting", "2d_fighting", "aircraft"])
def test_dash_with_dodge_and_block_compiles_against_real_unity(
        tmp_path, variant, input_reader_sources):
    from tests.test_dodge_provider import _compile_controller

    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "Dash", "args": {}}, {"atom": "Dodge", "args": {}},
         {"atom": "Block", "args": {}}],
        abilities=["block", "dodge", "dash"])
    assert findings == [], (variant, findings)


def test_authored_code_cannot_write_the_dash_flags(tmp_path, input_reader_sources):
    from tests.test_dodge_provider import _compile_controller

    atoms = [{"atom": "Dash", "args": {}}]
    reads = _compile_controller(
        tmp_path / "reads", "fighting", input_reader_sources, atoms, abilities=list(ABILITIES),
        update_extra='if (_isDodging || _isInvincible) Debug.Log("dashing");')
    assert reads == []
    for flag in ("_isDodging", "_isInvincible"):
        writes = _compile_controller(
            tmp_path / flag, "fighting", input_reader_sources, atoms,
            abilities=list(ABILITIES), update_extra=f"{flag} = true;")
        assert [error["code"] for error in writes] == ["CS0200"], flag


def test_contract_only_dash_atom_compiles_against_real_unity():
    from tests.test_reload_provider import _compile

    _, files = _generate(_schema(atoms=[_dash()]), [_unit("pointer")])
    check = _compile({
        "Assets/Scripts/GameSequencer.cs": files["BindProof/Assets/Scripts/GameSequencer.cs"],
        "Assets/Scripts/DashProvider.cs": files[CONTRACT_PATH],
    })
    assert check.accepted, check.errors


def test_the_dash_i_frames_bridge_compiles_against_real_unity(tmp_path, input_reader_sources):
    from tests.test_reload_provider import _compile
    from tests.test_dodge_provider import _findings

    micros = _compose(tmp_path, [DASHER, PLAYER_HEALTH, ENEMY_HEALTH])
    sources = dict(input_reader_sources)
    for kind in ("controller", "health", "context"):
        for path in sorted((micros / kind / "Scripts").glob("*.cs")):
            sources[f"Assets/Micros/{kind}/Scripts/{path.name}"] = path.read_text(encoding="utf-8")
    assert _findings(_compile(sources)) == []


# ── the Editor acceptance covers every dash variant ───────────────────────────

def test_play_mode_acceptance_names_every_dash_variant():
    """The hand-written Play Mode test, the acceptance generator and this
    suite's variant split must name the same dashers, so the advancing Editor
    proof cannot silently skip a variant."""
    from tools.generate_firing_provider_acceptance import (
        DASH_ENTITY,
        DASH_ENTITY_ATOMS,
        DASH_OPTIONS,
        GUARD_DASHER,
        dash_dasher_name,
        dash_variants,
    )

    assert dash_variants() == DASH_VARIANTS
    dashers = [dash_dasher_name(variant) for variant in DASH_VARIANTS]
    assert len(set(dashers)) == len(dashers)
    # The dash alone: no dodge, no attack and no guard.
    assert DASH_OPTIONS["abilities"] == ["dash"]
    assert GUARD_DASHER == "GuardDasher"
    assert DASH_ENTITY == "Sprint"
    assert [atom.atom for atom in DASH_ENTITY_ATOMS] == ["Dash", "Despawn"]
    assert DASH_ENTITY_ATOMS[0].args == {}
    # The C# test lists exactly these classes.
    source = (REPO_ROOT / "tests/unity_firing_provider/DashProviderPlayModeTests.cs"
              ).read_text(encoding="utf-8")
    for dasher in dashers:
        assert f'"{dasher}"' in source


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_q_is_not_aircraft_yaw_when_the_controller_dashes(tmp_path, input_backend):
    """Q is the dash key, so a dashing aircraft must not also yaw left."""
    controller = _controller(tmp_path / "dash", "aircraft", input_backend=input_backend)
    yaw = next(line for line in controller.splitlines() if "float yawInput" in line)
    assert "Q" not in yaw and "qKey" not in yaw and "eKey" in yaw or "KeyCode.E" in yaw
    plain = _controller(tmp_path / "plain", "aircraft", abilities=[], input_backend=input_backend)
    plain_yaw = next(line for line in plain.splitlines() if "float yawInput" in line)
    assert "qKey" in plain_yaw or "KeyCode.Q" in plain_yaw
