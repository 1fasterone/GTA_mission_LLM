"""Rule 5: an authored Unity message with no code in its body is not rendered.

Engineer-authored fixtures (labeled test data), never pipeline output. The
shape reproduces the live skydive_rings run (2026-12-06, commit 22607db): Step
3.5 authored `private void OnAudioFilterRead(float[] data, int channels)` with
only a "placeholder" comment for a body into the audio micro.
`lint_code_fragment` rejected that body as prose inside `default_fix`, compose
restored it verbatim, and the project compiled clean. In Play Mode the engine
then logged "GameObject has multiple AudioSources and/or AudioListeners
attached" because AudioDirector carries several AudioSources, and that
unhandled error failed all 18 PlayMode tests.

The rule is structural, so every test here runs without the pinned SDK.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from src.unity_authored_reject import (_carries_no_code, RejectionPlan,
                                       screen_authored_fragments)
from src.unity_compose import MicroComposer, Subsystem

PLACEHOLDER = "// Placeholder for future spatial audio effects if needed"
FILTER = "private void OnAudioFilterRead(float[] data, int channels)"


@pytest.fixture(autouse=True)
def no_sdk(monkeypatch):
    """Rule 5 must not depend on the toolchain rules 1 to 4 need."""
    monkeypatch.setattr("src.unity_component_api.shutil.which", lambda _name: None)


def _audio(*methods: dict) -> Subsystem:
    return Subsystem(kind="audio", name="AudioManager",
                     options={"extra_methods": list(methods)})


def _screen(sub: Subsystem) -> tuple[MicroComposer, RejectionPlan]:
    composer = MicroComposer("EmptyMessageFixture")
    plan = screen_authored_fragments(composer, [sub])
    return composer, plan


def _rejected(plan: RejectionPlan) -> list[tuple[str, str, str]]:
    return [(r["channel"], r["member"], r["reason"])
            for r in plan.record()["rejections"]]


def _rendered_audio(composer: MicroComposer, sub: Subsystem, tmp_path: Path) -> str:
    composer.emit([sub], tmp_path / "Assets")
    scripts = sorted((tmp_path / "Assets" / "Micros" / "audio").rglob("*.cs"))
    assert scripts, "the audio micro rendered no script"
    return "\n".join(path.read_text(encoding="utf-8") for path in scripts)


@pytest.mark.parametrize("body", ["", "   \n\t", PLACEHOLDER,
                                  "/* later */\n// and more ; } {"])
def test_bodies_with_only_comments_or_whitespace_carry_no_code(body):
    assert _carries_no_code(body)


@pytest.mark.parametrize("body", ["return;", "x = 1; // set", '"text";', "{ }",
                                  "/* c */ Tick();"])
def test_bodies_with_any_code_or_literal_carry_code(body):
    assert not _carries_no_code(body)


def test_live_shape_an_empty_audio_filter_is_rejected_and_not_rendered(tmp_path):
    sub = _audio({"signature": FILTER, "body": PLACEHOLDER},
                 {"signature": "private void Duck(float amount)",
                  "body": "AudioListener.volume = 1f - amount;"})
    composer, plan = _screen(sub)

    assert _rejected(plan) == [("extra_methods", "OnAudioFilterRead",
                                "empty_engine_message")]
    assert plan.record()["rejections"][0]["original"] == {"signature": FILTER,
                                                          "body": PLACEHOLDER}
    source = _rendered_audio(composer, sub, tmp_path)
    assert "OnAudioFilterRead" not in source
    assert "private void Duck(float amount)" in source
    # The Pipeline LLM's exact text stays in the subsystem options.
    assert sub.options["extra_methods"][0]["body"] == PLACEHOLDER


def test_an_audio_filter_with_code_ships(tmp_path):
    body = "for (int i = 0; i < data.Length; i++) data[i] *= 0.5f;"
    sub = _audio({"signature": FILTER, "body": body})
    composer, plan = _screen(sub)

    assert _rejected(plan) == []
    assert "OnAudioFilterRead" in _rendered_audio(composer, sub, tmp_path)


def test_an_empty_method_the_engine_never_calls_ships(tmp_path):
    """Code may call an authored helper by name; dropping it could break the
    caller (CS0103), and an empty one changes nothing at runtime."""
    sub = _audio({"signature": "private void ApplySpatialBlend()", "body": PLACEHOLDER})
    composer, plan = _screen(sub)

    assert _rejected(plan) == []
    assert "ApplySpatialBlend" in _rendered_audio(composer, sub, tmp_path)


def test_rule_5_warns_in_its_own_words():
    _composer, plan = _screen(_audio({"signature": FILTER, "body": PLACEHOLDER}))

    warnings = plan.warnings()
    assert any("1 authored Unity message(s) with no code" in w for w in warnings)
    assert not any("proven unable to compile" in w for w in warnings)


def test_screening_with_rule_5_is_deterministic():
    sub = _audio({"signature": FILTER, "body": PLACEHOLDER})
    assert _screen(sub)[1].record() == _screen(sub)[1].record()
