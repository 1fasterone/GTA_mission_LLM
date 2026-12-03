"""
6-step GTA5 mission pipeline — fully synchronous.

STEP 2 — LLM generates mission concept (story, no code)
STEP 3 — LLM fills the mission schema (plain English descriptions)
         + location sanity check against concept keywords
STEP 4 — RAG resolves all descriptions → GTA5 model IDs
         + step↔entity consistency enforcement
STEP 5 — deterministic Python fixer + model-ID pick + unresolved-model diagnostics
STEP 6 — Pipeline compiles schema → .NET 4.8 C# (no LLM involved)
"""

from pathlib import Path

from rich.console import Console
from rich.panel   import Panel

from .backends           import make_chat_client, make_rag_client
from .resolver           import (ModelResolver, _load_lookups,
                                pick_model_deterministic)
from .llm_boundary       import freeze, thaw
from .llm_budgets        import (GTA5_CONCEPT, GTA5_FILL, ReplyTruncatedError,
                                 context_wall, reply_truncated)
from .mission_schema     import MissionSchema, MissionObject
from .code_generator     import CodeGenerator
from .prompts            import (
    CONCEPT_SYSTEM, CONCEPT_USER,
    SCHEMA_FILL_SYSTEM, SCHEMA_FILL_USER,
)
from .themes             import (
    resolve_theme, render_concept_bias, render_schema_hints,
)
from .archetypes         import (
    detect_archetype, render_concept_hint, render_structure_hint, apply_scaffold,
)
from .micro.code_fields  import (
    lint_usings, lint_fields, lint_code_fragment, lint_method, lint_hash_references,
    lint_member_references, lint_vector3_static_misuse, lint_enum_references,
    lint_bare_task_static_misuse, lint_function_call_ref_misuse,
    lint_world_get_out_param_misuse, lint_vector3_raw_call_arg,
    lint_vector3_entity_prop_misuse, lint_undeclared_catch_exception_var,
    lint_function_call_arity,
)

# Names + namespaces the mission template already emits — LLM extras that
# collide get dropped so the generated C# always compiles.
_GTA_RESERVED_FIELDS = {
    "_state", "_step", "_lastblipstep", "_startblip", "_startready",
    "_peds", "_vehicles", "_props", "_blip", "_lapsdone", "_cpidx",
    "_stepstart", "spawnorigin", "waypoints",
    # HeliRace-style AI difficulty + config menu (see mission.cs.j2)
    "_aidifficultyidx", "_menuopen", "_menuselection",
    "_cfgweatheridx", "_cfgweatheroptions",
    # HeliRace-style events / HUD / scavenger (see mission.cs.j2)
    "_eventsfired", "_weatherchanged", "_missionstart",
    "_scavvisited", "_scavblips",
    # Minigame skeleton (see minigame.cs.j2)
    "_cfgrows", "_cfgvalues", "_score", "_bestscore", "_roundstart",
    "_ini", "_resultsat", "cfgrow",
    # Minigame round types (survive_waves / pursuit_survive + micro partials)
    "_spawned", "_spawnedvehicles", "_spawnedprops",
    "_wave", "_intermissionuntil", "_waveendsat", "_prevalive",
    "_nextescalation", "_helispawned",
    # Minigame round type (drift_score)
    "_combomultiplier", "_isdrifting", "_lastdriftat",
    # Minigame hero ability layer (survive_waves + xmen hero selector)
    "_abilitycooldown", "_mysticmark", "_mysticmarkset",
    # Minigame round type (theft_streak)
    "_stolenvehicle", "_securedhandles", "_garagepos", "_garageblip",
}
_GTA_TEMPLATE_USINGS = {
    "System", "System.Collections.Generic", "System.Windows.Forms",
    "GTA", "GTA.Math", "GTA.Native",
}


# ── SHVDN3 reality allowlists — loaders shared with the GTA micro layer.
# Kept as module-level constants here so existing call sites (and tests that
# monkeypatch them) keep working; the loaders themselves moved to
# src/gta_allowlists.py to avoid a pipeline <-> micro import cycle.
from .gta_allowlists import (
    load_hash_allowlist as _load_hash_allowlist,
    load_api_surface as _load_api_surface,
    load_enum_allowlist as _load_enum_allowlist,
    load_native_arity as _load_native_arity,
)

