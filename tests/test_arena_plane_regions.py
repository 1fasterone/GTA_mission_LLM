"""ArenaPlane's per-group world regions go through `_attach_regions`.

`_layout_arena_plane` used to append one region per packed/preplaced group to
`world_spec.regions` on every pass, so a relayout (replay, `unity-validate
--compose`) doubled them: neon_fugitive_flooded_district went 22 -> 44
regions, and neon_fugitive_run02 (a schema saved after an earlier layout)
carried 15 duplicate names after ONE pass. Every other archetype already
attaches through `_attach_regions`, which replaces only what
`meta.layout_regions` records as layout-written and never deletes or
overwrites a region it did not write.

Fixtures are captured pipeline schemas under tests/fixtures (labeled test
data); nothing here fills a schema.
"""
from __future__ import annotations

import collections
import json
from pathlib import Path

from src.unity_layout import compute_layout
from src.unity_schema import UnitySchema, WorldRegion, WorldSpec

_FIXTURES = Path(__file__).parent / "fixtures"
_FRESH = "neon_fugitive_flooded_district_llm.schema.json"
_STALE = "neon_fugitive_run02_failed_llm.schema.json"


def _load(name: str) -> UnitySchema:
    return UnitySchema.model_validate(
        json.loads((_FIXTURES / name).read_text(encoding="utf-8")))


def _names(schema: UnitySchema) -> list[str]:
    return [r.name for r in schema.world_spec.regions]


def _duplicates(schema: UnitySchema) -> list[str]:
    return sorted(n for n, c in collections.Counter(_names(schema)).items() if c > 1)


def test_a_relayout_does_not_duplicate_the_arena_regions():
    s = _load(_FRESH)
    compute_layout(s)
    assert s.meta.get("layout_archetype") == "ArenaPlane"
    first = [r.model_dump() for r in s.world_spec.regions]
    assert first and not _duplicates(s)
    compute_layout(s)
    assert [r.model_dump() for r in s.world_spec.regions] == first


def test_the_record_names_exactly_the_regions_the_layout_wrote():
    s = _load(_FRESH)
    compute_layout(s)
    assert sorted(s.meta["layout_regions"]) == sorted(_names(s))


def test_an_authored_region_named_after_a_group_is_kept_verbatim():
    probe = _load(_FRESH)
    compute_layout(probe)
    group = probe.world_spec.regions[0].name
    s = _load(_FRESH)
    authored = WorldRegion(name=group, biome="flooded", entities=[group],
                           bounds=[1.0, 2.0, 3.0, 4.0])
    s.world_spec = WorldSpec(regions=[authored])
    msgs = compute_layout(s)
    compute_layout(s)
    assert _names(s).count(group) == 1
    assert s.world_spec.regions[0].model_dump() == authored.model_dump()
    assert group not in s.meta["layout_regions"]
    assert any(f"Kept 1 region(s) the layout did not write ({group})" in m for m in msgs)
    assert not _duplicates(s)


def test_unrecorded_regions_from_an_older_pass_are_kept_once_and_named():
    """run02 was saved after a layout that predates the record: its 15
    per-group regions carry no provenance, so they are kept (never deleted)
    and the generated twins yield, loudly."""
    s = _load(_STALE)
    stored = [r.model_dump() for r in s.world_spec.regions]
    msgs = compute_layout(s)
    assert s.meta.get("layout_archetype") == "ArenaPlane"
    assert not _duplicates(s)
    assert [r.model_dump() for r in s.world_spec.regions[:len(stored)]] == stored
    assert not set(s.meta["layout_regions"]) & {r["name"] for r in stored}
    assert any(f"Kept {len(stored)} region(s) the layout did not write" in m for m in msgs)
    after_one = [r.model_dump() for r in s.world_spec.regions]
    compute_layout(s)
    assert [r.model_dump() for r in s.world_spec.regions] == after_one
