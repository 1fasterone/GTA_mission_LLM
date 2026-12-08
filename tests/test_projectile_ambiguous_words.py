"""Ambiguous projectile words need a launch or weapon word beside them.

Engineer-authored briefs (labeled test data), never pipeline output. The live
case is skydive_rings (2026-12-06, commit 22607db): its HUD line "an arrow
toward the next ring" made `projectile_classifier` claim a 0.95 physical
projectile contract, and the resolver armed a skydiver with a rifle view-model
and a 30-round projectile weapon in a brief with nothing to fight. The same
bare match also fired on a lightning bolt (dropzone), a rider "slung" in a
monobike wheel (monaco-monobike-gp), a next-gate arrow (skyring_descent) and
graph arrows (vizconcept).
"""
from __future__ import annotations

import pytest

from src.intent.projectile import physical_projectile_contract_for


def _fires(brief: str) -> bool:
    return physical_projectile_contract_for("3D", brief) is not None


@pytest.mark.parametrize("brief", [
    "UIManager HUD: speed bottom centre, an arrow toward the next ring at screen centre.",
    "Use the arrow keys to steer the boat through the canal.",
    "Use the arrow-key layout to move the cursor.",
    "Hold the rocket boost to overtake the rival karts.",
    "Ride the rocket ship to the moon base at dawn.",
    "A lightning bolt splits the sky as the thief bolts for the exit.",
    "The rider sits slung inside one giant spoked wheel.",
    "The car slingshotted out of the slipstream into the lead.",
    "Glowing nodes are joined by bright directional arrows.",
])
def test_an_ambiguous_word_alone_is_not_projectile_evidence(brief):
    assert not _fires(brief)


@pytest.mark.parametrize("brief", [
    "The archer looses a volley of arrows at the gate.",
    "The player draws the bow and fires arrows at the targets.",
    "Enemy turrets fire homing rockets at the player.",
    "Stylized bloom on the rifle bolts and the muzzle flash.",
    "Twin-stick aiming lets the warden move while flinging bramble bolts.",
    "Use the arrow keys to move and fire arrows from your bow.",
])
def test_an_ambiguous_word_beside_a_launch_or_weapon_word_is_evidence(brief):
    assert _fires(brief)


@pytest.mark.parametrize("brief", [
    "An automatic rifle firing visible physical bullets.",
    "A crossbow duel at dusk.",
    "Ballistic drop matters at long range.",
    "Pick up a slingshot in the attic.",
])
def test_unambiguous_words_need_no_corroboration(brief):
    assert _fires(brief)


def test_corroboration_does_not_cross_a_sentence():
    assert not _fires("Follow the arrow to the dock. Fire the flare gun when you land.")


def test_corroboration_is_bounded_to_nearby_words():
    assert not _fires("Shoot photos of every landmark on the island while a small "
                      "glowing arrow marks the next one.")


def test_skydive_hud_line_from_the_live_run_is_not_evidence():
    brief = ("- UIManager (ui_manager) HUD: score and combo multiplier top left, rings\n"
             "  remaining and altitude top right, speed and parachute status bottom centre,\n"
             "  an arrow toward the next ring at screen centre, time elapsed; results screen\n"
             "  after landing")
    assert not _fires(brief)
