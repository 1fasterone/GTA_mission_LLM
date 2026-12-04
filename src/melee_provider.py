"""The melee provider contract shared by melee input and the MeleeAttack atom.

R4 (S6), fourth behavior and the third contract. A controller (Controller.cs.j2
with the "melee_attack" ability) implements ``IMeleeProvider``. Its ``Update``
melee input (V) and the Unity ``MeleeAttack`` lowerer both reach the same
``TryMeleeAttack()`` gate, so the melee cooldown has exactly one owner, and a
refused swing names its reason as a ``MeleeResult`` instead of failing
silently.

Melee state lives in its own ``melee_attack`` section, not in ``shoot`` or
``throw_grenade``: a controller may strike without a gun or grenades, and a
gun-only or grenade-only controller must not have to implement a melee gate.
Each provider contract follows its ability (``src/provider_contracts.py``
lists them).

This module holds only the names both sides agree on and imports nothing, like
``src/firing_provider.py`` and ``src/grenade_provider.py``.
"""
from __future__ import annotations

CONTRACT = "IMeleeProvider"
# The scene object the lowered C# resolves the provider on (its tag).
HOST = "Player"
# The composed-unit target scene.unity.j2 attaches to that object.
HOST_TARGET = "player"
# The controller ability whose section implements the contract.
ABILITY = "melee_attack"
# The call the MeleeAttack lowerer emits; MeleeProvider.cs declares it.
MELEE_CALL = "MeleeProviders.MeleePlayer()"
# Each atom lowered through the provider, with the one call it emits and the
# controller gate that call reaches.
ATOM_CALLS: dict[str, str] = {
    "MeleeAttack": MELEE_CALL,
}
ATOM_GATES: dict[str, str] = {
    "MeleeAttack": "TryMeleeAttack",
}
# The template, relative to the controller micro's own template folder.
TEMPLATE = "MeleeProvider.cs.j2"
# The same template, relative to templates/unity (the project generator's root).
PROJECT_TEMPLATE = "micro/controller/MeleeProvider.cs.j2"
SCRIPT = "MeleeProvider.cs"
# Named when a lowered atom needs the contract and nothing implements it.
REMEDY = ("compose a controller on the player target whose variant renders "
          "Controller.cs.j2 with the melee_attack ability")
