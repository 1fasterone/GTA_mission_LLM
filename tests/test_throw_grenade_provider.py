"""R4 (S6): the ThrowGrenade atom and the grenade input share one gate.

The third S6 behavior and the first on its own contract: grenades are not part
of the shoot section, so a controller with the throw_grenade ability implements
IGrenadeProvider (src/grenade_provider.py), not IFiringProvider. Before R4 the
G key spent a grenade even when no grenadePrefab was assigned, and no generator
ever assigns one, so a generated game threw nothing. The gate now throws a
generated fallback grenade whose GrenadeFuse damages everything in its blast.

Every schema and controller below is engineer-authored test data, never
Pipeline LLM output. Coverage is per controller variant: each variant whose
controller implements IGrenadeProvider renders the TryThrowGrenade gate, is
checked structurally and is compiled with Roslyn against the real Unity
reference assemblies (`component_api.unity_editor`); each variant that does not
is shown to emit no gate and to leave a ThrowGrenade atom with no implementer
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

from src import firing_provider, grenade_provider, provider_contracts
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
    provides_firing,
)
from src.unity_compose import ComposedUnit
from src.unity_generator import UnityProjectGenerator, _make_guid
from src.unity_schema import EntitySpec, UnitySchema

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = f"BindProof/Assets/Scripts/{grenade_provider.SCRIPT}"
FIRING_CONTRACT_PATH = f"BindProof/Assets/Scripts/{firing_provider.SCRIPT}"
ABILITIES = ["throw_grenade"]
CONFIG = {
    "lm_studio":      {"base_url": "http://localhost:1234/v1", "model": "test"},
    "unity_pipeline": {
        "unity_output_dir":  str(REPO_ROOT / "output" / "unity"),
        "unity_template_dir": str(REPO_ROOT / "templates" / "unity"),
    },
}
GATE = "public GrenadeResult TryThrowGrenade()"
ROUTINE = "private void LaunchGrenade()"
FALLBACK = "private GameObject BuildFallbackGrenade(Vector3 origin)"
INPUT_LINE = "if (grenadeDown) TryThrowGrenade();"


def _schema_for(variant: str, abilities: list[str] | None = None,
                input_backend: str = "legacy") -> ControllerSchema:
    pipeline = ControllerPipeline(CONFIG)
    schema = ControllerSchema(
        name="Thrower", variant=variant, input_backend=input_backend,
        abilities=list(ABILITIES if abilities is None else abilities))
    return pipeline.default_fix(schema, variant)


# Variants whose rendered controller implements the grenade provider, read
# through the same predicate the controller micro and the atom bindings use.
GRENADE_VARIANTS = [v for v in VARIANTS
                    if provides_contract(provider_contracts.GRENADE, _schema_for(v).abilities, v)]
NON_GRENADE_VARIANTS = [v for v in VARIANTS if v not in GRENADE_VARIANTS]


def test_the_variant_split_is_the_reviewed_one():
    """The same split as the firing provider: vehicles prune throw_grenade,
    pointer prunes it too, and multi_mode renders another template."""
    from tests.test_reload_provider import FIRING_VARIANTS

    assert GRENADE_VARIANTS == FIRING_VARIANTS == [
        "first_person", "third_person", "top_down",
        "2d_platformer", "2d_topdown", "2d_fighting", "platformer_2_5d",
        "flying", "swimming", "climbing", "aircraft", "fighting",
    ]
    assert NON_GRENADE_VARIANTS == [
        "vehicle_car", "vehicle_bike", "vehicle_hover", "pointer", "multi_mode",
    ]


def _write(tmp_path: Path, variant: str, **schema_args) -> tuple[ControllerSchema, Path]:
    schema = _schema_for(variant, **schema_args)
    ControllerPipeline(CONFIG).write_files(schema, variant, tmp_path)
    return schema, tmp_path / "Scripts"


def _controller(tmp_path: Path, variant: str = "third_person", **schema_args) -> str:
    _, scripts = _write(tmp_path, variant, **schema_args)
    return (scripts / "Thrower.cs").read_text(encoding="utf-8")


def _method(source: str, signature: str) -> str:
    start = source.index(signature)
    return source[start:source.index("\n    }\n", start) + len("\n    }\n")]


def _routine_calls(source: str) -> list[str]:
    return [line for line in source.splitlines()
            if "LaunchGrenade()" in line and not line.lstrip().startswith("//")
            and "void LaunchGrenade()" not in line]


# ── the controller's one grenade gate, per variant ────────────────────────────

@pytest.mark.parametrize("variant", GRENADE_VARIANTS)
def test_grenade_input_and_grenade_atom_reach_one_gate(tmp_path, variant):
    _, scripts = _write(tmp_path, variant)
    controller = (scripts / "Thrower.cs").read_text(encoding="utf-8")

    declaration = next(line for line in controller.splitlines()
                       if line.startswith("public class Thrower"))
    assert "IGrenadeProvider" in declaration
    # A grenade-only controller carries no gun and implements no firing contract.
    assert "IFiringProvider" not in declaration
    assert not (scripts / firing_provider.SCRIPT).exists()
    # The grenade input asks the gate; it no longer throws directly.
    assert controller.count(INPUT_LINE) == 1
    assert "_grenadesLeft > 0) ThrowGrenade();" not in controller

    gate = _method(controller, GATE)
    # The refusal comes first, then the one accepted path.
    order = [gate.index(token) for token in (
        "return GrenadeResult.NoGrenades;", "_grenadesLeft--;",
        "LaunchGrenade();", "return GrenadeResult.Thrown;")]
    assert order == sorted(order)
    # Only the gate reaches the launch, and only the gate spends a grenade.
    calls = _routine_calls(controller)
    assert len(calls) == 1 and calls[0] in gate
    assert [line.strip() for line in controller.splitlines()
            if re.search(r"\b_grenadesLeft\s*(--|-=|\+\+|\+=|=[^=])", line)] == [
        "_grenadesLeft = maxGrenades;", "_grenadesLeft--;"]
    assert "public int  GrenadesLeft => _grenadesLeft;" in controller
    assert controller.count("{") == controller.count("}")

    contract = (scripts / grenade_provider.SCRIPT).read_text(encoding="utf-8")
    assert "public interface IGrenadeProvider" in contract
    assert "GrenadeResult TryThrowGrenade();" in contract
    assert "int GrenadesLeft { get; }" in contract
    assert "public static GrenadeResult ThrowPlayer()" in contract
    assert (scripts / grenade_provider.FUSE_SCRIPT).exists()


@pytest.mark.parametrize("variant", GRENADE_VARIANTS)
def test_an_unassigned_prefab_throws_the_generated_grenade(tmp_path, variant):
    """The pre-R4 throw returned after spending a grenade when no prefab was
    assigned, which is always: no generator assigns one."""
    controller = _controller(tmp_path, variant)
    assert "if (grenadePrefab == null) return;" not in controller
    launch = _method(controller, ROUTINE)
    assert ("GameObject grenade = grenadePrefab != null\n"
            "            ? Instantiate(grenadePrefab, origin, transform.rotation)\n"
            "            : BuildFallbackGrenade(origin);") in launch
    fallback = _method(controller, FALLBACK)
    for line in ("GameObject.CreatePrimitive(PrimitiveType.Sphere);",
                 "var fuse = grenade.AddComponent<GrenadeFuse>();",
                 "fuse.thrower     = gameObject;",
                 "fuse.fuseTime    = grenadeFuseTime;",
                 "fuse.blastRadius = grenadeBlastRadius;",
                 "fuse.damage      = grenadeDamage;"):
        assert line in fallback
    two_d = variant.startswith("2d_")
    # A 2D world gets a 2D body and collider; the 3D sphere collider would
    # refuse to share the object with them.
    assert ("DestroyImmediate(grenade.GetComponent<Collider>());" in fallback) == two_d
    assert ("grenade.AddComponent<CircleCollider2D>();" in fallback) == two_d
    assert ("Rigidbody2D" in launch) == two_d
    assert ("ForceMode.Impulse" in launch) == (not two_d)
    # The grenade never collides with the thrower it leaves.
    ignore = "Physics2D.IgnoreCollision(" if two_d else "Physics.IgnoreCollision("
    assert ignore in launch
    facing = "float facing = _facing;" if variant == "2d_fighting" else "float facing = 1f;"
    assert (facing in launch) == two_d


def test_the_fuse_damages_every_body_in_range_once_except_the_thrower():
    fuse = (REPO_ROOT / "templates/unity/micro/controller" / grenade_provider.FUSE_TEMPLATE
            ).read_text(encoding="utf-8")
    detonate = _method(fuse, "public void Detonate()")
    order = [detonate.index(token) for token in (
        "Physics.SyncTransforms();", "Physics2D.SyncTransforms();",
        "Physics.OverlapSphere(transform.position, blastRadius)",
        "Physics2D.OverlapCircleAll(transform.position, blastRadius)",
        "Destroy(gameObject);")]
    assert order == sorted(order)
    strike = _method(fuse, "private void Strike(GameObject target, HashSet<GameObject> struck)")
    assert "receiver.transform.IsChildOf(thrower.transform)" in strike
    assert "thrower.transform.IsChildOf(receiver.transform)" in strike
    assert "if (!struck.Add(receiver)) return;" in strike
    # The same message Health.TakeDamage(float) answers.
    assert ('receiver.SendMessage("TakeDamage", damage, '
            'SendMessageOptions.DontRequireReceiver);') in strike
    assert "public void TakeDamage(float amount)" in (
        REPO_ROOT / "templates/unity/micro/health/Health.cs.j2").read_text(encoding="utf-8")


@pytest.mark.parametrize("input_backend", ["legacy", "input_system"])
def test_both_input_backends_throw_through_the_gate(tmp_path, input_backend):
    controller = _controller(tmp_path, input_backend=input_backend)
    reads = {"legacy": "bool grenadeDown = Input.GetKeyDown(KeyCode.G);",
             "input_system": "bool grenadeDown = kb != null && kb.gKey.wasPressedThisFrame;"}
    assert reads[input_backend] in controller
    assert controller.count(INPUT_LINE) == 1


def test_throw_and_throw_grenade_declare_distinct_forces(tmp_path):
    """Regression: both sections declared `throwForce` (CS0102) before R4."""
    controller = _controller(tmp_path, abilities=["throw", "throw_grenade"])
    declared = re.findall(r"\[SerializeField\] private \w+\s+(\w+)\s*=", controller)
    assert len(declared) == len(set(declared)), sorted(
        name for name in declared if declared.count(name) > 1)
    assert declared.count("throwForce") == 1
    assert declared.count("grenadeThrowForce") == 1
    assert "* grenadeThrowForce" in _method(controller, ROUTINE)


def test_the_reserved_field_names_cover_the_grenade_section():
    reserved = ControllerPipeline._RESERVED_FIELD_NAMES
    for name in ("maxgrenades", "grenadethrowforce", "grenadeprefab", "grenadefusetime",
                 "grenadeblastradius", "grenadedamage", "grenadesleft"):
        assert name in reserved


def test_a_gun_and_grenades_implement_both_contracts(tmp_path):
    _, scripts = _write(tmp_path, "first_person", abilities=["shoot", "throw_grenade"])
    controller = (scripts / "Thrower.cs").read_text(encoding="utf-8")
    declaration = next(line for line in controller.splitlines()
                       if line.startswith("public class Thrower"))
    assert "IFiringProvider" in declaration and "IGrenadeProvider" in declaration
    assert (scripts / firing_provider.SCRIPT).exists()
    assert (scripts / grenade_provider.SCRIPT).exists()
    # Grenades stay out of the firing contract.
    firing = (scripts / firing_provider.SCRIPT).read_text(encoding="utf-8")
    assert "Grenade" not in firing


@pytest.mark.parametrize("variant", NON_GRENADE_VARIANTS)
def test_variants_without_a_grenade_controller_emit_no_gate(tmp_path, variant):
    schema, scripts = _write(tmp_path, variant)
    assert not provides_contract(provider_contracts.GRENADE, schema.abilities, variant)
    controller = (scripts / "Thrower.cs").read_text(encoding="utf-8")
    assert "TryThrowGrenade" not in controller
    assert "IGrenadeProvider" not in controller
    assert not (scripts / grenade_provider.SCRIPT).exists()
    assert not (scripts / grenade_provider.FUSE_SCRIPT).exists()
    # Why: vehicles and pointer prune throw_grenade; multi_mode renders
    # another template.
    assert ("throw_grenade" not in schema.abilities
            or controller_template(variant) != "Controller.cs.j2")


# ── the provider contract registry ────────────────────────────────────────────

def test_each_atom_routes_through_exactly_one_contract():
    assert provider_contracts.CONTRACTS == (provider_contracts.FIRING,
                                            provider_contracts.GRENADE,
                                            provider_contracts.MELEE,
                                            provider_contracts.PRIMARY_ATTACK,
                                            provider_contracts.SECONDARY_ATTACK,
                                            provider_contracts.BLOCK,
                                            provider_contracts.DODGE,
                                            provider_contracts.DASH)
    assert provider_contracts.contract_for_atom("ThrowGrenade") is provider_contracts.GRENADE
    for atom in ("Shoot", "Reload", "CycleWeapon"):
        assert provider_contracts.contract_for_atom(atom) is provider_contracts.FIRING
    assert provider_contracts.contract_for_atom("Grab") is None
    grenade = provider_contracts.GRENADE
    assert (grenade.contract, grenade.host, grenade.host_target, grenade.ability) == (
        "IGrenadeProvider", "Player", "player", "throw_grenade")
    assert grenade.atom_calls == {"ThrowGrenade": "GrenadeProviders.ThrowPlayer()"}
    assert grenade.atom_gates == {"ThrowGrenade": "TryThrowGrenade"}
    assert grenade.mode == "shared_grenade_provider"
    # The firing predicate is the firing contract's own.
    assert provides_firing(["shoot"], "first_person")
    assert not provides_firing(["throw_grenade"], "first_person")


def test_a_duplicate_route_is_refused_at_import(monkeypatch):
    twin = provider_contracts.GRENADE._replace(contract="ITwinProvider")
    monkeypatch.setattr(provider_contracts, "CONTRACTS",
                        (provider_contracts.FIRING, provider_contracts.GRENADE, twin))
    with pytest.raises(ValueError, match=r"duplicate atom \['ThrowGrenade'\]"):
        provider_contracts._check_unique()
    lopsided = provider_contracts.GRENADE._replace(atom_gates={})
    monkeypatch.setattr(provider_contracts, "CONTRACTS", (lopsided,))
    with pytest.raises(ValueError, match="names calls and gates for different atoms"):
        provider_contracts._check_unique()


# ── the ThrowGrenade lowerer and its typed binding ────────────────────────────

def _throw(**args) -> AtomInvocation:
    return AtomInvocation(atom="ThrowGrenade", args=args)


def test_throw_grenade_lowers_to_the_one_resolver_and_names_every_refusal():
    snippet = unity_atom_snippet("ThrowGrenade", {})
    assert snippet.startswith(f"var _grenade = {grenade_provider.THROW_CALL};")
    assert ('Debug.LogError("[atom.ThrowGrenade] no IGrenadeProvider on the Player: '
            'compose a controller with the throw_grenade ability")') in snippet
    assert ('Debug.LogWarning("[atom.ThrowGrenade] the grenade provider refused the '
            'throw: " + _grenade)') in snippet
    # It owns no grenade state of its own.
    for owned in ("_grenadesLeft", "grenadePrefab", "Instantiate", "AddForce",
                  "throw_force", "max_grenades", "GrenadeFuse"):
        assert owned not in snippet
    for alias in ("throw_grenade", "grenade", "frag", "lob"):
        assert get_atom(alias).name == "ThrowGrenade"
    definition = get_atom("ThrowGrenade")
    assert definition.params == []
    assert definition.duration == "instant"
    assert definition.engines == ["unity"]


def test_two_throws_in_one_sequence_do_not_redeclare_the_result():
    body = unity_coroutine_body([{"atom": "ThrowGrenade", "args": {}},
                                 {"atom": "ThrowGrenade", "args": {}}])
    # Each multi-line snippet is its own block, so `_grenade` is scoped (CS0128).
    assert body.count("{\n    var _grenade =") == 2


def test_throw_grenade_binding_records_its_runtime_provider():
    implemented = bind_atom(0, _throw(), {grenade_provider.CONTRACT: "Thrower"})
    assert implemented.status == "lowered"
    assert implemented.provider == "src/atoms/backends/unity.py:_throw_grenade"
    # Host-independent: it resolves the Player itself.
    assert implemented.host_members == []
    assert implemented.destroys_host is False
    assert implemented.runtime_provider is not None
    assert implemented.runtime_provider.model_dump() == {
        "contract": "IGrenadeProvider", "host": "Player", "implementer": "Thrower"}

    # A firing implementer is not a grenade implementer.
    gun_only = bind_atom(0, _throw(), {firing_provider.CONTRACT: "Shooter"})
    assert gun_only.runtime_provider is not None
    assert gun_only.runtime_provider.implementer is None


def test_retired_grenade_args_are_reported_not_honoured():
    binding = bind_atom(0, _throw(throw_force=30.0, max_grenades=9))
    assert binding.ignored_args == ["max_grenades", "throw_force"]
    assert unity_atom_snippet("ThrowGrenade", {"throw_force": 30.0}) == unity_atom_snippet(
        "ThrowGrenade", {})

    generator, _ = _generate(_schema(atoms=[_throw(throw_force=30.0, max_grenades=9)]))
    assert any("atoms[0] 'ThrowGrenade' declares no parameters, so arg(s) max_grenades, "
               "throw_force change nothing" in warning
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
    return ComposedUnit(kind="controller", variant=variant, class_name="Thrower",
                        guid=_make_guid("BindProof/Micros/controller/Thrower"),
                        target=target,
                        abilities=_schema_for(variant, abilities=abilities).abilities)


def _generate(schema: UnitySchema, units: list[ComposedUnit] | None = None
              ) -> tuple[UnityProjectGenerator, dict[str, str]]:
    generator = UnityProjectGenerator("templates/unity")
    return generator, generator.generate(schema, {}, composed_units=units)


def _binding(generator: UnityProjectGenerator, source: str = "atoms"):
    route = generator.last_atom_bindings.route(source)
    assert route is not None
    return next(binding for binding in route.atoms if binding.atom == "ThrowGrenade")


@pytest.mark.parametrize("variant", GRENADE_VARIANTS)
def test_throw_grenade_binds_to_every_grenade_variant(variant):
    assert contract_implementers_for([_unit(variant)]) == {grenade_provider.CONTRACT: "Thrower"}
    generator, files = _generate(_schema(atoms=[_throw()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Thrower"
    assert grenade_provider.THROW_CALL in files["BindProof/Assets/Scripts/GameSequencer.cs"]
    # The controller micro emits the contract; a second copy would be CS0101.
    assert CONTRACT_PATH not in files
    assert not any("IGrenadeProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


@pytest.mark.parametrize("variant", NON_GRENADE_VARIANTS)
def test_throw_grenade_without_a_grenade_variant_compiles_against_the_contract_and_warns(variant):
    assert contract_implementers_for([_unit(variant)]) == {}
    generator, files = _generate(_schema(atoms=[_throw()]), [_unit(variant)])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    assert CONTRACT_PATH in files and f"{CONTRACT_PATH}.meta" in files
    # Only the contract: the fuse belongs to a controller's fallback grenade.
    assert not any(path.endswith(grenade_provider.FUSE_SCRIPT) for path in files)
    warnings = generator.last_atom_binding_report.warnings
    assert any("atoms[0] 'ThrowGrenade' resolves IGrenadeProvider on the Player at runtime, "
               "but no composed class implements IGrenadeProvider" in warning
               and grenade_provider.REMEDY in warning for warning in warnings)


def test_a_gun_only_controller_is_not_the_grenade_implementer():
    """The contracts are separate: a shooting controller implements the firing
    contract only, so ThrowGrenade warns and gets the grenade contract alone."""
    gun_only = _unit("first_person", abilities=["shoot"])
    assert contract_implementers_for([gun_only]) == {firing_provider.CONTRACT: "Thrower"}
    generator, files = _generate(_schema(atoms=[_throw(), AtomInvocation(atom="Shoot")]),
                                 [gun_only])
    assert _binding(generator).runtime_provider.implementer is None
    assert CONTRACT_PATH in files
    # The firing contract is the micro's; it gets no contract-only copy.
    assert FIRING_CONTRACT_PATH not in files
    assert any("no composed class implements IGrenadeProvider" in warning
               for warning in generator.last_atom_binding_report.warnings)
    assert not any("no composed class implements IFiringProvider" in warning
                   for warning in generator.last_atom_binding_report.warnings)


def test_one_controller_with_both_abilities_implements_both_contracts():
    both = _unit("third_person", abilities=["shoot", "throw_grenade"])
    assert contract_implementers_for([both]) == {
        firing_provider.CONTRACT: "Thrower", grenade_provider.CONTRACT: "Thrower"}
    _, files = _generate(_schema(atoms=[_throw(), AtomInvocation(atom="Reload")]), [both])
    assert CONTRACT_PATH not in files and FIRING_CONTRACT_PATH not in files


def test_a_throwing_controller_off_the_player_is_not_the_implementer():
    off_player = _unit("first_person", target="systems")
    assert contract_implementers_for([off_player]) == {}
    generator, files = _generate(_schema(atoms=[_throw()]), [off_player])
    binding = _binding(generator)
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer is None
    # The off-Player controller's micro already emits GrenadeProvider.cs.
    assert CONTRACT_PATH not in files


def test_throw_grenade_in_an_entity_route_resolves_the_same_provider():
    entity = EntitySpec(name="Depot", kind="prop", count=1, atoms=[_throw()])
    generator, files = _generate(_schema(entities=[entity]), [_unit("first_person")])
    binding = _binding(generator, "entities[Depot].atoms")
    assert binding.runtime_provider is not None
    assert binding.runtime_provider.implementer == "Thrower"
    assert grenade_provider.THROW_CALL in files["BindProof/Assets/Scripts/DepotBehavior.cs"]


def test_replaying_a_throw_grenade_schema_twice_reproduces_the_record():
    first = _schema(atoms=[_throw(), _throw()])
    _generate(first, [_unit("first_person")])
    saved = json.loads(first.model_dump_json())
    for _ in range(2):
        replayed = UnitySchema.model_validate(saved)
        generator, _ = _generate(replayed, [_unit("first_person")])
        assert any("replayed identically" in note
                   for note in generator.last_atom_binding_report.notes)
        assert replayed.meta[BINDINGS_KEY] == saved["meta"][BINDINGS_KEY]


def test_a_saved_descriptive_throw_grenade_record_drifts_once_and_is_restamped():
    """A record stamped before R4 lowered ThrowGrenade named it descriptive."""
    schema = _schema(atoms=[_throw()])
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
    assert restamped["runtime_provider"]["contract"] == "IGrenadeProvider"
    assert restamped["runtime_provider"]["implementer"] == "Thrower"


# ── the ownership audit route ─────────────────────────────────────────────────

def _row(report: dict, descriptor: str) -> dict:
    return next(row for row in report["representative_connections"]
                if row["descriptor"] == descriptor)


def test_throw_grenade_is_owned_by_the_one_grenade_provider():
    from src.atoms.ownership_audit import CONNECTED_AND_OWNED, _source_ref, build_report

    row = _row(build_report(), "unity:AtomDef:ThrowGrenade")
    assert row["classification"] == CONNECTED_AND_OWNED
    assert row["mode"] == "shared_grenade_provider"
    assert row["provider"] == _source_ref(unity._SNIPPETS["ThrowGrenade"])
    assert row["owner_candidates"] == ["ControllerPipeline"]
    assert row["generated_host"] == "Player"
    assert "GrenadeProviders.ThrowPlayer() -> Player IGrenadeProvider.TryThrowGrenade" in (
        row["lifecycle_seam"])
    assert "grenade input" in row["lifecycle_seam"]
    assert row["next_slice"] is None
    assert row["template_owner_preserved"] == "ControllerPipeline"


def test_a_throw_lowerer_that_bypasses_the_provider_loses_its_seam(monkeypatch):
    from src.atoms.ownership_audit import (
        CONNECTED_BUT_NOT_ATTACHED, build_report, validate_report)

    monkeypatch.setitem(unity._SNIPPETS, "ThrowGrenade",
                        lambda _args: 'SendMessage("ThrowGrenade");')
    reopened = build_report()
    row = _row(reopened, "unity:AtomDef:ThrowGrenade")
    assert row["classification"] == CONNECTED_BUT_NOT_ATTACHED
    assert "does not call GrenadeProviders.ThrowPlayer()" in row["missing_seam"]
    assert any("emitted but unattached" in error for error in validate_report(reopened))
    # The firing atoms are proven separately and stay owned.
    for atom in ("Shoot", "Reload", "CycleWeapon"):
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


def test_an_input_that_launches_past_the_gate_loses_the_seam(tmp_path, monkeypatch):
    from src.atoms import ownership_audit

    def direct_launch(text: str) -> str:
        line = f"        {INPUT_LINE}\n"
        assert line in text
        return text.replace(line, "        if (grenadeDown) LaunchGrenade();\n")

    monkeypatch.setattr(ownership_audit, "ROOT", _audit_root(tmp_path, direct_launch))
    seam, gap, _ = ownership_audit._provider_seam("ThrowGrenade")
    assert seam is None
    assert gap is not None
    assert f"lacks {INPUT_LINE!r}" in gap
    assert "reaches LaunchGrenade() from 2 call sites; only TryThrowGrenade() may" in gap
    # The firing gates are untouched by that mutation.
    for atom in ("Shoot", "Reload", "CycleWeapon"):
        assert ownership_audit._provider_seam(atom)[1] is None


def test_a_gate_without_the_fallback_grenade_loses_the_seam(tmp_path, monkeypatch):
    """The pre-R4 dead throw: no prefab, no grenade."""
    from src.atoms import ownership_audit

    def no_fallback(text: str) -> str:
        old = "            : BuildFallbackGrenade(origin);\n"
        assert old in text
        return text.replace(old, "            : null;\n")

    monkeypatch.setattr(ownership_audit, "ROOT", _audit_root(tmp_path, no_fallback))
    gap = ownership_audit._provider_seam("ThrowGrenade")[1]
    assert gap is not None and "lacks ': BuildFallbackGrenade(origin);'" in gap


def test_a_firing_atom_is_not_proven_through_the_grenade_contract():
    from src.atoms import ownership_audit

    with pytest.raises(ownership_audit.OwnershipEvidenceError,
                       match="Grab is not routed through a provider contract"):
        ownership_audit._provider_seam("Grab")


def test_report_rows_are_derived_not_copied():
    """The ThrowGrenade row is built by the same helper as Shoot's, from live source."""
    from src.atoms.ownership_audit import build_report

    report = build_report()
    shoot = copy.deepcopy(_row(report, "unity:AtomDef:Shoot"))
    grenade = copy.deepcopy(_row(report, "unity:AtomDef:ThrowGrenade"))
    for row in (shoot, grenade):
        for key in ("descriptor", "provider", "lifecycle_seam", "diagnostic", "provenance",
                    "mode"):
            row.pop(key)
    assert shoot == grenade


