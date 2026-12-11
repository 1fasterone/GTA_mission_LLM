"""Every runtime provider contract a controller gate implements and an atom resolves.

R3 (S5) introduced one contract, ``IFiringProvider``; R4 (S6) adds
``IGrenadeProvider``, ``IMeleeProvider``, ``IPrimaryAttackProvider``,
``ISecondaryAttackProvider``, ``IBlockProvider``, ``IDodgeProvider`` and ``IDashProvider``. Each
contract follows the controller ability whose section owns its state, and
each atom lowered through a contract emits exactly one resolver call that
reaches exactly one gate. The consumers loop over
``CONTRACTS`` instead of naming a contract:

- ``src/micro/controller.py`` emits each contract a composed controller
  implements (``provides_contract``);
- ``src/atom_bindings.py`` reads each resolver call back out of the lowered C#
  and names the implementer, or the remedy when there is none;
- ``src/unity_generator.py`` emits a contract-only copy for a lowered atom that
  needs a contract no composed micro emitted;
- ``src/atoms/ownership_audit.py`` proves each atom's gate from source.

The names themselves live in one small module per contract
(``src/firing_provider.py``, ``src/grenade_provider.py``,
``src/melee_provider.py``, ``src/primary_attack_provider.py``,
``src/secondary_attack_provider.py``, ``src/block_provider.py``,
``src/dodge_provider.py``, ``src/dash_provider.py``), which import nothing.

An atom's call is the resolver call up to its arguments: every call but
``BlockProviders.BlockPlayer(`` takes none, so it ends in ``()``; Block's
passes the guard's seconds, so its call is the prefix both sides match.
"""
from __future__ import annotations

from typing import Mapping, NamedTuple, Optional

from . import (
    block_provider,
    dash_provider,
    dodge_provider,
    firing_provider,
    grenade_provider,
    melee_provider,
    primary_attack_provider,
    secondary_attack_provider,
)


class ProviderContract(NamedTuple):
    """One runtime contract: what implements it and what reaches it."""

    contract: str
    # The scene object (tag) the resolver looks on, and the composed-unit
    # target scene.unity.j2 attaches to that object.
    host: str
    host_target: str
    # The controller ability whose section implements the contract.
    ability: str
    # atom -> the one resolver call its lowerer emits / the gate it reaches.
    atom_calls: Mapping[str, str]
    atom_gates: Mapping[str, str]
    # The contract template, relative to the controller micro's folder and to
    # templates/unity, and the script it is emitted as.
    template: str
    project_template: str
    script: str
    remedy: str
    # The ownership audit's mode for each atom route through this contract.
    mode: str


