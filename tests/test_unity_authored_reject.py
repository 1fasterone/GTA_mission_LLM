"""Authored Step 3.5 fragments proven unable to compile are rejected, not shipped.

Engineer-authored fixtures (labeled test data), never pipeline output. Each
fixture reproduces one failure SHAPE the live `neon` batch (20 runs of
prompts/neon_fugitive.txt at 7f4e745) shipped to the Unity Editor or to the C#
syntax gate. The fragments are written by hand here to match those shapes; none
is copied from a run's schema:

- a `using` naming no namespace (CS0234/CS0138: `Unity.TextMeshPro`,
  `UnityEngine.AudioMixer`, `UnityEngine.AudioSource`);
- a member the template already declares (CS0102/CS0111: an authored method
  named like the inventory's `OnItemUsed` event, the spawner's
  `ResolveSpawnPosition()`, the AI's `_velocity` field);
- a body that does not parse (CS1513 on a lone `{`, CS1022 on a stray `}`,
  CS1002 on a missing `;`, CS1513 on an unclosed `update_extra`).

The Roslyn-backed tests need the pinned .NET SDK and skip without it;
REQUIRE_COMPONENT_API=1 turns that skip into a failure.
"""
from __future__ import annotations

import json
import os
import shutil

import pytest

from src.unity_authored_reject import (RejectionPlan, fragment_content,
                                       screen_authored_fragments)
from src.unity_compose import MicroComposer, Subsystem


@pytest.fixture
def roslyn():
    if shutil.which("dotnet") is None:
        if os.environ.get("REQUIRE_COMPONENT_API") == "1":
            pytest.fail("required pinned SDK unavailable")
        pytest.skip("authored rejection needs the pinned SDK extractor")


def _screen(*subsystems: Subsystem) -> tuple[MicroComposer, RejectionPlan]:
    composer = MicroComposer("RejectFixture")
    plan = screen_authored_fragments(composer, list(subsystems))
    return composer, plan


def _rejected(plan: RejectionPlan) -> list[tuple[str, str, str, str]]:
    return [(r["subsystem"]["kind"], r["channel"], r["member"], r["reason"])
            for r in plan.record()["rejections"]]


def _shipped(composer: MicroComposer, sub: Subsystem):
    _pipeline, schema, _variant, _class, _guid = composer._resolve(sub)
    return schema


# ── rule 1: usings (Roslyn against the Unity reference profile) ──────────────

def _screen_with_profile(*subsystems: Subsystem) -> tuple[MicroComposer, RejectionPlan]:
    from src.unity_authored_check import resolve_references
    from src.unity_component_api import extract_components
    references, _profile = resolve_references(_unity_references())
    composer = MicroComposer("RejectFixture")
    api = extract_components(composer, list(subsystems))
    composer.component_api = api
    plan = screen_authored_fragments(composer, list(subsystems), component_api=api,
                                     references=references)
    return composer, plan


def test_usings_the_profile_proves_absent_are_rejected_and_valid_ones_ship():
    """`_KNOWN_NAMESPACES` is not the judge. `System.Text.RegularExpressions`
    and `UnityEngine.Networking` are outside it but real (review of #325), so
    they ship; a type named as a namespace (CS0138) and a namespace nothing
    declares (CS0234) are rejected."""
    hud = Subsystem(kind="hud", name="GameHud", options={
        "extra_usings": ["UnityEngine.UI", "Unity.TextMeshPro",
                         "System.Text.RegularExpressions"],
        "extra_methods": [{"signature": "private bool IsCode(string text)",
                           "body": "return Regex.IsMatch(text, \"^[A-Z]{3}$\");"}]})
    transition = Subsystem(kind="transition", name="SceneTransition", options={
        "extra_usings": ["UnityEngine.AudioSource", "UnityEngine.ParticleSystem",
                         "UnityEngine.Networking"]})
    composer, plan = _screen_with_profile(hud, transition)
    rows = plan.record()["rejections"]
    assert [(r["subsystem"]["kind"], r["channel"], r["original"], r["reason"])
            for r in rows] == [
        ("hud", "extra_usings", "Unity.TextMeshPro", "unknown_namespace"),
        ("transition", "extra_usings", "UnityEngine.AudioSource", "unknown_namespace"),
        ("transition", "extra_usings", "UnityEngine.ParticleSystem", "unknown_namespace"),
    ]
    assert "CS0234" in rows[0]["detail"]
    assert "CS0138" in rows[1]["detail"] and "CS0138" in rows[2]["detail"]
    assert _shipped(composer, hud).extra_usings[:2] == ["UnityEngine.UI",
                                                        "System.Text.RegularExpressions"]
    assert [m.signature for m in _shipped(composer, hud).extra_methods] == [
        "private bool IsCode(string text)"]
    assert _shipped(composer, transition).extra_usings == ["UnityEngine.Networking"]


def test_heal_restores_the_mixer_namespace_a_rejected_using_named():
    from src.micro.code_fields import CodeField, heal_missing_usings

    class _Schema:
        extra_usings: list[str] = []
        extra_fields = [CodeField(name="_group", type="AudioMixerGroup", default="null")]
        awake_extra = update_extra = fixed_update_extra = ""
        extra_methods: list = []

    schema = _Schema()
    schema.extra_usings = []
    heal_missing_usings(schema, template_usings={"UnityEngine"})
    assert "UnityEngine.Audio" in schema.extra_usings


