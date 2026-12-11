"""R4 (S6): the CycleWeapon atom and the weapon-cycle input share one gate.

The second S6 behavior, on the same firing provider as Reload. Every schema and
controller below is engineer-authored test data, never Pipeline LLM output.
Coverage is per controller variant: each variant whose controller implements
IFiringProvider renders the TryCycleWeapon gate, is checked structurally and is
compiled with Roslyn against the real Unity reference assemblies
(`component_api.unity_editor`) with a two-weapon loadout; each variant that
does not is shown to emit no gate and to leave a CycleWeapon atom with no
implementer (a build warning, a contract-only copy, a logged runtime refusal).
The Roslyn tests skip when the pinned SDK or the Editor install is absent;
REQUIRE_COMPONENT_API / REQUIRE_UNITY_REFERENCES turn those skips into
failures, as in tests/test_reload_provider.py.
"""
from __future__ import annotations

import copy
import difflib
import json
import re
from pathlib import Path

import pytest

from src import firing_provider, provider_contracts
from src.atom_bindings import BINDINGS_KEY, bind_atom, contract_implementers_for
from src.atoms import get_atom
from src.atoms.backends import unity
from src.atoms.backends.unity import unity_atom_snippet, unity_coroutine_body
from src.atoms.base import AtomInvocation
from src.micro.controller import (
    VARIANTS,
    ControllerPipeline,
    ControllerSchema,
    WeaponDef,
    controller_template,
    provides_firing,
)
from src.unity_compose import ComposedUnit
from src.unity_generator import UnityProjectGenerator, _make_guid
from src.unity_schema import EntitySpec, UnitySchema

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = f"BindProof/Assets/Scripts/{firing_provider.SCRIPT}"
ABILITIES = ["shoot", "cycle_weapon"]
LOADOUT = [
    WeaponDef(name="Sidearm", damage=10.0, fire_rate=0.2, magazine_size=3,
              reload_time=1.0, shoot_range=50.0),
    WeaponDef(name="Shotgun", damage=30.0, fire_rate=0.8, magazine_size=2,
              reload_time=1.0, shoot_range=20.0),
]
CONFIG = {
    "lm_studio":      {"base_url": "http://localhost:1234/v1", "model": "test"},
    "unity_pipeline": {
        "unity_output_dir":  str(REPO_ROOT / "output" / "unity"),
        "unity_template_dir": str(REPO_ROOT / "templates" / "unity"),
    },
}
GATE = "public CycleWeaponResult TryCycleWeapon(bool forward)"
ROUTINE = "private void SwitchWeapon(int step)"
INPUT_LINES = ("if (scroll > 0f) TryCycleWeapon(forward: true);",
               "if (scroll < 0f) TryCycleWeapon(forward: false);")


def _schema_for(variant: str, abilities: list[str] | None = None,
                input_backend: str = "legacy",
                weapons: list[WeaponDef] | None = None) -> ControllerSchema:
    pipeline = ControllerPipeline(CONFIG)
    schema = ControllerSchema(
        name="Shooter", variant=variant, input_backend=input_backend,
        abilities=list(ABILITIES if abilities is None else abilities),
        weapons=copy.deepcopy(LOADOUT if weapons is None else weapons))
    return pipeline.default_fix(schema, variant)


# Variants whose rendered controller implements the provider, read through the
# same predicate the controller micro and the atom bindings use.
FIRING_VARIANTS = [v for v in VARIANTS if provides_firing(_schema_for(v).abilities, v)]
NON_FIRING_VARIANTS = [v for v in VARIANTS if v not in FIRING_VARIANTS]


def test_the_variant_split_is_the_reviewed_one():
    """The same split as Reload: cycle_weapon adds shoot, and the vehicles,
    pointer and multi_mode render no firing code either way."""
    from tests.test_reload_provider import FIRING_VARIANTS as RELOAD_FIRING_VARIANTS

    assert FIRING_VARIANTS == RELOAD_FIRING_VARIANTS == [
        "first_person", "third_person", "top_down",
        "2d_platformer", "2d_topdown", "2d_fighting", "platformer_2_5d",
        "flying", "swimming", "climbing", "aircraft", "fighting",
    ]
    assert NON_FIRING_VARIANTS == [
        "vehicle_car", "vehicle_bike", "vehicle_hover", "pointer", "multi_mode",
    ]