FIRING = ProviderContract(
    contract=firing_provider.CONTRACT,
    host=firing_provider.HOST,
    host_target=firing_provider.HOST_TARGET,
    ability=firing_provider.ABILITY,
    atom_calls=firing_provider.ATOM_CALLS,
    atom_gates=firing_provider.ATOM_GATES,
    template=firing_provider.TEMPLATE,
    project_template=firing_provider.PROJECT_TEMPLATE,
    script=firing_provider.SCRIPT,
    remedy=firing_provider.REMEDY,
    mode="shared_firing_provider",
)
GRENADE = ProviderContract(
    contract=grenade_provider.CONTRACT,
    host=grenade_provider.HOST,
    host_target=grenade_provider.HOST_TARGET,
    ability=grenade_provider.ABILITY,
    atom_calls=grenade_provider.ATOM_CALLS,
    atom_gates=grenade_provider.ATOM_GATES,
    template=grenade_provider.TEMPLATE,
    project_template=grenade_provider.PROJECT_TEMPLATE,
    script=grenade_provider.SCRIPT,
    remedy=grenade_provider.REMEDY,
    mode="shared_grenade_provider",
)
MELEE = ProviderContract(
    contract=melee_provider.CONTRACT,
    host=melee_provider.HOST,
    host_target=melee_provider.HOST_TARGET,
    ability=melee_provider.ABILITY,
    atom_calls=melee_provider.ATOM_CALLS,
    atom_gates=melee_provider.ATOM_GATES,
    template=melee_provider.TEMPLATE,
    project_template=melee_provider.PROJECT_TEMPLATE,
    script=melee_provider.SCRIPT,
    remedy=melee_provider.REMEDY,
    mode="shared_melee_provider",
)
PRIMARY_ATTACK = ProviderContract(
    contract=primary_attack_provider.CONTRACT,
    host=primary_attack_provider.HOST,
    host_target=primary_attack_provider.HOST_TARGET,
    ability=primary_attack_provider.ABILITY,
    atom_calls=primary_attack_provider.ATOM_CALLS,
    atom_gates=primary_attack_provider.ATOM_GATES,
    template=primary_attack_provider.TEMPLATE,
    project_template=primary_attack_provider.PROJECT_TEMPLATE,
    script=primary_attack_provider.SCRIPT,
    remedy=primary_attack_provider.REMEDY,
    mode="shared_primary_attack_provider",
)
SECONDARY_ATTACK = ProviderContract(
    contract=secondary_attack_provider.CONTRACT,
    host=secondary_attack_provider.HOST,
    host_target=secondary_attack_provider.HOST_TARGET,
    ability=secondary_attack_provider.ABILITY,
    atom_calls=secondary_attack_provider.ATOM_CALLS,
    atom_gates=secondary_attack_provider.ATOM_GATES,
    template=secondary_attack_provider.TEMPLATE,
    project_template=secondary_attack_provider.PROJECT_TEMPLATE,
    script=secondary_attack_provider.SCRIPT,
    remedy=secondary_attack_provider.REMEDY,
    mode="shared_secondary_attack_provider",
)
BLOCK = ProviderContract(
    contract=block_provider.CONTRACT,
    host=block_provider.HOST,
    host_target=block_provider.HOST_TARGET,
    ability=block_provider.ABILITY,
    atom_calls=block_provider.ATOM_CALLS,
    atom_gates=block_provider.ATOM_GATES,
    template=block_provider.TEMPLATE,
    project_template=block_provider.PROJECT_TEMPLATE,
    script=block_provider.SCRIPT,
    remedy=block_provider.REMEDY,
    mode="shared_block_provider",
)
DODGE = ProviderContract(
    contract=dodge_provider.CONTRACT,
    host=dodge_provider.HOST,
    host_target=dodge_provider.HOST_TARGET,
    ability=dodge_provider.ABILITY,
    atom_calls=dodge_provider.ATOM_CALLS,
    atom_gates=dodge_provider.ATOM_GATES,
    template=dodge_provider.TEMPLATE,
    project_template=dodge_provider.PROJECT_TEMPLATE,
    script=dodge_provider.SCRIPT,
    remedy=dodge_provider.REMEDY,
    mode="shared_dodge_provider",
)
DASH = ProviderContract(
    contract=dash_provider.CONTRACT,
    host=dash_provider.HOST,
    host_target=dash_provider.HOST_TARGET,
    ability=dash_provider.ABILITY,
    atom_calls=dash_provider.ATOM_CALLS,
    atom_gates=dash_provider.ATOM_GATES,
    template=dash_provider.TEMPLATE,
    project_template=dash_provider.PROJECT_TEMPLATE,
    script=dash_provider.SCRIPT,
    remedy=dash_provider.REMEDY,
    mode="shared_dash_provider",
)
CONTRACTS: tuple[ProviderContract, ...] = (FIRING, GRENADE, MELEE, PRIMARY_ATTACK,
                                           SECONDARY_ATTACK, BLOCK, DODGE, DASH)


def contract_for_atom(atom: str) -> Optional[ProviderContract]:
    """The contract ``atom`` is lowered through, or None."""
    return next((contract for contract in CONTRACTS if atom in contract.atom_calls), None)


def _check_unique() -> None:
    # One owner per contract name, atom and resolver call: a duplicate would let
    # a lowered snippet resolve two contracts, or an atom reach two gates.
    contracts = [contract.contract for contract in CONTRACTS]
    atoms = [atom for contract in CONTRACTS for atom in contract.atom_calls]
    calls = [call for contract in CONTRACTS for call in contract.atom_calls.values()]
    for kind, names in (("contract", contracts), ("atom", atoms), ("resolver call", calls)):
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"provider contracts: duplicate {kind} {duplicates}")
    for contract in CONTRACTS:
        if set(contract.atom_calls) != set(contract.atom_gates):
            raise ValueError(f"provider contracts: {contract.contract} names calls and "
                             "gates for different atoms")


_check_unique()