def test_the_committed_inventories_carry_the_throw_grenade_route():
    inventory = json.loads((REPO_ROOT / "docs/mechanic_ownership_inventory.json")
                           .read_text(encoding="utf-8"))
    row = _row(inventory, "unity:AtomDef:ThrowGrenade")
    assert row["classification"] == "connected_and_owned"
    assert row["mode"] == "shared_grenade_provider"
    baseline = json.loads((REPO_ROOT / "lookups/atoms/support_baseline.json")
                          .read_text(encoding="utf-8"))
    for atom in ("Shoot", "Reload", "CycleWeapon", "ThrowGrenade"):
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


@pytest.mark.parametrize("variant", GRENADE_VARIANTS)
def test_each_grenade_variant_and_the_grenade_atom_compile_against_real_unity(
        tmp_path, variant, input_reader_sources):
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "ThrowGrenade", "args": {}}, {"atom": "ThrowGrenade", "args": {}}])
    assert findings == [], (variant, findings)


@pytest.mark.parametrize("variant", ["third_person", "2d_platformer"])
def test_every_throwing_ability_together_compiles_against_real_unity(
        tmp_path, variant, input_reader_sources):
    """The CS0102 regression, compiled: throw and throw_grenade beside a gun."""
    findings = _compile_controller(
        tmp_path, variant, input_reader_sources,
        [{"atom": "ThrowGrenade", "args": {}}, {"atom": "Shoot", "args": {}}],
        abilities=["shoot", "throw", "throw_grenade"])
    assert findings == [], (variant, findings)