_GTA_HASH_ALLOWLIST: "frozenset[str] | None" = _load_hash_allowlist()
_GTA_API_SURFACE:    "dict | None"           = _load_api_surface()
_GTA_ENUM_ALLOWLIST: "dict | None"           = _load_enum_allowlist()
_GTA_NATIVE_ARITY:   "dict[str, int] | None" = _load_native_arity()


def _lint_mission_extras(schema: MissionSchema) -> None:
    """Defensively clean the LLM-authored mission-specific C# (in place)."""
    schema.extra_usings = lint_usings(schema.extra_usings, already_in_template=_GTA_TEMPLATE_USINGS)
    schema.extra_fields = lint_fields(schema.extra_fields, reserved=_GTA_RESERVED_FIELDS)
    schema.extra_init   = lint_code_fragment(schema.extra_init, what="Init() body")
    schema.extra_tick   = lint_code_fragment(schema.extra_tick, what="OnTick() body")
    taken: set[str] = set()
    cleaned = []
    for m in schema.extra_methods:
        m2 = lint_method(m, taken_names=taken)
        if m2 is not None:
            cleaned.append(m2)
    schema.extra_methods = cleaned

    # Neutralize any invented GTA.Native.Hash reference, invented C# member on
    # a known SHVDN3 type, invented enum value, Vector3.Distance/.Dot
    # instance-call misuse, bare Task.X() static misuse, Function.Call(ref
    # ...) misuse, a hallucinated `out` param on World.GetX, a raw Vector3
    # passed to Function.Call, a Function.Call(Hash.X, ...) with the wrong
    # argument count for X, or an Entity-only property (.Position, ...)
    # accessed on a plain Vector3 — run last, after the other passes have
    # already balanced braces / capped lines. lint_undeclared_catch_exception_var
    # runs first among these since it rewrites (rather than neutralizes) — a
    # corrected `catch (Exception ex)` header must be in place before any
    # comment-out pass might otherwise touch the same line.
    for field in ("extra_init", "extra_tick"):
        value = getattr(schema, field)
        value = lint_undeclared_catch_exception_var(value)
        value = lint_hash_references(value, allowed=_GTA_HASH_ALLOWLIST)
        value = lint_member_references(value, surface=_GTA_API_SURFACE)
        value = lint_enum_references(value, enums=_GTA_ENUM_ALLOWLIST)
        value = lint_vector3_static_misuse(value)
        value = lint_bare_task_static_misuse(value)
        value = lint_function_call_ref_misuse(value)
        value = lint_world_get_out_param_misuse(value)
        value = lint_vector3_raw_call_arg(value)
        value = lint_function_call_arity(value, arity=_GTA_NATIVE_ARITY)
        value = lint_vector3_entity_prop_misuse(value)
        setattr(schema, field, value)
    for m in schema.extra_methods:
        m.body = lint_undeclared_catch_exception_var(m.body)
        m.body = lint_hash_references(m.body, allowed=_GTA_HASH_ALLOWLIST)
        m.body = lint_member_references(m.body, surface=_GTA_API_SURFACE)
        m.body = lint_enum_references(m.body, enums=_GTA_ENUM_ALLOWLIST)
        m.body = lint_vector3_static_misuse(m.body)
        m.body = lint_bare_task_static_misuse(m.body)
        m.body = lint_function_call_ref_misuse(m.body)
        m.body = lint_world_get_out_param_misuse(m.body)
        m.body = lint_vector3_raw_call_arg(m.body)
        m.body = lint_function_call_arity(m.body, arity=_GTA_NATIVE_ARITY)
        m.body = lint_vector3_entity_prop_misuse(m.body)

console = Console()

# ── FIX 3: Location keyword map ───────────────────────────────────────────────
# Used to detect when the LLM story describes location X but the schema
# resolves to location Y.