def _write(tmp_path: Path, variant: str, **schema_args) -> tuple[ControllerSchema, Path]:
    schema = _schema_for(variant, **schema_args)
    ControllerPipeline(CONFIG).write_files(schema, variant, tmp_path)
    return schema, tmp_path / "Scripts"


def _controller(tmp_path: Path, variant: str = "third_person", **schema_args) -> str:
    _, scripts = _write(tmp_path, variant, **schema_args)
    return (scripts / "Shooter.cs").read_text(encoding="utf-8")


def _method(source: str, signature: str) -> str:
    start = source.index(signature)
    return source[start:source.index("\n    }\n", start) + len("\n    }\n")]


def _routine_calls(source: str) -> list[str]:
    return [line for line in source.splitlines()
            if "SwitchWeapon(" in line and not line.lstrip().startswith("//")
            and "void SwitchWeapon(" not in line]


# ── the controller's one weapon-switch gate, per variant ──────────────────────

@pytest.mark.parametrize("variant", FIRING_VARIANTS)
def test_cycle_input_and_cycle_atom_reach_one_gate(tmp_path, variant):
    _, scripts = _write(tmp_path, variant)
    controller = (scripts / "Shooter.cs").read_text(encoding="utf-8")

    declaration = next(line for line in controller.splitlines()
                       if line.startswith("public class Shooter"))
    assert "IFiringProvider" in declaration
    # The weapon-cycle input asks the gate; it no longer switches directly.
    for line in INPUT_LINES:
        assert controller.count(line) == 1

    gate = _method(controller, GATE)
    # Refusals come first, in a fixed order, then the one accepted path.
    order = [gate.index(token) for token in (
        "CycleWeaponResult.SingleWeapon", "CycleWeaponResult.Reloading",
        "SwitchWeapon(forward ? 1 : -1);", "return CycleWeaponResult.Switched;")]
    assert order == sorted(order)
    # The gate moves no state itself; the routine past it does.
    routine = _method(controller, ROUTINE)
    for change in ("_weaponIndex =", "_currentAmmo =", "_reserveAmmo +="):
        assert change not in gate
        assert change in routine
    # Only the gate reaches the routine, and the routine is the only writer of
    # the selected weapon.
    calls = _routine_calls(controller)
    assert len(calls) == 1 and calls[0] in gate
    assert [line for line in controller.splitlines()
            if re.search(r"\b_weaponIndex\s*=[^=]", line)] == [
        "        _weaponIndex = (_weaponIndex + step + weaponNames.Length) % weaponNames.Length;"]
    assert "public int  CurrentWeaponIndex => _weaponIndex;" in controller

    contract = (scripts / firing_provider.SCRIPT).read_text(encoding="utf-8")
    assert "CycleWeaponResult TryCycleWeapon(bool forward);" in contract
    assert "int CurrentWeaponIndex { get; }" in contract
    assert "public static CycleWeaponResult CycleWeaponPlayer()" in contract
    assert "provider.TryCycleWeapon(forward: true)" in contract
    assert controller.count("{") == controller.count("}")


