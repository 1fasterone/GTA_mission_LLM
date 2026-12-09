"""
Pydantic schema models for Unity project generation.
Two stages:
  UnitySchema (raw) — plain English descriptions, no package IDs
  UnitySchema (resolved) — package IDs + versions filled by RAG/lookup

The schema is the IR (intermediate representation) for the full multimodal
compiler pipeline. Steps 4-6 are deterministic; only Steps 2-3 are LLM-driven.
"""

from __future__ import annotations
import re
from typing import Any, Literal, Optional, get_args
from pydantic import BaseModel, Field, field_validator, model_validator

from .micro.code_fields import CodeField, CodeMethod
from .atoms.base import AtomInvocation


# ── Core engine literals ───────────────────────────────────────────────────────

GameType       = Literal["2D", "2.5D", "3D", "VR", "top_down", "2d_topdown", "isometric"]
Platform       = Literal["pc", "mobile", "console", "webgl", "all"]
RenderPipeline = Literal["URP", "HDRP", "builtin"]
UnityVersion   = Literal["6000.0", "6000.1", "6000.4", "2022.3", "2021.3"]
ScriptType     = Literal[
    "player", "camera", "game_manager", "enemy",
    "collectible", "ui_manager", "audio_manager", "health",
    "dialogue_manager", "mesh_builder", "procedural_mesh",
    "level_generator", "greybox_level_generator", "material_palette", "custom"
]
ScriptAttach   = Literal["player", "camera", "game_manager", "systems"]
VisualStyle    = Literal["cartoon", "realistic", "low_poly", "stylized", "pixel_art", "retro"]
FeatureFlag    = Literal[
    "physics", "ui_toolkit", "input_system", "cinemachine",
    "tilemaps", "navmesh", "audio", "networking",
    "addressables", "localization", "timeline", "animation_rigging",
    # Composition already owns these subsystems and Step 3 explicitly
    # advertises them.  Keep this closed vocabulary in sync with that prompt
    # so strict normalization never discards a documented feature request.
    "inventory", "dialogue", "npc_dialog", "vfx", "scene_transition",
]
TriggerType    = Literal["on_start", "on_enter_zone", "on_enemy_death", "on_pickup", "on_timer", "manual"]
AudioCategory  = Literal["music", "sfx", "ambient", "voice"]
MeshType       = Literal["terrain", "room", "road", "water", "custom"]

# ── Multimodal IR literals ────────────────────────────────────────────────────

AudioGenMethod    = Literal["sfxr", "stable_audio", "elevenlabs", "procedural", "recorded"]
MaterialGenMethod = Literal["procedural", "substance", "sdxl", "imported"]
ModelCategory     = Literal["vehicle", "character", "prop", "environment"]
ModelGenMethod    = Literal["blender_microgen", "parametric_base", "imported"]
VfxType           = Literal["particle", "volumetric", "shader_fx"]
ShaderLanguage    = Literal["shadergraph", "hlsl", "glsl"]
BTNodeType        = Literal["sequence", "selector", "action", "condition", "decorator"]
WiringType        = Literal["uses", "triggers", "references", "contains"]
CharacterRole     = Literal["player", "npc", "enemy", "boss", "companion"]
MissionObjType    = Literal["reach", "collect", "defeat", "survive", "escort", "timer"]
WeatherType       = Literal["clear", "rain", "storm", "snow", "fog", "wind", "overcast"]
WorldScale        = Literal["tiny", "small", "medium", "large", "massive"]
AIBehaviorKind    = Literal["idle", "patrol", "guard", "chase", "flee", "attack", "custom"]

# ── Validation sets ───────────────────────────────────────────────────────────

_VALID_GAME_TYPES:    frozenset[str] = frozenset(get_args(GameType))
_VALID_PLATFORMS:     frozenset[str] = frozenset(get_args(Platform))
_VALID_PIPELINES:     frozenset[str] = frozenset(get_args(RenderPipeline))
_VALID_VERSIONS:      frozenset[str] = frozenset(get_args(UnityVersion))
_VALID_SCRIPT_TYPES:  frozenset[str] = frozenset(get_args(ScriptType))
FEATURE_FLAG_VALUES:   tuple[str, ...] = get_args(FeatureFlag)
_VALID_FEATURES:       frozenset[str] = frozenset(FEATURE_FLAG_VALUES)
_VALID_VISUAL_STYLES: frozenset[str] = frozenset(get_args(VisualStyle))
_VALID_TRIGGERS:      frozenset[str] = frozenset(get_args(TriggerType))
_VALID_CATEGORIES:    frozenset[str] = frozenset(get_args(AudioCategory))
_VALID_MESH_TYPES:    frozenset[str] = frozenset(get_args(MeshType))

_VALID_AUDIO_GEN:     frozenset[str] = frozenset(get_args(AudioGenMethod))
_VALID_MAT_GEN:       frozenset[str] = frozenset(get_args(MaterialGenMethod))
_VALID_MODEL_CAT:     frozenset[str] = frozenset(get_args(ModelCategory))
_VALID_MODEL_GEN:     frozenset[str] = frozenset(get_args(ModelGenMethod))
_VALID_VFX_TYPE:      frozenset[str] = frozenset(get_args(VfxType))
_VALID_SHADER_LANG:   frozenset[str] = frozenset(get_args(ShaderLanguage))
_VALID_BT_NODE:       frozenset[str] = frozenset(get_args(BTNodeType))
_VALID_WIRING:        frozenset[str] = frozenset(get_args(WiringType))
_VALID_CHAR_ROLE:     frozenset[str] = frozenset(get_args(CharacterRole))
_VALID_MISSION_OBJ:   frozenset[str] = frozenset(get_args(MissionObjType))
_VALID_WEATHER:       frozenset[str] = frozenset(get_args(WeatherType))
_VALID_WORLD_SCALE:   frozenset[str] = frozenset(get_args(WorldScale))
_VALID_AI_BEH:        frozenset[str] = frozenset(get_args(AIBehaviorKind))

# The one scene cap. `UnitySchema.scene_specs` enforces it, the Step 3 clamp
# reads it back off that field (unity_schema_clamp._cap), the programmatic
# fixer applies it to `scenes`, the concept-scene rescue budgets against it and
# the Step 3 prompt states it. The neon_fugitive brief names 9 scenes (six
# districts, a menu, a boss arena, credits); the old cap of 8 dropped its boss
# arena in two of eleven live runs and orphaned the entities listed there.
# The compiler-owned "Main" hub is inserted after the cap and is not counted.
SCENE_CAP = 12

# The schema deliberately accepts a small number of common aliases so the
# pipeline can recover from harmless model vocabulary drift.  A fallback to a
# default is different: it changes the game the user asked for.  Keep those
# repairs in the IR rather than silently erasing their cause.
NORMALIZATION_META_KEY = "normalization"
NORMALIZATION_FORMAT = "game-o-matic/schema-normalization/v1"
_NORMALIZATION_INPUT_KEY = "_compiler_normalization_input"

_PLATFORM_ALIASES = {
    "android": "mobile", "ios": "mobile", "iphone": "mobile",
    "ipad": "mobile", "phone": "mobile", "smartphone": "mobile",
    "tablet": "mobile", "handheld": "mobile", "touch": "mobile",
    "windows": "pc", "mac": "pc", "macos": "pc", "linux": "pc",
    "desktop": "pc", "standalone": "pc", "steam": "pc",
    "web": "webgl", "browser": "webgl", "html5": "webgl",
    "switch": "console", "playstation": "console", "ps5": "console",
    "xbox": "console", "quest": "mobile",
    "cross_platform": "all", "multiplatform": "all", "any": "all",
}
_LOCOMOTION_ALIASES = {
    "driving": "drive", "car": "drive", "vehicle": "drive", "racing": "drive",
    "flying": "fly", "flight": "fly",
    "swimming": "swim", "underwater": "swim", "diving": "swim",
    "walking": "walk", "running": "walk", "on_foot": "walk",
    "none": "none", "static": "none", "pointer": "none", "mouse": "none",
    "point_and_click": "none", "ui": "none", "menu": "none",
    "stationary": "none", "no_movement": "none", "n/a": "none",
}
_GAME_TYPE_ALIASES = frozenset({
    "2d", "2.5d", "3d", "vr", "2d_topdown", "2d topdown", "2d-topdown",
    "flat top_down", "flat topdown", "top_down", "topdown", "top-down",
    "isometric", "iso",
})
_PIPELINE_ALIASES = frozenset({
    "universal", "urp", "lightweight", "lwrp", "high definition", "hdrp", "hd",
    "builtin", "built-in", "built_in", "standard", "legacy",
})


