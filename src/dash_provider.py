"""The dash provider contract shared by the dash input and the Dash atom.

R4 (S6), ninth behavior and the eighth contract. A controller
(Controller.cs.j2 with the "dash" ability) implements ``IDashProvider``. Its
dash input (Q) and the Unity ``Dash`` lowerer both reach the same
``TryDash()`` gate, so the dash's cooldown, its window and its i-frames have
exactly one owner, and a refused dash names its reason as a ``DashResult``
instead of failing silently.

Dash and dodge share one body in Controller.cs.j2: the same serialized
``dash*`` fields, the same Q key, the same timestamps and the same i-frames
that reach Health. A controller with dash and no dodge renders the gate under
dash's own names; one with both renders the dodge gate only, and ``TryDash()``
answers through it, so there is still one gate and one cooldown. Either way a
Health on the same object reads the i-frames through its ``ReadInvincible``
delegate, which GameContext wires (``src/unity_compose.py``).

This module holds only the names both sides agree on and imports nothing, like
``src/dodge_provider.py`` and the other contract modules.
"""
from __future__ import annotations

CONTRACT = "IDashProvider"
# The scene object the lowered C# resolves the provider on (its tag).
HOST = "Player"
# The composed-unit target scene.unity.j2 attaches to that object.
HOST_TARGET = "player"
# The controller ability whose section implements the contract.
ABILITY = "dash"
# The one call the Dash lowerer emits. DashProvider.cs declares it.
DASH_CALL = "DashProviders.DashPlayer()"
# What a started Dash step waits on: true while the Player's dash lasts.
DASHING_CALL = "DashProviders.PlayerDashing"
# Each atom lowered through the provider, with the one call it emits and the
# controller gate that call reaches.
ATOM_CALLS: dict[str, str] = {
    "Dash": DASH_CALL,
}
ATOM_GATES: dict[str, str] = {
    "Dash": "TryDash",
}
# The template, relative to the controller micro's own template folder.
TEMPLATE = "DashProvider.cs.j2"
# The same template, relative to templates/unity (the project generator's root).
PROJECT_TEMPLATE = "micro/controller/DashProvider.cs.j2"
SCRIPT = "DashProvider.cs"
# Named when a lowered atom needs the contract and nothing implements it.
REMEDY = ("compose a controller on the player target whose variant renders "
          "Controller.cs.j2 with the dash ability")
# How the i-frames reach damage: the provider's property, and the Health
# delegate GameContext points at it.
INVINCIBLE_PROPERTY = "IsInvincible"
INVINCIBLE_READER = "ReadInvincible"