def test_without_the_sdk_nothing_is_rejected_and_the_gap_is_named(monkeypatch):
    """Nothing can be proven without Roslyn, so nothing is rejected: the
    authored code ships for the Unity Editor gate and the record names why."""
    monkeypatch.setattr("src.unity_component_api.shutil.which", lambda _name: None)
    spawner = Subsystem(kind="spawner", name="EnemySpawner", options={
        "extra_usings": ["UnityEngine.AudioMixer"],
        "extra_methods": [{"signature": "private Vector3 ResolveSpawnPosition()",
                           "body": "return Vector3.zero;"}]})
    composer, plan = _screen(spawner)
    assert _rejected(plan) == []
    record = plan.record()
    assert record["status"] == "partial"
    assert any("Unity Editor gate" in note for note in record["unverified"])
    assert any("UnityEngine.AudioMixer" in note and "kept unjudged" in note
               for note in record["unverified"])
    assert _shipped(composer, spawner).extra_usings == ["UnityEngine.AudioMixer"]
    assert len(_shipped(composer, spawner).extra_methods) == 1


# ── rule 2: members the template already declares ────────────────────────────

def test_method_named_like_a_template_event_is_rejected(roslyn):
    inventory = Subsystem(kind="inventory", name="PlayerInventory", options={
        "extra_methods": [
            {"signature": "private void OnItemUsed(PlayerInventoryItemDefinition item)",
             "body": "OnItemUsed?.Invoke(item);"},
            {"signature": "private int CountCharges()", "body": "return 3;"}]})
    composer, plan = _screen(inventory)
    assert _rejected(plan) == [("inventory", "extra_methods", "OnItemUsed",
                                "duplicate_member")]
    detail = plan.record()["rejections"][0]["detail"]
    assert "event" in detail and "CS0102" in detail
    shipped = [m.signature for m in _shipped(composer, inventory).extra_methods]
    assert shipped == ["private int CountCharges()"]


def test_same_signature_is_rejected_and_an_overload_ships(roslyn):
    spawner = Subsystem(kind="spawner", name="EnemySpawner", options={
        "extra_methods": [
            {"signature": "private Vector3 ResolveSpawnPosition()",
             "body": "return Vector3.zero;"},
            {"signature": "private Vector3 ResolveSpawnPosition(int lane)",
             "body": "return Vector3.right * lane;"}]})
    composer, plan = _screen(spawner)
    assert _rejected(plan) == [("spawner", "extra_methods", "ResolveSpawnPosition",
                                "duplicate_member")]
    shipped = [m.signature for m in _shipped(composer, spawner).extra_methods]
    assert shipped == ["private Vector3 ResolveSpawnPosition(int lane)"]


def test_field_named_like_a_template_field_is_rejected(roslyn):
    """Only the variant that really declares `_velocity` (the boids) collides:
    the host's members come from Roslyn, not from a hand-kept name list."""
    fields = [{"name": "_velocity", "type": "Vector3"},
              {"name": "_neonGlow", "type": "float", "default": "1f"}]
    swarm = Subsystem(kind="ai", variant="flying_swarm", name="EnemyAI",
                      options={"extra_fields": fields})
    composer, plan = _screen(swarm)
    assert _rejected(plan) == [("ai", "extra_fields", "_velocity", "duplicate_member")]
    assert [f.name for f in _shipped(composer, swarm).extra_fields] == ["_neonGlow"]
    patrol = Subsystem(kind="ai", name="EnemyAI",
                       options={"extra_fields": [dict(f) for f in fields]})
    composer, plan = _screen(patrol)
    assert _rejected(plan) == []
    assert [f.name for f in _shipped(composer, patrol).extra_fields] == [
        "_velocity", "_neonGlow"]


def test_authored_duplicates_keep_the_first_copy(roslyn):
    method = {"signature": "private void Pulse()", "body": "Debug.Log(1);"}
    health = Subsystem(kind="health", name="PlayerHealth", options={
        "extra_methods": [method, dict(method), {"signature": "private void Pulse()",
                                                 "body": "Debug.Log(2);"}]})
    composer, plan = _screen(health)
    assert [r[3] for r in _rejected(plan)] == ["duplicate_member", "duplicate_member"]
    assert [r["index"] for r in plan.record()["rejections"]] == [1, 2]
    shipped = _shipped(composer, health).extra_methods
    assert [(m.signature, m.body) for m in shipped] == [("private void Pulse()",
                                                         "Debug.Log(1);")]


def test_member_named_like_its_class_is_rejected(roslyn):
    health = Subsystem(kind="health", name="PlayerHealth", options={
        "extra_fields": [{"name": "PlayerHealth", "type": "int"}]})
    _composer, plan = _screen(health)
    assert _rejected(plan) == [("health", "extra_fields", "PlayerHealth",
                                "duplicate_member")]
    assert "CS0542" in plan.record()["rejections"][0]["detail"]


# ── rule 3: fragments that do not parse ──────────────────────────────────────

@pytest.mark.parametrize(("kind", "name", "options", "channel", "code"), [
    # A lone `{` body: three controller methods in one live run (CS1513).
    ("controller", "PlayerController",
     {"extra_methods": [{"signature": "private float GetRainIntensity()", "body": "{"}]},
     "extra_methods", "CS1513"),
    # An update_extra whose `if` block never closes (CS1513).
    ("camera", "PlayerCamera",
     {"update_extra": "if (_shake > 0f) { _shake -= Time.deltaTime;"},
     "update_extra", "CS1513"),
    # A body with one closing brace too many (CS1022).
    ("inventory", "PlayerInventory",
     {"extra_methods": [{"signature": "private void Top(int amount)",
                         "body": "if (amount > 0) { amount--; }\n}"}]},
     "extra_methods", "CS1022"),
    # A `;` swallowed into the string literal (CS1002).
    ("hud", "GameHud",
     {"extra_methods": [{"signature": "private string Label(int done, int total)",
                         "body": "return done + \"/\" + total + \";\""}]},
     "extra_methods", "CS1002"),
])
def test_a_fragment_that_does_not_parse_is_rejected(roslyn, kind, name, options,
                                                    channel, code):
    sub = Subsystem(kind=kind, name=name, options=options)
    composer, plan = _screen(sub)
    rejected = plan.record()["rejections"]
    assert [(r["channel"], r["reason"]) for r in rejected] == [(channel, "syntax")]
    assert code in rejected[0]["detail"]
    shipped = getattr(_shipped(composer, sub), channel)
    assert not shipped