def _normalization_issue(field: str, raw: Any, normalized: Any) -> dict[str, Any] | None:
    """Return a report entry only when validation had to discard intent."""
    if field == "features":
        if not isinstance(raw, list):
            return {"field": field, "input": raw, "normalized": normalized,
                    "reason": "expected a list of supported feature flags"}
        dropped = [str(item) for item in raw
                   if str(item).lower().strip() not in _VALID_FEATURES]
        if dropped:
            return {"field": field, "input": raw, "normalized": normalized,
                    "dropped": dropped, "reason": "unsupported feature flags"}
        return None

    text = str(raw).strip()
    if field == "color_space" and text.title() == "Gamma" and normalized == "Linear":
        return {
            "field": field,
            "input": raw,
            "normalized": normalized,
            "reason": "URP/HDRP requires Linear color space",
        }
    accepted = {
        "game_type": text.lower() in _GAME_TYPE_ALIASES,
        "platform": text.lower().replace("-", "_") in (_VALID_PLATFORMS | _PLATFORM_ALIASES.keys()),
        "locomotion": text.lower() in ({"walk", "drive", "fly", "swim", "none"} | _LOCOMOTION_ALIASES.keys()),
        "render_pipeline": text.upper() in {item.upper() for item in _VALID_PIPELINES} or text.upper() in {item.upper() for item in _PIPELINE_ALIASES},
        "unity_version": bool(re.search(r"(?:6000|6)\.(\d+)", text)
                              or re.fullmatch(r"(?:unity\s+)?(?:6|6000)", text, re.IGNORECASE)
                              or "2022" in text or "2021" in text
                              or text in _VALID_VERSIONS),
        "visual_style": text.lower().replace("-", "_").replace(" ", "_") in _VALID_VISUAL_STYLES,
        "color_space": text.title() in {"Linear", "Gamma"},
    }.get(field, True)
    if accepted:
        return None
    return {"field": field, "input": raw, "normalized": normalized,
            "reason": "unsupported value; compiler default applied"}

# ── Hex color helpers ──────────────────────────────────────────────────────────

_HEX_RE = re.compile(r'^#[0-9A-Fa-f]{6}$')


def _norm_hex(v: str, default: str = "#FFFFFF") -> str:
    """Normalise a CSS hex color to #RRGGBB uppercase, or return default."""
    s = str(v).strip()
    if not s.startswith('#'):
        s = '#' + s
    s = s.upper()
    return s if _HEX_RE.match(s) else default


def _role_key(name: str) -> str:
    """Single-token comparable form of a character/entity name.

    Schema entity names are single-token by parser requirement
    ("GrandmaEdna"), while CharacterSpec names may carry the display form
    ("Grandma Edna") -- both collapse to "grandmaedna" so the role-graph
    cross-check (UnitySchema.enforce_role_graph) can match them.
    """
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


_DEFAULT_PALETTES: dict[str, dict[str, str]] = {
    "cartoon":   {"name": "Cartoon",   "primary": "#4A90E2", "secondary": "#7ED321",
                  "accent": "#F5A623", "background": "#87CEEB", "trim": "#FFFFFF"},
    "realistic": {"name": "Realistic", "primary": "#8B6355", "secondary": "#5D8A5E",
                  "accent": "#C19A6B", "background": "#4A7FA5", "trim": "#BDC3C7"},
    "low_poly":  {"name": "LowPoly",   "primary": "#E74C3C", "secondary": "#27AE60",
                  "accent": "#F1C40F", "background": "#2980B9", "trim": "#ECF0F1"},
    "stylized":  {"name": "Stylized",  "primary": "#9B59B6", "secondary": "#1ABC9C",
                  "accent": "#E67E22", "background": "#2C3E50", "trim": "#F0F0F0"},
    "pixel_art": {"name": "PixelArt",  "primary": "#3498DB", "secondary": "#2ECC71",
                  "accent": "#E74C3C", "background": "#1A1A2E", "trim": "#FFFFFF"},
    "retro":     {"name": "Retro",     "primary": "#FF6B35", "secondary": "#004E89",
                  "accent": "#F7C59F", "background": "#1A1A2E", "trim": "#EBEBEB"},
}


# ── Existing schema primitives (preserved for backward compatibility) ──────────

class StoryBeat(BaseModel):
    id:          str
    label:       str
    description: str
    trigger:     str = "manual"

    @field_validator("trigger", mode="before")
    @classmethod
    def normalise_trigger(cls, v: str) -> str:
        t = str(v).lower().strip().replace("-", "_").replace(" ", "_")
        return t if t in _VALID_TRIGGERS else "manual"


class AudioTrack(BaseModel):
    name:        str
    description: str
    loop:        bool = True
    category:    str  = "music"

    @field_validator("category", mode="before")
    @classmethod
    def normalise_category(cls, v: str) -> str:
        c = str(v).lower().strip()
        return c if c in _VALID_CATEGORIES else "music"


class ProceduralMesh(BaseModel):
    name:        str
    description: str
    mesh_type:   str = "custom"
    resolution:  int = 32

    @field_validator("mesh_type", mode="before")
    @classmethod
    def normalise_mesh_type(cls, v: str) -> str:
        t = str(v).lower().strip()
        return t if t in _VALID_MESH_TYPES else "custom"

    @field_validator("resolution", mode="before")
    @classmethod
    def clamp_resolution(cls, v) -> int:
        try:
            return max(8, min(128, int(v)))
        except (TypeError, ValueError):
            return 32


EntityShape     = Literal["cube", "sphere", "capsule", "cylinder", "quad", "plane"]
EntityPlacement = Literal["single", "line", "ring", "grid", "scatter", "path"]
EntityColorRole = Literal["primary", "secondary", "accent", "trim", "background"]

_VALID_ENTITY_SHAPES:     frozenset[str] = frozenset(get_args(EntityShape))
_VALID_ENTITY_PLACEMENTS: frozenset[str] = frozenset(get_args(EntityPlacement))
_VALID_ENTITY_ROLES:      frozenset[str] = frozenset(get_args(EntityColorRole))

# World extent every position field is clamped to. Ground (X/Z) and altitude
# (Y) have separate limits because they bound different things: X/Z is the
# footprint terrain and packing have to cover, Y is how far a scene can rise or
# drop. A VerticalCorridor is sized from the brief's altitude figures up to
# MAX_ALTITUDE_M (src/unity_layout_archetype._CORRIDOR_HEIGHT_MAX reads it from
# here). With one shared ±2000 clamp, a 4000 m skydive laid out correctly in
# memory, and reloading its saved schema moved every group above 2000 m onto
# the aircraft at the clamp.
MAX_WORLD_XZ:   float = 2000.0
MAX_ALTITUDE_M: float = 12_000.0


def _clamp_xyz(nums: list[float]) -> list[float]:
    """[x, y, z] clamped to the world extent: X/Z to ±MAX_WORLD_XZ, Y to
    ±MAX_ALTITUDE_M."""
    x, y, z = nums[:3]
    return [max(-MAX_WORLD_XZ, min(MAX_WORLD_XZ, x)),
            max(-MAX_ALTITUDE_M, min(MAX_ALTITUDE_M, y)),
            max(-MAX_WORLD_XZ, min(MAX_WORLD_XZ, z))]


def _clamp_points(v, cap: int, allow_bank: bool = False) -> list:
    """Shared coercion for point-list fields: ≤ `cap` [x, y, z] float triples,
    dropping anything malformed. With `allow_bank`, an optional 4th component
    is kept as a bank angle (degrees of roll about the direction of travel)
    clamped to ±45 — a zero bank is dropped back to a plain triple so
    unbanked schemas stay byte-identical downstream."""
    if not isinstance(v, list):
        return []
    width = 4 if allow_bank else 3
    out: list[list[float]] = []
    for p in v[:cap]:
        try:
            nums = [float(x) for x in list(p)[:width]]
        except (TypeError, ValueError):
            continue
        while len(nums) < 3:
            nums.append(0.0)
        point = _clamp_xyz(nums)
        if allow_bank and len(nums) > 3:
            bank = max(-45.0, min(45.0, nums[3]))
            if bank != 0.0:
                point.append(bank)
        out.append(point)
    return out


# Kinds that can never BE the player, so may never hold the "Player" tag.
# Deliberately a denylist of scenery/hostile kinds rather than an allowlist:
# the player is not always kind="player" — a racing scaffold's PlayerKart is
# kind="vehicle" and must keep the tag (see src/unity_racetrack.py).
_NEVER_PLAYER_KINDS: frozenset[str] = frozenset({
    "prop", "obstacle", "pickup", "ground", "road", "rail", "tree", "building",
    "crowd", "npc", "enemy", "fx", "hazard", "item", "ramp", "platform",
    "wall", "decor", "weapon",
})