def test_a_switch_returns_the_rounds_the_new_magazine_cannot_hold(tmp_path):
    """The magazine is shared across the loadout, so the clamp to the new
    weapon's magazine_size used to destroy the excess rounds."""
    routine = _method(_controller(tmp_path), ROUTINE)
    kept = routine.index("int kept = Mathf.Min(_currentAmmo, weaponMagazineSize[_weaponIndex]);")
    returned = routine.index("_reserveAmmo += _currentAmmo - kept;")
    assigned = routine.index("_currentAmmo = kept;")
    assert kept < returned < assigned
    # Still announced to any receiver, exactly as before R4.
    assert ('SendMessage("OnWeaponChanged", _weaponIndex, '
            'SendMessageOptions.DontRequireReceiver);') in routine


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_both_input_backends_cycle_through_the_gate(tmp_path, input_backend):
    controller = _controller(tmp_path, input_backend=input_backend)
    assert controller.count("float scroll =") == 1
    reads = {"legacy": 'float scroll = Input.GetAxis("Mouse ScrollWheel");',
             "input_system": "float scroll = mouse != null ? mouse.scroll.ReadValue().y : 0f;"}
    assert reads[input_backend] in controller
    for line in INPUT_LINES:
        assert controller.count(line) == 1
    assert controller.count("TryCycleWeapon(forward:") == 2


def test_the_gate_ships_with_shoot_and_the_ability_adds_only_its_input(tmp_path):
    """Every implementer satisfies the contract, so the gate renders with shoot
    alone; the cycle_weapon token adds the scroll input and nothing else."""
    with_token = _controller(tmp_path / "a", abilities=["shoot", "cycle_weapon"])
    without = _controller(tmp_path / "b", abilities=["shoot"])
    assert GATE in without and ROUTINE in without
    assert "TryCycleWeapon(forward: true)" not in without.replace(
        "provider.TryCycleWeapon(forward: true)", "")
    # Blank lines are template whitespace, not source.
    added = [line[1:].strip() for line in difflib.unified_diff(
                 without.splitlines(), with_token.splitlines(), lineterm="", n=0)
             if line.startswith("+") and not line.startswith("+++") and line[1:].strip()]
    removed = [line for line in difflib.unified_diff(
                   without.splitlines(), with_token.splitlines(), lineterm="", n=0)
               if line.startswith("-") and not line.startswith("---")]
    assert removed == []
    assert added == [
        'float scroll = Input.GetAxis("Mouse ScrollWheel");',
        "// Weapon-cycle input asks the same gate the CycleWeapon atom does",
        "// (IFiringProvider).",
        *INPUT_LINES,
    ]


@pytest.mark.parametrize("variant", NON_FIRING_VARIANTS)
def test_variants_without_a_firing_controller_emit_no_cycle_gate(tmp_path, variant):
    schema, scripts = _write(tmp_path, variant)
    assert not provides_firing(schema.abilities, variant)
    controller = (scripts / "Shooter.cs").read_text(encoding="utf-8")
    assert "TryCycleWeapon" not in controller
    assert "SwitchWeapon" not in controller
    assert "IFiringProvider" not in controller
    assert not (scripts / firing_provider.SCRIPT).exists()
    # Why: vehicles prune shoot and cycle_weapon; pointer and multi_mode
    # render other templates.
    assert ("shoot" not in schema.abilities
            or controller_template(variant) != "Controller.cs.j2")


# ── the CycleWeapon lowerer and its typed binding ─────────────────────────────

def _cycle(**args) -> AtomInvocation:
    return AtomInvocation(atom="CycleWeapon", args=args)


def test_cycle_weapon_lowers_to_the_one_resolver_and_names_every_refusal():
    snippet = unity_atom_snippet("CycleWeapon", {})
    assert snippet.startswith(f"var _cycle = {firing_provider.CYCLE_WEAPON_CALL};")
    assert 'Debug.LogError("[atom.CycleWeapon] no IFiringProvider on the Player' in snippet
    assert ('Debug.LogWarning("[atom.CycleWeapon] the firing provider refused the weapon '
            'switch: " + _cycle)') in snippet
    # It owns no weapon state of its own.
    for owned in ("_weaponIndex", "_currentAmmo", "_reserveAmmo", "weaponNames",
                  "SwitchWeapon", "SendMessage", "weapon_count"):
        assert owned not in snippet
    for alias in ("cycle_weapon", "switch_weapon", "next_weapon"):
        assert get_atom(alias).name == "CycleWeapon"
    definition = get_atom("CycleWeapon")
    assert definition.params == []
    assert definition.duration == "instant"
    assert firing_provider.ATOM_CALLS["CycleWeapon"] == firing_provider.CYCLE_WEAPON_CALL
    assert firing_provider.ATOM_GATES["CycleWeapon"] == "TryCycleWeapon"


