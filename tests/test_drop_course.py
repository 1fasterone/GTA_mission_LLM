"""VerticalCorridor: a real drop course and a realistic exit.

plans/pending/vertical-corridor-drop-course.md. The SkyDive Rings Challenge
e2e showed four layout faults in one scene: ring groups collapsed onto the
aircraft after a reload (a ±2000 schema clamp under a 4000 m corridor), each
ring type clumped at one altitude, the player spawned inside the aircraft, and
the ground was a patchwork of one tile per airborne group. These tests hold
the fixes at the layout seam (`compute_layout`) — deterministic, no Unity.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.unity_layout import compute_layout
from src.unity_layout_archetype import corridor_height
from src.unity_schema import (
    MAX_ALTITUDE_M,
    MAX_WORLD_XZ,
    EntitySpec,
    UnitySchema,
    WorldRegion,
    WorldSpec,
)

_FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> UnitySchema:
    return UnitySchema.model_validate(
        json.loads((_FIXTURES / name).read_text(encoding="utf-8")))


def _dropzone() -> UnitySchema:
    """The DropZone skydiving fixture (1500 m corridor, a Cessna exit)."""
    return _load("dropzone_skydive.schema.json")


def _tall_dropzone() -> UnitySchema:
    """The same game with a 4000 m exit — taller than the old ±2000 clamp."""
    s = _dropzone()
    s.description += " The jump run exits at an altitude of 4000m."
    return s


def _entity(schema: UnitySchema, name: str) -> EntitySpec:
    return next(e for e in schema.entities if e.name == name)


def _roundtrip(schema: UnitySchema) -> UnitySchema:
    return UnitySchema.model_validate_json(schema.model_dump_json())


# ── Phase 1.1: one vertical limit ────────────────────────────────────────────

class TestVerticalLimit:
    def test_the_altitude_limit_covers_the_tallest_corridor(self):
        from src.unity_layout_archetype import _CORRIDOR_HEIGHT_MAX
        assert _CORRIDOR_HEIGHT_MAX == MAX_ALTITUDE_M

    def test_a_4000m_corridor_survives_a_json_round_trip(self):
        s = _tall_dropzone()
        h, _why, _d = corridor_height(s)
        assert h == 4000.0
        compute_layout(s)
        assert max(p[1] for e in s.entities for p in e.instance_positions) > 2000.0
        back = _roundtrip(s)
        assert [e.model_dump() for e in back.entities] == \
               [e.model_dump() for e in s.entities]

    def test_ground_extent_is_still_clamped(self):
        e = EntitySpec(name="Far", instance_positions=[[5000.0, 5000.0, -5000.0]],
                       origin_offset=[9000.0, -9000.0], elevation=99_999.0)
        assert e.instance_positions == [[MAX_WORLD_XZ, 5000.0, -MAX_WORLD_XZ]]
        assert e.origin_offset == [MAX_WORLD_XZ, -MAX_WORLD_XZ]
        assert e.elevation == MAX_ALTITUDE_M

    def test_authored_scene_altitudes_use_the_altitude_limit(self):
        from src.unity_sceneinput import to_unity_position
        assert to_unity_position([0.0, 4000.0, 0.0]) == [0.0, 4000.0, 0.0]
        assert to_unity_position([3000.0, 0.0, 0.0])[0] == MAX_WORLD_XZ


# ── Phase 1.2: regions are replaced, not appended ────────────────────────────

class TestLayoutRegions:
    def test_two_passes_write_the_same_regions(self):
        s = _dropzone()
        compute_layout(s)
        first = [r.model_dump() for r in s.world_spec.regions]
        compute_layout(s)
        assert [r.model_dump() for r in s.world_spec.regions] == first

    def test_an_authored_region_named_after_an_entity_is_kept_verbatim(self):
        """Review of #331: provenance is the record, never a name or a shape.
        A region the author wrote for an entity keeps its bounds and biome."""
        s = _dropzone()
        authored = WorldRegion(name="Player", biome="desert", entities=["Player"],
                               bounds=[-3.0, -3.0, 3.0, 3.0])
        s.world_spec = WorldSpec(regions=[authored])
        compute_layout(s)
        compute_layout(s)
        mine = [r for r in s.world_spec.regions if r.name == "Player"]
        assert [r.model_dump() for r in mine] == [authored.model_dump()]
        assert "Player" not in s.meta["layout_regions"]

    def test_regions_without_a_record_are_kept_and_never_duplicated_after(self):
        """A schema saved before the record existed has no provenance, so its
        regions are kept; from that pass on the record replaces only the
        layout's own."""
        s = _dropzone()
        legacy = [WorldRegion(name=e.name, entities=[e.name], bounds=[0, 0, 1, 1])
                  for e in s.entities]
        s.world_spec = WorldSpec(regions=list(legacy))
        compute_layout(s)
        first = [r.model_dump() for r in s.world_spec.regions]
        assert first[:len(legacy)] == [r.model_dump() for r in legacy]
        compute_layout(s)
        assert [r.model_dump() for r in s.world_spec.regions] == first

    def test_a_region_another_pass_wrote_is_kept(self):
        s = _dropzone()
        track = WorldRegion(name="Racetrack", entities=["A", "B"],
                            bounds=[-5.0, -5.0, 5.0, 5.0])
        s.world_spec = WorldSpec(regions=[track])
        compute_layout(s)
        compute_layout(s)
        assert [r.name for r in s.world_spec.regions].count("Racetrack") == 1
        assert s.world_spec.regions[0].model_dump() == track.model_dump()


