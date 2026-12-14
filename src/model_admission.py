"""
Model admission check — may this model enter the animated-character library?

A model is admitted only if it has bones, the animation clips a kit needs, a
sensible size, a sane triangle count and a recorded, usable licence. The check
exists because 0 of the 86 converted Sketchfab character/enemy models carried
a rig or a clip (docs/KIT_ARENA_ACTION_ASSET_AUDIT.md), and nothing noticed.

Shape matches the other validators here: pure logic, reports findings, never
mutates anything, never raises on a bad model. Facts come from one of two
places, both of which only READ the model:

* `facts_from_convert_result` — the `<model>.convert.json` the Sketchfab
  converter writes (bones, clip names, size, tris), so a fresh download is
  judged without reopening Blender.
* `inspect_fbx` — a headless Blender import of any FBX, for models already in
  the library (their conversion record predates rigs, or does not exist).

Folder category is deliberately NOT an input: `character/` holds vehicles and
palm trees. Role is assigned in a kit manifest, not inferred here.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

from .blender.locator import find_blender

# ── Clip roles ───────────────────────────────────────────────────────────────
# A clip's role is decided by keywords in its (last path segment) name. Order
# matters only for names that match two roles; death is tested before attack
# ("death_hit"), attack before walk.
_ROLE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("death", ("death", "die", "dying", "dead", "defeat", "knockout", "ko")),
    ("attack", ("attack", "strike", "slash", "punch", "bite", "swing", "claw",
                "melee", "smash", "stab", "kick", "swipe")),
    ("walk", ("walk", "run", "move", "locomotion", "crawl", "fly", "hover",
              "slither", "scuttle", "jog", "sprint")),
    ("idle", ("idle", "stand", "breath", "wait", "rest")),
)

_EXACT_ONLY = frozenset({"ko", "die"})

ALL_ROLES = tuple(role for role, _ in _ROLE_KEYWORDS)


def _words(name: str) -> list[str]:
    """Lower-case word pieces of the last '|' or '/' segment of a clip name,
    with camelCase split ('WalkCycle' -> walk, cycle)."""
    last = re.split(r"[|/\\]", name)[-1]
    last = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", last)
    return [w for w in re.split(r"[^A-Za-z0-9]+", last.lower()) if w]


def classify_clip(name: str) -> Optional[str]:
    """The role a clip name plays, or None when it matches no role."""
    words = _words(name)
    for role, keys in _ROLE_KEYWORDS:
        for w in words:
            # whole-word match, plus stem match ('attacking', 'running');
            # the two short keys only match exactly so 'kobold' or 'diesel'
            # never classify.
            if any(w == k or (k not in _EXACT_ONLY and w.startswith(k)) for k in keys):
                return role
    return None


def clip_roles(names: Iterable[str]) -> dict[str, list[str]]:
    """role -> the clip names that fill it (unclassified clips are omitted)."""
    out: dict[str, list[str]] = {}
    for n in names:
        role = classify_clip(n)
        if role:
            out.setdefault(role, []).append(n)
    return out


# ── Facts, policy, report ────────────────────────────────────────────────────

@dataclass(frozen=True)
class ModelFacts:
    name: str
    bones: int = 0
    clip_names: tuple[str, ...] = ()
    tris: Optional[int] = None
    largest_dim_m: Optional[float] = None
    licence: Optional[str] = None       # catalog slug: cc0 / by / by-sa / by-nd ...
    attribution: Optional[str] = None
    source: str = "unknown"             # how the facts were obtained


@dataclass(frozen=True)
class AdmissionPolicy:
    required_roles: tuple[str, ...] = ("walk", "attack", "death")
    recommended_roles: tuple[str, ...] = ("idle",)
    min_bones: int = 1
    # Largest bounding-box dimension, metres. Wide enough for a rat and a
    # boss, tight enough to catch cm-for-m mistakes (0.02 m, 13 m).
    min_size_m: float = 0.3
    max_size_m: float = 4.5
    max_tris: int = 20000
    # CC-BY-ND forbids derivatives and converting + rig-retargeting is one, so
    # it is NOT admitted here even though the Sketchfab fetcher accepts it.
    allowed_licences: tuple[str, ...] = ("cc0", "by", "by-sa")
    require_attribution_for: tuple[str, ...] = ("by", "by-sa")


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str        # "error" blocks admission, "warn" does not
    message: str


@dataclass(frozen=True)
class AdmissionReport:
    facts: ModelFacts
    findings: tuple[Finding, ...] = field(default_factory=tuple)

    @property
    def errors(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "error")

    @property
    def admitted(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.facts.name,
            "admitted": self.admitted,
            "source": self.facts.source,
            "bones": self.facts.bones,
            "clips": list(self.facts.clip_names),
            "tris": self.facts.tris,
            "largest_dim_m": self.facts.largest_dim_m,
            "licence": self.facts.licence,
            "findings": [{"code": f.code, "severity": f.severity,
                          "message": f.message} for f in self.findings],
        }


def admit(facts: ModelFacts, policy: AdmissionPolicy = AdmissionPolicy()) -> AdmissionReport:
    """Judge one model. Missing evidence is a finding, never a silent pass."""
    out: list[Finding] = []

    if facts.bones < policy.min_bones:
        out.append(Finding("admit.no_rig", "error",
                           f"{facts.bones} bones: a static mesh cannot play clips"))

    roles = clip_roles(facts.clip_names)
    if not facts.clip_names:
        out.append(Finding("admit.no_clips", "error", "0 animation clips"))
    else:
        for role in policy.required_roles:
            if role not in roles:
                out.append(Finding(
                    "admit.missing_clip", "error",
                    f"no '{role}' clip (have: {', '.join(sorted(facts.clip_names))})"))
        for role in policy.recommended_roles:
            if role not in roles:
                out.append(Finding("admit.missing_recommended_clip", "warn",
                                   f"no '{role}' clip"))

    if facts.largest_dim_m is None:
        out.append(Finding("admit.size_unknown", "error", "size not measured"))
    elif not (policy.min_size_m <= facts.largest_dim_m <= policy.max_size_m):
        out.append(Finding(
            "admit.size_out_of_range", "error",
            f"largest dimension {facts.largest_dim_m:.2f} m outside "
            f"[{policy.min_size_m}, {policy.max_size_m}] m"))

    if facts.tris is None:
        out.append(Finding("admit.tris_unknown", "warn", "triangle count not measured"))
    elif facts.tris > policy.max_tris:
        out.append(Finding("admit.too_heavy", "error",
                           f"{facts.tris} triangles > {policy.max_tris}"))

    lic = (facts.licence or "").strip().lower()
    if not lic:
        out.append(Finding("admit.licence_unrecorded", "error",
                           "no licence recorded for this model"))
    elif lic not in policy.allowed_licences:
        out.append(Finding("admit.licence_not_allowed", "error",
                           f"licence '{lic}' not in {list(policy.allowed_licences)}"))
    elif lic in policy.require_attribution_for and not (facts.attribution or "").strip():
        out.append(Finding("admit.attribution_missing", "error",
                           f"licence '{lic}' requires attribution and none is recorded"))

    return AdmissionReport(facts=facts, findings=tuple(out))


# ── Facts from the converter's result ────────────────────────────────────────

def _uid_of(name: str) -> str:
    m = re.search(r"([0-9a-f]{32})$", name)
    return m.group(1) if m else ""


def _short_uid_of(name: str) -> str:
    """The 6-hex tag `copy_collection_into_project` leaves on a copied model
    (`<slug18>-<uid6>`). Only a hint: it must resolve to exactly one entry."""
    m = re.search(r"-([0-9a-f]{6})$", name)
    return m.group(1) if m else ""


def catalog_entry_for(name: str, entries: Iterable[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The Sketchfab catalog entry for a model: by its 32-hex uid, else by the
    6-hex tag of a copied model when that tag names exactly ONE entry. An
    ambiguous tag abstains (None), so the gate reports the licence as
    unrecorded rather than borrowing another model's."""
    entries = list(entries)
    uid = _uid_of(name)
    if uid:
        for e in entries:
            if e.get("sketchfab_uid") == uid or uid in str(e.get("filename", "")):
                return e
        return None
    tag = _short_uid_of(name)
    if not tag:
        return None
    hits = [e for e in entries
            if str(e.get("sketchfab_uid", "")).startswith(tag)
            or re.search(rf"-{tag}[0-9a-f]{{26}}", str(e.get("filename", "")))]
    return hits[0] if len(hits) == 1 else None