class EntitySpec(BaseModel):
    """A prompt-derived group of scene objects: N primitives placed by a rule.

    This is the Tier-2 vocabulary that lets a concept's *content* reach the
    scene — "6 rival cars", "a ring of buildings", "a crowd of spheres" — instead
    of the one hardcoded player+enemy the base scene emits. A deterministic
    bootstrap turns each EntitySpec into `count` GameObjects at the given layout.
    """
    name:       str   = "Entities"
    kind:       str   = "prop"
    count:      int   = 1
    shape:      str   = "cube"
    placement:  str   = "single"
    color_role: str   = "accent"
    spacing:    float = 2.0
    radius:     float = 8.0
    scale:      float = 1.0
    tag:        str   = "Untagged"
    behavior:   str   = ""
    # 2-5 plain words describing the physical object ("pine tree", "wooden
    # ramp", "hanging banner") — steers the per-entity asset-catalog match so
    # the group spawns a fitting real model instead of the shared default prop.
    # "default prop" is the escape hatch that keeps Models/Defaults' Prop.fbx.
    model_hint: str   = ""
    # Live Sketchfab search query (Tier S, src/unity_entity_asset_resolver.py) —
    # deliberately SEPARATE from model_hint, which drives literal keyword-overlap
    # matching against Kenney's short curated tags (src/unity_asset_catalog.py);
    # an evocative multi-word phrase reused there would dilute that scoring.
    # Normally filled by src/unity_sketchfab_translator.py (a shared project
    # style brief + this entity's noun phrase) so independently-sourced
    # Sketchfab picks read as one art direction instead of "constructed chaos".
    # Empty -> the resolver falls back to model_hint / tokenized entity name.
    sketchfab_query: str = ""
    atoms:      list[AtomInvocation] = Field(default_factory=list)
    # placement == "path": world-space [x, y, z] points (y = elevation!). The
    # spawner lays the instances along this polyline AND emits a "Waypoints"
    # container of empty GameObjects at the points — winding roads, patrol
    # routes, and racing lines that waypoint-following AI can consume.
    # An optional 4th component per point is a BANK angle: degrees of roll
    # about the direction of travel (clamped ±45; negative leans the surface
    # left, positive right), linearly interpolated between points exactly
    # like elevation — consumed by tiled groups (path_width > 0) to build
    # banked corners and off-camber sections.
    path_points: list[list[float]] = Field(default_factory=list)
    # placement == "path" only: cross-track width in meters. 0.0 (default) =
    # legacy behavior — spread `count` instances evenly along the polyline.
    # > 0.0 = TILE mode: the spawner width-normalizes the resolved model to
    # this many meters across, derives the instance count from the path's arc
    # length / segment length (authored `count` is only a fallback when the
    # model can't be measured), and lays segments end-to-end facing the path
    # tangent — continuous road ribbons and guardrails instead of scattered
    # pieces.
    path_width: float = 0.0
    # World-space Y this group's instances sit at — the altitude/depth axis a
    # ground-plane layout has no way to express. 0.0 (default) = let the
    # spatial primitive decide (src/unity_spatial.py): on a surface game that
    # means the floor, and in a volume game (fly/swim locomotion) it means the
    # altitude tier of this group's kind. A non-zero value is an explicit
    # authored altitude and always wins over the derived tier.
    elevation:  float = 0.0
    # World-space [x, z] center this group is packed into by src/unity_layout.py
    # (Step 5 of the pipeline) — every group used to spawn centered on the
    # scene origin regardless of `radius`, so distinct groups (e.g. a ring of
    # buildings and a ring of vehicles, both radius=8) landed on the exact
    # same circle and stacked. [0, 0] until the layout pass runs.
    origin_offset: list[float] = Field(default_factory=lambda: [0.0, 0.0])
    # Bounding radius (world units) of this group's footprint AFTER layout —
    # used both for non-overlapping group packing and for sizing the scene's
    # ground plane to the content instead of a fixed constant. 0.0 = not yet
    # computed (placement == "path", or the layout pass hasn't run).
    group_radius: float = 0.0
    # Baked-deterministic per-instance [x, y, z] world positions computed by
    # the layout pass for placement in {single, line, ring, grid, scatter} —
    # supersedes EntitySpawner's runtime PlaceAt() formulas (which only knew
    # about ONE group at a time and, for "scatter", ignored `spacing`/scale
    # entirely) with positions that already account for group_radius packing,
    # scale-derived footprint, and guaranteed minimum inter-instance spacing.
    # Empty -> spawner falls back to its legacy runtime formulas (2D archetypes
    # never populate this).
    instance_positions: list[list[float]] = Field(default_factory=list)
    # Baked per-instance facing (yaw, degrees about world Y) parallel to
    # `instance_positions` — for groups whose orientation matters, e.g. a
    # starting grid aligned to the race direction (src/unity_racetrack.py).
    # Authored by deterministic scaffolds, never by the LLM. Empty -> the
    # spawner leaves each instance at the model's default rotation.
    instance_yaws: list[float] = Field(default_factory=list)
    # Z-axis tilt in degrees (2D games only — rotates the entity's transform,
    # which a BoxCollider2D follows correctly, giving a genuinely sloped
    # collision surface, not just a sloped-looking sprite). For a ramp prop
    # (model_hint mentions "ramp"): 0.0 (default) = un-authored; the fixer
    # (unity_pipeline.py's _apply_ramp_tilts) assigns a sensible default when
    # the LLM leaves this at 0 on an entity it clearly intends as a ramp,
    # rather than requiring the schema-fill step to reason about slope
    # geometry itself. Positive tilts right side up, negative left side up.
    tilt_deg: float = 0.0

    @field_validator("tilt_deg", mode="before")
    @classmethod
    def _clamp_tilt(cls, v) -> float:
        try:
            return max(-60.0, min(60.0, float(v)))
        except (TypeError, ValueError):
            return 0.0

    @field_validator("path_points", mode="before")
    @classmethod
    def _clamp_path(cls, v) -> list:
        """Coerce to ≤ 64 [x, y, z] (or [x, y, z, bank°]) points; the bank
        angle is clamped to ±45 and dropped when 0. Drop anything malformed."""
        return _clamp_points(v, 64, allow_bank=True)

    @field_validator("instance_positions", mode="before")
    @classmethod
    def _clamp_instance_positions(cls, v) -> list:
        """Coerce to ≤ 200 [x, y, z] float triples (matches `count`'s cap)."""
        return _clamp_points(v, 200)

    @field_validator("instance_yaws", mode="before")
    @classmethod
    def _clamp_instance_yaws(cls, v) -> list:
        """Coerce to ≤ 200 floats wrapped into [-360, 360]; drop malformed."""
        try:
            return [max(-360.0, min(360.0, float(x))) for x in list(v)[:200]]
        except (TypeError, ValueError):
            return []

    @field_validator("origin_offset", mode="before")
    @classmethod
    def _clamp_offset(cls, v) -> list:
        """Coerce to exactly [x, z] floats, clamped to a sane world range."""
        try:
            nums = [float(x) for x in list(v)[:2]]
        except (TypeError, ValueError):
            return [0.0, 0.0]
        while len(nums) < 2:
            nums.append(0.0)
        return [max(-MAX_WORLD_XZ, min(MAX_WORLD_XZ, n)) for n in nums]

    @field_validator("elevation", mode="before")
    @classmethod
    def _clamp_elevation(cls, v) -> float:
        """Clamped to the same altitude range instance positions use, so an
        authored altitude can't push a group outside anything that has to
        contain it — and a laid-out altitude survives a JSON round trip."""
        try:
            return max(-MAX_ALTITUDE_M, min(MAX_ALTITUDE_M, float(v)))
        except (TypeError, ValueError):
            return 0.0

    @field_validator("group_radius", mode="before")
    @classmethod
    def _clamp_group_radius(cls, v) -> float:
        try:
            return max(0.0, min(MAX_WORLD_XZ, float(v)))
        except (TypeError, ValueError):
            return 0.0

    @field_validator("path_width", mode="before")
    @classmethod
    def _clamp_path_width(cls, v) -> float:
        try:
            return max(0.0, min(100.0, float(v)))
        except (TypeError, ValueError):
            return 0.0

    @field_validator("model_hint", mode="before")
    @classmethod
    def _clamp_model_hint(cls, v) -> str:
        """Lowercase, ≤ 6 plain words — a search phrase, not a sentence."""
        words = re.sub(r"[^a-z0-9\s-]", " ", str(v or "").lower()).split()
        return " ".join(words[:6])

    @model_validator(mode="after")
    def _reserve_player_tag(self) -> "EntitySpec":
        """"Player" is a SINGLETON tag — only a kind="player" entity may hold it.

        Every player-facing lookup in the generated game is
        `GameObject.FindWithTag("Player")`: the camera rig mounts to it, the
        weapon mounts to its eye, and enemy AI chases it. Unity returns an
        arbitrary match when several objects share a tag, so one mis-tagged prop
        silently captures all of them. Hit live on AstralArena, where the LLM
        tagged a "WeaponModels" prop group "Player": the camera locked onto the
        prop (no first-person view, no follow), the gun never mounted because
        the prop has no eye transform, and the real player still turned under
        mouse look — so the swarm chasing it appeared to swing around with the
        mouse. Every one of those symptoms was this single tag.
        """
        if self.tag == "Player" and (self.kind or "").lower() in _NEVER_PLAYER_KINDS:
            self.tag = "Untagged"
        return self

    @model_validator(mode="after")
    def _no_enemy_firing_squad(self) -> "EntitySpec":
        """A group of enemies is a crowd, not a parade.

        "line" places instances evenly along a single axis, which is right for
        fence posts and start grids but makes a combat encounter read as a row
        of models standing shoulder to shoulder facing the player — the exact
        "still clumped up" look, because a line concentrates every instance in
        one band. Enemies get scattered instead. Groups that carry authored
        positions (a racetrack start grid) never reach the layout pass at all,
        so this cannot disturb them.
        """
        if (self.kind or "").lower() == "enemy" and self.placement == "line" \
                and self.count > 2 and not self.instance_positions:
            self.placement = "scatter"
        return self

    @field_validator("count", mode="before")
    @classmethod
    def _clamp_count(cls, v) -> int:
        try:
            return max(0, min(200, int(v)))
        except (TypeError, ValueError):
            return 1

    @field_validator("shape", mode="before")
    @classmethod
    def _clamp_shape(cls, v: str) -> str:
        s = str(v).strip().lower()
        return s if s in _VALID_ENTITY_SHAPES else "cube"

    @field_validator("placement", mode="before")
    @classmethod
    def _clamp_placement(cls, v: str) -> str:
        s = str(v).strip().lower()
        return s if s in _VALID_ENTITY_PLACEMENTS else "single"

    @field_validator("color_role", mode="before")
    @classmethod
    def _clamp_role(cls, v: str) -> str:
        s = str(v).strip().lower()
        return s if s in _VALID_ENTITY_ROLES else "accent"

    @field_validator("spacing", "radius", "scale", mode="before")
    @classmethod
    def _clamp_floats(cls, v) -> float:
        try:
            return max(0.05, min(500.0, float(v)))
        except (TypeError, ValueError):
            return 1.0