# ── Phase 1.3: the layout's own elevation is not authored intent ─────────────

class TestElevationProvenance:
    def test_a_relayout_rederives_instead_of_keeping_its_own_output(self):
        """The generator clears measured groups and re-runs the layout. Their
        elevations must come back from the evidence, not from the last pass."""
        s = _tall_dropzone()
        compute_layout(s)
        first = {e.name: e.model_dump() for e in s.entities}
        for e in s.entities:
            e.instance_positions = []
        # Perturb what a stale earlier pass would have left behind.
        s.description = s.description.replace("4000m", "3000m")
        compute_layout(s)
        h, _why, _d = corridor_height(s)
        assert h == 3000.0
        moved = [n for n, d in first.items()
                 if d["elevation"] and _entity(s, n).elevation != d["elevation"]]
        assert moved, "every group kept the first pass's altitude as if authored"

    def test_the_record_names_only_derived_elevations(self):
        s = _dropzone()
        _entity(s, "FormationTarget").elevation = 777.0
        compute_layout(s)
        record = s.meta.get("layout_elevations") or {}
        assert "FormationTarget" not in record
        assert record, "no derived elevation was recorded"
        assert all(abs(_entity(s, n).elevation - y) < 1e-6
                   for n, y in record.items())

    def test_an_authored_elevation_survives_every_pass(self):
        s = _dropzone()
        _entity(s, "FormationTarget").elevation = 777.0
        compute_layout(s)
        for e in s.entities:
            e.instance_positions = []
        compute_layout(s)
        target = _entity(s, "FormationTarget")
        assert target.elevation == 777.0
        assert all(p[1] == 777.0 for p in target.instance_positions)

    def test_a_ground_game_writes_no_record(self):
        s = UnitySchema(
            project_name="Yard", company_name="C",
            description="A third-person game in a depot yard.",
            game_type="3D", platform="pc", render_pipeline="URP",
            unity_version="6000.0", color_space="Linear", locomotion="walk",
            features=[], scenes=["Main"], packages=[],
            entities=[EntitySpec(name="Player", kind="character", count=1,
                                 placement="single", tag="Player"),
                      EntitySpec(name="Crates", kind="prop", count=6,
                                 placement="scatter", spacing=2.0)])
        compute_layout(s)
        assert "layout_elevations" not in s.meta


# ── Phase 2: the drop course ─────────────────────────────────────────────────

_RINGS = ("StandardRing", "PrecisionRing", "BoostRing", "ComboRing",
          "CheckpointRing")


def _skydive_rings() -> UnitySchema:
    """The SkyDive Rings Challenge live run's schema with every layout output
    stripped (tests/fixtures/README.md): what Step 5 actually received."""
    return _load("skydive_rings_pre_layout.schema.json")


def _ring_sequence(schema: UnitySchema) -> list[tuple[float, str, list[float]]]:
    """Every ring instance, top of the drop first: (y, group, [x, y, z])."""
    out = [(p[1], e.name, p) for e in schema.entities if e.name in _RINGS
           for p in e.instance_positions]
    return sorted(out, key=lambda t: -t[0])