def facts_from_convert_result(result: dict[str, Any], name: str,
                              entry: Optional[dict[str, Any]] = None, *,
                              source: str = "convert.json") -> ModelFacts:
    size = result.get("size_after") or []
    return ModelFacts(
        name=name,
        bones=int(result.get("bones") or 0),
        clip_names=tuple(result.get("action_names") or ()),
        tris=result.get("tris"),
        largest_dim_m=max(size) if size else None,
        licence=(entry or {}).get("license"),
        attribution=(entry or {}).get("attribution"),
        source=source,
    )


# ── Facts from an FBX (headless Blender, read-only) ──────────────────────────

_INSPECT_SCRIPT = '''
import bpy, json, mathutils
FBX_IN = r"{fbx_in}"
result = {{"ok": False}}
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=FBX_IN)
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    mn = [1e18] * 3
    mx = [-1e18] * 3
    tris = 0
    for m in meshes:
        m.data.calc_loop_triangles()
        tris += len(m.data.loop_triangles)
        for c in m.bound_box:
            w = m.matrix_world @ mathutils.Vector(c)
            for i in range(3):
                mn[i] = min(mn[i], w[i])
                mx[i] = max(mx[i], w[i])
    dims = [round(mx[i] - mn[i], 4) for i in range(3)] if meshes else None
    result = {{"ok": True,
              "bones": sum(len(r.data.bones) for r in rigs),
              "action_names": sorted(a.name for a in bpy.data.actions),
              "tris": tris, "size_after": dims}}
except Exception as exc:
    result = {{"ok": False, "error": str(exc)}}
with open(r"{result_path}", "w", encoding="utf-8") as f:
    json.dump(result, f)
'''


