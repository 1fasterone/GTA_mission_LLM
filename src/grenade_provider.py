"""The grenade provider contract shared by grenade input and the ThrowGrenade atom.

R4 (S6), third behavior and the first outside the firing provider. A controller
(Controller.cs.j2 with the "throw_grenade" ability) implements
``IGrenadeProvider``. Its ``Update`` grenade input (G) and the Unity
``ThrowGrenade`` lowerer both reach the same ``TryThrowGrenade()`` gate, so the
grenade count has exactly one owner, and a refused throw names its reason as a
``GrenadeResult`` instead of failing silently.

Grenades are not part of the ``shoot`` section, so they are not part of
``IFiringProvider`` either: a controller may throw grenades without a gun, and
a gun-only controller must not have to implement a grenade gate. Each provider
contract follows its ability (``src/provider_contracts.py`` lists them).

This module holds only the names both sides agree on and imports nothing, like
``src/firing_provider.py``.
"""
from __future__ import annotations

CONTRACT = "IGrenadeProvider"
# The scene object the lowered C# resolves the provider on (its tag).
HOST = "Player"
# The composed-unit target scene.unity.j2 attaches to that object.
HOST_TARGET = "player"
# The controller ability whose section implements the contract.
ABILITY = "throw_grenade"
# The call the ThrowGrenade lowerer emits; GrenadeProvider.cs declares it.
THROW_CALL = "GrenadeProviders.ThrowPlayer()"
# Each atom lowered through the provider, with the one call it emits and the
# controller gate that call reaches.
ATOM_CALLS: dict[str, str] = {
    "ThrowGrenade": THROW_CALL,
}
ATOM_GATES: dict[str, str] = {
    "ThrowGrenade": "TryThrowGrenade",
}
# The template, relative to the controller micro's own template folder.
TEMPLATE = "GrenadeProvider.cs.j2"
# The same template, relative to templates/unity (the project generator's root).
PROJECT_TEMPLATE = "micro/controller/GrenadeProvider.cs.j2"
SCRIPT = "GrenadeProvider.cs"
# The fuse the generated fallback grenade carries; emitted beside the controller.
FUSE_TEMPLATE = "GrenadeFuse.cs.j2"
FUSE_SCRIPT = "GrenadeFuse.cs"
# Named when a lowered atom needs the contract and nothing implements it.
REMEDY = ("compose a controller on the player target whose variant renders "
          "Controller.cs.j2 with the throw_grenade ability")