class TestDropCourseGeometry:
    """`_drop_course` / `_verify_drop_course` as pure functions."""

    def test_slots_fall_strictly_and_evenly(self):
        from src.unity_layout import _drop_course
        pts = _drop_course(30, 3400.0, 600.0, 0.5)
        ys = [p[1] for p in pts]
        assert ys[0] == 3400.0 and ys[-1] == 600.0
        assert all(a > b for a, b in zip(ys, ys[1:]))
        gaps = {round(a - b, 3) for a, b in zip(ys, ys[1:])}
        assert max(gaps) - min(gaps) < 0.01, gaps

    def test_every_gate_is_reachable_from_the_one_before(self):
        from src.unity_layout import _drop_course, drop_course_violations
        for n, top, floor, glide in [(30, 3400, 600, 0.5), (5, 1275, 225, 0.5),
                                     (2, 100, 20, 0.2), (40, 10_000, 1500, 1.0)]:
            pts = [p[:3] for p in _drop_course(n, top, floor, glide)]
            assert drop_course_violations(pts, glide) == [], (n, top, floor)

    def test_the_weave_is_bounded_near_the_exit_column(self):
        """The golden-angle weave never wanders off: |sum of unit vectors
        turning by phi| <= 1/sin(phi/2) ~ 1.07, whatever the gate count."""
        import math
        from src.unity_layout import _COURSE_STEP_FRACTION, _drop_course
        n, top, floor, glide = 60, 3400.0, 600.0, 0.5
        step = glide * (top - floor) / (n - 1) * _COURSE_STEP_FRACTION
        for x, _y, z, _yaw in _drop_course(n, top, floor, glide, origin=(5.0, -7.0)):
            assert math.hypot(x - 5.0, z + 7.0) <= 1.08 * step + 1e-6

    def test_gates_face_the_way_the_course_travels(self):
        import math
        from src.unity_layout import _drop_course
        pts = _drop_course(6, 1000.0, 100.0, 0.5)
        for a, b in zip(pts, pts[1:]):
            want = math.degrees(math.atan2(b[0] - a[0], b[2] - a[2]))
            assert abs(a[3] - want) < 1e-2
        assert pts[-1][3] == pts[-2][3]

    def test_a_single_gate_sits_under_the_exit(self):
        from src.unity_layout import _drop_course
        assert _drop_course(1, 900.0, 100.0, 0.5, origin=(2.0, -3.0)) == \
            [(2.0, 900.0, -3.0, 0.0)]

    def test_the_layout_refuses_an_unflyable_course(self):
        import pytest
        from src.unity_layout import _verify_drop_course
        from src.unity_layout_archetype import LayoutStrictError
        too_wide = [[0.0, 1000.0, 0.0], [80.0, 900.0, 0.0]]   # 0.8 > 0.5
        with pytest.raises(LayoutStrictError, match="unflyable drop course"):
            _verify_drop_course(too_wide, 0.5, "P")
        uphill = [[0.0, 900.0, 0.0], [0.0, 950.0, 0.0]]
        with pytest.raises(LayoutStrictError, match="not below"):
            _verify_drop_course(uphill, 0.5, "P")