def test_a_body_that_spills_out_of_its_slot_is_rejected(roslyn):
    camera = Subsystem(kind="camera", name="PlayerCamera", options={
        "update_extra": "_tilt = 0f; } private void Hijack() { _tilt = 1f;",
        "extra_fields": [{"name": "_tilt", "type": "float"}]})
    composer, plan = _screen(camera)
    assert _rejected(plan) == [("camera", "update_extra", "", "escapes_slot")]
    assert "Hijack" in plan.record()["rejections"][0]["detail"]
    assert _shipped(composer, camera).update_extra == ""


def test_a_caller_of_a_rejected_method_is_rejected_too(roslyn):
    controller = Subsystem(kind="controller", name="PlayerController", options={
        "extra_methods": [
            {"signature": "private void SwitchDistrictAudio(string district)", "body": "{"},
            {"signature": "private void Arrive()",
             "body": "SwitchDistrictAudio(\"docks\");"},
            {"signature": "private void Quiet()",
             "body": "var SwitchDistrictAudio = 1; Debug.Log(SwitchDistrictAudio);"}],
        "update_extra": "if (Input.anyKeyDown) this.SwitchDistrictAudio(\"market\");"})
    composer, plan = _screen(controller)
    assert _rejected(plan) == [
        ("controller", "extra_methods", "SwitchDistrictAudio", "syntax"),
        ("controller", "extra_methods", "Arrive", "references_rejected"),
        ("controller", "update_extra", "", "references_rejected"),
    ]
    shipped = _shipped(composer, controller)
    assert [m.signature for m in shipped.extra_methods] == ["private void Quiet()"]
    assert shipped.update_extra == ""


# ── the plan's contract with compose ──────────────────────────────────────────

def _all_shapes() -> list[Subsystem]:
    return [
        Subsystem(kind="hud", name="GameHud", options={
            "extra_usings": ["Unity.TextMeshPro"],
            "extra_methods": [{"signature": "private string Label(int done)",
                               "body": "return done + \";\""}]}),
        Subsystem(kind="inventory", name="PlayerInventory", options={
            "extra_methods": [
                {"signature": "private void OnItemUsed(PlayerInventoryItemDefinition item)",
                 "body": "OnItemUsed?.Invoke(item);"}]}),
        Subsystem(kind="spawner", name="EnemySpawner", options={
            "extra_methods": [{"signature": "private Vector3 ResolveSpawnPosition()",
                               "body": "return Vector3.zero;"}]}),
        Subsystem(kind="ai", variant="flying_swarm", name="EnemyAI", options={
            "extra_fields": [{"name": "_velocity", "type": "Vector3"}]}),
        Subsystem(kind="camera", name="PlayerCamera", options={
            "update_extra": "if (_shake > 0f) { _shake -= Time.deltaTime;"}),
    ]


def test_options_keep_the_verbatim_text_and_the_record_keeps_the_original(roslyn):
    subs = _all_shapes()
    before = [json.dumps(s.options, sort_keys=True) for s in subs]
    composer, plan = _screen(*subs)
    assert [json.dumps(s.options, sort_keys=True) for s in subs] == before
    composer.plan(subs)
    assert [json.dumps(s.options, sort_keys=True) for s in subs] == before
    record = plan.record()
    assert record["format"] == "authored-rejections/v1"
    assert record["status"] == "applied"
    originals = {(r["subsystem"]["kind"], r["channel"]): r["original"]
                 for r in record["rejections"]}
    assert originals[("camera", "update_extra")] == subs[4].options["update_extra"]
    assert originals[("ai", "extra_fields")]["name"] == "_velocity"


def test_shipped_sources_declare_and_parse_cleanly_after_the_plan(roslyn):
    """Roslyn's own declaration check (the S1 contract gate raises on parse
    errors and on CS0102/CS0111) accepts the authored render once the plan is
    bound, and refuses the same render without it."""
    from src.unity_component_api import (ComponentApiError, extract_sources,
                                         render_authored_sources)
    subs = _all_shapes()
    raw, _ = render_authored_sources(MicroComposer("RejectFixture"), subs)
    with pytest.raises(ComponentApiError):
        extract_sources(raw)
    composer, _plan = _screen(*subs)
    shipped, _ = render_authored_sources(composer, subs)
    extract_sources(shipped)


def test_a_composer_without_a_plan_renders_every_fragment(roslyn):
    """The Step 3.5 correction oracle builds its own composer: the Pipeline
    LLM must still be shown the raw fragment and the error it causes."""
    spawner = Subsystem(kind="spawner", name="EnemySpawner", options={
        "extra_methods": [{"signature": "private Vector3 ResolveSpawnPosition()",
                           "body": "return Vector3.zero;"}]})
    _screen(spawner)
    oracle = MicroComposer("RejectFixture")
    assert oracle.authored_rejections is None
    assert len(_shipped(oracle, spawner).extra_methods) == 1


def test_structural_declarations_are_never_judged(roslyn):
    """default_fix appends the default transitions' condition fields after
    the authored ones. They are not authored, and the authored field that
    shares one's name replaces it rather than colliding with it."""
    fsm = Subsystem(kind="statemachine", variant="enemy_fsm", name="EnemyBrain",
                    options={"extra_fields": [{"name": "_seesPlayer", "type": "bool"},
                                              {"name": "_rage", "type": "float"}]})
    composer, plan = _screen(fsm)
    assert _rejected(plan) == []
    names = [f.name for f in _shipped(composer, fsm).extra_fields]
    assert names.count("_seesPlayer") == 1
    assert {"_rage", "attackRange", "_distToPlayer"} <= set(names)


