"""The block provider contract shared by the block input and the Block atom.

R4 (S6), seventh behavior and the sixth contract. A controller
(Controller.cs.j2 with the "block" ability) implements ``IBlockProvider``. Its
held block input (R) and the Unity ``Block`` lowerer both reach the same
``TryBlock(seconds)`` gate, so the guard has exactly one owner, and a refused
raise names its reason as a ``BlockResult`` instead of failing silently.

The guard is the first contract that must reach a second micro to mean
anything. Before R4 the controller set ``_isBlocking`` from the held key and
nothing read it: no Health asked, so a block absorbed nothing. The contract
now carries ``GuardFraction``, and a Health on the same object reads it
through its ``ReadGuard`` delegate before it applies a hit. GameContext wires
that delegate per actor (``src/unity_compose.py``, the "Block guard" bridge),
so one blocker's guard never shields another actor.

This module holds only the names both sides agree on and imports nothing, like
``src/firing_provider.py`` and the other contract modules.
"""
from __future__ import annotations

CONTRACT = "IBlockProvider"
# The scene object the lowered C# resolves the provider on (its tag).
HOST = "Player"
# The composed-unit target scene.unity.j2 attaches to that object.
HOST_TARGET = "player"
# The controller ability whose section implements the contract.
ABILITY = "block"
# The call the Block lowerer emits, up to its one argument: the seconds the
# guard is held. BlockProvider.cs declares it. Unlike the other contracts'
# calls it takes an argument, so the lowered C# and every reader match this
# prefix.
BLOCK_CALL = "BlockProviders.BlockPlayer("
# Each atom lowered through the provider, with the one call it emits and the
# controller gate that call reaches.
ATOM_CALLS: dict[str, str] = {
    "Block": BLOCK_CALL,
}
ATOM_GATES: dict[str, str] = {
    "Block": "TryBlock",
}
# The template, relative to the controller micro's own template folder.
TEMPLATE = "BlockProvider.cs.j2"
# The same template, relative to templates/unity (the project generator's root).
PROJECT_TEMPLATE = "micro/controller/BlockProvider.cs.j2"
SCRIPT = "BlockProvider.cs"
# Named when a lowered atom needs the contract and nothing implements it.
REMEDY = ("compose a controller on the player target whose variant renders "
          "Controller.cs.j2 with the block ability")
# How the guard reaches damage: the provider's property, and the Health
# delegate GameContext points at it.
GUARD_PROPERTY = "GuardFraction"
GUARD_READER = "ReadGuard"