class TestRingCourse:
    """The grouping fix on the live skydive schema."""

    def test_every_ring_gets_its_own_altitude(self):
        s = _skydive_rings()
        compute_layout(s)
        seq = _ring_sequence(s)
        assert len(seq) == 30
        assert len({round(y, 3) for y, _n, _p in seq}) == 30

    def test_ring_types_interleave_instead_of_running_in_blocks(self):
        s = _skydive_rings()
        compute_layout(s)
        names = [n for _y, n, _p in _ring_sequence(s)]
        switches = sum(1 for a, b in zip(names, names[1:]) if a != b)
        # Blocks would switch 4 times; an even interleave switches on most gates.
        assert switches >= 20, names

    def test_checkpoints_spread_through_the_drop(self):
        s = _skydive_rings()
        compute_layout(s)
        seq = _ring_sequence(s)
        top, floor = seq[0][0], seq[-1][0]
        slot = (top - floor) / (len(seq) - 1)
        ys = sorted((y for y, n, _p in seq if n == "CheckpointRing"), reverse=True)
        for y, frac in zip(ys, (1 / 6, 1 / 2, 5 / 6)):
            assert abs(y - (top - (top - floor) * frac)) <= 1.5 * slot, ys

    def test_the_course_spans_the_drop_below_the_exit(self):
        s = _skydive_rings()
        compute_layout(s)
        seq = _ring_sequence(s)
        spawn = _entity(s, "Skydiver").instance_positions[0]
        assert seq[0][0] == 0.85 * 4000 and seq[-1][0] == 0.15 * 4000
        assert seq[0][0] < spawn[1]
        assert (seq[0][2][0], seq[0][2][2]) == (spawn[0], spawn[2]), \
            "the first gate should sit straight under the exit point"

    def test_every_ring_is_reachable_from_the_exit_down(self):
        from src.unity_layout import _DEFAULT_GLIDE_RATIO, drop_course_violations
        s = _skydive_rings()
        compute_layout(s)
        pts = [p for _y, _n, p in _ring_sequence(s)]
        start = _entity(s, "Skydiver").instance_positions[0]
        assert drop_course_violations(pts, _DEFAULT_GLIDE_RATIO, start) == []

    def test_a_tighter_glide_ratio_tightens_the_course(self):
        from src.unity_layout import drop_course_violations
        s = _skydive_rings()
        s.meta["glide_ratio"] = 0.2
        msgs = compute_layout(s)
        pts = [p for _y, _n, p in _ring_sequence(s)]
        assert drop_course_violations(pts, 0.2) == []
        assert any("schema.meta['glide_ratio']" in m for m in msgs), msgs

    def test_rings_carry_their_facing(self):
        s = _skydive_rings()
        compute_layout(s)
        for name in _RINGS:
            e = _entity(s, name)
            assert len(e.instance_yaws) == len(e.instance_positions) == e.count

    def test_the_course_is_named_in_provenance(self):
        msgs = compute_layout(_skydive_rings())
        line = next((m for m in msgs if m.startswith("Drop course:")), "")
        assert "30 gate(s) from 5 group(s)" in line, msgs
        assert "glide 0.5" in line

    def test_a_gate_with_authored_altitude_keeps_it(self):
        s = _skydive_rings()
        _entity(s, "ComboRing").elevation = 1234.0
        compute_layout(s)
        combo = _entity(s, "ComboRing")
        assert {p[1] for p in combo.instance_positions} == {1234.0}
        assert len(_ring_sequence(s)) == 30
        assert sum(1 for _y, n, _p in _ring_sequence(s) if n != "ComboRing") == 27

    def test_the_course_layout_is_deterministic_and_idempotent(self):
        a, b = _skydive_rings(), _skydive_rings()
        compute_layout(a)
        compute_layout(b)
        assert [e.model_dump() for e in a.entities] == \
               [e.model_dump() for e in b.entities]
        first = [e.model_dump() for e in a.entities]
        compute_layout(a)
        assert [e.model_dump() for e in a.entities] == first


class TestScenerySpread:
    def test_cloud_banks_sit_in_the_band_the_brief_states(self):
        s = _skydive_rings()
        compute_layout(s)
        ys = [p[1] for p in _entity(s, "CloudBank").instance_positions]
        assert len(ys) == 8 and len(set(ys)) == 8
        assert all(2500.0 <= y <= 3200.0 for y in ys), ys

    def test_scenery_without_a_band_spreads_through_the_course(self):
        s = _skydive_rings()
        compute_layout(s)
        ys = sorted(p[1] for p in _entity(s, "UpdraftColumn").instance_positions)
        assert len(set(ys)) == 3
        assert ys[0] >= 0.15 * 4000 and ys[-1] <= 0.85 * 4000
        assert ys[-1] - ys[0] > 1000.0

    def test_scenery_never_sits_on_a_ring(self):
        import math
        from src.unity_layout import instance_body_radius
        s = _skydive_rings()
        compute_layout(s)
        rings = [p for _y, _n, p in _ring_sequence(s)]
        ring_r = max(instance_body_radius(_entity(s, n).scale, None) for n in _RINGS)
        for name in ("CloudBank", "UpdraftColumn"):
            e = _entity(s, name)
            body = instance_body_radius(e.scale, None)
            for p in e.instance_positions:
                assert min(math.dist(p, r) for r in rings) >= ring_r + body, name

    def test_a_shaped_group_keeps_one_anchor(self):
        """A ring of formation divers is a shape, not "eight of these around
        the drop": it stays together at one altitude."""
        s = _dropzone()
        compute_layout(s)
        assert len({p[1] for p in _entity(s, "FormationDivers").instance_positions}) == 1