def test_screening_is_deterministic(roslyn):
    first = _screen(*_all_shapes())[1].record()
    second = _screen(*_all_shapes())[1].record()
    assert first == second


def test_final_record_carries_the_rejections_and_warns(roslyn, monkeypatch):
    """`final_component_record` binds the plan for every compose path (live
    `unity-create` and the `unity-validate --compose` replay)."""
    from src.unity_authored_check import final_component_record
    monkeypatch.setattr("src.unity_authored_check.resolve_references",
                        lambda _config: ((), {"status": "unavailable",
                                              "error": "no editor in this test"}))
    subs = _all_shapes()
    composer = MicroComposer("RejectFixture")
    record, warnings = final_component_record(composer, subs, {}, None)
    assert composer.authored_rejections is not None
    rejections = record["authored_rejections"]["rejections"]
    # Five shapes need only the SDK; hud's `Unity.TextMeshPro` needs the
    # reference profile this test withholds, so it is kept and named.
    assert len(rejections) == 5
    assert any("Unity.TextMeshPro" in note
               for note in record["authored_rejections"]["unverified"])
    assert any("proven unable to compile" in w for w in warnings)


def test_plan_apply_leaves_the_structural_tail_alone():
    from src.micro.code_fields import CodeField

    class _Schema:
        extra_fields = [CodeField(name="_rage", type="float"),
                        CodeField(name="_rage", type="float")]

    sub = Subsystem(kind="statemachine", name="EnemyBrain")
    key = ("statemachine", "EnemyBrain", "systems", "enemy_fsm")
    from src.unity_authored_reject import Rejection
    content = fragment_content(_Schema.extra_fields[0])
    plan = RejectionPlan([Rejection(key, "extra_fields", 0, 0, content, "_rage",
                                    "duplicate_member", "fixture")], status="applied")
    schema = _Schema()
    plan.apply(sub, "enemy_fsm", schema, structural_counts={"extra_fields": 1})
    assert [f.name for f in schema.extra_fields] == ["_rage"]
    schema = _Schema()
    schema.extra_fields = [CodeField(name="_rage", type="float")]
    plan.apply(sub, "enemy_fsm", schema, structural_counts={"extra_fields": 1})
    assert [f.name for f in schema.extra_fields] == ["_rage"]


# ── rule 4: binding errors against the Unity reference profile ────────────────
# Engineer-authored shapes of the neon run-12 Editor errors that only binding
# reveals: a member a Unity type lacks (CS1061 MainModule.colorOverLifetime), an
# operator the operands do not support (CS0019 string > float), a local that
# shadows an enclosing one (CS0136), a static member the composed class lacks
# (CS0117 PlayerController.Instance), and a caller of a rejected member.

def _unity_references(*, package_assemblies: bool = False):
    """The machine's Unity Editor profile. ENGINE-ONLY unless asked: the binding
    fixture below proves what an unresolved package namespace may excuse, so it
    must not change with whatever `component_api.package_assemblies` this
    machine's config.yaml points at."""
    from pathlib import Path

    import yaml

    from src.unity_authored_check import resolve_references
    if shutil.which("dotnet") is None:
        if os.environ.get("REQUIRE_COMPONENT_API") == "1":
            pytest.fail("required pinned SDK unavailable")
        pytest.skip("rule 4 needs the pinned SDK")
    root = Path(__file__).resolve().parents[1]
    local = root / "config.yaml"
    config = yaml.safe_load((local if local.is_file() else root / "config.example.yaml")
                            .read_text(encoding="utf-8")) or {}
    section = dict(config.get("component_api") or {})
    if package_assemblies:
        if not section.get("package_assemblies"):
            pytest.skip("no component_api.package_assemblies configured on this machine "
                        "(python main.py unity-reference-assemblies <compiled project>)")
    else:
        section["package_assemblies"] = []
    config = {**config, "component_api": section}
    paths, evidence = resolve_references(config)
    if not paths:
        if os.environ.get("REQUIRE_UNITY_REFERENCES") == "1":
            pytest.fail(evidence["error"])
        pytest.skip(evidence["error"])
    return config


def _binding_fixture():
    from src.unity_schema import UnitySchema, UnityScript
    subs = [
        Subsystem(kind="health", variant="simple", target="player", name="PlayerHealth",
                  options={
                      "extra_methods": [
                          {"signature": "public void Flash()",
                           "body": "var main = GetComponent<ParticleSystem>().main;\n"
                                   "main.colorOverLifetime.enabled = true;"},
                          {"signature": "private bool IsStale(string stamp)",
                           "body": "return stamp > 2f;"},
                          {"signature": "private void FindSpawner()",
                           "body": "var spawner = FindFirstObjectByType<EntitySpawner>();"},
                          {"signature": "public float Ratio()", "body": "return 1f;"}],
                      "update_extra": "int frames = 0;\nif (frames > 1) { int frames = 2; }"}),
        Subsystem(kind="hud", name="GameHud", options={
            "extra_fields": [{"name": "_meter", "type": "Slider"}]}),
    ]
    scripts = [
        UnityScript(name="Radio", type="custom", description="d",
                    extra_usings=["UnityEngine.UI"],
                    extra_methods=[
                        {"signature": "private void Play(int beat)",
                         "body": "float k = PlayerHealth.Instance.Ratio();"},
                        {"signature": "private void Next()", "body": "Play(1);"}],
                    update_extra="Next();"),
        UnityScript(name="Pickup", type="custom", description="d",
                    update_extra="var hp = GameContext.Instance.Get<PlayerHealth>();\n"
                                 "if (hp != null) hp.Flash();"),
        UnityScript(name="Beacon", type="custom", description="d",
                    update_extra="transform.Rotate(0f, 90f * Time.deltaTime, 0f);"),
    ]
    schema = UnitySchema(project_name="RejectBinding", company_name="T", game_type="3D",
                         platform="PC", render_pipeline="Built-in", unity_version="6000.1",
                         color_space="Linear", description="d", features=[],
                         scenes=["Main"], scripts=scripts, packages=[])
    return subs, schema


