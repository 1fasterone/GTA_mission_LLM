"""S3 mechanic descriptor connection and ownership closure audit.

This audit is structural only.  It traces existing descriptor producers to the
deterministic code that consumes them, then classifies a representative set of
runtime routes without changing schemas, atom vocabulary, generated gameplay,
or template ownership.
"""
from __future__ import annotations

import argparse
import ast
import inspect
import json
import re
import textwrap
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, NamedTuple

from .. import provider_contracts
from .backends import unity
from .behavior_map import MICROGEN_ATOM_MAP, expand_behavior
from .support_audit import BASELINE

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs/mechanic_ownership_inventory.json"

CONNECTED_AND_OWNED = "connected_and_owned"
CONNECTED_BUT_NOT_ATTACHED = "connected_but_not_attached"
AMBIGUOUS_OWNER = "ambiguous_owner"
MISSING_PROVIDER = "missing_provider"
RETIRED = "retired"
CONNECTION_STATES = frozenset({
    CONNECTED_AND_OWNED,
    CONNECTED_BUT_NOT_ATTACHED,
    AMBIGUOUS_OWNER,
    MISSING_PROVIDER,
    RETIRED,
})


class OwnershipEvidenceError(ValueError):
    """Raised when source evidence cannot identify even a candidate owner."""


def _source_ref(obj: Any) -> str:
    path = inspect.getsourcefile(obj)
    if path is None:
        raise OwnershipEvidenceError(f"no source file for {obj!r}")
    _, line = inspect.getsourcelines(obj)
    relative = Path(path).resolve().relative_to(ROOT).as_posix()
    return f"{relative}:{line}"


def _tree(relative: str) -> ast.Module:
    return ast.parse((ROOT / relative).read_text(encoding="utf-8"))


def _assignment_ref(relative: str, name: str) -> str:
    for node in ast.walk(_tree(relative)):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return f"{relative}:{node.lineno}"
    raise OwnershipEvidenceError(f"missing assignment {relative}:{name}")


def _class_field_ref(relative: str, class_name: str, field_name: str) -> str:
    for node in _tree(relative).body:
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        for statement in node.body:
            if isinstance(statement, ast.Assign):
                targets = statement.targets
            elif isinstance(statement, ast.AnnAssign):
                targets = [statement.target]
            else:
                continue
            if any(isinstance(item, ast.Name) and item.id == field_name for item in targets):
                return f"{relative}:{statement.lineno}"
    raise OwnershipEvidenceError(f"missing field {relative}:{class_name}.{field_name}")


def _token_ref(relative: str, token: str) -> str:
    for line_number, line in enumerate((ROOT / relative).read_text(encoding="utf-8").splitlines(), 1):
        if token in line:
            return f"{relative}:{line_number}"
    raise OwnershipEvidenceError(f"missing source evidence {relative}:{token}")


