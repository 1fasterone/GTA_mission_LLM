"""Scripted Play Mode playtest (M0 of docs/PLAYABLE_RESET_PLAN.md).

No live Unity here (repo convention): the C# template is pinned by text, the
Python report parser and the drop-in are exercised directly. The real Editor
run is `python unity_cli.py playtest <project> --scripted` or
`python main.py unity-batch <name> --scripted`.
"""
from __future__ import annotations

import json
from pathlib import Path

from src.unity_playtest import (
    ScriptedPlaytestReport,
    drop_playtest_assembly,
    parse_playtest_report,
)

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT / "templates" / "unity"
CS = (TEMPLATE_DIR / "editor" / "PlayModePlaytest.cs").read_text(encoding="utf-8")

NAMES = ["player_visible", "input_moves_camera", "entities_present", "objective_shown",
         "win_reached", "lose_triggers", "layout_structured", "no_console_errors"]


def _report(verdicts: list[str], **extra) -> dict:
    data = {
        "harness_ok": True, "planned_seconds": 60, "wall_seconds": 61.5, "game_seconds": 60.9,
        "criteria": [{"id": i + 1, "name": NAMES[i], "verdict": v, "detail": f"d{i + 1}"}
                     for i, v in enumerate(verdicts)],
        "console_errors": [], "notes": [], "screenshots": [],
    }
    data.update(extra)
    return data


def _write(tmp_path: Path, data) -> Path:
    path = tmp_path / "playtest_report.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# ── Template text ──────────────────────────────────────────────────────────

def test_template_grades_all_eight_criteria_by_name() -> None:
    for name in NAMES:
        assert f'"{name}"' in CS, name


def test_template_never_references_game_or_input_assemblies_directly() -> None:
    # Same rule as PlayModeSmoke: the asmdef has no Assembly-CSharp / Input
    # System reference, so these must be reached by reflection only.
    assert "using UnityEngine.InputSystem" not in CS
    assert "using TMPro" not in CS
    assert 'Type.GetType("UnityEngine.InputSystem.InputSystem, Unity.InputSystem")' in CS
    assert '"OnMissionComplete"' in CS and '"OnDeath"' in CS


def test_template_waits_on_fixed_updates_not_frame_counts() -> None:
    assert "WaitForFixedUpdate" in CS
    assert "Time.realtimeSinceStartup" in CS
    # Batchmode frames last ~30 us; a frame-count wait would make "10 s" meaningless.
    assert "i < 600" not in CS


def test_template_never_reassigns_scene_camera_target_texture() -> None:
    # Only the isolated copy camera may get a targetTexture.
    assert "cam.targetTexture" not in CS
    assert "capture.targetTexture = rt" in CS


def test_template_takes_three_screenshots_and_writes_report() -> None:
    for name in ("playtest_shot_t0.png", "playtest_shot_t10.png", "playtest_shot_end.png",
                 "playtest_report.json"):
        assert name in CS


def test_template_relaxes_background_input_for_batchmode() -> None:
    assert "backgroundBehavior" in CS and "IgnoreFocus" in CS


def test_template_never_reports_unmeasured_as_pass() -> None:
    # An aborted run grades the missing criteria unmeasurable.
    assert 'Grade(id, CriterionName(id), "unmeasurable"' in CS


def test_template_records_errors_instead_of_letting_the_runner_abort() -> None:
    # Without this the runner fails the test at the first logged error and no
    # playtest_report.json is ever written (measured on a built-in-RP project).
    assert "LogAssert.ignoreFailingMessages = true" in CS
    assert "LogAssert.ignoreFailingMessages = prevIgnore" in CS


def test_template_finds_micros_by_event_contract_not_class_name() -> None:
    # Generated classes are PlayerHealth / <Mission>Objectives, not Health / Objectives.
    assert 'FindComponentWithEvent("OnMissionComplete")' in CS
    assert 'FindComponentWithEvent("OnDeath")' in CS
    assert '.Name == "Health"' not in CS and '.Name == typeName' not in CS


def test_python_constants_match_template_filenames() -> None:
    from src import unity_playtest as up

    assert up._REPORT_FILENAME in CS
    for shot in up._SCRIPTED_SHOTS:
        assert shot in CS


# ── Drop-in ────────────────────────────────────────────────────────────────