def test_contract_only_throw_grenade_atom_compiles_against_real_unity():
    from tests.test_reload_provider import _compile

    _, files = _generate(_schema(atoms=[_throw()]), [_unit("pointer")])
    check = _compile({
        "Assets/Scripts/GameSequencer.cs": files["BindProof/Assets/Scripts/GameSequencer.cs"],
        "Assets/Scripts/GrenadeProvider.cs": files[CONTRACT_PATH],
    })
    assert check.accepted, check.errors


# ── the Editor acceptance covers every grenade variant ────────────────────────

def test_play_mode_acceptance_names_every_grenade_variant():
    """The hand-written Play Mode test, the acceptance generator and this
    suite's variant split must name the same throwers, so the advancing Editor
    proof cannot silently skip a variant."""
    from tools.generate_firing_provider_acceptance import (
        GRENADE_ENTITY,
        GRENADE_ENTITY_ATOMS,
        GRENADE_OPTIONS,
        grenade_shooter_name,
        grenade_variants,
        reload_variants,
    )

    assert grenade_variants() == GRENADE_VARIANTS
    throwers = [grenade_shooter_name(variant) for variant in GRENADE_VARIANTS]
    assert len(set(throwers)) == len(throwers)
    # Grenades alone: the throwers prove the contract stands without a gun.
    assert GRENADE_OPTIONS["abilities"] == ["throw_grenade"]
    assert "grenade_prefab" not in GRENADE_OPTIONS
    assert GRENADE_ENTITY == "Depot"
    assert [atom.atom for atom in GRENADE_ENTITY_ATOMS] == ["ThrowGrenade", "Despawn"]
    assert GRENADE_ENTITY_ATOMS[-1].args == {"entity": "self"}
    # The gun-only refusal spawns the first variant's reload shooter.
    assert reload_variants()[0] == GRENADE_VARIANTS[0]

    test = (REPO_ROOT / "tests/unity_firing_provider/GrenadeProviderPlayModeTests.cs"
            ).read_text(encoding="utf-8")
    block = re.search(r"string\[\] Throwers =\s*\{(.*?)\};", test, re.S)
    assert block is not None
    assert re.findall(r'"(\w+)"', block.group(1)) == throwers
    assert "host.AddComponent<DepotBehavior>();" in test
    assert test.count("[UnityTest]") == 2
    # The defaults the test asserts are the template's.
    template = (REPO_ROOT / "templates/unity/micro/controller/Controller.cs.j2"
                ).read_text(encoding="utf-8")
    for constant, field in (("MaxGrenades = 3;", "maxGrenades        = 3;"),
                            ("FuseTime = 2f;", "grenadeFuseTime    = 2f;"),
                            ("GrenadeDamage = 60f;", "grenadeDamage      = 60f;")):
        assert constant in test and field in template
    runner = (REPO_ROOT / "tools/run_firing_provider_acceptance.ps1").read_text(encoding="utf-8")
    assert '"GrenadeProviderPlayModeTests.cs"' in runner
    test_filter = re.search(r'"-testFilter",\s*"([^"]+)"', runner)
    assert test_filter is not None
    assert "GrenadeProviderPlayModeTests" in test_filter.group(1).split(";")
    assert "GRENADE_PROVIDER_VARIANT_PASS thrower=$thrower " in runner
    assert '"GRENADE_PROVIDER_NO_PROVIDER_PASS"' in runner
    assert "$grenadeShooters.Count + 1" in runner


