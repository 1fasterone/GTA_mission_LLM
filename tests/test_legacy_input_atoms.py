"""Input atoms lower only names the generated project's Input Manager defines.

Engineer-authored fixtures (labeled test data), never pipeline output. The
shape reproduces the live skydive_rings run (2026-12-06, commit 22607db): Step
3 input bindings named MoveX, MoveY, Dive and DeployParachute; BindAction
lowered them to `Input.GetButtonDown("MoveX")` in GameSequencer; Step 6 writes
no InputManager.asset, so Unity's default axes were the only ones defined, and
the first call threw "ArgumentException: Input Button MoveX is not setup",
which failed all 18 PlayMode tests of a project that compiled clean.
"""
from __future__ import annotations

import pytest

from src.atom_bindings import _route_messages, bind_atom, derive_atom_bindings
from src.atoms.backends.unity import (LEGACY_INPUT_AXES, undefined_legacy_inputs,
                                      unity_atom_snippet)
from src.unity_schema import AtomInvocation, UnitySchema

# atom -> the args that make it read one undefined and one defined name
INPUT_ATOMS = {
    "BindAction":      ({"action_name": "MoveX", "event_name": "OnMovex"},
                        {"action_name": "Jump", "event_name": "OnJump"}),
    "BindAxis":        ({"axis_name": "Pitch", "param_name": "OnPitch"},
                        {"axis_name": "Horizontal", "param_name": "OnSteer"}),
    "ReadInput":       ({"action_name": "DeployParachute", "set_flag": "OnDeploy"},
                        {"action_name": "Fire1", "set_flag": "OnFire"}),
    "MapInputToEvent": ({"action_name": "Dive", "event_name": "OnDive"},
                        {"action_name": "Vertical", "event_name": "OnClimb"}),
}


def _schema(*atoms: AtomInvocation) -> UnitySchema:
    return UnitySchema(project_name="InputAxes", game_type="3D", platform="PC",
                       render_pipeline="URP", atoms=list(atoms))


@pytest.mark.parametrize("atom", sorted(INPUT_ATOMS))
def test_an_undefined_name_is_not_lowered_to_a_throwing_input_call(atom):
    undefined, _defined = INPUT_ATOMS[atom]
    snippet = unity_atom_snippet(atom, undefined)

    assert "Input." not in snippet
    assert snippet.startswith(f"// {atom}: ") and "\n" not in snippet
    assert "not lowered" in snippet
    assert undefined_legacy_inputs(atom, undefined) == [
        next(v for k, v in undefined.items() if k in ("action_name", "axis_name"))]


@pytest.mark.parametrize("atom", sorted(INPUT_ATOMS))
def test_a_default_axis_still_lowers_to_input(atom):
    _undefined, defined = INPUT_ATOMS[atom]
    name = next(v for k, v in defined.items() if k in ("action_name", "axis_name"))

    assert name in LEGACY_INPUT_AXES
    assert "Input.Get" in unity_atom_snippet(atom, defined)
    assert f'"{name}"' in unity_atom_snippet(atom, defined)
    assert undefined_legacy_inputs(atom, defined) == []


@pytest.mark.parametrize("atom", sorted(INPUT_ATOMS))
def test_each_lowerer_default_is_a_defined_axis(atom):
    assert undefined_legacy_inputs(atom, {}) == []
    assert "Input." in unity_atom_snippet(atom, {})


def test_matching_is_exact_because_unity_looks_names_up_as_written():
    assert undefined_legacy_inputs("BindAction", {"action_name": "jump"}) == ["jump"]


def test_a_name_with_a_line_break_cannot_escape_the_comment():
    snippet = unity_atom_snippet("BindAction", {"action_name": "Dive\nSendMessage(\"x\");"})
    assert "\n" not in snippet and snippet.startswith("//")


def test_atoms_that_read_no_input_report_nothing():
    assert undefined_legacy_inputs("Teleport", {"x": 1}) == []


def test_binding_records_and_names_the_undefined_input():
    binding = bind_atom(2, AtomInvocation(atom="BindAction",
                                          args={"action_name": "MoveX",
                                                "event_name": "OnMovex"}))
    assert binding.status == "lowered"
    assert binding.undefined_inputs == ["MoveX"]
    # The abstention comment touches no host member, so no empty-host warning.
    assert binding.host_members == []

    messages = _route_messages(derive_atom_bindings(_schema(
        AtomInvocation(atom="BindAction", args={"action_name": "MoveX",
                                                "event_name": "OnMovex"}))))
    assert any("'MoveX'" in m and "does not define" in m and "Horizontal" in m
               for m in messages)


def test_live_shape_game_sequencer_carries_no_undefined_input_call():
    from src.unity_generator import UnityProjectGenerator
    schema = _schema(*[AtomInvocation(atom="BindAction",
                                      args={"action_name": name,
                                            "event_name": f"On{name}"})
                       for name in ("MoveX", "MoveY", "Dive", "DeployParachute", "Jump")])
    files = UnityProjectGenerator().generate(schema, {})
    sequencer = next(v for k, v in files.items()
                     if "GameSequencer" in k and k.endswith(".cs"))

    for name in ("MoveX", "MoveY", "Dive", "DeployParachute"):
        assert f'Input.GetButtonDown("{name}")' not in sequencer
        assert f"'{name}' is not an axis" in sequencer
    assert 'Input.GetButtonDown("Jump")' in sequencer