@pytest.fixture(scope="module")
def binding_run():
    from src.unity_authored_check import final_component_record
    config = _unity_references()
    subs, schema = _binding_fixture()
    before = schema.model_dump_json()
    composer = MicroComposer("RejectBinding")
    record, warnings = final_component_record(composer, subs, config, schema)
    return {"config": config, "subs": subs, "schema": schema, "before": before,
            "composer": composer, "record": record, "warnings": warnings}


def _owner(row: dict) -> str:
    return row.get("script") or row["subsystem"]["kind"]


def test_binding_errors_are_rejected_with_the_compiler_wording(binding_run):
    rows = binding_run["record"]["authored_rejections"]["rejections"]
    proven = {(_owner(r), r["channel"], r["member"]): r["detail"]
              for r in rows if r["reason"] == "binding_error"}
    assert set(proven) == {("health", "extra_methods", "Flash"),
                           ("health", "extra_methods", "IsStale"),
                           ("health", "update_extra", ""),
                           ("Radio", "extra_methods", "Play"),
                           ("Pickup", "update_extra", "")}
    assert "CS1061" in proven[("health", "extra_methods", "Flash")]
    assert "colorOverLifetime" in proven[("health", "extra_methods", "Flash")]
    assert "CS0019" in proven[("health", "extra_methods", "IsStale")]
    assert "CS0136" in proven[("health", "update_extra", "")]
    assert "CS0117" in proven[("Radio", "extra_methods", "Play")]
    assert any("proven unable to compile" in w for w in binding_run["warnings"])


def test_what_a_missing_package_or_runtime_file_could_explain_still_ships(binding_run):
    record = binding_run["record"]["authored_rejections"]
    members = {(_owner(r), r["member"]) for r in record["rejections"]}
    assert ("hud", "_meter") not in members          # Slider: UnityEngine.UI unresolved
    assert ("health", "FindSpawner") not in members  # EntitySpawner: a Step 6 runtime file
    assert ("health", "Ratio") not in members        # binds cleanly
    assert ("Beacon", "") not in members
    why = {row["fragment"]: row["why"] for row in record["binding"]["unverified"]}
    assert "UnityEngine.UI" in why["hud/GameHud extra_fields[0]"]
    assert "EntitySpawner" in why["health/PlayerHealth extra_methods[2]"]
    assert "UnityEngine.UI" in record["binding"]["unresolved_namespaces"]
    assert record["binding"]["unattributed"] == []


def test_callers_of_a_rejected_member_follow_across_files_and_rounds(binding_run):
    record = binding_run["record"]["authored_rejections"]
    reasons = {(_owner(r), r["channel"], r["member"]): r["reason"]
               for r in record["rejections"]}
    # Radio imports UnityEngine.UI, so its CS0103 could be a package name: the
    # rule-3 cascade, not the compiler, rejects Play's callers.
    assert reasons[("Radio", "extra_methods", "Next")] == "references_rejected"
    assert reasons[("Radio", "update_extra", "")] == "references_rejected"
    # Pickup only fails once Flash is gone: a later round finds it.
    assert reasons[("Pickup", "update_extra", "")] == "binding_error"
    assert record["binding"]["rounds"] >= 2 and record["binding"]["converged"] is True
    assert binding_run["record"]["script_source_check"]["diagnostics"] == [
        d for d in binding_run["record"]["script_source_check"]["diagnostics"]
        if d["callsite"]["line_text"].strip() == "using UnityEngine.UI;"]


def test_schema_stays_verbatim_and_step6_drops_the_recorded_script_fragments(binding_run):
    from src.unity_compose import drop_owned_scripts
    from src.unity_generator import (UnityProjectGenerator, prepare_scripts,
                                     script_render_context, stub_known_types)
    schema = binding_run["schema"]
    assert schema.model_dump_json() == binding_run["before"]
    project = schema.model_copy(deep=True)
    project.meta["component_api_final"] = binding_run["record"]
    units = binding_run["composer"].plan(binding_run["subs"])
    project.scripts = drop_owned_scripts(project.scripts, units)
    known = stub_known_types(project, units)
    prepare_scripts(project)
    by_name = {s.name: s for s in project.scripts}
    assert by_name["Radio"].extra_methods == [] and by_name["Radio"].update_extra == ""
    assert by_name["Pickup"].update_extra == ""
    assert "transform.Rotate" in by_name["Beacon"].update_extra
    rendered = UnityProjectGenerator().render_project_scripts(
        project, script_render_context(project, units), known)
    text = "\n".join(rendered.values())
    assert "PlayerHealth.Instance" not in text and "hp.Flash()" not in text


def test_the_binding_check_is_deterministic(binding_run):
    from src.unity_authored_check import final_component_record
    subs, schema = _binding_fixture()
    record, _warnings = final_component_record(MicroComposer("RejectBinding"), subs,
                                               binding_run["config"], schema)
    assert (record["authored_rejections"]
            == binding_run["record"]["authored_rejections"])


