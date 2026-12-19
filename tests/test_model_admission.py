"""Tests for src/model_admission.py: the animated-character admission check.

Engineer-authored facts (labelled test data, not pipeline output). No Blender
is invoked; inspect_fbx is only exercised through its own failure path.
"""

from pathlib import Path

import pytest

from src.model_admission import (
    AdmissionPolicy,
    ModelFacts,
    admit,
    catalog_entry_for,
    classify_clip,
    clip_roles,
    facts_from_convert_result,
    inspect_fbx,
    judge_fbx,
    _INSPECT_SCRIPT,
)

GOOD = dict(
    name="zombie-1234567890abcdef1234567890abcdef",
    bones=24,
    clip_names=("Armature|Idle", "Armature|Walk", "Armature|Attack", "Armature|Death"),
    tris=8000,
    largest_dim_m=1.8,
    licence="by",
    attribution='"Zombie" by Someone is licensed under CC-BY 4.0.',
)


def _codes(report):
    return {f.code for f in report.findings}


def test_good_model_is_admitted():
    r = admit(ModelFacts(**GOOD))
    assert r.admitted and not r.findings


@pytest.mark.parametrize("name,role", [
    ("Armature|Walk", "walk"), ("RunCycle", "walk"), ("running", "walk"),
    ("Zombie_Attack_01", "attack"), ("Bite", "attack"), ("DeathFall", "death"),
    ("die", "death"), ("Idle", "idle"), ("T-Pose", None),
    ("diesel", None), ("kobold", None),
])
def test_classify_clip(name, role):
    assert classify_clip(name) == role


def test_clip_roles_groups_names():
    roles = clip_roles(["a|Walk", "a|Run", "a|Attack"])
    assert roles == {"walk": ["a|Walk", "a|Run"], "attack": ["a|Attack"]}


def test_static_mesh_rejected_for_no_rig_and_no_clips():
    r = admit(ModelFacts(**{**GOOD, "bones": 0, "clip_names": ()}))
    assert not r.admitted
    assert {"admit.no_rig", "admit.no_clips"} <= _codes(r)


def test_rigged_but_missing_required_clip_rejected_with_have_list():
    r = admit(ModelFacts(**{**GOOD, "clip_names": ("a|Idle", "a|Walk")}))
    missing = [f for f in r.errors if f.code == "admit.missing_clip"]
    assert {m.message.split("'")[1] for m in missing} == {"attack", "death"}
    assert "a|Idle" in missing[0].message


def test_missing_idle_is_only_a_warning():
    r = admit(ModelFacts(**{**GOOD, "clip_names": GOOD["clip_names"][1:]}))
    assert r.admitted
    assert "admit.missing_recommended_clip" in _codes(r)


@pytest.mark.parametrize("dim", [0.02, 13.0])
def test_size_out_of_range_rejected(dim):
    assert "admit.size_out_of_range" in _codes(admit(ModelFacts(**{**GOOD, "largest_dim_m": dim})))


def test_unmeasured_size_is_an_error_not_a_pass():
    assert "admit.size_unknown" in _codes(admit(ModelFacts(**{**GOOD, "largest_dim_m": None})))


def test_heavy_model_rejected_and_unknown_tris_only_warns():
    assert "admit.too_heavy" in _codes(admit(ModelFacts(**{**GOOD, "tris": 60000})))
    r = admit(ModelFacts(**{**GOOD, "tris": None}))
    assert r.admitted and "admit.tris_unknown" in _codes(r)


@pytest.mark.parametrize("lic,code", [
    (None, "admit.licence_unrecorded"), ("", "admit.licence_unrecorded"),
    ("by-nd", "admit.licence_not_allowed"), ("by-nc", "admit.licence_not_allowed"),
])
def test_licence_rules(lic, code):
    assert code in _codes(admit(ModelFacts(**{**GOOD, "licence": lic})))


def test_cc0_needs_no_attribution_but_cc_by_does():
    assert admit(ModelFacts(**{**GOOD, "licence": "cc0", "attribution": None})).admitted
    assert "admit.attribution_missing" in _codes(
        admit(ModelFacts(**{**GOOD, "licence": "by", "attribution": " "})))


def test_policy_is_overridable():
    p = AdmissionPolicy(required_roles=("walk",), max_size_m=20.0, allowed_licences=("by-nd",))
    r = admit(ModelFacts(**{**GOOD, "clip_names": ("Walk",), "largest_dim_m": 13.0,
                            "licence": "by-nd"}), p)
    assert r.admitted


def test_facts_from_convert_result_uses_largest_dimension_and_catalog_licence():
    res = {"bones": 5, "action_names": ["Walk"], "tris": 100, "size_after": [0.5, 0.4, 1.7]}
    f = facts_from_convert_result(res, "m", {"license": "cc0", "attribution": "x"})
    assert (f.bones, f.largest_dim_m, f.licence, f.tris) == (5, 1.7, "cc0", 100)


def test_facts_from_convert_result_tolerates_pre_rig_records():
    """Old convert.json files have no bones/actions keys: that is 0 bones, 0 clips."""
    f = facts_from_convert_result({"size_after": [1, 1, 1]}, "m")
    assert f.bones == 0 and f.clip_names == ()
    assert not admit(f).admitted


def test_catalog_entry_matched_by_uid():
    uid = "ab" * 16
    entries = [{"sketchfab_uid": "0" * 32}, {"sketchfab_uid": uid, "license": "by"}]
    assert catalog_entry_for(f"bulky-knight-{uid}", entries)["license"] == "by"
    assert catalog_entry_for("no-uid-here", entries) is None


def test_uninspectable_model_is_a_loud_rejection(tmp_path, monkeypatch):
    monkeypatch.setattr("src.model_admission.find_blender", lambda *_a, **_k: None)
    f = tmp_path / "x.fbx"
    f.write_bytes(b"")
    assert inspect_fbx(f) is None
    r = judge_fbx(f, [])
    assert not r.admitted and _codes(r) >= {"admit.not_inspected"}


def test_inspect_script_formats_and_compiles():
    compile(_INSPECT_SCRIPT.format(fbx_in="a.fbx", result_path="r.json"), "<inspect>", "exec")


def test_report_to_dict_round_trips_findings():
    d = admit(ModelFacts(**{**GOOD, "bones": 0})).to_dict()
    assert d["admitted"] is False and d["findings"][0]["code"] == "admit.no_rig"
    assert isinstance(Path(d["name"]).name, str)


def test_source_label_is_overridable():
    f = facts_from_convert_result({"size_after": [1, 1, 1]}, "m", source="fbx-inspect")
    assert f.source == "fbx-inspect"


def test_catalog_entry_resolves_shortened_uid_tag():
    uid = "ab12cd" + "0" * 26
    entries = [{"sketchfab_uid": uid, "license": "by"},
               {"sketchfab_uid": "ffffff" + "1" * 26, "license": "cc0"}]
    assert catalog_entry_for("bulky-knight-ab12cd", entries)["license"] == "by"


def test_catalog_entry_abstains_on_ambiguous_shortened_tag():
    entries = [{"sketchfab_uid": "ab12cd" + "0" * 26, "license": "by"},
               {"sketchfab_uid": "ab12cd" + "1" * 26, "license": "cc0"}]
    assert catalog_entry_for("bulky-knight-ab12cd", entries) is None