class TestAltitudeBand:
    def _schema_with(self, sentence: str) -> UnitySchema:
        from src.unity_spatial_facts import attach_spatial_facts, extract_spatial_facts
        s = _dropzone()
        attach_spatial_facts(s, extract_spatial_facts(sentence))
        return s

    def test_a_range_in_one_sentence_is_one_band(self):
        from src.unity_layout_archetype import entity_altitude_band
        s = self._schema_with(
            "- CloudBank: soft white cloud banks layered between 2500 m and 3200 m.")
        band = entity_altitude_band(s, EntitySpec(name="CloudBank"), 4000.0)
        assert band is not None and band[:2] == (2500.0, 3200.0)

    def test_a_figure_owned_by_another_noun_is_not_taken(self):
        """The sweep's one false positive: the aircraft's 4000 m sits in the
        same window as "the cloud layer", after the number."""
        from src.unity_layout_archetype import entity_altitude_band
        s = self._schema_with(
            "Each run begins with a jump from a transport aircraft at 4000 m, "
            "above the cloud layer.")
        assert entity_altitude_band(s, EntitySpec(name="Clouds"), 4000.0) is None
        assert entity_altitude_band(s, EntitySpec(name="CloudBank"), 4000.0) is None

    def test_figures_above_the_corridor_are_ignored(self):
        from src.unity_layout_archetype import entity_altitude_band
        s = self._schema_with("The cloud banks float at 9000 m.")
        assert entity_altitude_band(s, EntitySpec(name="CloudBank"), 4000.0) is None

    def test_no_facts_no_band(self):
        from src.unity_layout_archetype import entity_altitude_band
        s = _dropzone()
        s.meta.pop("spatial_facts", None)
        assert entity_altitude_band(s, EntitySpec(name="CloudBank"), 4000.0) is None


# ── Phase 2.5: the checks judge the course in 3-D ────────────────────────────

class TestCourseChecks:
    def test_preflight_catches_an_overlap_across_group_elevations(self):
        """A multi-altitude group has no one layer: its `elevation` is only
        its first instance's. Skipping the pair on that number hid a cloud
        parked exactly on a ring."""
        from src.unity_spatial_realization import realize_spatial_layout
        from src.unity_spatial_roles import derive_spatial_roles
        from src.unity_spatial_validation import validate_spatial_layout
        src = _skydive_rings()
        realized = realize_spatial_layout(src.model_copy(deep=True))
        rows = {r["entity"]: r for r in realized["layout"]["entities"]}
        assert rows["CloudBank"]["elevation"] != rows["StandardRing"]["elevation"]
        report = validate_spatial_layout(src, world_layout=realized,
                                         spatial_roles=derive_spatial_roles(src))
        assert _check(report, "group_footprints") == "pass"

        rows["CloudBank"]["instance_positions"][3] = list(
            rows["StandardRing"]["instance_positions"][5])
        report = validate_spatial_layout(src, world_layout=realized,
                                         spatial_roles=derive_spatial_roles(src))
        assert _check(report, "group_footprints") == "fail"

    def test_step7_passes_a_laid_out_course(self):
        from src.unity_playability import evaluate
        s = _skydive_rings()
        compute_layout(s)
        assert s.meta["drop_course"]["groups"] == list(_RINGS)
        rep = evaluate(s)
        assert rep.checks["objective_kinematics"], \
            [f.summary for f in rep.findings if f.check == "objective_kinematics"]

    def test_step7_fails_a_gate_out_of_reach(self):
        from src.unity_playability import evaluate
        s = _skydive_rings()
        compute_layout(s)
        ring = _entity(s, "BoostRing")
        x, y, z = ring.instance_positions[1]
        ring.instance_positions[1] = [x + 600.0, y, z]
        rep = evaluate(s)
        assert not rep.checks["objective_kinematics"]
        assert any("drop course" in f.summary for f in rep.findings), \
            [f.summary for f in rep.findings]

    def test_a_relayout_of_a_baked_course_keeps_its_record(self):
        s = _skydive_rings()
        compute_layout(s)
        record = dict(s.meta["drop_course"])
        compute_layout(s)   # everything preplaced now
        assert s.meta["drop_course"] == record


def _check(report: dict, name: str) -> str:
    return next(c["status"] for c in report["checks"] if c["check"] == name)


# ── Phase 3: a realistic exit ────────────────────────────────────────────────