def test_without_the_reference_profile_rule_4_is_named_not_run(roslyn, monkeypatch):
    from src.unity_authored_check import final_component_record
    monkeypatch.setattr("src.unity_authored_check.resolve_references",
                        lambda _config: ((), {"status": "unavailable",
                                              "error": "no editor in this test"}))
    subs, schema = _binding_fixture()
    record, warnings = final_component_record(MicroComposer("RejectBinding"), subs,
                                              {}, schema)
    binding = record["authored_rejections"]["binding"]
    assert binding == {"status": "not_run", "reason": "no Unity reference profile resolved"}
    assert any("rule 4) not run" in w for w in warnings)
    assert all(r["reason"] != "binding_error"
               for r in record["authored_rejections"]["rejections"])


def test_recorded_script_rejections_drop_by_content_and_report_misses():
    from src.unity_authored_reject import apply_recorded_script_rejections
    from src.unity_schema import CodeMethod, UnitySchema, UnityScript
    twin = {"signature": "private void Tick()", "body": "Step();"}
    script = UnityScript(name="Clock", type="custom", description="d",
                         extra_methods=[twin, dict(twin)], update_extra="Tick();")
    schema = UnitySchema(project_name="Replay", company_name="T", game_type="3D",
                         platform="PC", render_pipeline="Built-in", unity_version="6000.1",
                         color_space="Linear", description="d", features=[],
                         scenes=["Main"], scripts=[script], packages=[])
    content = fragment_content(CodeMethod(**twin))
    schema.meta["component_api_final"] = {"authored_rejections": {"rejections": [
        {"script": "Clock", "channel": "extra_methods", "index": 1, "occurrence": 1,
         "original": json.loads(content)},
        {"script": "Clock", "channel": "update_extra", "index": 0, "occurrence": 0,
         "original": "Gone();"}]}}
    misses = apply_recorded_script_rejections(schema)
    assert [m.signature for m in script.extra_methods] == ["private void Tick()"]
    assert script.update_extra == "Tick();"
    assert len(misses) == 1 and "update_extra[0]" in misses[0]


def test_the_step35_oracle_ignores_a_record_left_in_a_saved_schema():
    """A replayed schema still carries its run's record; the correction oracle
    (no explicit record) must render every authored fragment verbatim."""
    from src.unity_authored_check import AuthoredSourceChecker
    from src.unity_schema import UnitySchema, UnityScript
    script = UnityScript(name="Clock", type="custom", description="d", update_extra="Tick();")
    schema = UnitySchema(project_name="Replay", company_name="T", game_type="3D",
                         platform="PC", render_pipeline="Built-in", unity_version="6000.1",
                         color_space="Linear", description="d", features=[],
                         scenes=["Main"], scripts=[script], packages=[])
    schema.meta["component_api_final"] = {"authored_rejections": {"rejections": [
        {"script": "Clock", "channel": "update_extra", "index": 0, "occurrence": 0,
         "original": "Tick();"}]}}
    composer = MicroComposer("Replay")
    oracle = AuthoredSourceChecker(composer=composer, subsystems=[], component_api=None,
                                   references=(), schema=schema)
    shipped = oracle._shipped_scripts(schema)
    assert "authored_rejections" not in shipped.meta["component_api_final"]
    judged = AuthoredSourceChecker(composer=composer, subsystems=[], component_api=None,
                                   references=(), schema=schema,
                                   rejections={"rejections": []})
    assert judged._shipped_scripts(schema).meta["component_api_final"][
        "authored_rejections"] == {"rejections": []}


def test_a_fragment_is_located_only_where_it_occurs_exactly_once():
    from src.unity_authored_reject import _locate, _numbered
    text = ("class A\n{\n    [SerializeField] private int _hp = 3;\n"
            "    void Update()\n    {\n        Tick();\n        Tick();\n    }\n}\n")
    numbered = _numbered(text)
    assert _locate(numbered, ["private int _hp = 3;"], True) == (3, 3)
    assert _locate(numbered, ["nt _hp = 3;"], True) is None     # not at a token boundary
    assert _locate(numbered, ["Tick();"], False) is None        # twice: never guessed
    assert _locate(numbered, ["Tick();", "Tick();"], False) == (6, 7)


# ── custom-script usings: rule 1 is the judge, not Step 6's allowlist ─────────
# Review of #325: Step 6's custom-script normalizer (`normalize_custom_script`
# -> `lint_extensible`) dropped every `using` outside `_KNOWN_NAMESPACES`, so a
# script importing `System.Text.RegularExpressions` lost the import, and rule 4
# then rejected its `Regex` code as unbound. Engineer-authored fixture.

def _regex_fixture():
    from src.unity_schema import UnitySchema, UnityScript
    subs = [Subsystem(kind="health", variant="simple", target="player", name="PlayerHealth")]
    scripts = [
        UnityScript(name="CodeLock", type="custom", description="d",
                    extra_usings=["System.Text.RegularExpressions",
                                  "UnityEngine.AudioSource",
                                  "using UnityEngine.ParticleSystem;"],
                    extra_fields=[{"name": "_code", "type": "string",
                                   "default": "\"ABC\""}],
                    extra_methods=[{"signature": "private bool IsCode(string text)",
                                    "body": "return Regex.IsMatch(text, \"^[A-Z]{3}$\");"}],
                    update_extra="if (IsCode(_code)) { enabled = false; }"),
    ]
    schema = UnitySchema(project_name="RegexUsings", company_name="T", game_type="3D",
                         platform="PC", render_pipeline="Built-in", unity_version="6000.1",
                         color_space="Linear", description="d", features=[],
                         scenes=["Main"], scripts=scripts, packages=[])
    return subs, schema


def _prepared(schema, record, composer, subs):
    from src.unity_compose import drop_owned_scripts
    from src.unity_generator import (UnityProjectGenerator, prepare_scripts,
                                     script_render_context, stub_known_types)
    project = schema.model_copy(deep=True)
    project.meta["component_api_final"] = record
    units = composer.plan(subs)
    project.scripts = drop_owned_scripts(project.scripts, units)
    known = stub_known_types(project, units)
    prepare_scripts(project)
    rendered = UnityProjectGenerator().render_project_scripts(
        project, script_render_context(project, units), known)
    by_name = {s.name: s for s in project.scripts}
    return by_name, rendered