def test_drop_assembly_default_leaves_the_smoke_path_unchanged(tmp_path: Path) -> None:
    dst = drop_playtest_assembly(tmp_path, TEMPLATE_DIR)
    assert sorted(p.name for p in dst.iterdir()) == ["PlayModeSmoke.Tests.asmdef", "PlayModeSmoke.cs"]


def test_drop_assembly_scripted_adds_the_playtest_beside_the_smoke(tmp_path: Path) -> None:
    dst = drop_playtest_assembly(tmp_path, TEMPLATE_DIR, scripted=True)
    assert sorted(p.name for p in dst.iterdir()) == [
        "PlayModePlaytest.cs", "PlayModeSmoke.Tests.asmdef", "PlayModeSmoke.cs"]


# ── Report parser ──────────────────────────────────────────────────────────

def test_parse_missing_report_is_a_harness_failure(tmp_path: Path) -> None:
    rep = parse_playtest_report(tmp_path / "playtest_report.json")
    assert not rep.harness_ok and not rep.passed
    assert "no playtest report" in rep.reason


def test_parse_malformed_json_is_a_harness_failure(tmp_path: Path) -> None:
    path = tmp_path / "playtest_report.json"
    path.write_text("{not json", encoding="utf-8")
    assert not parse_playtest_report(path).harness_ok


def test_parse_non_object_is_a_harness_failure(tmp_path: Path) -> None:
    assert not parse_playtest_report(_write(tmp_path, [1, 2])).harness_ok


def test_parse_all_pass(tmp_path: Path) -> None:
    rep = parse_playtest_report(_write(tmp_path, _report(["pass"] * 8)))
    assert rep.harness_ok and rep.passed
    assert rep.count("pass") == 8 and rep.failures == []
    assert rep.wall_seconds == 61.5


def test_unmeasurable_is_never_a_pass(tmp_path: Path) -> None:
    rep = parse_playtest_report(_write(tmp_path, _report(["pass"] * 7 + ["unmeasurable"])))
    assert rep.harness_ok and not rep.passed
    assert rep.count("unmeasurable") == 1


def test_failures_listed_and_rendered_worst_first(tmp_path: Path) -> None:
    rep = parse_playtest_report(_write(tmp_path, _report(
        ["pass", "fail", "pass", "fail", "unmeasurable", "pass", "pass", "pass"])))
    assert [c.id for c in rep.failures] == [2, 4]
    text = rep.render()
    assert text.splitlines()[0].startswith("SCRIPTED PLAYTEST 5/8 pass, 2 fail, 1 unmeasurable")
    assert "FAIL  2 input_moves_camera: d2" in text
    assert "?     5 win_reached: d5" in text


def test_unknown_verdict_is_a_harness_failure(tmp_path: Path) -> None:
    rep = parse_playtest_report(_write(tmp_path, _report(["pass"] * 7 + ["maybe"])))
    assert not rep.harness_ok and "unknown verdict" in rep.reason


def test_incomplete_criteria_are_a_harness_failure(tmp_path: Path) -> None:
    rep = parse_playtest_report(_write(tmp_path, _report(["pass"] * 6)))
    assert not rep.harness_ok and "expected 1..8" in rep.reason


def test_duplicate_criterion_is_a_harness_failure(tmp_path: Path) -> None:
    data = _report(["pass"] * 8)
    data["criteria"][7]["id"] = 7
    assert not parse_playtest_report(_write(tmp_path, data)).harness_ok


def test_harness_not_ok_carries_the_reason(tmp_path: Path) -> None:
    rep = parse_playtest_report(_write(tmp_path, _report(
        ["unmeasurable"] * 8, harness_ok=False, harness_note="harness exception: boom")))
    assert not rep.harness_ok and "boom" in rep.reason
    assert rep.render().startswith("SCRIPTED PLAYTEST HARNESS FAILURE")


def test_report_dataclass_default_is_not_passing() -> None:
    assert not ScriptedPlaytestReport(harness_ok=True).passed


# ── Flag plumbing ──────────────────────────────────────────────────────────

def test_batch_verify_command_adds_scripted_only_on_request(tmp_path: Path) -> None:
    from src.unity_batch import default_verify_command

    kw = {"python": "py", "repo_root": tmp_path, "project": tmp_path / "p", "config": tmp_path / "c"}
    assert "--scripted" not in default_verify_command(**kw)
    assert default_verify_command(**kw, scripted=True)[-1] == "--scripted"