_LOCATION_KEYWORDS: dict[str, list[str]] = {
    "docks":         ["dock", "terminal", "cargo ship", "shipping containers", "crane"],
    "airport":       ["airport", "lsia", "runway", "hangar", "airfield", "tarmac"],
    "downtown":      ["downtown", "legion square", "maze bank", "city hall", "skyscraper"],
    "vinewood":      ["vinewood", "hills", "celebrity", "mansion", "observatory"],
    "sandy_shores":  ["sandy shores", "desert", "trailer park", "meth lab", "alamo sea"],
    "paleto_bay":    ["paleto", "paleto bay", "blaine county", "north yankton"],
    "alamo_sea":     ["alamo sea", "alamo", "lake", "dam"],
    "military_base": ["military", "fort zancudo", "army base", "air force", "soldiers",
                      "fort", "military facility", "base"],
    "prison":        ["prison", "bolingbroke", "penitentiary", "inmates", "yard", "cell"],
    "port":          ["port", "la mesa", "pier", "dockyard", "boats", "harbor"],
    "highway":       ["highway", "freeway", "interstate", "overpass", "motorway"],
}

# ── Step 5a: programmatic schema fixer ───────────────────────────────────────

def _programmatic_fix(schema: MissionSchema) -> MissionSchema:
    schema.weather = schema.weather.upper()
    for ped in schema.peds:
        ped.description = ped.description.strip()
        ped.count = max(1, min(8, ped.count))
    for v in schema.vehicles:
        v.description = v.description.strip()
        v.count = max(1, min(4, v.count))
    for o in schema.objects:
        o.description = o.description.strip()
    # Clamp racing/timer step params to sane ranges
    for step in schema.steps:
        if step.type == "race_lap":
            lc = step.params.get("lap_count", 3)
            try:
                step.params["lap_count"] = max(1, min(20, int(lc)))
            except (TypeError, ValueError):
                step.params["lap_count"] = 3
        if step.type == "timer":
            sec = step.params.get("seconds", 120)
            try:
                step.params["seconds"] = max(10, min(600, int(sec)))
            except (TypeError, ValueError):
                step.params["seconds"] = 120
        if step.type == "scavenger":
            tc = step.params.get("target_count", 5)
            try:
                step.params["target_count"] = max(3, min(10, int(tc)))
            except (TypeError, ValueError):
                step.params["target_count"] = 5
            rad = step.params.get("radius", 3.0)
            try:
                step.params["radius"] = max(2.0, min(10.0, float(rad)))
            except (TypeError, ValueError):
                step.params["radius"] = 3.0
    # Events: never fire at the very start or after the finish line; stable order.
    for evt in schema.events:
        evt.at_progress = round(max(0.1, min(0.9, evt.at_progress)), 2)
    schema.events.sort(key=lambda e: (e.at_progress, e.event_type))
    schema.reward_cash = max(0, min(1_000_000, int(schema.reward_cash)))
    # Clean any LLM-authored mission-specific C# fragments
    _lint_mission_extras(schema)
    return schema


# ── Pipeline class ────────────────────────────────────────────────────────────