class TestExitPose:
    def test_the_player_starts_just_out_of_the_aircraft(self):
        import math
        from src.unity_layout import instance_body_radius
        s = _skydive_rings()
        compute_layout(s)
        plane = _entity(s, "TransportAircraft")
        diver = _entity(s, "Skydiver")
        px, py, pz = diver.instance_positions[0]
        ax, ay, az = plane.instance_positions[0]
        assert py < ay, "the player must start below the aircraft's deck"
        assert pz < az, "aft of the aircraft along the jump run"
        clear = instance_body_radius(plane.scale, None) + instance_body_radius(diver.scale, None)
        assert math.hypot(px - ax, pz - az) >= clear
        assert plane.instance_yaws == [0.0] and diver.instance_yaws == [0.0]

    def test_measured_aircraft_moves_the_player_clear_of_its_real_body(self):
        """The live run's corsair is 15.18 m, clamped to 13.5 m and spawned
        at scale 2 (27 m). Step 5 sized it as a 1.2 m primitive."""
        import math
        from src.unity_generator import UnityProjectGenerator
        s = _skydive_rings()
        compute_layout(s)
        assert abs(_entity(s, "Skydiver").instance_positions[0][2]) < 5.0
        UnityProjectGenerator._model_aware_relayout(s, {"TransportAircraft": 13.5})
        diver = _entity(s, "Skydiver")
        px, py, pz = diver.instance_positions[0]
        body = 13.5 * 2.0 * 0.5
        assert math.hypot(px, pz) > body, (px, pz)
        assert py < 4000.0
        # The course follows the new exit point, and is still flyable.
        from src.unity_layout import _DEFAULT_GLIDE_RATIO, drop_course_violations
        seq = [p for _y, _n, p in _ring_sequence(s)]
        assert (seq[0][0], seq[0][2]) == (px, pz)
        assert drop_course_violations(seq, _DEFAULT_GLIDE_RATIO, [px, py, pz]) == []
        assert all(2500.0 <= p[1] <= 3200.0
                   for p in _entity(s, "CloudBank").instance_positions)

    def test_the_measured_relayout_is_idempotent(self):
        from src.unity_generator import UnityProjectGenerator
        s = _skydive_rings()
        compute_layout(s)
        UnityProjectGenerator._model_aware_relayout(s, {"TransportAircraft": 13.5})
        first = [e.model_dump() for e in s.entities]
        UnityProjectGenerator._model_aware_relayout(s, {"TransportAircraft": 13.5})
        assert [e.model_dump() for e in s.entities] == first

    def test_authored_groups_keep_their_transforms_in_the_relayout(self):
        from src.unity_generator import UnityProjectGenerator
        s = _skydive_rings()
        compute_layout(s)
        s.meta["authored_models"] = {"CloudBank": {"resource_path": "x"}}
        before = [list(p) for p in _entity(s, "CloudBank").instance_positions]
        UnityProjectGenerator._model_aware_relayout(s, {"TransportAircraft": 13.5})
        assert _entity(s, "CloudBank").instance_positions == before

    def test_footprints_are_the_size_the_spawner_renders(self):
        """A clamped model is laid out at its clamped size, not its import
        size (kind_sizes.json clamp_sizes: vehicle 13.5 m)."""
        from pathlib import Path
        from src.unity_generator import UnityProjectGenerator
        from src.unity_model_resolver import ResolvedModel
        s = _skydive_rings()
        res = "Models/Kenney/Vehicle/corsair"
        src = str(Path("Models/FBX format/corsair.fbx").resolve())
        for fit, want in ((0.0, 15.1842), (-13.5, 13.5), (-40.0, 15.1842),
                          (4.5, 4.5)):
            model = ResolvedModel(kind="vehicle", src=src, dest_rel="x",
                                  resource_path=res, fit_size=fit)
            got = UnityProjectGenerator._entity_footprints(
                s, {"TransportAircraft": res}, {res: model}, "lookups")
            assert abs(got["TransportAircraft"] - want) < 1e-3, (fit, got)


