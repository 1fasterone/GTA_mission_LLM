"""Harvesting the package assemblies the authored-code checks bind against.

Live, skydive_rings_v2 2026-12-08: `component_api.package_assemblies` was
empty, so UnityEngine.UI stayed unresolved and rule 4 of
`unity_authored_reject` let `private RingCourseSystem _ringCourseSystem` (a
type no script declares) ship as "unverified" because Waypoint.cs imports
UnityEngine.UI. The Editor then failed with CS0246.

`harvest_package_assemblies` reads which assemblies a default script can see
from Unity's own response file, never from file names. The project trees here
are engineer-built fakes of a compiled project's Library/ (labeled test data);
no Unity install is needed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.unity_reference_profile import (HARVEST_FORMAT, HARVEST_RECORD,
                                         ReferenceProfileUnavailable, _package_paths,
                                         harvest_package_assemblies)


def _asmdef(path: Path, name: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"name": name}), encoding="utf-8")


def _rsp(project: Path, dag: str, names: list[str], extra: list[str] = ()) -> None:
    rsp = project / "Library" / "Bee" / "artifacts" / f"{dag}.dag" / "Assembly-CSharp.rsp"
    rsp.parent.mkdir(parents=True, exist_ok=True)
    lines = ["-target:library", '-out:"Library/Bee/artifacts/x.dag/Assembly-CSharp.dll"',
             '-r:"C:/Program Files/Unity/Editor/Data/Managed/UnityEngine/UnityEngine.CoreModule.dll"',
             *extra,
             *(f'-r:"Library/Bee/artifacts/{dag}.dag/{n}.ref.dll"' for n in names)]
    rsp.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _compiled_project(root: Path) -> Path:
    """A compiled project: four package assemblies, one project-owned, one
    embedded package, Editor assemblies, a precompiled plugin, and a test
    framework assembly the default assembly does not reference."""
    project = root / "Game"
    (project / "ProjectSettings").mkdir(parents=True)
    (project / "ProjectSettings" / "ProjectVersion.txt").write_text(
        "m_EditorVersion: 6000.1.4f1\nm_EditorVersionWithRevision: 6000.1.4f1 (x)\n",
        encoding="utf-8")
    cache = project / "Library" / "PackageCache"
    _asmdef(cache / "com.unity.ugui@1" / "Runtime" / "UGUI" / "UnityEngine.UI.asmdef",
            "UnityEngine.UI")
    _asmdef(cache / "com.unity.ugui@1" / "Runtime" / "TMP" / "Unity.TextMeshPro.asmdef",
            "Unity.TextMeshPro")
    _asmdef(cache / "com.unity.ugui@1" / "Editor" / "UnityEditor.UI.asmdef", "UnityEditor.UI")
    _asmdef(cache / "com.unity.cinemachine@3" / "Runtime" / "Unity.Cinemachine.asmdef",
            "Unity.Cinemachine")
    _asmdef(cache / "com.unity.cinemachine@3" / "Editor" / "Unity.Cinemachine.Editor.asmdef",
            "Unity.Cinemachine.Editor")
    _asmdef(cache / "com.unity.inputsystem@1" / "Unity.InputSystem.asmdef", "Unity.InputSystem")
    _asmdef(cache / "com.unity.test-framework@1" / "UnityEngine.TestRunner.asmdef",
            "UnityEngine.TestRunner")
    _asmdef(project / "Assets" / "Atmosphere" / "Atmosphere.asmdef", "Atmosphere")
    _asmdef(project / "Packages" / "com.local.vendor" / "Vendor.Runtime.asmdef",
            "Vendor.Runtime")
    built = project / "Library" / "ScriptAssemblies"
    built.mkdir(parents=True)
    for name in ("UnityEngine.UI", "Unity.TextMeshPro", "UnityEditor.UI", "Unity.Cinemachine",
                 "Unity.Cinemachine.Editor", "Unity.InputSystem", "UnityEngine.TestRunner",
                 "Atmosphere", "Vendor.Runtime", "Assembly-CSharp"):
        (built / f"{name}.dll").write_bytes(f"MZ {name}".encode())
    _rsp(project, "1900b0aE",
         ["Atmosphere", "Unity.Cinemachine", "Unity.Cinemachine.Editor", "Unity.InputSystem",
          "Unity.TextMeshPro", "UnityEditor.UI", "UnityEngine.UI", "Vendor.Runtime"],
         extra=['-r:"Library/PackageCache/com.unity.nuget.newtonsoft-json@3/Newtonsoft.Json.dll"'])
    return project


def test_only_package_runtime_assemblies_the_default_assembly_sees_are_kept(tmp_path):
    project = _compiled_project(tmp_path)
    out = tmp_path / "refs"
    record = harvest_package_assemblies(project, out)
    assert sorted(record["assemblies"]) == ["Unity.Cinemachine.dll", "Unity.InputSystem.dll",
                                            "Unity.TextMeshPro.dll", "UnityEngine.UI.dll"]
    assert record["left_out"] == {
        "editor_only": ["Unity.Cinemachine.Editor", "UnityEditor.UI"],
        "project_owned": ["Atmosphere", "Vendor.Runtime"],
        "not_a_package_source_assembly": [],
    }
    # The test framework is compiled but the default assembly does not
    # reference it; Newtonsoft is a precompiled plugin, not a dag reference.
    assert not (out / "UnityEngine.TestRunner.dll").exists()
    assert not (out / "Newtonsoft.Json.dll").exists()
    assert record["format"] == HARVEST_FORMAT
    assert record["editor_version"] == "6000.1.4f1"
    assert json.loads((out / HARVEST_RECORD).read_text(encoding="utf-8")) == record
    assert sorted(p.name for p in _package_paths([str(out)])) == sorted(record["assemblies"])


def test_a_harvest_replaces_the_previous_one(tmp_path):
    project = _compiled_project(tmp_path)
    out = tmp_path / "refs"
    out.mkdir()
    (out / "Stale.Package.dll").write_bytes(b"MZ stale")
    harvest_package_assemblies(project, out)
    assert not (out / "Stale.Package.dll").exists()


def test_a_reference_only_some_build_graphs_share_is_left_out(tmp_path):
    """A project also built for a player has a second response file: keep what
    EVERY default-assembly compile references."""
    project = _compiled_project(tmp_path)
    _rsp(project, "player", ["Unity.Cinemachine", "UnityEngine.UI"])
    record = harvest_package_assemblies(project, tmp_path / "refs")
    assert sorted(record["assemblies"]) == ["Unity.Cinemachine.dll", "UnityEngine.UI.dll"]
    assert len(record["response_files"]) == 2


def test_a_project_the_editor_never_compiled_abstains_with_the_remedy(tmp_path):
    project = tmp_path / "Fresh"
    project.mkdir()
    with pytest.raises(ReferenceProfileUnavailable, match="has not compiled it"):
        harvest_package_assemblies(project, tmp_path / "refs")


def test_an_unfinished_compile_abstains_instead_of_harvesting_part_of_it(tmp_path):
    project = _compiled_project(tmp_path)
    (project / "Library" / "ScriptAssemblies" / "Unity.InputSystem.dll").unlink()
    with pytest.raises(ReferenceProfileUnavailable, match="Unity.InputSystem"):
        harvest_package_assemblies(project, tmp_path / "refs")


def test_the_cli_writes_the_harvest_and_names_the_config_line(tmp_path, capsys):
    """An explicit --out needs no config.yaml: CI has none (it is gitignored),
    and the first CI run of #331 failed reading it."""
    from cli.unity_project import unity_reference_assemblies
    project = _compiled_project(tmp_path)
    out = tmp_path / "refs"
    unity_reference_assemblies(str(project), out=str(out),
                               config=str(tmp_path / "no_such_config.yaml"))
    assert (out / "UnityEngine.UI.dll").is_file()
    printed = capsys.readouterr().out
    assert "4 package assembly(ies)" in printed
    assert "component_api.package_assemblies" in printed


def test_the_cli_default_destination_comes_from_the_config(tmp_path):
    from cli.unity_project import unity_reference_assemblies
    project = _compiled_project(tmp_path)
    root = tmp_path / "unity_out"
    config = tmp_path / "config.yaml"
    config.write_text(f"unity_pipeline:\n  unity_output_dir: {root.as_posix()}\n",
                      encoding="utf-8")
    unity_reference_assemblies(str(project), out=None, config=str(config))
    harvested = root / "_reference_assemblies" / "6000.1.4f1"
    assert (harvested / "UnityEngine.UI.dll").is_file()
    assert (harvested / HARVEST_RECORD).is_file()