def test_the_blast_reaches_each_colliders_nearest_damage_receiver_once():
    """Review fix (#324): a body whose colliders sit on children and whose
    TakeDamage sits on its root takes the blast on the root, once however many
    of its colliders are in range. The fuse resolves that receiver itself: a
    SendMessageUpwards per collider would reach the root once per collider."""
    fuse = (REPO_ROOT / "templates/unity/micro/controller" / grenade_provider.FUSE_TEMPLATE
            ).read_text(encoding="utf-8")
    strike = _method(fuse, "private void Strike(GameObject target, HashSet<GameObject> struck)")
    order = [strike.index(token) for token in (
        "GameObject receiver = DamageReceiver(target);",
        "if (receiver == null) return;",
        "if (!struck.Add(receiver)) return;",
        'receiver.SendMessage("TakeDamage"')]
    assert order == sorted(order)
    assert "SendMessageUpwards(" not in fuse
    receiver = _method(fuse, "private static GameObject DamageReceiver(GameObject target)")
    assert "for (Transform node = target.transform; node != null; node = node.parent)" in receiver
    receives = _method(fuse, "private static bool ReceivesDamage(System.Type type)")
    # Found by name, as SendMessage finds it, including a base class's private one.
    assert 'method.Name == "TakeDamage"' in receives
    assert "System.Reflection.BindingFlags.DeclaredOnly" in receives
    assert "current = current.BaseType" in receives
    # The Play Mode case: a rig whose two child colliders are both in the blast.
    test = (REPO_ROOT / "tests/unity_firing_provider/GrenadeProviderPlayModeTests.cs"
            ).read_text(encoding="utf-8")
    assert "private GrenadeDamageProbe MakeRig(string name, bool twoD, Vector3 position)" in test
    assert "Assert.AreEqual(1, rig.hits," in test