class TestCorridorGround:
    def test_one_ground_region_covers_the_whole_drop(self):
        s = _skydive_rings()
        compute_layout(s)
        regions = s.world_spec.regions
        assert [r.name for r in regions] == ["DropZoneGround"]
        xmin, zmin, xmax, zmax = regions[0].bounds
        for e in s.entities:
            for p in e.instance_positions:
                assert xmin <= p[0] <= xmax and zmin <= p[2] <= zmax, e.name

    def test_the_terrain_bake_gets_one_tile(self):
        from src.unity_terraingen import terrain_jobs_for_world
        s = _skydive_rings()
        compute_layout(s)
        jobs = terrain_jobs_for_world(s.world_spec)
        assert [j.name for j in jobs] == ["DropZoneGround"]

    def test_the_region_name_never_collides_with_an_entity(self):
        s = _skydive_rings()
        s.entities.append(EntitySpec(name="DropZoneGround", kind="prop",
                                     count=1, placement="single"))
        compute_layout(s)
        names = [r.name for r in s.world_spec.regions]
        assert names == ["DropZoneGroundRegion"]


class TestSemanticIdentity:
    """The layout's own bookkeeping (`layout_regions`, `layout_elevations`,
    `drop_course`) is realization output. Hashing it made every layout pass
    invalidate the spatial sidecars it was checked against."""

    def test_layout_bookkeeping_does_not_move_the_semantic_hash(self):
        from src.unity_spatial_identity import semantic_schema_hash
        s = _skydive_rings()
        before = semantic_schema_hash(s)
        compute_layout(s)
        for key in ("layout_regions", "layout_elevations", "drop_course"):
            assert key in s.meta, key
        assert semantic_schema_hash(s) == before

    def test_authored_meaning_still_moves_it(self):
        from src.unity_spatial_identity import semantic_schema_hash
        s = _skydive_rings()
        before = semantic_schema_hash(s)
        s.meta["glide_ratio"] = 0.8
        assert semantic_schema_hash(s) != before


# ── Review of #331 ───────────────────────────────────────────────────────────

def _short_dropzone() -> UnitySchema:
    """The DropZone game at the minimum corridor height (20 m). Engineer edit
    of the fixture's altitude figures, so the exit platform is still found."""
    raw = (_FIXTURES / "dropzone_skydive.schema.json").read_text(encoding="utf-8")
    raw = raw.replace("1500m", "20m").replace("600m", "12m").replace("300m", "6m")
    return UnitySchema.model_validate(json.loads(raw))


class TestShortCorridor:
    def test_the_minimum_height_corridor_lays_a_flyable_course(self):
        """At H = 20 the just-exited spawn (H - 3) was level with the course
        top (0.85 H), and `_verify_drop_course` rejected the valid scene."""
        s = _short_dropzone()
        assert corridor_height(s)[0] == 20.0
        compute_layout(s)
        spawn_y = _entity(s, "Player").instance_positions[0][1]
        gates = sorted((p[1] for p in _entity(s, "AltitudeGates").instance_positions),
                       reverse=True)
        assert gates[0] < spawn_y
        from src.unity_layout import _COURSE_START_DROP
        assert gates[0] <= spawn_y - _COURSE_START_DROP + 1e-6

    def test_a_tall_corridor_keeps_its_course_band(self):
        s = _dropzone()
        compute_layout(s)
        top = max(p[1] for p in _entity(s, "AltitudeGates").instance_positions)
        assert abs(top - 0.85 * corridor_height(s)[0]) < 1e-3


class TestAuthoredRegionsPerGroup:
    """BoundedVolume writes one region per group, named after it, through
    `_attach_regions`. An authored region of the same name wins: the layout
    yields, records only what it wrote, and says so."""

    def test_the_authored_region_wins_a_name_collision(self):
        s = _load("skyline_glider.schema.json")
        authored = WorldRegion(name="CloudBanks", biome="storm", entities=["CloudBanks"],
                               bounds=[1.0, 2.0, 3.0, 4.0])
        s.world_spec = WorldSpec(regions=[authored])
        msgs = compute_layout(s)
        assert s.meta.get("layout_archetype") == "BoundedVolume"
        compute_layout(s)
        regions = s.world_spec.regions
        assert [r.name for r in regions].count("CloudBanks") == 1
        assert regions[0].model_dump() == authored.model_dump()
        assert {"Player", "RingGates", "FloatingIslands"} <= {r.name for r in regions}
        assert "CloudBanks" not in s.meta["layout_regions"]
        assert any("Kept 1 region(s) the layout did not write (CloudBanks)" in m
                   for m in msgs)

    def test_without_a_collision_two_passes_are_identical(self):
        s = _load("skyline_glider.schema.json")
        compute_layout(s)
        first = [r.model_dump() for r in s.world_spec.regions]
        compute_layout(s)
        assert [r.model_dump() for r in s.world_spec.regions] == first