def inspect_fbx(fbx_path: Path, *, blender_cfg: Optional[dict] = None,
                timeout: float = 120) -> Optional[dict[str, Any]]:
    """Import one FBX in headless Blender and return the same keys the
    converter records. None when Blender is missing, times out or the file
    will not import — a clean miss, the caller reports it as 'not inspected'."""
    cfg = blender_cfg or {}
    inst = find_blender(cfg.get("blender_path"))
    if inst is None:
        return None
    fbx_path = Path(fbx_path).resolve()
    with tempfile.TemporaryDirectory() as td:
        script = Path(td) / "inspect.py"
        result = Path(td) / "result.json"
        script.write_text(_INSPECT_SCRIPT.format(
            fbx_in=str(fbx_path).replace("\\", "/"),
            result_path=str(result).replace("\\", "/")), encoding="utf-8")
        try:
            subprocess.run([str(inst.path), "--background", "--factory-startup",
                            "--python", str(script)],
                           capture_output=True, timeout=timeout)
        except (subprocess.TimeoutExpired, OSError):
            return None
        if not result.exists():
            return None
        try:
            data = json.loads(result.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
    return data if data.get("ok") else None


def judge_fbx(fbx_path: Path, entries: Iterable[dict[str, Any]], *,
              blender_cfg: Optional[dict] = None,
              policy: AdmissionPolicy = AdmissionPolicy()) -> AdmissionReport:
    """Inspect one FBX and judge it. A model that cannot be inspected is
    reported as an error finding (loud), not skipped."""
    fbx_path = Path(fbx_path)
    name = fbx_path.stem
    entry = catalog_entry_for(name, entries)
    data = inspect_fbx(fbx_path, blender_cfg=blender_cfg)
    if data is None:
        return AdmissionReport(
            facts=ModelFacts(name=name, licence=(entry or {}).get("license"),
                             attribution=(entry or {}).get("attribution"),
                             source="not-inspected"),
            findings=(Finding("admit.not_inspected", "error",
                              "Blender missing, timed out, or the FBX would not import"),))
    return admit(facts_from_convert_result(data, name, entry, source="fbx-inspect"), policy)
