"""The dodge provider contract shared by the dodge input and the Dodge atom.

R4 (S6), eighth behavior and the seventh contract. A controller
(Controller.cs.j2 with the "dodge" ability) implements ``IDodgeProvider``. Its
dodge input (Q) and the Unity ``Dodge`` lowerer both reach the same
``TryDodge()`` gate, so the dodge's cooldown, its window and its i-frames have
exactly one owner, and a refused dodge names its reason as a ``DodgeResult``
instead of failing silently.

Like the guard (``src/block_provider.py``), the i-frames mean nothing unless
they reach the damage path. Before R4 the dodge routine set ``_isInvincible``
and nothing read it: no Health asked, so a dodge refused no hit. The contract
now carries ``IsInvincible``, and a Health on the same object reads it through
its ``ReadInvincible`` delegate before it applies a hit. GameContext wires that
delegate per actor (``src/unity_compose.py``, the "Dodge i-frames" bridge), so
one dodger's i-frames never shield another actor.

Dash shares the dodge's input and state but is not migrated here: a controller
with dash and no dodge renders the pre-R4 dash and implements no contract.

This module holds only the names both sides agree on and imports nothing, like
``src/firing_provider.py`` and the other contract modules.
"""
from __future__ import annotations

CONTRACT = "IDodgeProvider"
# The scene object the lowered C# resolves the provider on (its tag).
HOST = "Player"
# The composed-unit target scene.unity.j2 attaches to that object.
HOST_TARGET = "player"
# The controller ability whose section implements the contract.
ABILITY = "dodge"
# The one call the Dodge lowerer emits. DodgeProvider.cs declares it.
DODGE_CALL = "DodgeProviders.DodgePlayer()"
# What a started Dodge step waits on: true while the Player's dodge lasts.
DODGING_CALL = "DodgeProviders.PlayerDodging"
# Each atom lowered through the provider, with the one call it emits and the
# controller gate that call reaches.
ATOM_CALLS: dict[str, str] = {
    "Dodge": DODGE_CALL,
}
ATOM_GATES: dict[str, str] = {
    "Dodge": "TryDodge",
}
# The template, relative to the controller micro's own template folder.
TEMPLATE = "DodgeProvider.cs.j2"
# The same template, relative to templates/unity (the project generator's root).
PROJECT_TEMPLATE = "micro/controller/DodgeProvider.cs.j2"
SCRIPT = "DodgeProvider.cs"
# Named when a lowered atom needs the contract and nothing implements it.
REMEDY = ("compose a controller on the player target whose variant renders "
          "Controller.cs.j2 with the dodge ability")
# How the i-frames reach damage: the provider's property, and the Health
# delegate GameContext points at it.
INVINCIBLE_PROPERTY = "IsInvincible"
INVINCIBLE_READER = "ReadInvincible"