@pytest.fixture(scope="module")
def regex_run():
    from src.unity_authored_check import final_component_record
    config = _unity_references()
    subs, schema = _regex_fixture()
    composer = MicroComposer("RegexUsings")
    record, warnings = final_component_record(composer, subs, config, schema)
    return {"subs": subs, "schema": schema, "composer": composer,
            "record": record, "warnings": warnings}


def test_a_custom_script_namespace_the_profile_resolves_ships_with_its_code(regex_run):
    record = regex_run["record"]
    rows = record["authored_rejections"]["rejections"]
    # Rule 1 judges the name Step 6 renders, so the `using X;` form is caught too.
    assert [(r["script"], r["channel"], r["original"], r["reason"]) for r in rows] == [
        ("CodeLock", "extra_usings", "UnityEngine.AudioSource", "unknown_namespace"),
        ("CodeLock", "extra_usings", "using UnityEngine.ParticleSystem;",
         "unknown_namespace")]
    assert all("CS0138" in r["detail"] for r in rows)
    assert record["authored_rejections"]["binding"]["status"] == "applied"
    assert record["script_source_check"]["accepted"] is True
    by_name, rendered = _prepared(regex_run["schema"], record, regex_run["composer"],
                                  regex_run["subs"])
    lock = by_name["CodeLock"]
    assert lock.extra_usings == ["System.Text.RegularExpressions"]
    assert [m.signature for m in lock.extra_methods] == ["private bool IsCode(string text)"]
    assert "IsCode(_code)" in lock.update_extra
    source = next(text for path, text in rendered.items() if path.endswith("CodeLock.cs"))
    assert "using System.Text.RegularExpressions;" in source
    assert "using UnityEngine.AudioSource;" not in source
    assert "using UnityEngine.ParticleSystem;" not in source
    assert "Regex.IsMatch(text" in source


def test_without_the_profile_custom_script_usings_ship_and_are_named(monkeypatch):
    """Nothing proves a namespace absent without the reference profile, so
    Step 6 drops none of them, a type named as a namespace included; the
    record names every one for the Unity Editor gate."""
    from src.unity_authored_check import final_component_record
    monkeypatch.setattr("src.unity_authored_check.resolve_references",
                        lambda _config: ((), {"status": "unavailable",
                                              "error": "no editor in this test"}))
    subs, schema = _regex_fixture()
    composer = MicroComposer("RegexUsings")
    record, warnings = final_component_record(composer, subs, {}, schema)
    rejections = record["authored_rejections"]
    assert all(r["channel"] != "extra_usings" for r in rejections["rejections"])
    note = next(n for n in rejections["unverified"] if "kept unjudged" in n)
    for name in ("System.Text.RegularExpressions", "UnityEngine.AudioSource",
                 "UnityEngine.ParticleSystem"):
        assert name in note
    assert note in warnings
    by_name, _rendered = _prepared(schema, record, composer, subs)
    assert by_name["CodeLock"].extra_usings == ["System.Text.RegularExpressions",
                                                "UnityEngine.AudioSource",
                                                "UnityEngine.ParticleSystem"]


def test_step6_dedupes_custom_script_usings_and_never_judges_them():
    """The custom-script normalizer keeps every dotted name (the `using X;`
    form normalized), for rule 1 to judge. A micro's own lint keeps the
    allowlist: compose hands its `default_fix` no authored usings."""
    from src.micro.code_fields import lint_extensible
    from src.unity_generator import normalize_custom_script
    from src.unity_schema import UnityScript
    usings = ["System.Text.RegularExpressions", "using UnityEngine.AudioSource;",
              "UnityEngine", "System.Text.RegularExpressions", "static UnityEngine.Mathf"]
    script = UnityScript(name="CodeLock", type="custom", description="d",
                         extra_usings=list(usings),
                         update_extra="if (Regex.IsMatch(\"ABC\", \"^[A-Z]+$\")) { }")
    normalize_custom_script(script, [script])
    assert script.extra_usings == ["System.Text.RegularExpressions",
                                   "UnityEngine.AudioSource"]
    micro = UnityScript(name="CodeLock", type="custom", description="d",
                        extra_usings=list(usings))
    lint_extensible(micro, reserved_fields=set(), template_usings={"UnityEngine"})
    assert micro.extra_usings == []


def test_step6_names_custom_script_usings_no_record_judged():
    from src.unity_authored_reject import unjudged_script_usings
    from src.unity_schema import UnitySchema, UnityScript
    scripts = [UnityScript(name="CodeLock", type="custom", description="d",
                           extra_usings=["System.Text.RegularExpressions", "System.Linq"]),
               UnityScript(name="Mover", type="player", description="d",
                           extra_usings=["UnityEngine.Networking"])]
    schema = UnitySchema(project_name="NoRecord", company_name="T", game_type="3D",
                         platform="PC", render_pipeline="Built-in", unity_version="6000.1",
                         color_space="Linear", description="d", features=[],
                         scenes=["Main"], scripts=scripts, packages=[])
    messages = unjudged_script_usings(schema)
    assert len(messages) == 1
    assert "script/CodeLock" in messages[0]
    assert "using System.Text.RegularExpressions;" in messages[0]
    assert "Unity Editor gate" in messages[0]
    schema.meta["component_api_final"] = {"authored_rejections": {"rejections": []}}
    assert unjudged_script_usings(schema) == []