def _literal_call_refs(relative: str, call_name: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for node in ast.walk(_tree(relative)):
        if not isinstance(node, ast.Call):
            continue
        function_name = ""
        if isinstance(node.func, ast.Name):
            function_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            function_name = node.func.attr
        if function_name != call_name or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            result[first.value] = f"{relative}:{node.lineno}"
    return dict(sorted(result.items()))


def _has_hosted_script_binding(template: str, guid_expression: str) -> bool:
    expected_script = (
        "m_Script: {fileID: 11500000, guid: "
        f"{{{{ {guid_expression} }}}}, type: 3}}"
    )
    for block in template.split("--- !u!114"):
        lines = tuple(line.strip() for line in block.splitlines())
        if "MonoBehaviour:" not in lines or expected_script not in lines:
            continue
        for line in lines:
            prefix = "m_GameObject: {fileID: "
            if line.startswith(prefix) and line.endswith("}"):
                file_id = line.removeprefix(prefix).removesuffix("}").strip()
                if file_id and file_id != "0":
                    return True
    return False


def _scene_component_attachment_ref(
    relative: str,
    guid_expression: str,
) -> str | None:
    template = (ROOT / relative).read_text(encoding="utf-8")
    if not _has_hosted_script_binding(template, guid_expression):
        return None
    token = (
        "m_Script: {fileID: 11500000, guid: "
        f"{{{{ {guid_expression} }}}}, type: 3}}"
    )
    return _token_ref(relative, token)


def _path_from_ref(reference: str) -> Path:
    return ROOT / reference.rsplit(":", 1)[0]


def _call_free(function: Any) -> bool:
    """True when a function body (docstring aside) makes no call at all."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    definition = tree.body[0]
    if not isinstance(definition, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise OwnershipEvidenceError(f"cannot read the body of {function!r}")
    return not any(isinstance(node, ast.Call)
                   for statement in definition.body
                   for node in ast.walk(statement))


def _unity_companion_emitters() -> list[str]:
    """Source of every Unity micro hook that still emits a companion script.

    R2 retired the standalone ``<Kind>DefaultBehavior`` companions. Retirement
    is proven per registered Unity micro, not assumed: any ``_after_write``
    (the base or a subclass override) that makes a call is a live emitter.
    """
    from ..micro import REGISTRY

    emitters = set()
    for pipeline in REGISTRY.values():
        # ModelPipeline is an asset pipeline with no post-write hook at all.
        hook = getattr(pipeline, "_after_write", None)
        if hook is not None and not _call_free(hook):
            emitters.add(_source_ref(hook))
    return sorted(emitters)


_CONTROLLER_TEMPLATE = "templates/unity/micro/controller/Controller.cs.j2"


def _contract_template(contract: provider_contracts.ProviderContract) -> str:
    """The repo-relative template that declares ``contract``."""
    return "templates/unity/" + contract.project_template


def _implements(contract_name: str) -> re.Pattern[str]:
    """A C# class declaration (not a comment or the interface itself) whose
    base list names ``contract_name``."""
    return re.compile(
        r"^\s*(?:public\s+|internal\s+)?(?:(?:sealed|abstract|partial)\s+)*class\s+\S.*?:"
        r".*\b" + re.escape(contract_name) + r"\b")


def _provider_owner_candidates(
        contract: provider_contracts.ProviderContract) -> dict[str, str]:
    """The owner of every template class that implements ``contract``.

    A micro template's owner is the registered pipeline that renders it; any
    other template is its own owner. Two implementers would be two candidate
    owners, which the classification reports as ambiguous rather than picking.
    """
    from ..micro import REGISTRY

    implements = _implements(contract.contract)
    templates_root = ROOT / "templates/unity"
    owners: dict[str, str] = {}
    for path in sorted(templates_root.rglob("*.j2")):
        relative = path.relative_to(ROOT).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not implements.search(line):
                continue
            parts = path.relative_to(templates_root).parts
            pipeline = REGISTRY.get(parts[1]) if len(parts) > 2 and parts[0] == "micro" else None
            owners[f"{relative}:{number}"] = pipeline.__name__ if pipeline else relative
    return owners


def _optional_token_ref(relative: str, token: str) -> str | None:
    try:
        return _token_ref(relative, token)
    except OwnershipEvidenceError:
        return None


class _GateProof(NamedTuple):
    """What proves one atom reaches its controller gate through its provider."""

    # Tokens that must exist: the contract member, its resolver and the
    # controller's gate, plus the input line that calls the same gate.
    tokens: tuple[tuple[str, str], ...]
    # The controller gate method's declaration line.
    gate_signature: str
    # The private routine past the gate, and its own declaration (excluded
    # when counting call sites).
    routine_call: str
    routine_declaration: str
    # The input that shares the gate, for the seam description.
    input_name: str


_FIRING_TEMPLATE = _contract_template(provider_contracts.FIRING)
_GRENADE_TEMPLATE = _contract_template(provider_contracts.GRENADE)
_MELEE_TEMPLATE = _contract_template(provider_contracts.MELEE)
_PRIMARY_ATTACK_TEMPLATE = _contract_template(provider_contracts.PRIMARY_ATTACK)
_SECONDARY_ATTACK_TEMPLATE = _contract_template(provider_contracts.SECONDARY_ATTACK)
_BLOCK_TEMPLATE = _contract_template(provider_contracts.BLOCK)
_DODGE_TEMPLATE = _contract_template(provider_contracts.DODGE)
_DASH_TEMPLATE = _contract_template(provider_contracts.DASH)
# The guard is the first gate whose state must reach another micro: Health
# reads it before applying a hit, and GameContext wires that read per actor.
_HEALTH_TEMPLATE = "templates/unity/micro/health/Health.cs.j2"
# The strike every melee-style gate shares (StrikeAhead in Controller.cs.j2):
# the nearest damage receiver in front, so a collider with none never absorbs
# the strike, and one wholly behind the attacker is out of it.
_STRIKE_TOKENS: tuple[tuple[str, str], ...] = (
    (_CONTROLLER_TEMPLATE, "GameObject receiver = StrikeReceiver(c.gameObject);"),
    (_CONTROLLER_TEMPLATE, "if (inFront < 0f) continue;"),
)
# One proof per atom in provider_contracts.CONTRACTS; _provider_seam reads the
# atom's contract (its resolver call, gate, host) from there.
_GATE_PROOFS: dict[str, _GateProof] = {
    # R3 (S5).
    "Shoot": _GateProof(
        tokens=(
            (_FIRING_TEMPLATE, "FireResult TryFire();"),
            (_FIRING_TEMPLATE, "public static FireResult FirePlayer()"),
            (_CONTROLLER_TEMPLATE, "if (fireDown) TryFire();"),
            (_CONTROLLER_TEMPLATE,
             "return TryShoot() ? FireResult.Fired : FireResult.NoProjectile;"),
        ),
        gate_signature="public FireResult TryFire()",
        routine_call="TryShoot()",
        routine_declaration="bool TryShoot()",
        input_name="fire",
    ),
    # R4 (S6).
    "Reload": _GateProof(
        tokens=(
            (_FIRING_TEMPLATE, "ReloadResult TryReload();"),
            (_FIRING_TEMPLATE, "public static ReloadResult ReloadPlayer()"),
            (_CONTROLLER_TEMPLATE, "if (reloadDown) TryReload();"),
        ),
        gate_signature="public ReloadResult TryReload()",
        routine_call="ReloadRoutine()",
        routine_declaration="IEnumerator ReloadRoutine()",
        input_name="reload",
    ),
    # R4 (S6), second behavior.
    "CycleWeapon": _GateProof(
        tokens=(
            (_FIRING_TEMPLATE, "CycleWeaponResult TryCycleWeapon(bool forward);"),
            (_FIRING_TEMPLATE, "public static CycleWeaponResult CycleWeaponPlayer()"),
            (_CONTROLLER_TEMPLATE, "if (scroll > 0f) TryCycleWeapon(forward: true);"),
            (_CONTROLLER_TEMPLATE, "if (scroll < 0f) TryCycleWeapon(forward: false);"),
        ),
        gate_signature="public CycleWeaponResult TryCycleWeapon(bool forward)",
        routine_call="SwitchWeapon(",
        routine_declaration="void SwitchWeapon(",
        input_name="weapon-cycle",
    ),
    # R4 (S6), third behavior: the first gate on its own contract.
    "ThrowGrenade": _GateProof(
        tokens=(
            (_GRENADE_TEMPLATE, "GrenadeResult TryThrowGrenade();"),
            (_GRENADE_TEMPLATE, "public static GrenadeResult ThrowPlayer()"),
            (_CONTROLLER_TEMPLATE, "if (grenadeDown) TryThrowGrenade();"),
            # Without a prefab the gate still throws: the controller builds
            # the fallback grenade and its fuse.
            (_CONTROLLER_TEMPLATE, ": BuildFallbackGrenade(origin);"),
            ("templates/unity/micro/controller/GrenadeFuse.cs.j2", "public void Detonate()"),
        ),
        gate_signature="public GrenadeResult TryThrowGrenade()",
        routine_call="LaunchGrenade()",
        routine_declaration="void LaunchGrenade()",
        input_name="grenade",
    ),
    # R4 (S6), fourth behavior: the third contract.
    "MeleeAttack": _GateProof(
        tokens=(
            (_MELEE_TEMPLATE, "MeleeResult TryMeleeAttack();"),
            (_MELEE_TEMPLATE, "public static MeleeResult MeleePlayer()"),
            (_CONTROLLER_TEMPLATE, "if (meleeDown) TryMeleeAttack();"),
            # The gate owns the cooldown, and the swing is the shared strike.
            (_CONTROLLER_TEMPLATE,
             "if (Time.time < _lastMeleeTime + meleeCooldown) return MeleeResult.CoolingDown;"),
            (_CONTROLLER_TEMPLATE,
             "return StrikeAhead(meleeDamage, meleeRange, meleeRange * 0.5f);"),
            *_STRIKE_TOKENS,
        ),
        gate_signature="public MeleeResult TryMeleeAttack()",
        routine_call="MeleeStrike()",
        routine_declaration="bool MeleeStrike()",
        input_name="melee",
    ),
    # R4 (S6), fifth behavior: the fourth contract, on the melee swing's strike.
    "PrimaryAttack": _GateProof(
        tokens=(
            (_PRIMARY_ATTACK_TEMPLATE, "PrimaryAttackResult TryPrimaryAttack();"),
            (_PRIMARY_ATTACK_TEMPLATE, "public static PrimaryAttackResult PrimaryAttackPlayer()"),
            (_CONTROLLER_TEMPLATE, "if (punchDown) TryPrimaryAttack();"),
            (_CONTROLLER_TEMPLATE,
             "if (Time.time < _lastPrimaryTime + primaryCooldown) "
             "return PrimaryAttackResult.CoolingDown;"),
            (_CONTROLLER_TEMPLATE,
             "return StrikeAhead(primaryDamage, primaryRange, primaryRange * 0.6f);"),
            *_STRIKE_TOKENS,
        ),
        gate_signature="public PrimaryAttackResult TryPrimaryAttack()",
        routine_call="PrimaryStrike()",
        routine_declaration="bool PrimaryStrike()",
        input_name="punch",
    ),
    # R4 (S6), sixth behavior: the fifth contract, on the same shared strike.
    "SecondaryAttack": _GateProof(
        tokens=(
            (_SECONDARY_ATTACK_TEMPLATE, "SecondaryAttackResult TrySecondaryAttack();"),
            (_SECONDARY_ATTACK_TEMPLATE,
             "public static SecondaryAttackResult SecondaryAttackPlayer()"),
            (_CONTROLLER_TEMPLATE, "if (kickDown) TrySecondaryAttack();"),
            (_CONTROLLER_TEMPLATE,
             "if (Time.time < _lastSecondaryTime + secondaryCooldown) "
             "return SecondaryAttackResult.CoolingDown;"),
            (_CONTROLLER_TEMPLATE,
             "return StrikeAhead(secondaryDamage, secondaryRange, secondaryRange * 0.6f);"),
            *_STRIKE_TOKENS,
        ),
        gate_signature="public SecondaryAttackResult TrySecondaryAttack()",
        routine_call="SecondaryStrike()",
        routine_declaration="bool SecondaryStrike()",
        input_name="kick",
    ),
    # R4 (S6), seventh behavior: the sixth contract. The gate owns the guard,
    # and the guard reaches damage: a seam that stops at the controller would
    # prove a flag nothing reads, which is what the guard was before R4.
    "Block": _GateProof(
        tokens=(
            (_BLOCK_TEMPLATE, "BlockResult TryBlock(float seconds);"),
            (_BLOCK_TEMPLATE, "float GuardFraction { get; }"),
            (_BLOCK_TEMPLATE, "public static BlockResult BlockPlayer(float seconds)"),
            (_CONTROLLER_TEMPLATE, "if (blockHeld) TryBlock(0f);"),
            (_CONTROLLER_TEMPLATE, "if (_isDodging) return BlockResult.Dodging;"),
            (_CONTROLLER_TEMPLATE,
             "public float GuardFraction => _isBlocking ? Mathf.Clamp01(blockReduction) : 0f;"),
            (_HEALTH_TEMPLATE, "amount *= 1f - Mathf.Clamp01(ReadGuard?.Invoke() ?? 0f);"),
            ("src/unity_compose.py",
             "__guarded.GetComponent<{block_provider.CONTRACT}>()"),
            ("src/unity_compose.py",
             "if (__guard != null) __guarded.{block_provider.GUARD_READER} = "),
        ),
        gate_signature="public BlockResult TryBlock(float seconds)",
        routine_call="RaiseGuard(",
        routine_declaration="void RaiseGuard(",
        input_name="block",
    ),
    # R4 (S6), eighth behavior: the seventh contract. Like the guard, the
    # i-frames must reach damage: a seam that stopped at the controller would
    # prove a flag nothing reads, which is what the i-frames were before R4.
    "Dodge": _GateProof(
        tokens=(
            (_DODGE_TEMPLATE, "DodgeResult TryDodge();"),
            (_DODGE_TEMPLATE, "bool IsDodging { get; }"),
            (_DODGE_TEMPLATE, "bool IsInvincible { get; }"),
            (_DODGE_TEMPLATE, "public static DodgeResult DodgePlayer()"),
            (_CONTROLLER_TEMPLATE, "if (dodgeDown) TryDodge();"),
            # The gate owns the cooldown and the i-frames; both flags only
            # read its timestamps.
            (_CONTROLLER_TEMPLATE,
             "if (Time.time < _lastDodgeTime + dashCooldown) return DodgeResult.CoolingDown;"),
            (_CONTROLLER_TEMPLATE, "_invincibleUntil = Time.time + dashIFrames;"),
            (_CONTROLLER_TEMPLATE, "private bool  _isInvincible => Time.time < _invincibleUntil;"),
            (_HEALTH_TEMPLATE, "if (ReadInvincible?.Invoke() == true) return;"),
            ("src/unity_compose.py",
             "__evader.GetComponent<{dodge_provider.CONTRACT}>()"),
            ("src/unity_compose.py",
             "if (__dodge != null) __evader.{dodge_provider.INVINCIBLE_READER} = "),
        ),
        gate_signature="public DodgeResult TryDodge()",
        routine_call="DodgeRoutine()",
        routine_declaration="IEnumerator DodgeRoutine()",
        input_name="dodge",
    ),
    # R4 (S6), ninth behavior: the eighth contract. Dash shares the dodge's
    # timestamps, so its i-frames reach Health through the same
    # ReadInvincible bridge; a controller with both answers through the dodge
    # gate, so there is still one cooldown.
    "Dash": _GateProof(
        tokens=(
            (_DASH_TEMPLATE, "DashResult TryDash();"),
            (_DASH_TEMPLATE, "bool IsDashing { get; }"),
            (_DASH_TEMPLATE, "bool IsInvincible { get; }"),
            (_DASH_TEMPLATE, "public static DashResult DashPlayer()"),
            (_CONTROLLER_TEMPLATE, "if (dodgeDown) TryDash();"),
            (_CONTROLLER_TEMPLATE,
             "if (Time.time < _lastDodgeTime + dashCooldown) return DashResult.CoolingDown;"),
            (_CONTROLLER_TEMPLATE, "_invincibleUntil = Time.time + dashIFrames;"),
            (_CONTROLLER_TEMPLATE, "switch (TryDodge())"),
            (_HEALTH_TEMPLATE, "if (ReadInvincible?.Invoke() == true) return;"),
            ("src/unity_compose.py",
             "__dasher.GetComponent<{dash_provider.CONTRACT}>()"),
            ("src/unity_compose.py",
             "if (__dash != null) __dasher.{dash_provider.INVINCIBLE_READER} = "),
        ),
        gate_signature="public DashResult TryDash()",
        routine_call="DashRoutine()",
        routine_declaration="IEnumerator DashRoutine()",
        input_name="dash",
    ),
}


def _shared_tokens(
        contract: provider_contracts.ProviderContract) -> tuple[tuple[str, str], ...]:
    """What every atom routed through ``contract`` shares: the resolver finds
    the contract on its host, the micro emits it, and the implementer sits
    there."""
    template = _contract_template(contract)
    return (
        (template, f'GameObject.FindWithTag("{contract.host}")'),
        (template, f"GetComponent<{contract.contract}>()"),
        ("src/micro/controller.py", "env.get_template(contract.template)"),
        ("templates/unity/scene.unity.j2", f"m_TagString: {contract.host}"),
        # The implementer must sit where the resolver looks: the scene puts
        # exactly the player-target units on the Player-tagged object.
        ("templates/unity/scene.unity.j2",
         f'selectattr("target", "equalto", "{contract.host_target}")'),
        ("src/atom_bindings.py", "== contract.host_target"),
    )


def _method_body(lines: list[str], signature: str) -> list[str] | None:
    """The lines of the first method declared by ``signature``, or None.

    Template methods sit at class-member indentation (four spaces), so the
    body ends at the first line that is exactly the closing ``    }``.
    """
    for start, line in enumerate(lines):
        if signature in line and not line.lstrip().startswith("//"):
            for end in range(start + 1, len(lines)):
                if lines[end].rstrip() == "    }":
                    return lines[start:end + 1]
            return None
    return None


def _provider_seam(atom: str) -> tuple[str | None, str | None, list[str]]:
    """Prove ``atom`` and its player input reach one provider gate.

    R3 (S5) proved Shoot -> TryFire; R4 (S6) proves Reload -> TryReload,
    CycleWeapon -> TryCycleWeapon, ThrowGrenade -> TryThrowGrenade,
    MeleeAttack -> TryMeleeAttack, PrimaryAttack -> TryPrimaryAttack,
    SecondaryAttack -> TrySecondaryAttack, Block -> TryBlock and Dodge ->
    TryDodge and Dash -> TryDash the same way. Returns
    ``(lifecycle_seam, missing_seam, provenance)``. Each
    proof is read from live source: the lowered C#, the contract template, the
    controller template and the micro that emits the contract. The gate is
    shared only if its private routine is reached from exactly one call site,
    inside the gate. Any gap leaves the route without a seam, which validation
    rejects.
    """
    contract = provider_contracts.contract_for_atom(atom)
    if contract is None:
        raise OwnershipEvidenceError(f"{atom} is not routed through a provider contract")
    proof = _GATE_PROOFS[atom]
    call = contract.atom_calls[atom]
    gate = contract.atom_gates[atom]
    gaps: list[str] = []
    provenance: list[str] = []
    handler = unity._SNIPPETS.get(atom)
    if handler is None or call not in handler({}):
        gaps.append(f"the {atom} lowerer does not call {call}")
    for relative, token in (*proof.tokens,
                            (_CONTROLLER_TEMPLATE, proof.gate_signature),
                            *_shared_tokens(contract)):
        reference = _optional_token_ref(relative, token)
        if reference is None:
            gaps.append(f"{relative} lacks {token!r}")
        else:
            provenance.append(reference)
    # The gate is shared only if nothing else reaches the routine past it.
    lines = (ROOT / _CONTROLLER_TEMPLATE).read_text(encoding="utf-8").splitlines()
    routine_calls = [
        line for line in lines
        if proof.routine_call in line and not line.lstrip().startswith("//")
        and proof.routine_declaration not in line
    ]
    body = _method_body(lines, proof.gate_signature) or []
    if len(routine_calls) != 1 or routine_calls[0] not in body:
        gaps.append(f"{_CONTROLLER_TEMPLATE} reaches {proof.routine_call} from "
                    f"{len(routine_calls)} call sites; only {gate}() may")
    if gaps:
        return None, "; ".join(gaps), provenance
    # A call that takes arguments (Block's seconds) is matched by its prefix;
    # the seam names it with its arguments elided.
    shown = call if call.endswith(")") else f"{call}...)"
    return (
        f"atom route coroutine -> {shown} -> "
        f"{contract.host} {contract.contract}.{gate}, "
        f"the gate Update {proof.input_name} input also calls",
        None,
        provenance,
    )


def classify_connection(
    *,
    provider: str | None,
    owner_candidates: Iterable[str],
    lifecycle_seam: str | None,
    retired_by: str | None = None,
) -> str:
    """Classify one route from explicit structural evidence.

    A present provider with no candidate owner is not silently converted into a
    missing-provider result: the route is unknown and the audit must stop. A
    retired route names the source that refuses it and may keep no provider.
    """
    candidates = tuple(sorted(set(owner_candidates)))
    if retired_by is not None:
        if provider is not None or candidates:
            raise OwnershipEvidenceError(
                f"route retired by {retired_by} still has provider={provider!r} "
                f"and candidates={list(candidates)}"
            )
        return RETIRED
    if provider is None:
        return MISSING_PROVIDER
    if not candidates:
        raise OwnershipEvidenceError(
            "provider exists but owner route is unknown; candidates=[]; "
            f"missing_seam={lifecycle_seam or '<none>'}"
        )
    if len(candidates) > 1:
        return AMBIGUOUS_OWNER
    if lifecycle_seam is None:
        return CONNECTED_BUT_NOT_ATTACHED
    return CONNECTED_AND_OWNED


def _connection(
    *,
    descriptor: str,
    mode: str,
    selection: str,
    provider: str | None,
    owner_candidates: Iterable[str],
    generated_host: str | None,
    lifecycle_seam: str | None,
    missing_seam: str | None,
    provenance: Iterable[str],
    next_slice: str | None = None,
    template_owner_preserved: str | None = None,
    retired_by: str | None = None,
    retirement_reason: str | None = None,
) -> dict[str, Any]:
    candidates = sorted(set(owner_candidates))
    classification = classify_connection(
        provider=provider,
        owner_candidates=candidates,
        lifecycle_seam=lifecycle_seam,
        retired_by=retired_by,
    )
    if classification == RETIRED:
        diagnostic = (
            f"retired by {retired_by}: {retirement_reason or '<no reason recorded>'}"
        )
    elif classification == CONNECTED_AND_OWNED:
        diagnostic = (
            f"connected and owned by {candidates[0]} through {lifecycle_seam}"
        )
    elif classification == CONNECTED_BUT_NOT_ATTACHED:
        diagnostic = (
            f"provider emits {candidates[0]}, but no generated attachment is proven; "
            f"missing seam: {missing_seam or '<unspecified>'}"
        )
    elif classification == AMBIGUOUS_OWNER:
        diagnostic = (
            "ambiguous owner candidates: " + ", ".join(candidates)
            + f"; missing seam: {missing_seam or lifecycle_seam or '<unspecified>'}"
        )
    else:
        diagnostic = (
            f"missing provider for {descriptor}; later migration: "
            f"{next_slice or '<unspecified>'}"
        )
    return {
        "descriptor": descriptor,
        "mode": mode,
        "selection": selection,
        "provider": provider,
        "owner_candidates": candidates,
        "generated_host": generated_host,
        "lifecycle_seam": lifecycle_seam,
        "missing_seam": missing_seam,
        "classification": classification,
        "diagnostic": diagnostic,
        "next_slice": next_slice,
        "template_owner_preserved": template_owner_preserved,
        "retired_by": retired_by,
        "provenance": sorted(set(provenance)),
        "runtime_acceptance": "unverified",
    }


def _descriptor_producers() -> list[dict[str, Any]]:
    from ..atom_bindings import derive_atom_bindings
    from ..capability_resolver import resolve_capabilities, resolve_microgens
    from ..micro.gta5_base import GTA5MicroPipeline
    from ..unity_compose import MicroComposer, Subsystem
    from ..unity_generator import UnityProjectGenerator
    from ..unity_resolver import UnityResolver
    from .support_audit import _micro_inventory

    wiring_calls = _literal_call_refs("src/unity_compose.py", "unity_atom_snippet")
    bindings = _source_ref(derive_atom_bindings)
    return [
        {
            "producer": "UnitySchema.atoms",
            "source": _class_field_ref("src/unity_schema.py", "UnitySchema", "atoms"),
            "consumers": [
                _source_ref(resolve_capabilities),
                _source_ref(resolve_microgens),
                _source_ref(UnityProjectGenerator.generate),
                bindings,
            ],
        },
        {
            "producer": "MicrogensSpec.atoms",
            "source": _class_field_ref("src/unity_schema.py", "MicrogensSpec", "atoms"),
            "consumers": [_source_ref(resolve_microgens), _source_ref(UnityProjectGenerator.generate)],
        },
        {
            "producer": "EntitySpec.atoms and behavior map",
            "source": _class_field_ref("src/unity_schema.py", "EntitySpec", "atoms"),
            "descriptor_source": _assignment_ref("src/atoms/behavior_map.py", "_BEHAVIOR_MAP"),
            "consumers": [_source_ref(UnityResolver.expand_behaviors),
                          _source_ref(UnityProjectGenerator.generate), bindings],
        },
        {
            "producer": "UnityScript.atoms",
            "source": _class_field_ref("src/unity_schema.py", "UnityScript", "atoms"),
            "consumers": [_source_ref(UnityResolver.expand_behaviors),
                          _source_ref(UnityProjectGenerator.generate), bindings],
        },
        {
            # Descriptive only since R2: no Unity hook emits these sequences.
            "producer": "Unity micro default atom descriptors",
            "source": _assignment_ref("src/atoms/behavior_map.py", "MICROGEN_ATOM_MAP"),
            "consumers": [_source_ref(_micro_inventory)],
        },
        {
            "producer": "GTA5 micro default atom descriptors",
            "source": _assignment_ref("src/atoms/behavior_map.py", "GTA5_MICROGEN_ATOM_MAP"),
            "consumers": [_source_ref(GTA5MicroPipeline._after_write)],
        },
        {
            "producer": "Unity wiring atom calls",
            "source": _source_ref(MicroComposer._emit_wiring),
            "descriptors": sorted(wiring_calls),
            "consumers": [_token_ref("templates/unity/compose/GameWiring.cs.j2", "private void Awake()")],
        },
        {
            "producer": "Unity composed subsystem descriptors",
            "source": _source_ref(Subsystem),
            "consumers": [
                _source_ref(MicroComposer._resolve),
                _source_ref(MicroComposer.compose),
                _token_ref("templates/unity/scene.unity.j2", "Composed micros, attached per target"),
            ],
        },
    ]


def _representative_connections(baseline: dict[str, Any]) -> list[dict[str, Any]]:
    from ..atom_bindings import derive_atom_bindings, stamp_atom_bindings
    from ..micro import REGISTRY
    from ..micro.controller import ControllerPipeline
    from ..micro.unity_base import UnityMicroPipeline
    from ..unity_compose import MicroComposer
    from ..unity_generator import UnityProjectGenerator
    from ..unity_resolver import UnityResolver

    wait_provider = _source_ref(unity._SNIPPETS["Wait"])
    move_provider = _source_ref(unity._SNIPPETS["MoveTo"])
    wiring_provider = _source_ref(unity._SNIPPETS["WireInputToController"])
    sequencer_attachment = _scene_component_attachment_ref(
        "templates/unity/scene.unity.j2",
        "game_sequencer_guid",
    )
    companion_attachment = _scene_component_attachment_ref(
        "templates/unity/scene.unity.j2",
        "controller_default_behavior_guid",
    )
    companion_emitters = _unity_companion_emitters()
    controller_atoms = {entry["atom"] for entry in MICROGEN_ATOM_MAP["controller"]}
    if "Move" not in controller_atoms:
        raise OwnershipEvidenceError("controller default descriptor no longer contains Move")
    patrol_atoms = {atom.atom for atom in expand_behavior("patrol")}
    if "MoveTo" not in patrol_atoms:
        raise OwnershipEvidenceError("patrol descriptor no longer resolves MoveTo")
    if REGISTRY.get("controller") is not ControllerPipeline:
        raise OwnershipEvidenceError("controller registry no longer selects ControllerPipeline")
    provider_owners = {contract.contract: _provider_owner_candidates(contract)
                       for contract in provider_contracts.CONTRACTS}

    return [
        _connection(
            descriptor="unity:UnitySchema.atoms:Wait",
            mode="schema_level_atom",
            selection=_class_field_ref("src/unity_schema.py", "UnitySchema", "atoms"),
            provider=wait_provider,
            owner_candidates=["GameSequencer"],
            generated_host="_GameSequencer",
            lifecycle_seam=sequencer_attachment,
            missing_seam=None if sequencer_attachment else "scene or prefab component attachment",
            provenance=[
                _source_ref(UnityProjectGenerator.generate),
                _source_ref(derive_atom_bindings),
                _source_ref(stamp_atom_bindings),
                _token_ref("templates/unity/scene.unity.j2", "m_Name: _GameSequencer"),
                _token_ref("templates/unity/GameSequencer.cs.j2", "private IEnumerator Start()"),
            ],
        ),
        _connection(
            descriptor="unity:behavior_map:patrol:MoveTo",
            mode="entity_attachment",
            selection=_source_ref(UnityResolver.expand_behaviors),
            provider=move_provider,
            owner_candidates=["EntityBehavior"],
            generated_host="spawned entity GameObject",
            lifecycle_seam="EntitySpawner.AddComponent -> EntityBehavior.Start coroutine",
            missing_seam=None,
            provenance=[
                _assignment_ref("src/atoms/behavior_map.py", "_BEHAVIOR_MAP"),
                _token_ref("src/unity_resolver.py", "e.behavior = _pascal(e.name) + \"Behavior\""),
                _token_ref("templates/unity/EntitySpawner.cs.j2", "go.AddComponent(behaviorType)"),
                _token_ref("templates/unity/EntityBehavior.cs.j2", "private void Start()"),
            ],
        ),
        _connection(
            descriptor="unity:wiring:WireInputToController",
            mode="unity_wiring_seam",
            selection=_literal_call_refs("src/unity_compose.py", "unity_atom_snippet")[
                "WireInputToController"
            ],
            provider=wiring_provider,
            owner_candidates=["GameWiring"],
            generated_host="_Systems",
            lifecycle_seam="scene component -> GameWiring.Awake subscription",
            missing_seam=None,
            provenance=[
                _source_ref(MicroComposer.plan),
                _token_ref("templates/unity/scene.unity.j2", "set sys_units = composed_units"),
                _token_ref("templates/unity/compose/GameWiring.cs.j2", "private void Awake()"),
            ],
        ),
        _connection(
            descriptor="unity:MICROGEN_ATOM_MAP:controller:Move",
            mode="standalone_companion",
            selection=_assignment_ref("src/atoms/behavior_map.py", "MICROGEN_ATOM_MAP"),
            # Retired in R2 unless some Unity micro hook emits a companion again;
            # then the route reopens with that hook as its provider.
            provider=companion_emitters[0] if companion_emitters else None,
            owner_candidates=["ControllerDefaultBehavior"] if companion_emitters else [],
            generated_host="ControllerDefaultBehavior" if companion_emitters else None,
            lifecycle_seam=companion_attachment if companion_emitters else None,
            missing_seam=(
                "generated scene component or runtime AddComponent"
                if companion_emitters and not companion_attachment else None
            ),
            provenance=[
                _source_ref(UnityMicroPipeline._after_write),
                _source_ref(MicroComposer.compose),
                _token_ref("src/unity_compose.py", "pipeline.write_files(schema, variant, kind_dir)"),
            ],
            template_owner_preserved="ControllerPipeline",
            retired_by=None if companion_emitters else _source_ref(UnityMicroPipeline._after_write),
            retirement_reason=(
                "no Unity micro writes a <Kind>DefaultBehavior companion; no scene ever "
                "attached one, and the controller companion's looping Look/Move/Sprint/"
                "Jump would fight the template-owned controller it sat beside"
            ),
        ),
        _connection(
            descriptor="unity:Subsystem:controller",
            mode="template_owned_mechanic",
            selection=_source_ref(MicroComposer._resolve),
            provider=_source_ref(ControllerPipeline.write_files),
            owner_candidates=["ControllerPipeline"],
            generated_host="Player",
            lifecycle_seam="MicroComposer.plan GUID -> scene player component",
            missing_seam=None,
            provenance=[
                _assignment_ref("src/micro/__init__.py", "REGISTRY"),
                _source_ref(MicroComposer.plan),
                _token_ref("templates/unity/scene.unity.j2", "for u in player_units"),
            ],
            template_owner_preserved="ControllerPipeline",
        ),
        # R3 (S5) Shoot and R4 (S6) Reload, CycleWeapon, ThrowGrenade,
        # MeleeAttack, PrimaryAttack, SecondaryAttack, Block, Dodge and Dash: each
        # atom and its player input share one provider gate.
        *[_provider_connection(atom, contract, baseline,
                               provider_owners[contract.contract])
          for contract in provider_contracts.CONTRACTS
          for atom in contract.atom_calls],
    ]


def _provider_connection(atom: str, contract: provider_contracts.ProviderContract,
                         baseline: dict[str, Any],
                         owners: dict[str, str]) -> dict[str, Any]:
    """The route of one provider-lowered atom, in its contract's mode
    (``shared_firing_provider``, ``shared_grenade_provider``,
    ``shared_melee_provider``, ``shared_primary_attack_provider``,
    ``shared_secondary_attack_provider``, ``shared_block_provider``,
    ``shared_dodge_provider``, ``shared_dash_provider``)."""
    from ..atom_bindings import runtime_provider
    from ..micro.controller import provides_contract

    seam, gap, provenance = _provider_seam(atom)
    debt = baseline["missing_lowerers"].get(f"unity:{atom}", {})
    return _connection(
        descriptor=f"unity:AtomDef:{atom}",
        mode=contract.mode,
        selection=_assignment_ref("src/atoms/controller.py", "CONTROLLER_ATOMS"),
        provider=(
            _source_ref(unity._SNIPPETS[atom])
            if atom in unity._SNIPPETS else None
        ),
        owner_candidates=sorted(set(owners.values())),
        generated_host=contract.host if seam else None,
        lifecycle_seam=seam,
        missing_seam=gap,
        provenance=[
            _token_ref("src/atoms/controller.py", f'name="{atom}"'),
            _source_ref(runtime_provider),
            _source_ref(provides_contract),
            *owners,
            *provenance,
        ],
        next_slice=debt.get("next_slice"),
        template_owner_preserved="ControllerPipeline",
    )


def _protected_template_owners() -> list[dict[str, Any]]:
    from ..micro import REGISTRY

    result = []
    for mechanic in ("controller", "board", "rules"):
        pipeline = REGISTRY[mechanic]
        result.append({
            "mechanic": mechanic,
            "ownership": "template_owned",
            "owner": pipeline.__name__,
            "source": _source_ref(pipeline),
            "migrated": False,
            "runtime_acceptance": "unverified",
        })
    result.append({
        "mechanic": "projectile",
        "ownership": "template_owned",
        "owner": "ControllerPipeline controller/projectile templates",
        "source": _token_ref(
            "templates/unity/micro/controller/ProjectileController.cs.j2",
            "class ProjectileController",
        ),
        "attachment": _token_ref(
            "templates/unity/micro/controller/Controller.cs.j2",
            "owner.AddComponent<ProjectilePool>()",
        ),
        "migrated": False,
        "runtime_acceptance": "unverified",
    })
    return result


def build_report() -> dict[str, Any]:
    """Build the deterministic S3 report from live source and registries."""
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    representatives = _representative_connections(baseline)
    summary = dict(sorted(Counter(row["classification"] for row in representatives).items()))
    return {
        "format": "mechanic-ownership/v1",
        "evidence_level": "structural_source_only",
        "runtime_acceptance": "unverified",
        "descriptor_producers": _descriptor_producers(),
        "representative_connections": representatives,
        "protected_template_owners": _protected_template_owners(),
        "summary": summary,
        "scope_limit": (
            "Representative structural closure. Per-build typed atom-route bindings are "
            "persisted in schema.meta.atom_bindings by src/atom_bindings.py (R2/S4); this "
            "report makes no runtime migration, compilation claim, or advancing runtime "
            "acceptance."
        ),
    }


def validate_report(report: dict[str, Any]) -> list[str]:
    """Reject unsupported ownership claims and incomplete abstentions."""
    errors: list[str] = []
    if report.get("format") != "mechanic-ownership/v1":
        errors.append("unsupported mechanic ownership report format")
    if report.get("runtime_acceptance") != "unverified":
        errors.append("S3 structural report cannot claim runtime acceptance")

    producers = report.get("descriptor_producers", [])
    producer_names = [row.get("producer") for row in producers]
    if len(producer_names) != len(set(producer_names)):
        errors.append("duplicate mechanic descriptor producer")
    for producer in producers:
        references = [producer.get("source"), producer.get("descriptor_source")]
        references.extend(producer.get("consumers", []))
        for reference in [item for item in references if item]:
            if not _path_from_ref(reference).is_file():
                errors.append(f"missing descriptor call-path evidence: {reference}")

    representatives = report.get("representative_connections", [])
    descriptors = [row.get("descriptor") for row in representatives]
    if len(descriptors) != len(set(descriptors)):
        errors.append("duplicate representative mechanic descriptor")
    required_modes = {
        "schema_level_atom", "entity_attachment", "unity_wiring_seam",
        "standalone_companion", "template_owned_mechanic",
    }
    actual_modes = {row.get("mode") for row in representatives}
    for mode in sorted(required_modes - actual_modes):
        errors.append(f"missing representative ownership mode: {mode}")
    for row in representatives:
        descriptor = row.get("descriptor", "<missing>")
        state = row.get("classification")
        candidates = row.get("owner_candidates", [])
        if state not in CONNECTION_STATES:
            errors.append(f"{descriptor}: unknown ownership classification {state!r}")
            continue
        if row.get("runtime_acceptance") != "unverified":
            errors.append(f"{descriptor}: unsupported runtime acceptance claim")
        for reference in [row.get("selection"), *row.get("provenance", [])]:
            if not reference or not _path_from_ref(reference).is_file():
                errors.append(f"{descriptor}: missing provenance {reference!r}")
        if state == CONNECTED_AND_OWNED:
            if not row.get("provider") or len(candidates) != 1:
                errors.append(f"{descriptor}: connected ownership needs one provider and owner")
            if not row.get("generated_host") or not row.get("lifecycle_seam"):
                errors.append(f"{descriptor}: connected ownership lacks host or lifecycle seam")
        elif state == CONNECTED_BUT_NOT_ATTACHED:
            if not row.get("provider") or len(candidates) != 1:
                errors.append(f"{descriptor}: unattached route needs one emitted owner candidate")
            if row.get("lifecycle_seam") or not row.get("missing_seam"):
                errors.append(f"{descriptor}: emission cannot claim attachment without a seam")
            # R2 ratchet: an emitted route must be attached or retired.
            errors.append(
                f"{descriptor}: emitted but unattached; attach it to a generated host "
                "or retire it (R2)"
            )
        elif state == RETIRED:
            if row.get("provider") is not None or candidates:
                errors.append(f"{descriptor}: retired route still names a provider or owner")
            if row.get("lifecycle_seam") or row.get("generated_host"):
                errors.append(f"{descriptor}: retired route cannot claim a host or seam")
            retired_by = row.get("retired_by")
            if not retired_by or not _path_from_ref(retired_by).is_file():
                errors.append(f"{descriptor}: retired route needs retired_by source evidence")
        elif state == AMBIGUOUS_OWNER:
            if not row.get("provider") or len(candidates) < 2:
                errors.append(f"{descriptor}: ambiguous route must name multiple owner candidates")
            for candidate in candidates:
                if candidate not in row.get("diagnostic", ""):
                    errors.append(f"{descriptor}: ambiguity diagnostic omits {candidate}")
            if not row.get("missing_seam"):
                errors.append(f"{descriptor}: ambiguous route must name the missing seam")
        elif state == MISSING_PROVIDER:
            if row.get("provider") is not None:
                errors.append(f"{descriptor}: missing-provider route unexpectedly has a provider")
            if not row.get("next_slice"):
                errors.append(f"{descriptor}: missing provider needs a later migration slice")
            # R3 ratchet: every representative route has a provider.
            errors.append(
                f"{descriptor}: no provider; supply a lowerer and its runtime owner (R3)")
        if not row.get("diagnostic"):
            errors.append(f"{descriptor}: missing deterministic diagnostic")

    expected_summary = dict(sorted(Counter(
        row.get("classification") for row in representatives
    ).items()))
    if report.get("summary") != expected_summary:
        errors.append("mechanic ownership summary does not match representative connections")

    protected = report.get("protected_template_owners", [])
    if {row.get("mechanic") for row in protected} != {"controller", "board", "rules", "projectile"}:
        errors.append("protected template-owner set must remain controller, board, rules, projectile")
    for row in protected:
        mechanic = row.get("mechanic", "<missing>")
        if row.get("ownership") != "template_owned" or row.get("migrated") is not False:
            errors.append(f"{mechanic}: S3 cannot replace template ownership")
        if row.get("runtime_acceptance") != "unverified":
            errors.append(f"{mechanic}: S3 cannot claim runtime acceptance")
        if not _path_from_ref(row.get("source", "")).is_file():
            errors.append(f"{mechanic}: missing template-owner source")
    return sorted(set(errors))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="check committed S3 report")
    modes.add_argument("--write", action="store_true", help="refresh the derived S3 report")
    options = parser.parse_args(argv)
    report = build_report()
    errors = validate_report(report)
    rendered = json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if options.check and (not REPORT.is_file() or REPORT.read_text(encoding="utf-8") != rendered):
        errors.append("derived mechanic ownership report is stale; inspect changes then run --write")
    if errors:
        print("\n".join(sorted(set(errors))))
        return 1
    if options.write:
        REPORT.write_text(rendered, encoding="utf-8")
    print(json.dumps({
        "mechanic_ownership_audit": "passed",
        "runtime_acceptance": "unverified",
        "summary": report["summary"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
