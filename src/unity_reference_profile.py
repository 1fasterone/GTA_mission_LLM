"""Real Unity reference assemblies for SDK Roslyn consumer checks.

R0 framework decision: framework member truth comes from the Unity Editor's
own reference assemblies, never from a copied Python member table.  The
selected-source Roslyn check (`unity_component_check.check_candidate`) binds
authored C# against exactly the paths this module resolves, so an inherited
MonoBehaviour member, a GetComponent overload or a UnityEngine type is judged
by the compiler that will later build the project.

Configuration (config.yaml)::

    component_api:
      unity_editor: C:/Program Files/Unity/Hub/Editor/6000.1.4f1
      package_assemblies: []   # optional: compiled package DLLs or folders

`unity_editor` is the Hub install root (the folder that contains `Editor/`).
Runtime module assemblies come from `Editor/Data/Managed/UnityEngine`
(UnityEngine*.dll only; UnityEditor assemblies are never runtime-visible) and
the .NET Standard 2.1 surface from `Editor/Data/NetStandard/ref/2.1.0`.

Packages (uGUI, TextMeshPro, Input System) compile per project and ship no
assembly inside the Editor.  `package_assemblies` may name compiled package
DLLs, or folders of them, from an already-imported project's
`Library/ScriptAssemblies`; `harvest_package_assemblies` (CLI:
`python main.py unity-reference-assemblies <compiled project>`) copies exactly
the ones a default script can see into one folder.  Without them, a namespace such as `TMPro` stays
unresolved; consumers report that as an unverified scope rather than as an
authoring error (see `unity_authored_check`).

Absence is a loud abstention with an explicit remedy, never a silent fallback
to an SDK-only compilation.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
from typing import Any, Mapping

from .ident import fhash


class ReferenceProfileUnavailable(RuntimeError):
    """No usable Unity reference profile is configured on this machine."""

    def __init__(self, message: str):
        super().__init__(f"[unity-references] {message}")


@dataclass(frozen=True)
class ReferenceProfile:
    """Sorted, de-duplicated reference assembly paths plus their identity."""

    editor: str
    editor_version: str
    paths: tuple[Path, ...]
    package_assemblies: tuple[str, ...]

    def describe(self) -> dict[str, Any]:
        """Portable evidence: assembly names and content hashes, no host paths."""
        return {
            "format": "unity-reference-profile/v1",
            "editor_version": self.editor_version,
            "assemblies": [{"name": p.name, "content_hash": fhash(p)} for p in self.paths],
            "package_assemblies": [Path(p).name for p in self.package_assemblies],
        }


_REMEDY = ("set component_api.unity_editor in config.yaml to a Unity Hub install "
           "root such as 'C:/Program Files/Unity/Hub/Editor/6000.1.4f1'")


def _settings(config: Mapping[str, Any] | None) -> Mapping[str, Any]:
    section = (config or {}).get("component_api") or {}
    if not isinstance(section, Mapping):
        raise ReferenceProfileUnavailable(
            f"component_api must be a mapping, got {type(section).__name__}; {_REMEDY}")
    return section


def _package_paths(entries: Any) -> list[Path]:
    if entries in (None, ""):
        return []
    if not isinstance(entries, (list, tuple)):
        raise ReferenceProfileUnavailable(
            "component_api.package_assemblies must be a list of DLL files or folders")
    found: list[Path] = []
    for raw in entries:
        path = Path(str(raw)).expanduser()
        if path.is_file() and path.suffix.lower() == ".dll":
            found.append(path)
        elif path.is_dir():
            # Editor-only package assemblies (*.Editor.dll) are never visible
            # to runtime scripts, so admitting them would bind code Unity's
            # player build rejects. Assembly-CSharp*.dll is the imported
            # project's OWN compiled scripts: admitting it would declare every
            # generated type twice (CS0433) and bind against stale source.
            found.extend(p for p in path.glob("*.dll")
                         if ".Editor" not in p.name
                         and not p.name.startswith("Assembly-CSharp"))
        else:
            raise ReferenceProfileUnavailable(
                f"package assembly path {str(path)!r} does not exist")
    return found


def unity_reference_profile(config: Mapping[str, Any] | None) -> ReferenceProfile:
    """Resolve the configured Unity reference profile or abstain loudly."""
    settings = _settings(config)
    editor_raw = str(settings.get("unity_editor") or "").strip()
    if not editor_raw:
        raise ReferenceProfileUnavailable(f"no Unity Editor configured; {_REMEDY}")
    editor = Path(editor_raw).expanduser()
    data = editor / "Editor" / "Data"
    managed = data / "Managed" / "UnityEngine"
    netstandard = data / "NetStandard" / "ref" / "2.1.0" / "netstandard.dll"
    if not managed.is_dir():
        raise ReferenceProfileUnavailable(
            f"{str(managed)!r} is missing — {editor_raw!r} is not a Unity Editor "
            f"install; {_REMEDY}")
    if not netstandard.is_file():
        raise ReferenceProfileUnavailable(
            f"{str(netstandard)!r} is missing from the configured Unity Editor; {_REMEDY}")
    engine = sorted(managed.glob("UnityEngine*.dll"))
    if not engine:
        raise ReferenceProfileUnavailable(
            f"no UnityEngine*.dll under {str(managed)!r}; {_REMEDY}")
    packages = _package_paths(settings.get("package_assemblies"))
    by_name: dict[str, Path] = {}
    for path in [*engine, netstandard, *packages]:
        resolved = path.resolve()
        # One assembly identity per file name: two copies of UnityEngine.UI.dll
        # would be CS0433 (type exists in both) for every uGUI reference.
        previous = by_name.get(resolved.name.lower())
        if previous is not None and previous != resolved:
            raise ReferenceProfileUnavailable(
                f"duplicate reference assembly {resolved.name!r}: "
                f"{str(previous)!r} and {str(resolved)!r}")
        by_name[resolved.name.lower()] = resolved
    paths = tuple(sorted(by_name.values(), key=lambda p: p.name.lower()))
    return ReferenceProfile(editor=str(editor), editor_version=editor.name,
                            paths=paths,
                            package_assemblies=tuple(str(p) for p in packages))


# ── harvesting package assemblies from a compiled project ───────────────────
#
# `package_assemblies` was empty on this machine, so every package namespace
# (UnityEngine.UI, TMPro, Unity.Cinemachine, UnityEngine.InputSystem ...) stayed
# unresolved, and rule 4 of `unity_authored_reject` had to let any CS0246 in a
# file that imports one of them ship as "unverified". Live, skydive_rings_v2
# 2026-12-08: `private RingCourseSystem _ringCourseSystem` (a type no script
# declares) shipped that way because Waypoint.cs imports UnityEngine.UI, and
# the Editor failed with CS0246.
#
# Which compiled assemblies a default script can see is not guessed from file
# names: Unity writes it down. `Library/Bee/artifacts/*.dag/Assembly-CSharp.rsp`
# is the compiler response file for the default assembly, one `-r:` line per
# reference. A harvested assembly is one that file references, whose asmdef
# lives in `Library/PackageCache` (a registry or git package, the same in every
# project that installs it), and that is not Editor-only. Project-owned
# assemblies (asmdefs under Assets/ or an embedded Packages/ folder) would
# declare one project's types for every project, and precompiled plugin DLLs
# are not compiled by Unity from source, so both stay out. Leaving an assembly
# out only keeps its namespace unresolved: rule 4 then records its errors as
# unverified, exactly as before. It never causes a false rejection.

HARVEST_FORMAT = "unity-package-assemblies/v1"
HARVEST_RECORD = "harvest.json"
_RSP_GLOB = "Library/Bee/artifacts/*.dag/Assembly-CSharp.rsp"
_RSP_REFERENCE_RE = re.compile(
    r'^-r:"?(?:.*[\/])?Library[\/]Bee[\/]artifacts[\/][^\/]+\.dag[\/]'
    r'(?P<name>[^\/"]+)\.ref\.dll"?\s*$')
_EDITOR_VERSION_RE = re.compile(r"^m_EditorVersion:\s*(\S+)", re.MULTILINE)


def _asmdef_names(root: Path) -> set[str]:
    """Assembly names declared by every asmdef under `root` (unreadable ones skipped)."""
    names: set[str] = set()
    if not root.is_dir():
        return names
    for asmdef in root.rglob("*.asmdef"):
        try:
            name = json.loads(asmdef.read_text(encoding="utf-8-sig")).get("name")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(name, str) and name.strip():
            names.add(name.strip())
    return names


def _rsp_references(rsp: Path) -> set[str]:
    return {hit.group("name") for line in rsp.read_text(encoding="utf-8-sig").splitlines()
            for hit in [_RSP_REFERENCE_RE.match(line.strip())] if hit}


def harvest_package_assemblies(project: Path | str, out_dir: Path | str) -> dict[str, Any]:
    """Copy the package assemblies `Assembly-CSharp` references into `out_dir`.

    `project` is a Unity project the Editor has compiled (its Library/ holds the
    response file and the built DLLs). `out_dir` is owned by the harvest: every
    `*.dll` already in it is replaced, so it never mixes two harvests. Writes
    `harvest.json` (the provenance: source project, Editor version, each
    assembly's content hash, what was left out and why) and returns it.

    Abstains loudly: no response file means the project was never compiled,
    and a referenced package assembly missing from Library/ScriptAssemblies
    means the compile did not finish; both raise ReferenceProfileUnavailable
    with the remedy.
    """
    project = Path(project).expanduser().resolve()
    out = Path(out_dir).expanduser()
    rsps = sorted(project.glob(_RSP_GLOB))
    if not rsps:
        raise ReferenceProfileUnavailable(
            f"{str(project)!r} has no {_RSP_GLOB}: the Unity Editor has not compiled it; "
            "open it in the Editor once or run `unity_cli.py e2e-verify` on it first")
    # A project that was also built for a player has one response file per
    # build graph. Keep only what EVERY default-assembly compile references.
    referenced = set.intersection(*(_rsp_references(rsp) for rsp in rsps))
    packaged = _asmdef_names(project / "Library" / "PackageCache")
    owned = _asmdef_names(project / "Assets") | _asmdef_names(project / "Packages")
    editor_only = sorted(n for n in referenced if ".Editor" in n or n.startswith("UnityEditor"))
    project_owned = sorted(n for n in referenced - set(editor_only) if n in owned)
    unpackaged = sorted(n for n in referenced - set(editor_only) - set(project_owned)
                        if n not in packaged)
    chosen = sorted(referenced - set(editor_only) - set(project_owned) - set(unpackaged))
    built = project / "Library" / "ScriptAssemblies"
    missing = [n for n in chosen if not (built / f"{n}.dll").is_file()]
    if missing:
        raise ReferenceProfileUnavailable(
            f"{len(missing)} referenced package assembly(ies) missing from {str(built)!r} "
            f"({', '.join(missing[:6])}): the Editor compile did not finish; recompile the "
            "project and harvest again")
    version_file = project / "ProjectSettings" / "ProjectVersion.txt"
    version_hit = (_EDITOR_VERSION_RE.search(version_file.read_text(encoding="utf-8"))
                   if version_file.is_file() else None)
    out.mkdir(parents=True, exist_ok=True)
    for stale in out.glob("*.dll"):
        stale.unlink()
    assemblies: dict[str, str] = {}
    for name in chosen:
        target = out / f"{name}.dll"
        shutil.copyfile(built / f"{name}.dll", target)
        assemblies[target.name] = fhash(target)
    record = {
        "format": HARVEST_FORMAT,
        "source_project": str(project),
        "editor_version": version_hit.group(1) if version_hit else None,
        "response_files": [str(rsp.relative_to(project)).replace("\\", "/") for rsp in rsps],
        "assemblies": assemblies,
        "left_out": {"editor_only": editor_only, "project_owned": project_owned,
                     "not_a_package_source_assembly": unpackaged},
    }
    (out / HARVEST_RECORD).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n",
                                      encoding="utf-8")
    return record