class EnvironmentSpec(BaseModel):
    """Scene mood — time of day drives the sun's angle/color; fog sets the tone.
    Lets "a mountain road at sunset" actually look like sunset."""
    time_of_day:   str            = "day"
    fog:           Optional[bool]  = None
    fog_color:     Optional[str]   = None
    sun_intensity: Optional[float] = None

    @field_validator("time_of_day", mode="before")
    @classmethod
    def _clamp_tod(cls, v: str) -> str:
        s = str(v).lower().strip()
        synonyms = {"morning": "dawn", "sunrise": "dawn", "noon": "day",
                    "midday": "day", "dusk": "sunset", "evening": "sunset",
                    "midnight": "night", "dark": "night"}
        s = synonyms.get(s, s)
        return s if s in ("dawn", "day", "sunset", "night") else "day"

    @field_validator("fog_color", mode="before")
    @classmethod
    def _norm_fog_color(cls, v):
        if v is None or str(v).strip() == "":
            return None
        return _norm_hex(str(v))

    @field_validator("sun_intensity", mode="before")
    @classmethod
    def _clamp_sun(cls, v):
        if v is None or str(v).strip() == "":
            return None
        try:
            return max(0.0, min(3.0, float(v)))
        except (TypeError, ValueError):
            return None


class SceneSpec(BaseModel):
    """Per-scene content: mood overrides + which entity groups live there.

    This is what makes "StormShelf — thunderheads, boss encounter" render
    differently from "FinalApproach — low-altitude dawn descent" instead of
    every gameplay scene being a byte-identical template. `name` must match an
    entry in schema.scenes; unset fields inherit the project environment.
    """
    name:        str = ""
    description: str = ""                       # one line; also drives mood inference
    time_of_day: str = ""                       # "" = inherit project environment
    fog:         Optional[bool] = None
    fog_color:   Optional[str]  = None
    # None = all entity groups spawn here (default); [] = an empty scene;
    # otherwise the entity NAMES active in this scene.
    entities:    Optional[list[str]] = None

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        return re.sub(r"[^a-zA-Z0-9_-]", "", str(v or ""))

    @field_validator("description", mode="before")
    @classmethod
    def _clamp_desc(cls, v: str) -> str:
        return str(v or "").strip()[:200]

    @field_validator("time_of_day", mode="before")
    @classmethod
    def _clamp_tod(cls, v: str) -> str:
        s = str(v or "").lower().strip()
        if not s:
            return ""                            # inherit
        synonyms = {"morning": "dawn", "sunrise": "dawn", "noon": "day",
                    "midday": "day", "dusk": "sunset", "evening": "sunset",
                    "midnight": "night", "dark": "night"}
        s = synonyms.get(s, s)
        return s if s in ("dawn", "day", "sunset", "night") else ""

    @field_validator("fog_color", mode="before")
    @classmethod
    def _norm_fog_color(cls, v):
        if v is None or str(v).strip() == "":
            return None
        return _norm_hex(str(v))

    @field_validator("entities", mode="before")
    @classmethod
    def _clean_entities(cls, v):
        if v is None:
            return None
        if not isinstance(v, list):
            return None
        return [str(x).strip() for x in v[:40] if str(x).strip()]


class ColorPalette(BaseModel):
    """Six named hex colors that drive material generation and scene lighting."""
    name:       str = "Stylized"
    primary:    str = "#9B59B6"
    secondary:  str = "#1ABC9C"
    accent:     str = "#E67E22"
    background: str = "#2C3E50"
    trim:       str = "#F0F0F0"

    @field_validator("primary", "secondary", "accent", "background", "trim", mode="before")
    @classmethod
    def normalise_hex(cls, v: str) -> str:
        return _norm_hex(v)


# ── World Spec ────────────────────────────────────────────────────────────────

class WorldRegion(BaseModel):
    name:     str         = "Region"
    biome:    str         = ""
    entities: list[str]   = Field(default_factory=list)
    bounds:   list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])  # xmin, zmin, xmax, zmax

    @field_validator("bounds", mode="before")
    @classmethod
    def _clamp_bounds(cls, v) -> list:
        if not isinstance(v, list):
            return [0.0, 0.0, 0.0, 0.0]
        result = []
        for x in (list(v) + [0.0, 0.0, 0.0, 0.0])[:4]:
            try:
                result.append(max(-10000.0, min(10000.0, float(x))))
            except (TypeError, ValueError):
                result.append(0.0)
        return result


class ProceduralRules(BaseModel):
    blender: dict[str, Any] = Field(default_factory=dict)
    unity:   dict[str, Any] = Field(default_factory=dict)
    navmesh: dict[str, Any] = Field(default_factory=dict)


# ── Course archetype layers (docs/COURSE_ARCHETYPE_LAYERS.md) ──────────────
# A small, medium-agnostic vocabulary for "this stretch of the course behaves
# differently" -- what `t` MEANS is owned by whichever spatial archetype
# consumes it (src/unity_layout.py): arc-length fraction along a path-route
# corridor for ArenaPlane, altitude/depth fraction for BoundedVolume, etc.
# Mirrors src.unity_route_axis.RouteZone; kept as a separate Pydantic model
# here since that module is pure geometry with no schema/validation
# dependency of its own.
class RouteZoneSpec(BaseModel):
    start_t:   float = 0.0
    end_t:     float = 1.0
    modifier:  Literal["flat", "ripple", "dip", "rough"] = "flat"
    amplitude: float = 0.0
    frequency: float = 0.0
    layer:     str = ""   # which surface/material/hazard layer this zone claims
    label:     str = ""   # human-readable only, never branched on

    @field_validator("start_t", "end_t", mode="before")
    @classmethod
    def _clamp_t(cls, v) -> float:
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.0

    @field_validator("amplitude", "frequency", mode="before")
    @classmethod
    def _clamp_nonneg(cls, v) -> float:
        try:
            return max(0.0, float(v))
        except (TypeError, ValueError):
            return 0.0


class CourseSpec(BaseModel):
    # Empty (the default) means "no authored zones" -- every archetype
    # interpreter falls back to its pre-existing behavior byte-for-byte.
    # Non-empty MUST be consumed by any archetype interpreter that claims to
    # support it (currently ArenaPlane's path-route corridor and
    # BoundedVolume — see src/unity_layout.py); an archetype that doesn't yet
    # logs a loud warning rather than silently ignoring authored zones.
    zones: list[RouteZoneSpec] = Field(default_factory=list)