# ── rule 1, structural half: a package namespace the pinned major lacks ──────
# Live, skydive_rings_v2 2026-12-08: the controller and menu micros authored
# `using Cinemachine;` (the Cinemachine 2.x namespace) in a project whose
# manifest installs com.unity.cinemachine 3.1.7 (namespace `Unity.Cinemachine`).
# `_KNOWN_NAMESPACES` lists both spellings, so rule 1 never judged it and the
# Editor failed with CS0246 twice. Engineer-written fragments of that shape.

def _pinned_schema(unity_version: str = "6000.1", packages=None):
    from src.unity_schema import UnityPackage, UnitySchema
    return UnitySchema(
        project_name="PinFixture", company_name="T", game_type="3D", platform="PC",
        render_pipeline="URP", unity_version=unity_version, color_space="Linear",
        description="d", features=[], scenes=["Main"],
        packages=[UnityPackage(description=d, package_id=p, version=v)
                  for d, p, v in (packages or [])])


def test_a_using_the_installed_cinemachine_major_does_not_declare_is_rejected():
    """No toolchain needed: the proof is the pin the manifest writes."""
    controller = Subsystem(kind="controller", name="PlayerController", options={
        "extra_usings": ["UnityEngine", "Cinemachine"]})
    menu = Subsystem(kind="menu", name="PauseMenu", options={
        "extra_usings": ["UnityEngine.UI", "Cinemachine", "Unity.Cinemachine"]})
    schema = _pinned_schema(packages=[("cinemachine", "com.unity.cinemachine", "3.1.7")])
    composer = MicroComposer("RejectFixture")
    plan = screen_authored_fragments(composer, [controller, menu], schema=schema)
    rows = plan.record()["rejections"]
    assert [(r["subsystem"]["kind"], r["channel"], r["original"], r["reason"])
            for r in rows] == [
        ("controller", "extra_usings", "Cinemachine", "unknown_namespace"),
        ("menu", "extra_usings", "Cinemachine", "unknown_namespace"),
    ]
    assert "com.unity.cinemachine 3.1.7" in rows[0]["detail"]
    assert "Unity.Cinemachine" in rows[0]["detail"]
    assert "Cinemachine" not in _shipped(composer, controller).extra_usings
    assert _shipped(composer, menu).extra_usings == ["UnityEngine.UI", "Unity.Cinemachine"]


def test_the_retired_namespace_follows_the_pinned_major():
    from src.unity_authored_reject import retired_package_namespaces
    # No package entry: the packages.json pin for the Unity version decides.
    assert set(retired_package_namespaces(_pinned_schema("6000.1"))) == {"Cinemachine"}
    assert set(retired_package_namespaces(_pinned_schema("2022.3"))) == {"Unity.Cinemachine"}
    # The resolved package entry outranks the version table.
    pinned = _pinned_schema("2022.3", packages=[("cm", "com.unity.cinemachine", "3.1.7")])
    assert set(retired_package_namespaces(pinned)) == {"Cinemachine"}
    # An unknown pin proves nothing, so nothing is retired.
    assert retired_package_namespaces(None) == {}
    odd = _pinned_schema("6000.1", packages=[("cm", "com.unity.cinemachine", "9.0.0")])
    assert retired_package_namespaces(odd) == {}


def test_without_a_schema_no_known_namespace_is_retired():
    """The structural half needs the project's pin; without a schema the old
    behaviour holds and `using Cinemachine;` is left to the Editor gate."""
    controller = Subsystem(kind="controller", name="PlayerController", options={
        "extra_usings": ["Cinemachine"]})
    composer = MicroComposer("RejectFixture")
    plan = screen_authored_fragments(composer, [controller])
    assert plan.record()["rejections"] == []
    assert "Cinemachine" in _shipped(composer, controller).extra_usings


# ── rule 4 with package assemblies in the profile ────────────────────────────
# Live, skydive_rings_v2 2026-12-08: the waypoint micro authored
# `private RingCourseSystem _ringCourseSystem` (the project's custom script is
# `RingCourse`). The waypoint template imports UnityEngine.UI, which an
# engine-only profile cannot resolve, so rule 4 recorded the CS0246 as
# unverified and the Editor failed. With the harvested package assemblies
# (`unity-reference-assemblies`), UnityEngine.UI resolves and the error is
# proven. Engineer-written fragments of that shape.

def test_with_package_assemblies_an_undeclared_type_in_a_ui_file_is_rejected():
    from src.unity_authored_check import final_component_record
    from src.unity_schema import UnitySchema, UnityScript
    config = _unity_references(package_assemblies=True)
    subs = [Subsystem(kind="waypoint", name="Waypoint", options={"extra_fields": [
        {"name": "_ringCourseSystem", "type": "RingCourseSystem", "default": "null"},
        {"name": "_ringCourse", "type": "RingCourse", "default": "null"},
        {"name": "_label", "type": "Text", "default": "null"}]})]
    schema = UnitySchema(project_name="PackageBinding", company_name="T", game_type="3D",
                         platform="PC", render_pipeline="Built-in", unity_version="6000.1",
                         color_space="Linear", description="d", features=[],
                         scenes=["Main"], packages=[],
                         scripts=[UnityScript(name="RingCourse", type="custom",
                                              description="d")])
    record, _warnings = final_component_record(MicroComposer("PackageBinding"), subs,
                                               config, schema)
    rejections = record["authored_rejections"]
    proven = {(r["subsystem"]["kind"], r["member"]): r for r in rejections["rejections"]}
    assert set(proven) == {("waypoint", "_ringCourseSystem")}
    row = proven[("waypoint", "_ringCourseSystem")]
    assert row["reason"] == "binding_error"
    assert "CS0246" in row["detail"] and "RingCourseSystem" in row["detail"]
    assert "UnityEngine.UI" not in rejections["binding"]["unresolved_namespaces"]
    assert rejections["binding"]["unverified"] == []