class MissionPipeline:
    def __init__(self, config: dict):
        lm_cfg   = config["lm_studio"]
        rag_cfg  = config.get("rag", {})
        pipe_cfg = config["pipeline"]

        self.llm = make_chat_client(config)
        self.rag = make_rag_client(config)
        lookups_dir = pipe_cfg.get("lookups_dir", "lookups")
        self.resolver = ModelResolver(
            rag         = self.rag,
            lookups_dir = lookups_dir,
            fallback    = rag_cfg.get("fallback_to_local", True),
            use_rag     = not config.get("basic_mode", False) and self.rag is not None,
        )
        self.lookups = _load_lookups(lookups_dir)
        self.generator = CodeGenerator(
            template_file          = pipe_cfg.get("template_file", "templates/mission.cs.j2"),
            minigame_template_file = pipe_cfg.get("minigame_template_file",
                                                  "templates/minigame.cs.j2"),
        )
        self.output_dir   = pipe_cfg.get("output_dir", "output")
        self.show_prompts = config.get("logging", {}).get("show_prompts", False)
        self.concept_temp = lm_cfg.get("concept_temperature", 0.85)
        self.schema_temp  = lm_cfg.get("schema_temperature", 0.2)

    # ── console helpers ───────────────────────────────────────────────────────

    def _step(self, n: int, title: str) -> None:
        console.print(f"\n[bold cyan]STEP {n}[/] -- {title}")

    def _ok(self, msg: str) -> None:
        console.print(f"  [green]OK[/] {msg}")

    def _warn(self, msg: str) -> None:
        console.print(f"  [yellow]WARN[/] {msg}")

    def _fix(self, msg: str) -> None:
        console.print(f"  [magenta]FIX[/] {msg}")

    # ── FIX 3: location sanity check ─────────────────────────────────────────

    def _check_location(self, concept: str, schema: MissionSchema) -> MissionSchema:
        """
        Compare keywords in the concept against the resolved location_name.
        If the story clearly describes a different location, auto-correct it.
        """
        concept_lower = concept.lower()
        resolved = schema.location_name

        # Score each location by how many of its keywords appear in the concept
        scores: dict[str, int] = {}
        for loc, keywords in _LOCATION_KEYWORDS.items():
            scores[loc] = sum(1 for kw in keywords if kw in concept_lower)

        best_loc  = max(scores, key=lambda l: scores[l])
        best_score = scores[best_loc]

        if best_score == 0:
            return schema   # no strong signal — trust the LLM

        if best_loc != resolved:
            self._warn(
                f"Location mismatch: concept signals '{best_loc}' "
                f"but schema says '{resolved}'"
            )
            self._fix(f"Correcting location_name: '{resolved}' -> '{best_loc}'")
            schema.location_name = best_loc
        else:
            self._ok(f"Location '{resolved}' matches concept keywords")

        return schema

    # ── FIX 2: step↔entity consistency ───────────────────────────────────────

    def _check_consistency(self, schema: MissionSchema) -> MissionSchema:
        """
        Enforce that every step type has the entities it needs to be completable.
        Auto-adds sensible defaults rather than letting the mission get stuck.
        """
        step_types = {s.type for s in schema.steps}

        # PICKUP needs at least one resolved pickup prop
        if "pickup" in step_types:
            pickup_props = [
                o for o in schema.objects
                if o.role == "pickup" and o.model and o.model != "UNRESOLVED"
            ]
            if not pickup_props:
                self._warn("PICKUP step exists but no pickup prop was resolved")
                self._fix("Adding prop_drug_package_01 as default pickup")
                schema.objects.append(MissionObject(
                    description = "generic package",
                    model       = "prop_drug_package_01",
                    role        = "pickup",
                ))

        # KILL_ALL needs at least one ped
        if "kill_all" in step_types and not schema.peds:
            self._warn("KILL_ALL step exists but no peds defined — mission cannot complete")

        # GET_IN_VEHICLE needs at least one vehicle
        if "get_in_vehicle" in step_types and not schema.vehicles:
            self._warn("GET_IN_VEHICLE step but no vehicles defined — adding burrito")
            from .mission_schema import MissionVehicle
            schema.vehicles.append(MissionVehicle(
                description = "van",
                model       = "burrito",
                role        = "escape",
                count       = 1,
            ))

        # CHECKPOINT / RACE_LAP → must have at least one vehicle
        racing_steps = {s.type for s in schema.steps} & {"checkpoint", "race_lap"}
        if racing_steps:
            from .mission_schema import MissionVehicle
            all_roles = {v.role for v in schema.vehicles}
            if not schema.vehicles:
                self._warn("RACE_LAP/CHECKPOINT step but no vehicles — adding sultan as race_opponent")
                schema.vehicles.append(MissionVehicle(
                    description="sports car", model="sultan", role="race_opponent", count=1))
            elif "race_opponent" not in all_roles:
                self._warn("RACE_LAP/CHECKPOINT but no race_opponent vehicle — promoting first vehicle")
                schema.vehicles[0].role = "race_opponent"

        # RACE_LAP / TIMER — default missing params
        from .code_generator import _TRACKS
        from .archetypes import track_from_text
        valid_tracks = set(_TRACKS.keys())
        intent_text = " ".join(filter(None, [
            str(schema.meta.get("user_prompt", "")), str(schema.meta.get("concept", "")),
        ]))
        for step in schema.steps:
            if step.type in ("race_lap", "checkpoint"):
                track = str(step.params.get("track", "")).strip()
                # Qualify shorthand ("figure_8" → "airport.figure_8") for the check.
                qualified = track if "." in track else f"{schema.location_name}.{track}"
                if not track or qualified not in valid_tracks:
                    inferred = track_from_text(intent_text, schema.location_name,
                                               valid_tracks=valid_tracks)
                    self._fix(f"{step.type} track {track!r} missing/invalid — using {inferred!r} from intent")
                    step.params["track"] = inferred
            if step.type == "race_lap" and not step.params.get("lap_count"):
                self._fix("race_lap missing lap_count — defaulting to 3")
                step.params["lap_count"] = 3
            if step.type == "timer" and not step.params.get("seconds"):
                self._fix("timer missing seconds — defaulting to 120")
                step.params["seconds"] = 120
            if step.type == "scavenger":
                # Editor-drawn 'locations' need >=2 valid points to be a course;
                # otherwise drop the param so codegen derives a compass scatter.
                drawn = step.params.get("locations")
                if drawn is not None:
                    valid = 0
                    if isinstance(drawn, list):
                        for q in drawn:
                            if isinstance(q, (list, tuple)) and len(q) >= 2:
                                valid += 1
                            elif isinstance(q, dict) and "x" in q and "y" in q:
                                valid += 1
                    if valid < 2:
                        self._warn("scavenger 'locations' has <2 valid points — using derived points")
                        step.params.pop("locations", None)

        # DELIVER needs at least one preceding go_to (sets the blip via SetBlip(0) in Init).
        # If none exists, _blip is always null and the step can never complete.
        if "deliver" in step_types:
            deliver_indices = [i for i, s in enumerate(schema.steps) if s.type == "deliver"]
            goto_indices    = [i for i, s in enumerate(schema.steps) if s.type == "go_to"]
            for di in deliver_indices:
                if not any(gi < di for gi in goto_indices):
                    self._warn(f"DELIVER step (index {di}) has no preceding go_to — _blip will be null")
                    self._fix("Inserting go_to step before DELIVER so the blip is initialised")
                    from .mission_schema import MissionStep as _MS
                    schema.steps.insert(di, _MS(type="go_to", label="Go to the delivery point"))
                    # Recompute indices after insertion
                    deliver_indices = [i for i, s in enumerate(schema.steps) if s.type == "deliver"]
                    goto_indices    = [i for i, s in enumerate(schema.steps) if s.type == "go_to"]

        return schema

    # ── Step 5b: deterministic pick for UNRESOLVED models ─────────────────────

    def _fix_unresolved(self, schema: MissionSchema) -> MissionSchema:
        """Last resolution tier: match the description to candidate model IDs.

        Deterministic (resolver.pick_model_deterministic) — no LLM, and no
        arbitrary first-candidate fallback. An abstain keeps UNRESOLVED; the
        final audit below names the spawn that will be skipped and why.
        """
        groups = (
            (schema.peds,     "peds",     "ped"),
            (schema.vehicles, "vehicles", "vehicle"),
            (schema.objects,  "objects",  "prop"),
        )
        for items, table, label in groups:
            candidates = self.lookups.get(table, {}).get("valid_models", [])
            for item in items:
                if item.model and item.model != "UNRESOLVED":
                    continue
                if not candidates:
                    self._warn(f"{label} '{item.description}': no valid_models in "
                               f"lookups/{table}.json — stays UNRESOLVED")
                    continue
                model, reason = pick_model_deterministic(
                    item.description, candidates, ped=(table == "peds"))
                if model:
                    item.model = model
                    self._fix(f"'{item.description}' -> {model} ({reason})")
                else:
                    item.model = "UNRESOLVED"
                    self._warn(f"{label} '{item.description}': abstained — {reason}; "
                               "set an explicit model ID or add a synonym to "
                               f"lookups/{table}.json")

        return schema

    # ── Step 5b: preserve unresolved assets as explicit abstentions ──────────

    def _record_unresolved(self, schema: MissionSchema) -> MissionSchema:
        """Persist resolver abstentions instead of guessing an unrelated asset.

        The old fallback made a fresh LLM request after the schema boundary and
        otherwise selected the first lookup entry.  Both paths were unsafe:
        the former made code generation model-dependent, while the latter
        silently turned an unknown request into an arbitrary spawn.  Keep the
        compiler's authoritative answer (``UNRESOLVED``), record it in the IR,
        and let the generator omit only that spawn with an auditable warning.
        """
        unresolved = schema.unresolved_models()
        if not unresolved:
            return schema
        meta = schema.meta if isinstance(schema.meta, dict) else {}
        meta["unresolved_models"] = {
            "stage": "5",
            "policy": "abstain",
            "items": sorted(unresolved),
            "remedy": "add a resolver synonym or use a known GTA5 model ID",
        }
        schema.meta = meta
        return schema

    # ── main run ──────────────────────────────────────────────────────────────

    def run(self, user_prompt: str,
            theme:       str | None = None,
            mashup_with: str | None = None,
            seed:        int | None = None) -> Path:
        """Run the mission compiler; the LLM freeze after Step 3 is per run."""
        try:
            return self._run_impl(user_prompt, theme=theme,
                                  mashup_with=mashup_with, seed=seed)
        finally:
            self.llm = thaw(self.llm)

    def _run_impl(self, user_prompt: str,
                  theme:       str | None = None,
                  mashup_with: str | None = None,
                  seed:        int | None = None) -> Path:
        console.print(Panel(
            f"[bold]GTA5 Mission Pipeline[/]\n{user_prompt}", style="blue"
        ))

        # Fixed seed → reproducible LLM generations (same seed the theme RNG uses).
        if seed is not None:
            self.llm.seed = seed

        # Resolve theme (may be None → behaves exactly as before)
        active_theme, rng, theme_meta = resolve_theme(
            user_prompt = user_prompt,
            theme_name  = theme,
            mashup_with = mashup_with,
            seed        = seed,
        )
        if active_theme:
            theme_block, twist = render_concept_bias(active_theme, rng=rng)
            schema_hints       = render_schema_hints(active_theme)
            theme_meta["twist_seed"] = twist
            self._ok(f"Theme: {active_theme.display}")
            if twist:
                self._ok(f"Twist seed: {twist}")
        else:
            theme_block, schema_hints = "", ""

        # Detect the gameplay archetype (race/heist/dive/fly/assault/chase) so the
        # mission gets a real genre structure, not a generic step list. Orthogonal
        # to themes (which only shape setting). None → behaves exactly as before.
        archetype       = detect_archetype(user_prompt)
        archetype_block = render_concept_hint(archetype)
        structure_block = render_structure_hint(archetype)
        if archetype:
            theme_meta["archetype"] = archetype.name
            self._ok(f"Archetype: {archetype.display}")

        # STEP 2 — mission concept ────────────────────────────────────────────
        self._step(2, "LLM generates mission concept")
        # A measured ceiling (src/llm_budgets.py) instead of the client-wide
        # lm_studio.max_tokens, under which a reasoning loop stopped only at
        # the context wall. A config that asks for less keeps its own value. A
        # reply cut off at the cap is refused, never handed to Step 3 as a
        # whole concept. A cap that lands inside the reasoning makes chat()
        # raise on the empty answer, and that is refused the same way, with
        # the remedy for where the cap came from.
        concept_max_tokens = GTA5_CONCEPT.cap(configured=getattr(self.llm, "max_tokens", None))
        try:
            concept = self.llm.chat(
                system      = CONCEPT_SYSTEM,
                user        = CONCEPT_USER.format(
                    user_prompt=user_prompt, theme_block=theme_block,
                    archetype_block=archetype_block,
                ),
                temperature = self.concept_temp,
                thinking    = True,
                max_tokens  = concept_max_tokens,
            )
        except ValueError as exc:
            if reply_truncated(self.llm):
                raise GTA5_CONCEPT.truncated(
                    concept_max_tokens, 0,
                    wall=context_wall(self.llm, concept_max_tokens),
                ) from exc
            raise
        if reply_truncated(self.llm):
            raise GTA5_CONCEPT.truncated(
                concept_max_tokens, len(concept or ""),
                wall=context_wall(self.llm, concept_max_tokens),
            )
        self._ok(f"{len(concept)} chars of story generated")
        if self.show_prompts:
            console.print(concept)

        # STEP 3 — fill schema + location check ───────────────────────────────
        self._step(3, "LLM fills mission schema")
        schema_user = SCHEMA_FILL_USER.format(
            concept=concept, schema_hints=schema_hints,
            structure_block=structure_block,
        )
        # Smaller / cross-family models intermittently emit bad JSON or a value the
        # schema rejects (even after clamping). Re-roll once with a firmer nudge
        # before giving up — mirrors the micro pipeline's STEP-3 hardening.
        from pydantic import ValidationError as _ValidationError
        schema = None
        last_err: Exception | None = None
        # A measured ceiling for this one call (src/llm_budgets.py), instead of
        # the client-wide lm_studio.max_tokens. A config that asks for less
        # keeps its own value.
        fill_max_tokens = GTA5_FILL.cap(configured=getattr(self.llm, "max_tokens", None))
        for attempt in range(2):
            user_msg = schema_user
            if attempt > 0:
                user_msg += (
                    "\n\nREMINDER: Output ONE valid JSON object only — no prose. Use the "
                    "exact enum values listed (ped role is guard|patrol|target|civilian|ally; "
                    "race rivals are VEHICLES with role race_opponent, never peds). Optional "
                    "events use event_type thunderstorm|police_pursuit with at_progress 0.1-0.9."
                )
            try:
                schema_raw = self.llm.chat(
                    system      = SCHEMA_FILL_SYSTEM,
                    user        = user_msg,
                    temperature = self.schema_temp if attempt == 0 else min(self.schema_temp, 0.1),
                    thinking    = False,
                    max_tokens  = fill_max_tokens,
                )
                # A reply the server cut off at the cap is a failed attempt,
                # never a mission. extract_json would bracket-close it (live,
                # 2026-07-12: a cut-off fill validates with its vehicles list
                # cut mid-entry and no objects at all).
                if reply_truncated(self.llm):
                    raise GTA5_FILL.truncated(
                        fill_max_tokens, len(schema_raw or ""),
                        wall=context_wall(self.llm, fill_max_tokens),
                    )
                schema_dict = self.llm.extract_json(schema_raw)
                schema = MissionSchema.model_validate(schema_dict)
                break
            except (ValueError, _ValidationError) as e:
                last_err = e
                if isinstance(e, ReplyTruncatedError):
                    # Loud on every attempt, the last one included.
                    self._warn(f"schema fill attempt {attempt + 1}: {e}"
                               + (" Retrying colder." if attempt == 0 else ""))
                elif attempt == 0:
                    self._warn(f"schema fill attempt 1 failed ({type(e).__name__}); retrying")
        if schema is None:
            raise RuntimeError(f"schema fill failed after 2 attempts: {last_err}") from last_err
        schema.meta = {**schema.meta, **theme_meta}
        # Persist the LLM concept (Step 2 story) so the Library page can show
        # a description for each saved mod, not just its filename.
        schema.meta["concept"]      = concept
        schema.meta["user_prompt"]  = user_prompt
        # Freeze boundary (src/llm_boundary.py): the Pipeline LLM's work ends
        # with the schema fill. Steps 4-6 are deterministic; a stray
        # llm.chat() from here on raises PostSchemaLLMError.
        self.llm = freeze(self.llm)
        self._ok(
            f"{len(schema.steps)} steps  {len(schema.peds)} peds  "
            f"{len(schema.vehicles)} vehicles  {len(schema.objects)} objects"
        )

        # FIX 3 — location sanity check
        schema = self._check_location(concept, schema)

        # Anti-repetition guard: if the LLM still produced a degenerate steps
        # array for this archetype (no genre-defining step), inject the canonical
        # sub-game scaffold so the output is a real race/heist/etc.
        if archetype:
            for m in apply_scaffold(schema, archetype):
                self._fix(m)

        # STEP 4 — RAG resolves model names + consistency check ───────────────
        self._step(4, "RAG resolves model names")
        schema = self.resolver.resolve_schema(schema)
        unresolved = schema.unresolved_models()
        if unresolved:
            self._warn(f"Still unresolved after RAG: {unresolved}")
        else:
            self._ok("All model names resolved")

        # FIX 2 — step↔entity consistency
        schema = self._check_consistency(schema)

        # STEP 5 — validate ───────────────────────────────────────────────────
        self._step(5, "Validating schema")
        schema = _programmatic_fix(schema)
        self._ok("Programmatic fixes applied (weather, counts, whitespace)")

        still_unresolved = schema.unresolved_models()
        if still_unresolved:
            self._ok(f"Deterministic model-ID match for {len(still_unresolved)} UNRESOLVED item(s)")
            schema = self._fix_unresolved(schema)

        # The schema boundary is now closed. An unknown model is an explicit,
        # persisted abstention -- never a late LLM guess or "first candidate"
        # fallback. Code generation can therefore remain deterministic.
        schema = self._record_unresolved(schema)

        # Final audit — anything still UNRESOLVED is named here; its spawn is skipped
        final_unresolved = schema.unresolved_models()
        if final_unresolved:
            for item in final_unresolved:
                self._warn(
                    f"Could not resolve model for {item} — recorded an abstention; "
                    "its spawn will be skipped in generated code"
                )
        else:
            self._ok("All models resolved — no skipped spawns")

        # STEP 6 — compile ────────────────────────────────────────────────────
        self._step(6, "Pipeline compiles to .NET 4.8 C#")
        output_path = self.generator.write(schema, self.output_dir)
        self._ok(f"Written -> {output_path}")
        self._ok(f"Schema  -> {output_path.with_suffix('.schema.json')}")

        # Compile-verify against the real ScriptHookVDotNet3.dll. This mostly
        # matters for the extra_usings/extra_fields/extra_init/extra_tick/
        # extra_methods channel (STEP 3's free-form C#) — the templated
        # skeleton itself is trusted, but LLM-authored fragments can reference
        # an undeclared field or use an API wrong (e.g. assigning to the
        # read-only Ped.Model) and still produce a schema that validates and
        # a .cs file that "writes" successfully while being dead on arrival in
        # the game. Advisory, not fatal — a bad compile still leaves a valid
        # schema.json a modder can hand-repair or regenerate from.
        from .gta5_compile_check import compile_check, format_findings
        compiles, findings, _info = compile_check(str(output_path))
        if compiles is False:
            self._warn(f"Generated script has {len(findings)} compile error(s) "
                        f"— it will NOT load in-game as written:")
            console.print(format_findings(findings))
        elif compiles is True:
            self._ok("Compile-verified against ScriptHookVDotNet3.dll")
        # compiles is None -> toolchain unavailable on this machine; skip silently.

        console.print(Panel(
            f"[bold green]Done![/]\n"
            f"Mission:  [cyan]{schema.mission_name}[/]\n"
            f"Location: [cyan]{schema.location_name}[/]\n"
            f"Output:   [cyan]{output_path}[/]",
            style="green",
        ))
        return output_path