class WorldSpec(BaseModel):
    biome:            str                    = "urban"
    time_of_day:      str                    = "day"
    weather:          str                    = "clear"
    scale:            str                    = "medium"
    regions:          list[WorldRegion]      = Field(default_factory=list)
    procedural_rules: Optional[ProceduralRules] = None
    course:           CourseSpec             = Field(default_factory=CourseSpec)

    @field_validator("time_of_day", mode="before")
    @classmethod
    def _norm_tod(cls, v: str) -> str:
        s = str(v).lower().strip()
        synonyms = {"morning": "dawn", "sunrise": "dawn", "noon": "day",
                    "midday": "day", "dusk": "sunset", "evening": "sunset",
                    "midnight": "night", "dark": "night"}
        s = synonyms.get(s, s)
        return s if s in ("dawn", "day", "sunset", "night") else "day"

    @field_validator("weather", mode="before")
    @classmethod
    def _norm_weather(cls, v: str) -> str:
        s = str(v).lower().strip()
        synonyms = {"sunny": "clear", "cloudy": "overcast", "windy": "wind",
                    "rainy": "rain", "stormy": "storm", "snowy": "snow", "foggy": "fog"}
        s = synonyms.get(s, s)
        return s if s in _VALID_WEATHER else "clear"

    @field_validator("scale", mode="before")
    @classmethod
    def _norm_scale(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_WORLD_SCALE else "medium"


# ── Dialog Graph ──────────────────────────────────────────────────────────────

class DialogChoice(BaseModel):
    text:      str
    next_node: str
    condition: str = ""  # optional guard — e.g. "player.has_item(KeyCard)"


class DialogNode(BaseModel):
    id:        str
    speaker:   str
    text:      str
    emotion:   str = "neutral"
    audio_ref: str = ""  # AudioSpec id — empty = no voiced line
    choices:   list[DialogChoice] = Field(default_factory=list)


class DialogGraph(BaseModel):
    start_node: str              = ""
    nodes:      list[DialogNode] = Field(default_factory=list)


# ── Behavior Tree ─────────────────────────────────────────────────────────────

class BTNode(BaseModel):
    id:       str
    type:     str               = "action"
    children: list[str]         = Field(default_factory=list)  # child BTNode ids
    action:   str               = ""
    params:   dict[str, Any]    = Field(default_factory=dict)

    @field_validator("type", mode="before")
    @classmethod
    def _norm_type(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_BT_NODE else "action"


class BehaviorTree(BaseModel):
    root:  str           = ""
    nodes: list[BTNode]  = Field(default_factory=list)


# ── NPC Brain ─────────────────────────────────────────────────────────────────

class NPCBrain(BaseModel):
    traits:        list[str]              = Field(default_factory=list)
    goals:         list[str]              = Field(default_factory=list)
    memory:        list[str]              = Field(default_factory=list)
    behavior_tree: Optional[BehaviorTree] = None


# ── Character Spec ────────────────────────────────────────────────────────────

class CharacterSpec(BaseModel):
    id:            str
    name:          str
    role:          str              = "npc"
    model_ref:     str              = ""  # ModelSpec id or file path
    animation_set: list[str]        = Field(default_factory=list)
    dialog_graph:  Optional[DialogGraph] = None
    npc_brain:     Optional[NPCBrain]    = None

    @field_validator("role", mode="before")
    @classmethod
    def _norm_role(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_CHAR_ROLE else "npc"


# ── Audio Spec (extended — keeps existing AudioTrack for backward compat) ─────

class AudioSpec(BaseModel):
    id:                str
    type:              str              = "sfx"
    description:       str              = ""
    generation_method: str              = "sfxr"
    parameters:        dict[str, Any]   = Field(default_factory=dict)
    file_ref:          str              = ""
    loop:              bool             = False

    @field_validator("type", mode="before")
    @classmethod
    def _norm_type(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_CATEGORIES else "sfx"

    @field_validator("generation_method", mode="before")
    @classmethod
    def _norm_gen(cls, v: str) -> str:
        s = str(v).lower().strip().replace("-", "_").replace(" ", "_")
        return s if s in _VALID_AUDIO_GEN else "sfxr"


# ── PBR Maps + Material Spec ──────────────────────────────────────────────────

class PBRMaps(BaseModel):
    albedo:    str = ""
    normal:    str = ""
    roughness: str = ""
    metallic:  str = ""
    ao:        str = ""


class MaterialSpec(BaseModel):
    id:                str
    name:              str
    shader_model:      str            = "Standard"
    pbr_maps:          Optional[PBRMaps] = None
    generation_method: str            = "procedural"
    parameters:        dict[str, Any] = Field(default_factory=dict)

    @field_validator("generation_method", mode="before")
    @classmethod
    def _norm_gen(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_MAT_GEN else "procedural"


# ── Model Spec ────────────────────────────────────────────────────────────────

class ModelSpec(BaseModel):
    id:                str
    name:              str
    category:          str            = "prop"
    generation_method: str            = "blender_microgen"
    parameters:        dict[str, Any] = Field(default_factory=dict)
    file_ref:          str            = ""
    materials:         list[str]      = Field(default_factory=list)  # MaterialSpec ids

    @field_validator("category", mode="before")
    @classmethod
    def _norm_cat(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_MODEL_CAT else "prop"

    @field_validator("generation_method", mode="before")
    @classmethod
    def _norm_gen(cls, v: str) -> str:
        s = str(v).lower().strip().replace("-", "_").replace(" ", "_")
        return s if s in _VALID_MODEL_GEN else "blender_microgen"


# ── Animation Spec ────────────────────────────────────────────────────────────

class AnimationSpec(BaseModel):
    id:     str
    name:   str
    clip:   str       = ""
    loop:   bool      = True
    events: list[str] = Field(default_factory=list)  # Unity Animation Event names


# ── VFX Spec ─────────────────────────────────────────────────────────────────

class VfxSpec(BaseModel):
    id:         str
    name:       str
    type:       str            = "particle"
    parameters: dict[str, Any] = Field(default_factory=dict)
    file_ref:   str            = ""

    @field_validator("type", mode="before")
    @classmethod
    def _norm_type(cls, v: str) -> str:
        s = str(v).lower().strip().replace(" ", "_")
        return s if s in _VALID_VFX_TYPE else "particle"


# ── Shader Spec ───────────────────────────────────────────────────────────────

class ShaderSpec(BaseModel):
    id:         str
    name:       str
    language:   str            = "shadergraph"
    parameters: dict[str, Any] = Field(default_factory=dict)
    file_ref:   str            = ""

    @field_validator("language", mode="before")
    @classmethod
    def _norm_lang(cls, v: str) -> str:
        s = str(v).lower().strip().replace(" ", "").replace("_", "").replace("-", "")
        if s in ("shadergraph", "graph", "sg"):
            return "shadergraph"
        if s in ("hlsl", "cg"):
            return "hlsl"
        if s in ("glsl",):
            return "glsl"
        return "shadergraph"


# ── Mission Spec ──────────────────────────────────────────────────────────────

class MissionObjective(BaseModel):
    id:          str
    description: str
    type:        str  = "reach"
    target_ref:  str  = ""
    count:       int  = 1
    optional:    bool = False

    @field_validator("type", mode="before")
    @classmethod
    def _norm_type(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_MISSION_OBJ else "reach"

    @field_validator("count", mode="before")
    @classmethod
    def _clamp_count(cls, v) -> int:
        try:
            return max(1, min(9999, int(v)))
        except (TypeError, ValueError):
            return 1


class MissionSpec(BaseModel):
    id:             str
    title:          str
    description:    str                    = ""
    objectives:     list[MissionObjective] = Field(default_factory=list)
    triggers:       list[str]              = Field(default_factory=list)
    rewards:        dict[str, Any]         = Field(default_factory=dict)
    story_beat_ref: str                    = ""  # StoryBeat.id


# ── AI Behavior Tree (standalone registry entry, referenced by CharacterSpec) ─

class AIBehaviorTree(BaseModel):
    id:   str
    name: str
    tree: Optional[BehaviorTree] = None


# ── Microgen Spec ─────────────────────────────────────────────────────────────

class MicrogensSpec(BaseModel):
    kind:         str
    input:        dict[str, Any]          = Field(default_factory=dict)
    output_files: list[str]               = Field(default_factory=list)
    atoms:        list[AtomInvocation]    = Field(default_factory=list)


# ── Wiring Map ────────────────────────────────────────────────────────────────

class WiringDependency(BaseModel):
    source: str   # originating asset/system id
    target: str   # destination asset/system id
    type:   str = "references"

    @field_validator("type", mode="before")
    @classmethod
    def _norm_type(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_WIRING else "references"


class WiringMap(BaseModel):
    dependencies: list[WiringDependency] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _accept_list(cls, v):
        """Absorb the two list shapes the LLM emits for `wiring`.

        The schema-fill step reliably hands back a LIST here instead of the
        mapping — either the bare dependency list (`[{source, target, type}]`)
        or the map wrapped in a list (`[{"dependencies": [...]}]`). Both carry
        the right data in the wrong container, so flatten them rather than
        hard-failing an otherwise valid schema.
        """
        if isinstance(v, list):
            deps: list = []
            for item in v:
                if isinstance(item, dict) and "dependencies" in item:
                    inner = item.get("dependencies") or []
                    if isinstance(inner, list):
                        deps.extend(inner)
                elif isinstance(item, dict):
                    deps.append(item)
            v = {"dependencies": deps}

        # Drop half-written edges. A dependency is a (source -> target) pair and
        # the LLM sometimes emits just one end ({"source": "ai"}); a single such
        # entry failed validation for the ENTIRE schema, throwing away a
        # 25-minute build over one unusable edge in an advisory wiring hint.
        if isinstance(v, dict) and isinstance(v.get("dependencies"), list):
            v = dict(v)
            v["dependencies"] = [
                d for d in v["dependencies"]
                if not isinstance(d, dict)
                or (str(d.get("source", "")).strip() and str(d.get("target", "")).strip())
            ]
        return v


# ── Capability models (behavior-first schema layer) ───────────────────────────
# The LLM fills these; the capability resolver (Step 5) converts them to atoms.
# Each field is a typed parameter — "jump: true" + "jump_force" both flow
# downstream to the Unity C# snippet that implements the Jump atom.

class InputBinding(BaseModel):
    action: str
    key:    str
    event:  str = ""  # SendMessage target; if empty → "On{Action}" at resolve time


class ControllerCapability(BaseModel):
    movement:          bool  = True
    jump:              bool  = True
    sprint:            bool  = False
    crouch:            bool  = False
    look_sensitivity:  float = 2.0
    speed:             float = 6.0
    sprint_multiplier: float = 1.7
    jump_force:        float = 8.0

    @field_validator("look_sensitivity", "speed", "sprint_multiplier", "jump_force", mode="before")
    @classmethod
    def _clamp_positive(cls, v) -> float:
        try:
            return max(0.01, float(v))
        except (TypeError, ValueError):
            return 1.0


class PhysicsCapability(BaseModel):
    gravity:   bool  = True
    collision: str   = "dynamic"   # none | static | kinematic | dynamic
    mass:      float = 80.0
    drag:      float = 0.0

    @field_validator("collision", mode="before")
    @classmethod
    def _norm_collision(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in ("none", "static", "kinematic", "dynamic") else "dynamic"

    @field_validator("mass", mode="before")
    @classmethod
    def _clamp_mass(cls, v) -> float:
        try:
            return max(0.001, min(100_000.0, float(v)))
        except (TypeError, ValueError):
            return 80.0

    @field_validator("drag", mode="before")
    @classmethod
    def _clamp_drag(cls, v) -> float:
        try:
            return max(0.0, float(v))
        except (TypeError, ValueError):
            return 0.0


class HudCapability(BaseModel):
    show_health:    bool = True
    show_ammo:      bool = False
    show_objective: bool = True
    show_minimap:   bool = False


class ModelCapability(BaseModel):
    lod:        str             = "auto"
    animations: dict[str, str] = Field(default_factory=dict)

    @field_validator("lod", mode="before")
    @classmethod
    def _norm_lod(cls, v) -> str:
        s = str(v).lower().strip()
        return s if s in ("auto", "0", "1", "2", "disabled") else "auto"


class InputCapability(BaseModel):
    bindings: list[InputBinding] = Field(default_factory=list)


class AnimationCapability(BaseModel):
    rig_type: str             = "generic"   # generic | humanoid
    clips:    dict[str, str]  = Field(default_factory=dict)  # state → clip path

    @field_validator("rig_type", mode="before")
    @classmethod
    def _norm_rig(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in ("generic", "humanoid") else "generic"


class DialogCapability(BaseModel):
    system:        str  = "simple"   # simple | branching | voiced
    bark_on_sight: bool = False

    @field_validator("system", mode="before")
    @classmethod
    def _norm_system(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in ("simple", "branching", "voiced") else "simple"


class AICapability(BaseModel):
    pathfinding:     bool  = True
    detection_range: float = 15.0
    behavior:        str   = "patrol"

    @field_validator("behavior", mode="before")
    @classmethod
    def _norm_behavior(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in _VALID_AI_BEH else "patrol"

    @field_validator("detection_range", mode="before")
    @classmethod
    def _clamp_range(cls, v) -> float:
        try:
            return max(0.5, min(200.0, float(v)))
        except (TypeError, ValueError):
            return 15.0


class VfxCapability(BaseModel):
    particles:       bool = True
    post_processing: bool = False


class ProjectCapabilities(BaseModel):
    """
    Capability graph — the LLM's vocabulary for activating microgens.
    Each present sub-model activates the matching microgen and seeds its
    atom sequence with typed parameters instead of hardcoded defaults.
    """
    controller: Optional[ControllerCapability] = None
    physics:    Optional[PhysicsCapability]    = None
    hud:        Optional[HudCapability]        = None
    input:      Optional[InputCapability]      = None
    model:      Optional[ModelCapability]      = None
    animation:  Optional[AnimationCapability]  = None
    dialog:     Optional[DialogCapability]     = None
    ai:         Optional[AICapability]         = None
    vfx:        Optional[VfxCapability]        = None


# ── Package + Script models ───────────────────────────────────────────────────

class UnityPackage(BaseModel):
    description: str
    package_id:  Optional[str] = None
    version:     Optional[str] = None


class UnityScript(BaseModel):
    name:        str
    type:        ScriptType
    description: str

    attach_to:          str              = "systems"
    extra_usings:       list[str]        = Field(default_factory=list)
    extra_fields:       list[CodeField]  = Field(default_factory=list)
    awake_extra:        str              = ""
    update_extra:       str              = ""
    fixed_update_extra: str              = ""
    extra_methods:      list[CodeMethod] = Field(default_factory=list)
    atoms:              list[AtomInvocation] = Field(default_factory=list)

    @field_validator("type", mode="before")
    @classmethod
    def normalise_type(cls, v: str) -> str:
        # Unknown types become "custom" so LLM-authored fragments carry the behavior
        t = str(v).lower().strip()
        return t if t in _VALID_SCRIPT_TYPES else "custom"

    @field_validator("attach_to", mode="before")
    @classmethod
    def normalise_attach(cls, v: str) -> str:
        s = str(v).lower().strip()
        return s if s in frozenset(get_args(ScriptAttach)) else "systems"


# ── Embodiment ────────────────────────────────────────────────────────────────

def is_embodied(schema) -> bool:
    """False only when the schema DECLARES it has no avatar.

    A positive declaration, never an inference. Reading non-embodiment off the
    absence of a Player tag would make every avatar check vacuous on exactly
    the builds they exist to catch — a schema-fill run that DROPPED its avatar
    looks identical to one that never wanted one, and the playability evaluator
    exists because the ToyRacer and DropZone runs did the former and still
    passed.

    It lives HERE, beside the field it reads, because the declaration is not a
    grading concern: the layout pass picks a different spatial primitive for it,
    compose picks a different subsystem set, the asset resolver picks a
    different route, and the fixer stops injecting an avatar. One predicate for
    all of them — a second reading of `locomotion` somewhere else is how the
    passes start disagreeing about what kind of game they are building.
    """
    return str(getattr(schema, "locomotion", "walk") or "walk") != "none"


# ── Root schema ───────────────────────────────────────────────────────────────

class UnitySchema(BaseModel):
    # ── Core project identity ─────────────────────────────────────────────────
    project_name:    str
    company_name:    str           = "MyCompany"
    description:     str           = ""
    game_type:       GameType
    platform:        Platform
    # "none" = NON-EMBODIED: the player acts on the game through a pointer or a
    # UI, and there is no avatar moving through space (a teaching sim, a card
    # game, a management or puzzle game). It is a POSITIVE declaration and must
    # stay one: the playability evaluator abstains on its avatar/spawn/reach
    # checks only when a schema SAYS it has no avatar. Inferring non-embodiment
    # from the absence of a Player tag would make those checks vacuous on
    # exactly the builds they exist to catch — the ToyRacer and DropZone runs
    # that lost their avatar to schema-fill and still looked structurally fine.
    locomotion:      Literal["walk", "drive", "fly", "swim", "none"] = "walk"
    # Control Surface Stack (docs/CONTROL_SURFACE_STACK.md) — an OPTIONAL,
    # ADDITIVE declaration of a runtime-switchable multi-mode controller
    # (e.g. ["on_foot", "vehicle_car"]). `locomotion` above remains the sole
    # source of truth for embodiment/layout (is_embodied, select_archetype,
    # _primitive_of all keep reading it unchanged) — this field is read only
    # by subsystems_for's controller-variant selection, and only takes effect
    # at 2+ distinct entries; 0 or 1 leaves every existing single-mode project
    # byte-identical to today.
    locomotion_modes: list[str] = Field(default_factory=list)
    render_pipeline: RenderPipeline
    unity_version:   UnityVersion  = "6000.0"
    color_space:     Literal["Linear", "Gamma"] = "Linear"
    visual_style:    str           = "stylized"

    # ── Legacy/existing collections (kept for backward compat) ────────────────
    scenes:            list[str]             = Field(default_factory=lambda: ["Main", "MainMenu"])
    scene_specs:       list[SceneSpec]       = Field(default_factory=list, max_length=SCENE_CAP)
    features:          list[str]             = Field(default_factory=list)
    packages:          list[UnityPackage]    = Field(default_factory=list, max_length=20)
    scripts:           list[UnityScript]     = Field(default_factory=list, max_length=24)
    story_beats:       list[StoryBeat]       = Field(default_factory=list)
    audio_tracks:      list[AudioTrack]      = Field(default_factory=list)
    procedural_meshes: list[ProceduralMesh]  = Field(default_factory=list)
    entities:          list[EntitySpec]      = Field(default_factory=list, max_length=40)
    atoms:             list[AtomInvocation]  = Field(default_factory=list)
    capabilities:      Optional[ProjectCapabilities] = None
    environment:       Optional[EnvironmentSpec]     = None
    color_palette:     Optional[ColorPalette]        = None
    meta:              dict                          = Field(default_factory=dict)

    # ── Multimodal IR — the full design space ─────────────────────────────────
    world_spec:     Optional[WorldSpec]   = None
    characters:     list[CharacterSpec]   = Field(default_factory=list)
    missions:       list[MissionSpec]     = Field(default_factory=list)
    audio_specs:    list[AudioSpec]       = Field(default_factory=list)
    materials:      list[MaterialSpec]    = Field(default_factory=list)
    models:         list[ModelSpec]       = Field(default_factory=list)
    animations:     list[AnimationSpec]   = Field(default_factory=list)
    vfx:            list[VfxSpec]         = Field(default_factory=list)
    shaders:        list[ShaderSpec]      = Field(default_factory=list)
    behavior_trees: list[AIBehaviorTree]  = Field(default_factory=list)
    microgens:      list[MicrogensSpec]   = Field(default_factory=list)
    wiring:         Optional[WiringMap]   = None

    # ── Validators ────────────────────────────────────────────────────────────

    @model_validator(mode="before")
    @classmethod
    def capture_normalization_inputs(cls, data: Any) -> Any:
        """Retain raw normalizer inputs long enough to report lossy repairs.

        The private key is removed by ``record_normalization`` before the
        schema can leave Pydantic.  A schema-fill cannot forge it because this
        pass always replaces any incoming value with the fields it received.
        """
        if not isinstance(data, dict):
            return data
        payload = dict(data)
        meta = dict(payload.get("meta") or {})
        prior_report = meta.get(NORMALIZATION_META_KEY)
        if not (isinstance(prior_report, dict)
                and prior_report.get("format") == NORMALIZATION_FORMAT):
            prior_report = None
        meta[_NORMALIZATION_INPUT_KEY] = {
            field: payload[field]
            for field in (
                "game_type", "platform", "locomotion", "render_pipeline",
                "unity_version", "features", "visual_style", "color_space",
            )
            if field in payload
        }
        if prior_report is not None:
            meta[_NORMALIZATION_INPUT_KEY]["_prior_report"] = prior_report
        payload["meta"] = meta
        return payload

    @field_validator("game_type", mode="before")
    @classmethod
    def normalise_game_type(cls, v: str) -> str:
        t = str(v).strip()
        upper = t.upper()
        if upper in {"2D", "2.5D", "3D", "VR"}:
            return upper
        lower = t.lower()
        if lower in {"2d_topdown", "2d topdown", "2d-topdown", "flat top_down", "flat topdown"}:
            return "2d_topdown"
        if lower in {"top_down", "topdown", "top-down"}:
            return "top_down"
        if lower in {"isometric", "iso"}:
            return "isometric"
        return t if t in _VALID_GAME_TYPES else "3D"

    @field_validator("platform", mode="before")
    @classmethod
    def normalise_platform(cls, v: str) -> str:
        """Map the words a model actually writes onto the closed Platform set.

        `Platform` is an ABSTRACT target class ("mobile"), but a brief that says
        "this ships to Android phones" gets answered with the CONCRETE store
        name — "Android", "iOS", "Quest". Without a synonym table those all fell
        through the `in _VALID_PLATFORMS` check to the "pc" default, so an
        explicitly mobile brief silently compiled as a desktop game: no touch
        bindings, landscape orientation, resizable window. Silently wrong, and
        invisible in the log — exactly what the no-silent-defaults doctrine is
        for. Mirrors `normalise_locomotion`'s synonym dict below.
        """
        p = str(v).lower().strip().replace("-", "_")
        if p in _VALID_PLATFORMS:
            return p
        return _PLATFORM_ALIASES.get(p, "pc")

    @field_validator("locomotion", mode="before")
    @classmethod
    def normalise_locomotion(cls, v: str) -> str:
        """How the player moves — routes compose to the matching controller
        (drive → real WheelCollider car, fly/swim → those variants)."""
        s = str(v).lower().strip()
        s = _LOCOMOTION_ALIASES.get(s, s)
        return s if s in ("walk", "drive", "fly", "swim", "none") else "walk"

    @field_validator("locomotion_modes", mode="before")
    @classmethod
    def normalise_locomotion_modes(cls, v: object) -> list:
        """Lowercase/strip only — vocabulary filtering + de-dupe happens in
        enforce_locomotion_modes below (a model validator, so it can RECORD
        what it drops into schema.meta instead of discarding it silently;
        unlike normalise_locomotion's all-or-nothing scalar clamp, a
        partially-valid multi-mode list still means something)."""
        if not isinstance(v, list):
            return []
        return [str(item).lower().strip() for item in v if str(item).strip()]

    @field_validator("render_pipeline", mode="before")
    @classmethod
    def normalise_pipeline(cls, v: str) -> str:
        p = str(v).upper().strip()
        if p in {"UNIVERSAL", "URP", "LIGHTWEIGHT", "LWRP"}:
            return "URP"
        if p in {"HIGH DEFINITION", "HDRP", "HD"}:
            return "HDRP"
        if p in {"BUILTIN", "BUILT-IN", "BUILT_IN", "STANDARD", "LEGACY"}:
            return "builtin"
        return p if p in _VALID_PIPELINES else "URP"

    @field_validator("unity_version", mode="before")
    @classmethod
    def normalise_version(cls, v: str) -> str:
        s = str(v).strip()
        m = re.search(r"(?:6000|6)\.(\d+)", s)
        if m:
            minor = int(m.group(1))
            # Editors newer than the pinned minors (6.2, 6.3, 6.5, …) take the
            # newest pin set — the 6000.0 pins (e.g. Cinemachine) are too old
            # for them and fail compilation from the PackageCache.
            if minor >= 2:
                return "6000.4"
            return "6000.1" if minor == 1 else "6000.0"
        if re.fullmatch(r"(?:unity\s+)?(?:6|6000)", s, re.IGNORECASE):
            return "6000.0"
        if "2022" in s:
            return "2022.3"
        if "2021" in s:
            return "2021.3"
        return s if s in _VALID_VERSIONS else "6000.0"

    @field_validator("features", mode="before")
    @classmethod
    def normalise_features(cls, v: list) -> list:
        return [f for f in (str(x).lower().strip() for x in v) if f in _VALID_FEATURES]

    @field_validator("visual_style", mode="before")
    @classmethod
    def normalise_visual_style(cls, v: str) -> str:
        s = str(v).lower().strip().replace("-", "_").replace(" ", "_")
        return s if s in _VALID_VISUAL_STYLES else "stylized"

    @field_validator("color_space", mode="before")
    @classmethod
    def normalise_color_space(cls, v: str) -> str:
        s = str(v).strip().title()
        return s if s in ("Linear", "Gamma") else "Linear"

    @model_validator(mode="after")
    def derive_color_space(self) -> "UnitySchema":
        if self.render_pipeline in ("URP", "HDRP"):
            self.color_space = "Linear"
        return self

    @model_validator(mode="after")
    def fill_default_palette(self) -> "UnitySchema":
        if self.color_palette is None:
            pal_data = _DEFAULT_PALETTES.get(self.visual_style,
                                             _DEFAULT_PALETTES["stylized"])
            self.color_palette = ColorPalette(**pal_data)
        return self

    @model_validator(mode="after")
    def enforce_locomotion_modes(self) -> "UnitySchema":
        """Control Surface Stack (docs/CONTROL_SURFACE_STACK.md): drop entries
        outside the current vocabulary and de-dupe by kind, RECORDING what
        changed in schema.meta rather than discarding it silently — an entry
        vanishing between the brief and the build with no trace is exactly
        what this repo's abstain-loudly doctrine (CLAUDE.md) exists to
        prevent. `_check_multi_mode_registry` (unity_playability.py) is what
        turns this record into a graded finding."""
        if not self.locomotion_modes:
            return self
        # Dimension mismatch (docs/CONTROL_SURFACE_STACK.md: "2D kinds...
        # out of scope — a project's world is fixed 3D or 2D, the stack
        # can't switch that at runtime"). Confirmed live (2026-08-28):
        # unity_compose.py's multi_mode branch had NO game_type guard at
        # all — a 2D schema-fill writing locomotion_modes=["on_foot",
        # "vehicle_car"] (a free-tier model reaching for the closest
        # vocabulary it knew for "bike riding") would have silently routed
        # a 2D project through the 3D-only ControllerMultiMode.cs.j2
        # template. Drop the WHOLE list here — the doc says 2D is entirely
        # out of scope, not "some kinds" — so subsystems_for never sees
        # enough entries to enter that branch, same "ground truth exists,
        # so repair deterministically" as the unknown/dupe drops below.
        if self.game_type in ("2D", "2d_topdown") and self.locomotion_modes:
            self.meta["locomotion_modes_lint"] = {
                "dropped_2d_dimension_mismatch": list(self.locomotion_modes),
            }
            self.locomotion_modes = []
            return self
        valid = ("on_foot", "vehicle_car", "flying")   # grows with the template vocabulary
        seen: set[str] = set()
        kept: list[str] = []
        dropped_unknown: list[str] = []
        dropped_dupe: list[str] = []
        for kind in self.locomotion_modes:
            if kind not in valid:
                dropped_unknown.append(kind)
                continue
            if kind in seen:
                dropped_dupe.append(kind)
                continue
            seen.add(kind)
            kept.append(kind)
        self.locomotion_modes = kept
        if dropped_unknown or dropped_dupe:
            self.meta["locomotion_modes_lint"] = {
                "dropped_unknown_kind":   dropped_unknown,
                "dropped_duplicate_kind": dropped_dupe,
            }
        return self

    # -- Role-graph invariants (cross-field; runs after per-entity guards) -----
    # A role inversion -- the boss filled in as role="player" and the real
    # player demoted -- is schema-valid in BOTH orientations, so field-level
    # coercion can never repair it; only a cross-field check can. Two ground
    # truths make the repair deterministic and LLM-free: entity tags are
    # assigned by the pre-flight tagger from the brief's ENTITIES list, and
    # EntitySpec._reserve_player_tag has already stripped "Player" from
    # never-player kinds before this root validator runs. Repairs are applied
    # in place and logged to meta["role_lint"]["repairs"]; anything that
    # cannot be derived without guessing is recorded under
    # meta["role_lint"]["violations"] for the Step-7 playability gate to
    # score -- never a hard failure, because one bad role must not throw away
    # an otherwise valid schema (same lesson as WiringMap._accept_list).

    @model_validator(mode="after")
    def enforce_role_graph(self) -> "UnitySchema":
        repairs:    list[str] = []
        violations: list[str] = []

        # R1 -- "Player" is a schema-wide SINGLETON tag. The per-entity guard
        # (_reserve_player_tag) sees one entity at a time, so duplicates across
        # groups survive it. Unity's FindWithTag returns an arbitrary match,
        # so a duplicate breaks camera/weapon/AI wiring nondeterministically
        # (the AstralArena failure). Keep the strongest holder -- kind="player"
        # first, else declaration order -- and untag the rest.
        holders = [e for e in self.entities if e.tag == "Player"]
        if len(holders) > 1:
            keep = next((e for e in holders
                         if (e.kind or "").lower() == "player"), holders[0])
            for e in holders:
                if e is not keep:
                    e.tag = "Untagged"
                    repairs.append(
                        f"R1: stripped duplicate Player tag from entity "
                        f"{e.name!r} (kept {keep.name!r})")

        # R1a -- the singleton tag on a GROUP is the same defect one level down.
        # A count=6 Player-tagged group spawns six tagged objects, so FindWithTag
        # picks arbitrarily among them, AND it silently fails the generator's
        # player-merge gate (which requires count==1), which costs the avatar its
        # resolved model and the layout's baked spawn in one move. The avatar is
        # singular by definition, so this needs no guessing.
        for e in self.entities:
            if e.tag == "Player" and e.count > 1:
                repairs.append(
                    f"R1a: clamped Player-tagged entity {e.name!r} from "
                    f"count={e.count} to 1 -- the avatar is singular")
                e.count = 1
                if len(e.instance_positions) > 1:
                    e.instance_positions = e.instance_positions[:1]

        # R1b -- restore an avatar the per-entity guard demoted. _reserve_player_tag
        # strips "Player" from never-player kinds, which is right in isolation and
        # terminal in effect: it is the ONLY code that removes the tag, and the
        # only code that re-assigns it (unity_concept_entities' rescue) skips
        # entity names that already exist. A live DropZone run authored its avatar
        # as kind='prop', tag='Player', count=6, and shipped a build with no
        # Player-tagged entity at all -- so the generator's player-merge (which
        # needs tag=Player, count==1, an avatar kind) never fired, the avatar kept
        # the scene template's origin spawn 2000 m below a descent course the
        # layout had placed it at the top of, and six lookalike props spawned at
        # the exit altitude instead.
        #
        # The repair is deterministic, not a guess: the entity is NAMED as the
        # player (unity_layout_archetype.pick_player_entity's rank-1 signal, the
        # same one the layout pass uses to decide where the player starts), and
        # the fill's own Player tag was the intent being restored. Logged to
        # role_lint like every other repair here.
        if not any(e.tag == "Player" for e in self.entities):
            from .unity_layout_archetype import pick_player_entity
            cand, signal = pick_player_entity(self.entities)
            if cand is not None:
                was = f"kind={cand.kind!r}, tag={cand.tag!r}, count={cand.count}"
                if (cand.kind or "").lower() in _NEVER_PLAYER_KINDS:
                    # A kind that may never hold the tag would be demoted again
                    # by _reserve_player_tag on the next validation pass.
                    cand.kind = "character"
                cand.tag = "Player"
                # The avatar is singular by definition: count>1 spawns N
                # Player-tagged objects AND silently disables the player-merge.
                if cand.count > 1:
                    cand.count = 1
                if len(cand.instance_positions) > 1:
                    cand.instance_positions = cand.instance_positions[:1]
                repairs.append(
                    f"R1b: no entity held tag=Player -- promoted {cand.name!r} "
                    f"({was}) to the avatar on the {signal} signal")

        # R2 -- characters[] must agree with the deterministic entity tags.
        # The character matching the Player-tagged entity IS the player; a
        # character whose entity is hostile-tagged can never be role="player".
        # This is the inversion catcher, and the repair source is the entity
        # layer, not the LLM.
        if self.characters:
            tag_by_key  = {_role_key(e.name): e.tag for e in self.entities}
            kind_by_key = {_role_key(e.name): (e.kind or "").lower()
                           for e in self.entities}
            for c in self.characters:
                key  = _role_key(c.name) or _role_key(c.id)
                tag  = tag_by_key.get(key)
                kind = kind_by_key.get(key, "")
                if tag == "Player" and c.role != "player":
                    repairs.append(
                        f"R2: character {c.name!r} matches the Player-tagged "
                        f"entity but had role={c.role!r} -> 'player'")
                    c.role = "player"
                elif c.role == "player" and (tag == "Enemy"
                                             or kind in ("enemy", "boss")):
                    demoted = "boss" if kind == "boss" else "enemy"
                    repairs.append(
                        f"R2: character {c.name!r} had role='player' but its "
                        f"entity is hostile-tagged -> {demoted!r}")
                    c.role = demoted

            # R3 -- exactly one player once any characters exist. After R2 the
            # remaining failure modes have no derivable repair (zero players
            # with no Player-tagged entity to promote from; two players both
            # matching neutral entities), so record for the playability gate
            # instead of guessing.
            players = [c.name for c in self.characters if c.role == "player"]
            if len(players) != 1:
                violations.append(
                    f"R3: role graph needs exactly 1 player character, "
                    f"found {len(players)}: {players or 'none'}")

        if repairs or violations:
            lint = dict(self.meta.get("role_lint") or {})
            lint["repairs"]    = list(lint.get("repairs")    or []) + repairs
            lint["violations"] = list(lint.get("violations") or []) + violations
            self.meta["role_lint"] = lint
        return self

    @model_validator(mode="after")
    def record_normalization(self) -> "UnitySchema":
        """Persist every lossy root-field normalization in the canonical IR."""
        raw_inputs = self.meta.pop(_NORMALIZATION_INPUT_KEY, {})
        if not isinstance(raw_inputs, dict):
            raw_inputs = {}
        prior_report = raw_inputs.pop("_prior_report", None)
        issues = [
            issue for field, raw in raw_inputs.items()
            if (issue := _normalization_issue(field, raw, getattr(self, field))) is not None
        ]
        if issues:
            self.meta[NORMALIZATION_META_KEY] = {
                "format": NORMALIZATION_FORMAT,
                "status": "repaired_with_loss",
                "issues": issues,
                "remedy": "use a supported schema value instead of relying on a compiler default",
            }
        elif isinstance(prior_report, dict):
            # A saved IR is canonical input for deterministic replay. Its
            # diagnostics describe the original schema-fill and must travel
            # with it instead of disappearing merely because its repaired
            # values now validate cleanly.
            self.meta[NORMALIZATION_META_KEY] = prior_report
        else:
            self.meta.pop(NORMALIZATION_META_KEY, None)
        return self

    def unresolved_packages(self) -> list[str]:
        return [p.description for p in self.packages if not p.package_id]


def normalization_issues(schema: UnitySchema) -> list[dict[str, Any]]:
    """Return persisted lossy-normalization diagnostics from a canonical IR."""
    report = (schema.meta or {}).get(NORMALIZATION_META_KEY)
    if not isinstance(report, dict) or report.get("format") != NORMALIZATION_FORMAT:
        return []
    issues = report.get("issues")
    return [issue for issue in issues if isinstance(issue, dict)] if isinstance(issues, list) else []
