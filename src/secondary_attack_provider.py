"""The secondary-attack provider contract shared by the kick input and the SecondaryAttack atom.

R4 (S6), sixth behavior and the fifth contract. A controller (Controller.cs.j2
with the "secondary_attack" ability) implements ``ISecondaryAttackProvider``.
Its ``Update`` kick input (K) and the Unity ``SecondaryAttack`` lowerer both
reach the same ``TrySecondaryAttack()`` gate, so the secondary attack's
cooldown has exactly one owner, and a refused kick names its reason as a
``SecondaryAttackResult`` instead of failing silently.

The secondary attack lives in its own ``secondary_attack`` section, not in
``primary_attack`` or ``melee_attack``: a fighter may kick without a punch or a
melee weapon swing, and a controller without the kick must not have to
implement its gate. Each provider contract follows its ability
(``src/provider_contracts.py`` lists them). The strike itself is the one the
melee swing and the punch share: the nearest damage receiver in reach ahead of
the attacker.

This module holds only the names both sides agree on and imports nothing, like
``src/firing_provider.py``, ``src/grenade_provider.py``,
``src/melee_provider.py`` and ``src/primary_attack_provider.py``.
"""
from __future__ import annotations

CONTRACT = "ISecondaryAttackProvider"
# The scene object the lowered C# resolves the provider on (its tag).
HOST = "Player"
# The composed-unit target scene.unity.j2 attaches to that object.
HOST_TARGET = "player"
# The controller ability whose section implements the contract.
ABILITY = "secondary_attack"
# The call the SecondaryAttack lowerer emits; SecondaryAttackProvider.cs declares it.
SECONDARY_ATTACK_CALL = "SecondaryAttackProviders.SecondaryAttackPlayer()"
# Each atom lowered through the provider, with the one call it emits and the
# controller gate that call reaches.
ATOM_CALLS: dict[str, str] = {
    "SecondaryAttack": SECONDARY_ATTACK_CALL,
}
ATOM_GATES: dict[str, str] = {
    "SecondaryAttack": "TrySecondaryAttack",
}
# The template, relative to the controller micro's own template folder.
TEMPLATE = "SecondaryAttackProvider.cs.j2"
# The same template, relative to templates/unity (the project generator's root).
PROJECT_TEMPLATE = "micro/controller/SecondaryAttackProvider.cs.j2"
SCRIPT = "SecondaryAttackProvider.cs"
# Named when a lowered atom needs the contract and nothing implements it.
REMEDY = ("compose a controller on the player target whose variant renders "
          "Controller.cs.j2 with the secondary_attack ability")
