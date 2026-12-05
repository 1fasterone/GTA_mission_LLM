"""The primary-attack provider contract shared by the punch input and the PrimaryAttack atom.

R4 (S6), fifth behavior and the fourth contract. A controller (Controller.cs.j2
with the "primary_attack" ability) implements ``IPrimaryAttackProvider``. Its
``Update`` punch input (J) and the Unity ``PrimaryAttack`` lowerer both reach
the same ``TryPrimaryAttack()`` gate, so the primary attack's cooldown has
exactly one owner, and a refused punch names its reason as a
``PrimaryAttackResult`` instead of failing silently.

The primary attack lives in its own ``primary_attack`` section, not in
``melee_attack`` or ``secondary_attack``: a brawler may punch without a melee
weapon swing or a kick, and a controller without the punch must not have to
implement its gate. Each provider contract follows its ability
(``src/provider_contracts.py`` lists them). The strike itself is the melee
swing's: the nearest damage receiver in reach ahead of the attacker.

This module holds only the names both sides agree on and imports nothing, like
``src/firing_provider.py``, ``src/grenade_provider.py`` and
``src/melee_provider.py``.
"""
from __future__ import annotations

CONTRACT = "IPrimaryAttackProvider"
# The scene object the lowered C# resolves the provider on (its tag).
HOST = "Player"
# The composed-unit target scene.unity.j2 attaches to that object.
HOST_TARGET = "player"
# The controller ability whose section implements the contract.
ABILITY = "primary_attack"
# The call the PrimaryAttack lowerer emits; PrimaryAttackProvider.cs declares it.
PRIMARY_ATTACK_CALL = "PrimaryAttackProviders.PrimaryAttackPlayer()"
# Each atom lowered through the provider, with the one call it emits and the
# controller gate that call reaches.
ATOM_CALLS: dict[str, str] = {
    "PrimaryAttack": PRIMARY_ATTACK_CALL,
}
ATOM_GATES: dict[str, str] = {
    "PrimaryAttack": "TryPrimaryAttack",
}
# The template, relative to the controller micro's own template folder.
TEMPLATE = "PrimaryAttackProvider.cs.j2"
# The same template, relative to templates/unity (the project generator's root).
PROJECT_TEMPLATE = "micro/controller/PrimaryAttackProvider.cs.j2"
SCRIPT = "PrimaryAttackProvider.cs"
# Named when a lowered atom needs the contract and nothing implements it.
REMEDY = ("compose a controller on the player target whose variant renders "
          "Controller.cs.j2 with the primary_attack ability")