# ── Editor entry-point: deterministic Step-6-only compile from a schema file ─
# Used by the GTA5 Mission Editor (sibling project) — the editor IS the schema
# author, so steps 1–5 (LLM concept, schema fill, RAG, fixers) are skipped.
def compile_from_schema(schema_path: Path | str,
                        output_dir: str = "output",
                        template_file: str = "templates/mission.cs.j2",
                        minigame_template_file: str = "templates/minigame.cs.j2") -> Path:
    import json
    schema_path = Path(schema_path)
    data = json.loads(schema_path.read_text(encoding="utf-8"))
    schema = MissionSchema(**data)
    _lint_mission_extras(schema)
    gen = CodeGenerator(template_file=template_file,
                        minigame_template_file=minigame_template_file)
    return gen.write(schema, output_dir)


def _main() -> int:
    import argparse, sys
    p = argparse.ArgumentParser(prog="python -m src.pipeline",
                                description="GTA5 mission pipeline (full LLM run, "
                                            "or --from-schema for Step-6-only compile)")
    p.add_argument("--from-schema", metavar="PATH",
                   help="Skip LLM/RAG and compile this schema JSON directly.")
    p.add_argument("--output-dir", default="output",
                   help="Where to write the .3.cs (default: output)")
    args = p.parse_args()

    if args.from_schema:
        out = compile_from_schema(args.from_schema, output_dir=args.output_dir)
        print(f"OK: {out}")
        return 0

    p.print_help()
    print("\n(Use main.py for the full LLM-driven pipeline.)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())