def test_two_switches_in_one_sequence_do_not_redeclare_the_result():
    body = unity_coroutine_body([{"atom": "CycleWeapon", "args": {}},
                                 {"atom": "CycleWeapon", "args": {}}])
    # Each multi-line snippet is its own block, so `_cycle` is scoped (CS0128).
    assert body.count("{\n    var _cycle =") == 2


def test_cycle_weapon_binding_records_its_runtime_provider():
    implemented = bind_atom(0, _cycle(), {firing_provider.CONTRACT: "Shooter"})
    assert implemented.status == "lowered"
    assert implemented.provider == "src/atoms/backends/unity.py:_cycle_weapon"
    # Host-independent: it resolves the Player itself.
    assert implemented.host_members == []
    assert implemented.destroys_host is False
    assert implemented.runtime_provider is not None
    assert implemented.runtime_provider.model_dump() == {
        "contract": "IFiringProvider", "host": "Player", "implementer": "Shooter"}

    missing = bind_atom(0, _cycle(), {})
    assert missing.runtime_provider is not None
    assert missing.runtime_provider.implementer is None


def test_retired_weapon_count_is_reported_not_honoured():
    binding = bind_atom(0, _cycle(weapon_count=3))
    assert binding.ignored_args == ["weapon_count"]
    assert unity_atom_snippet("CycleWeapon", {"weapon_count": 3}) == unity_atom_snippet(
        "CycleWeapon", {})

    generator, _ = _generate(_schema(atoms=[_cycle(weapon_count=3)]))
    assert any("atoms[0] 'CycleWeapon' declares no parameters, so arg(s) weapon_count "
               "change nothing" in warning
               for warning in generator.last_atom_binding_report.warnings)


# ── generation, per variant ───────────────────────────────────────────────────

def _schema(**overrides) -> UnitySchema:
    fields = dict(project_name="BindProof", game_type="3D", platform="PC",
                  render_pipeline="URP", scenes=["MainMenu", "Main"])
    fields.update(overrides)
    return UnitySchema(**fields)


def _unit(variant: str, target: str = "player") -> ComposedUnit:
    # ComposedUnit.abilities is the survived list (after default_fix).
    return ComposedUnit(kind="controller", variant=variant, class_name="Shooter",
                        guid=_make_guid("BindProof/Micros/controller/Shooter"),
                        target=target, abilities=_schema_for(variant).abilities)


def _generate(schema: UnitySchema, units: list[ComposedUnit] | None = None
              ) -> tuple[UnityProjectGenerator, dict[str, str]]:
    generator = UnityProjectGenerator("templates/unity")
    return generator, generator.generate(schema, {}, composed_units=units)


def _binding(generator: UnityProjectGenerator, source: str = "atoms"):
    route = generator.last_atom_bindings.route(source)
    assert route is not None
    return next(binding for binding in route.atoms if binding.atom == "CycleWeapon")


@pytest.mark.parametrize("variant", FIRING_VARIANTS)
def test_cycle_weapon_binds_to_every_firing_variant(variant):
    assert contract_implementers_for([_unit(variant)]) == {firing_provider.CONTRACT: "Shooter"}
    generator, files = _generate(_schema(atoms=[_cycle()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Shooter"
    assert firing_provider.CYCLE_WEAPON_CALL in files["BindProof/Assets/Scripts/GameSequencer.cs"]
    # The controller micro emits the contract; a second copy would be CS0101.
    assert CONTRACT_PATH not in files
    assert not any("IFiringProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


@pytest.mark.parametrize("variant", NON_FIRING_VARIANTS)
def test_cycle_weapon_without_a_firing_variant_compiles_against_the_contract_and_warns(variant):
    assert contract_implementers_for([_unit(variant)]) == {}
    generator, files = _generate(_schema(atoms=[_cycle()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    assert CONTRACT_PATH in files and f"{CONTRACT_PATH}.meta" in files
    warnings = generator.last_atom_binding_report.warnings
    assert any("atoms[0] 'CycleWeapon' resolves IFiringProvider on the Player at runtime, "
               "but no composed class implements IFiringProvider" in warning
               and firing_provider.REMEDY in warning for warning in warnings)
    assert not any("acts on its own host" in warning for warning in warnings)


def test_a_cycling_controller_off_the_player_is_not_the_implementer():
    off_player = _unit("first_person", target="systems")
    assert contract_implementers_for([off_player]) == {}
    generator, files = _generate(_schema(atoms=[_cycle()]), [off_player])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    # The off-Player controller's micro already emits FiringProvider.cs.
    assert CONTRACT_PATH not in files


def test_cycle_weapon_in_an_entity_route_resolves_the_same_provider():
    entity = EntitySpec(name="Arsenal", kind="prop", count=1, atoms=[_cycle()])
    generator, files = _generate(_schema(entities=[entity]), [_unit("first_person")])
    binding = _binding(generator, "entities[Arsenal].atoms")
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Shooter"
    behavior = files["BindProof/Assets/Scripts/ArsenalBehavior.cs"]
    assert firing_provider.CYCLE_WEAPON_CALL in behavior


def test_replaying_a_cycle_weapon_schema_twice_reproduces_the_record():
    first = _schema(atoms=[_cycle(), AtomInvocation(atom="Reload"),
                           AtomInvocation(atom="Shoot")])
    _generate(first, [_unit("first_person")])
    saved = json.loads(first.model_dump_json())
    for _ in range(2):
        replayed = UnitySchema.model_validate(saved)
        generator, _ = _generate(replayed, [_unit("first_person")])
        assert any("replayed identically" in note
                   for note in generator.last_atom_binding_report.notes)
        assert replayed.meta[BINDINGS_KEY] == saved["meta"][BINDINGS_KEY]


def test_a_saved_descriptive_cycle_weapon_record_drifts_once_and_is_restamped():
    """A record stamped before R4 lowered CycleWeapon named it descriptive."""
    schema = _schema(atoms=[_cycle()])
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
    assert restamped["runtime_provider"]["implementer"] == "Shooter"


# ── the ownership audit route ─────────────────────────────────────────────────

def _row(report: dict, descriptor: str) -> dict:
    return next(row for row in report["representative_connections"]
                if row["descriptor"] == descriptor)


def test_cycle_weapon_is_owned_by_the_one_firing_provider():
    from src.atoms.ownership_audit import CONNECTED_AND_OWNED, _source_ref, build_report

    row = _row(build_report(), "unity:AtomDef:CycleWeapon")
    assert row["classification"] == CONNECTED_AND_OWNED
    assert row["mode"] == "shared_firing_provider"
    assert row["provider"] == _source_ref(unity._SNIPPETS["CycleWeapon"])
    assert row["owner_candidates"] == ["ControllerPipeline"]
    assert row["generated_host"] == "Player"
    assert "IFiringProvider.TryCycleWeapon" in row["lifecycle_seam"]
    assert "weapon-cycle input" in row["lifecycle_seam"]
    assert row["next_slice"] is None
    assert row["template_owner_preserved"] == "ControllerPipeline"


def test_a_cycle_lowerer_that_bypasses_the_provider_loses_its_seam(monkeypatch):
    from src.atoms.ownership_audit import (
        CONNECTED_BUT_NOT_ATTACHED, build_report, validate_report)

    monkeypatch.setitem(unity._SNIPPETS, "CycleWeapon",
                        lambda _args: 'SendMessage("SwitchWeapon", 1);')
    reopened = build_report()
    row = _row(reopened, "unity:AtomDef:CycleWeapon")
    assert row["classification"] == CONNECTED_BUT_NOT_ATTACHED
    assert "does not call FiringProviders.CycleWeaponPlayer()" in row["missing_seam"]
    assert any("emitted but unattached" in error for error in validate_report(reopened))
    # The other provider atoms are proven separately and stay owned.
    for atom in ("Shoot", "Reload"):
        assert _row(reopened, f"unity:AtomDef:{atom}")["missing_seam"] is None


def _audit_root(tmp_path: Path, mutate) -> Path:
    """A copy of every file the provider proofs read, with the controller mutated."""
    from src.atoms import ownership_audit

    read = {relative for proof in ownership_audit._GATE_PROOFS.values()
            for relative, _ in proof.tokens}
    read |= {relative for contract in provider_contracts.CONTRACTS
             for relative, _ in ownership_audit._shared_tokens(contract)}
    for relative in sorted(read):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (REPO_ROOT / relative).read_text(encoding="utf-8")
        if relative == ownership_audit._CONTROLLER_TEMPLATE:
            text = mutate(text)
        target.write_text(text, encoding="utf-8")
    return tmp_path


def test_an_input_that_switches_past_the_gate_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms import ownership_audit

    def direct_switch(text: str) -> str:
        line = "        if (scroll > 0f) TryCycleWeapon(forward: true);\n"
        assert line in text
        return text.replace(line, "        if (scroll > 0f) SwitchWeapon(1);\n")

    monkeypatch.setattr(ownership_audit, "ROOT", _audit_root(tmp_path, direct_switch))
    seam, gap, _ = ownership_audit._provider_seam("CycleWeapon")
    assert seam is None
    assert gap is not None
    assert "lacks 'if (scroll > 0f) TryCycleWeapon(forward: true);'" in gap
    assert "reaches SwitchWeapon( from 2 call sites; only TryCycleWeapon() may" in gap
    # The shot and reload gates are untouched by that mutation.
    assert ownership_audit._provider_seam("Shoot")[1] is None
    assert ownership_audit._provider_seam("Reload")[1] is None


def test_a_switch_called_outside_its_gate_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms import ownership_audit

    def moved_call(text: str) -> str:
        # One call site still, but no longer inside TryCycleWeapon().
        old = ("        SwitchWeapon(forward ? 1 : -1);\n"
               "        return CycleWeaponResult.Switched;\n")
        assert old in text
        text = text.replace(old, "        return CycleWeaponResult.Switched;\n")
        return text.replace("        if (scroll < 0f) TryCycleWeapon(forward: false);\n",
                            "        if (scroll < 0f) TryCycleWeapon(forward: false);\n"
                            "        if (scroll != 0f) SwitchWeapon(1);\n")

    monkeypatch.setattr(ownership_audit, "ROOT", _audit_root(tmp_path, moved_call))
    gap = ownership_audit._provider_seam("CycleWeapon")[1]
    assert gap is not None and "from 1 call sites; only TryCycleWeapon() may" in gap


def test_report_rows_are_derived_not_copied():
    """The CycleWeapon row is built by the same helper as Shoot's, from live source."""
    from src.atoms.ownership_audit import build_report

    report = build_report()
    shoot = copy.deepcopy(_row(report, "unity:AtomDef:Shoot"))
    cycle = copy.deepcopy(_row(report, "unity:AtomDef:CycleWeapon"))
    for row in (shoot, cycle):
        for key in ("descriptor", "provider", "lifecycle_seam", "diagnostic", "provenance"):
            row.pop(key)
    assert shoot == cycle


def test_the_committed_inventories_carry_the_cycle_weapon_route():
    inventory = json.loads((REPO_ROOT / "docs/mechanic_ownership_inventory.json")
                           .read_text(encoding="utf-8"))
    assert _row(inventory, "unity:AtomDef:CycleWeapon")["classification"] == "connected_and_owned"
    baseline = json.loads((REPO_ROOT / "lookups/atoms/support_baseline.json")
                          .read_text(encoding="utf-8"))
    for atom in ("Shoot", "Reload", "CycleWeapon"):
        assert f"unity:{atom}" not in baseline["missing_lowerers"]
    remaining = [key for key, debt in baseline["missing_lowerers"].items()
                 if debt["next_slice"] == "S6"]
    assert len(remaining) == 15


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


@pytest.mark.parametrize("variant", FIRING_VARIANTS)
def test_each_firing_variant_and_the_weapon_atoms_compile_against_real_unity(
        tmp_path, variant, input_reader_sources):
    from tests.test_reload_provider import _compile

    _, scripts = _write(tmp_path, variant)
    sources = {f"Assets/Micros/controller/Scripts/{path.name}": path.read_text(encoding="utf-8")
               for path in sorted(scripts.glob("*.cs"))}
    sources.update(input_reader_sources)
    if variant == "climbing":
        # The project generator, not the micro, emits the climbing contract
        # the controller implements (UnityProjectGenerator, climbing_contract).
        sources["Assets/Scripts/IClimbingState.cs"] = UnityProjectGenerator(
            "templates/unity")._render("scripts/IClimbingState.cs.j2", {})
    sources["Assets/Scripts/WeaponAtomProbe.cs"] = _probe([
        {"atom": "CycleWeapon", "args": {}}, {"atom": "CycleWeapon", "args": {}},
        {"atom": "Reload", "args": {}}, {"atom": "Shoot", "args": {}}])
    check = _compile(sources)
    # The input micro's InputAction members need the Input System package
    # (unverified per R0, not findings). Everything R4 emits must bind cleanly.
    unverified = [error for error in check.errors
                  if error["path"].startswith("Assets/Micros/input/")
                  and error["code"] in {"CS0246", "CS0234"}]
    findings = [error for error in check.errors if error not in unverified]
    assert findings == [], (variant, findings)


def test_contract_only_cycle_weapon_atom_compiles_against_real_unity():
    from tests.test_reload_provider import _compile

    _, files = _generate(_schema(atoms=[_cycle()]), [_unit("pointer")])
    check = _compile({
        "Assets/Scripts/FiringProvider.cs": files[CONTRACT_PATH],
        "Assets/Scripts/GameSequencer.cs": files["BindProof/Assets/Scripts/GameSequencer.cs"],
    })
    assert check.accepted, check.errors


# ── the Editor acceptance covers every firing variant ─────────────────────────

def test_play_mode_acceptance_names_every_firing_variant():
    """The hand-written Play Mode test, the acceptance generator and this
    suite's variant split must name the same shooters, so the advancing Editor
    proof cannot silently skip a variant."""
    from tools.generate_firing_provider_acceptance import (
        CYCLE_OPTIONS,
        cycle_shooter_name,
        cycle_variants,
        reload_shooter_name,
    )

    assert cycle_variants() == FIRING_VARIANTS
    shooters = [cycle_shooter_name(variant) for variant in FIRING_VARIANTS]
    assert len(set(shooters)) == len(shooters)
    # The Play Mode test derives each variant's one-weapon shooter by prefix.
    assert [reload_shooter_name(v) for v in FIRING_VARIANTS] == [
        "Reload" + name[len("Cycle"):] for name in shooters]
    # Two weapons whose magazines differ, or the ammo-return proof proves nothing.
    sizes = [weapon["magazine_size"] for weapon in CYCLE_OPTIONS["weapons"]]
    assert len(sizes) == 2 and sizes[0] > sizes[1]
    assert "cycle_weapon" in CYCLE_OPTIONS["abilities"]

    test = (REPO_ROOT / "tests/unity_firing_provider/CycleWeaponProviderPlayModeTests.cs"
            ).read_text(encoding="utf-8")
    block = re.search(r"string\[\] Shooters =\s*\{(.*?)\};", test, re.S)
    assert block is not None
    assert re.findall(r'"(\w+)"', block.group(1)) == shooters
    runner = (REPO_ROOT / "tools/run_firing_provider_acceptance.ps1").read_text(encoding="utf-8")
    assert "CycleWeaponProviderPlayModeTests.cs" in runner
    assert "CycleWeaponProviderPlayModeTests;" in runner
    assert "CYCLE_WEAPON_PROVIDER_VARIANT_PASS shooter=$shooter " in runner
    assert '"CYCLE_WEAPON_PROVIDER_NO_PROVIDER_PASS"' in runner
