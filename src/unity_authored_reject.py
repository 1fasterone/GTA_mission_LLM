"""Reject Step 3.5 code fragments that are proven unable to compile.

Compose restores every authored channel verbatim after `default_fix` (S2:
authored code is evidence, so Roslyn, not a normalizer, should report what is
wrong with it). Some fragments, though, are proven unable to compile. Shipping
them proves nothing about the authored code. It only stops the Editor from
compiling every other script in the project. The live `neon` batch failed
exactly this way: every compile error in its furthest-reaching runs came from
such a fragment.

This pass REJECTS those fragments and never rewrites one:

1. An `extra_usings` entry Roslyn proves names no namespace the project has:
   a type (CS0138), or a name the Unity reference profile does not declare
   that is not a package namespace in `_KNOWN_NAMESPACES` (CS0246/CS0234).
   A known package namespace the project's pinned major does not declare is
   rejected without a toolchain (`retired_package_namespaces`: `Cinemachine`
   when com.unity.cinemachine 3.x is installed, whose namespace is
   `Unity.Cinemachine`); the proof is the pin in `schema.packages` or
   `packages.json`. A namespace outside that set which the profile resolves ships. The
   namespace the code really needs is re-added from its content by
   `heal_missing_usings`, the non-destructive pass compose already runs.
   For custom scripts this is the only judge of their usings: Step 6's
   `normalize_custom_script` no longer drops by allowlist. Without the
   profile they ship and are named (the record's `unverified`; with no
   record at all, `unjudged_script_usings` at Step 6).
2. A field or method whose identity collides with a member the rendered host
   class declares, or with an earlier authored member (CS0102/CS0111/CS0663),
   or that is named like its own class (CS0542). A field, property or event
   collides by name; a method collides with a non-method of the same name, or
   with a method of the same name, generic arity and parameter types
   (`ref`/`out`/`in` count as one kind). The first authored member is kept.
3. A fragment that does not parse on its own (CS1513/CS1022/CS1002 ...), or
   that spills out of its slot, such as a body declaring `} void X() {`. A
   surviving fragment that names a member only a rejected fragment declared is
   rejected too, because it would otherwise fail with CS0103.
4. A fragment the full project compilation proves does not bind (CS1061,
   CS0117, CS0019, CS0136, CS1612, a CS0246 no package could explain ...).
   Rules 1 to 3 hold the declaration errors the Editor reports first; rule 4
   holds the binding errors they used to mask.
5. A MonoBehaviour message method (`code_fields.unity_message_method`) whose
   body carries no code, only comments and whitespace. This is the one rule
   that is not about compiling. Such a method compiles, and it adds no
   behaviour, but the engine reacts to the message's mere presence: an empty
   `OnAudioFilterRead` on an object with more than one AudioSource logs an
   error on every play. Live, skydive_rings 2026-12-06: a "placeholder for
   future spatial audio" comment failed all 18 PlayMode tests of a project
   that compiled clean. `lint_code_fragment` already rejected that body as
   prose inside `default_fix`, and the verbatim restore put it back. The
   proof is structural (`_carries_no_code`), so it needs no toolchain.
   Rejecting it can never change what the build does: the engine reaches it
   only by name, and a fragment that calls it is cascaded like rule 3's.

Judgement is Roslyn's. For rules 2 and 3 the pinned S1 extractor
(`tools/csharp_component_api`) reports the host class's members from a probe
render of the fragment-free baseline, and it reports what each fragment
declares and whether it parses. Each fragment is wrapped in the same
`_inject.j2` text that ships it. Python only compares the identities Roslyn
reports.

Rule 4 compiles what ships against the Unity reference profile: every composed
micro under the current plan, plus every Assets/Scripts and GameContext file
Step 6 writes (`AuthoredSourceChecker.project_scripts`). It covers custom
scripts (`schema.scripts`, type `custom`) as well as micros, and rule 1 covers
their usings. Each error maps to ONE fragment by the line span the fragment's
own lines occupy, found exactly once in the compiled file. A line Step 6
normalized still maps when it occurs once in the file and in one unlocated
fragment. An error nothing maps to is recorded under `binding.unattributed` and
never rejected. An error a missing assembly could explain is recorded under
`binding.unverified` and ships: CS0012; and CS0246/CS0234/CS0103 in a file that
imports a namespace the profile cannot resolve (TMPro, UnityEngine.UI ... are
package assemblies the profile does not load), or naming such a namespace, or
naming a type that a Step 6 runtime file outside the compilation declares
(SceneSetup, EntitySpawner ...). The pass then re-runs the rule-3 cascade and
compiles again, because a caller in another file only fails once its callee is
gone, until a round rejects nothing (at most `BINDING_ROUNDS`).

The plan is content-addressed. For micros it is held on the composer, and
`MicroComposer._resolve` applies it after its verbatim restore, so
`Subsystem.options` and `schema.microgens[].input` keep the Pipeline LLM's
exact text. For custom scripts, Step 6's `prepare_scripts` applies the
persisted record (`apply_recorded_script_rejections`) before any normalizer.
Each rejection is printed as a red ABSTAIN line and recorded, with the original
fragment, in `meta.component_api_final.authored_rejections`. A composer without
a plan, and an `AuthoredSourceChecker` without a record (the Step 3.5
correction oracle), render the authored code verbatim, so the Pipeline LLM
still sees the raw errors.

Package namespaces (UnityEngine.UI, TMPro, Unity.Cinemachine ...) resolve only
when `component_api.package_assemblies` supplies their compiled assemblies;
`python main.py unity-reference-assemblies <compiled project>` harvests them
(`unity_reference_profile.harvest_package_assemblies`). Without them, an error
that only those assemblies could prove, such as a `Cinemachine.VirtualCamera`
the generated project's packages do not declare, is not covered and is named
rather than guessed. `extensions_*` stays with its own safe block
(`apply_extensions_safe_block`).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Sequence

from pydantic import BaseModel
from rich.console import Console
from rich.markup import escape

from .micro.code_fields import (_KNOWN_NAMESPACES, _TEMPLATE_USING_RE, _code_mask,
                                _fragment_declares, _method_name,
                                _signature_param_names, unity_message_method,
                                using_namespace)
from .unity_component_api import (ComponentApiError, canonical_json,
                                  extract_declarations, render_probe_subsystem)

console = Console()

FORMAT = "authored-rejections/v1"

USING_CHANNEL = "extra_usings"
FIELD_CHANNEL = "extra_fields"
METHOD_CHANNEL = "extra_methods"
STATEMENT_CHANNELS = ("awake_extra", "update_extra", "fixed_update_extra")
CHANNELS = (USING_CHANNEL, FIELD_CHANNEL, METHOD_CHANNEL, *STATEMENT_CHANNELS)
_MEMBER_CHANNELS = (FIELD_CHANNEL, METHOD_CHANNEL)

# Probe members: names no template or authored fragment uses. A probe render
# of the fragment-free baseline shows which file and class each channel lands
# in, and whether this writer renders that channel at all.
_PROBE = {
    FIELD_CHANNEL: "AuthoredRejectProbeField",
    METHOD_CHANNEL: "AuthoredRejectProbeMethod",
    **{channel: f"AuthoredRejectProbe_{channel}" for channel in STATEMENT_CHANNELS},
}
_SLOT_METHOD = "__AuthoredSlot"
_SLOT_CLASS = "__AuthoredSlotHost"

# Display-name normalization for identity comparison only. The host class is
# extracted in a compilation holding every selected micro, and each fragment
# in its own wrapper, so the same type can display qualified on one side and
# simple on the other. C# overload identity ignores how a type was spelled.
_QUALIFIER_RE = re.compile(r"\b(?:[A-Za-z_]\w*\.)+(?=[A-Za-z_])")
_IDENT_RE = re.compile(r"\b[A-Za-z_]\w*\b")
_BCL_ALIASES = {
    "Boolean": "bool", "Byte": "byte", "SByte": "sbyte", "Char": "char",
    "Decimal": "decimal", "Double": "double", "Single": "float",
    "Int16": "short", "Int32": "int", "Int64": "long",
    "UInt16": "ushort", "UInt32": "uint", "UInt64": "ulong", "String": "string",
}

SubsystemKey = tuple[str, str, str, str]


def subsystem_key(sub: Any, variant: str) -> SubsystemKey:
    """Identity of one selected subsystem: kind, name, target, resolved variant."""
    return (str(sub.kind), str(sub.name or ""), str(sub.target), str(variant or ""))


def fragment_content(value: Any) -> str:
    """Canonical text of one fragment: the key a rejection is recorded under."""
    if isinstance(value, BaseModel):
        return canonical_json(value.model_dump(mode="json"))
    return canonical_json(value)


@dataclass(frozen=True)
class Rejection:
    """One authored fragment that will not be rendered, and why."""

    subsystem: SubsystemKey
    channel: str
    index: int
    occurrence: int
    content: str
    member: str
    reason: str
    detail: str
    # "micro": a composed subsystem's fragment, dropped by RejectionPlan.apply.
    # "script": a custom script's fragment, dropped by
    # apply_recorded_script_rejections (Step 6's prepare_scripts).
    scope: str = "micro"

    def record(self) -> dict[str, Any]:
        kind, name, target, variant = self.subsystem
        owner: dict[str, Any] = (
            {"script": name} if self.scope == "script" else
            {"subsystem": {"kind": kind, "name": name, "target": target, "variant": variant}})
        return {
            **owner,
            "channel": self.channel,
            "index": self.index,
            "occurrence": self.occurrence,
            "member": self.member,
            "reason": self.reason,
            "detail": self.detail,
            "original": json.loads(self.content),
        }


class RejectionPlan:
    """The fragments compose must not render, keyed by content.

    `apply` is the only consumer: `MicroComposer._resolve` calls it after the
    verbatim restore. Content keys (plus the occurrence count, so a verbatim
    duplicate keeps its first copy) survive every re-render of the same
    subsystem, which is what makes the plan independent of call order.
    """

    def __init__(self, rejections: Iterable[Rejection], *, status: str,
                 unverified: Sequence[str] = (), binding: Mapping[str, Any] | None = None):
        self.rejections = list(rejections)
        self.status = status
        self.unverified = list(unverified)
        self.binding = dict(binding or {"status": "not_run"})
        self._keys = {(r.subsystem, r.channel, r.content, r.occurrence)
                      for r in self.rejections if r.scope == "micro"}

    def apply(self, sub: Any, variant: str, schema: Any, *,
              structural_counts: Mapping[str, int] | None = None) -> None:
        """Drop every rejected fragment of `sub` from its resolved micro schema.

        `structural_counts` names how many trailing entries of a declaration
        channel default_fix added: those are never authored, never judged.
        """
        if not self._keys:
            return
        key = subsystem_key(sub, variant)
        counts = structural_counts or {}
        for channel in CHANNELS:
            value = getattr(schema, channel, None)
            if isinstance(value, list):
                authored_len = len(value) - counts.get(channel, 0)
                kept, seen = [], Counter[str]()
                for position, item in enumerate(value):
                    if position >= authored_len:
                        kept.append(item)
                        continue
                    content = fragment_content(item)
                    occurrence = seen[content]
                    seen[content] += 1
                    if (key, channel, content, occurrence) not in self._keys:
                        kept.append(item)
                if len(kept) != len(value):
                    setattr(schema, channel, kept)
            elif isinstance(value, str) and value:
                if (key, channel, fragment_content(value), 0) in self._keys:
                    setattr(schema, channel, "")

    def record(self) -> dict[str, Any]:
        """The `meta.component_api_final.authored_rejections` record."""
        return {
            "format": FORMAT,
            "status": self.status,
            "unverified": list(self.unverified),
            "rejections": [r.record() for r in self.rejections],
            "binding": dict(self.binding),
        }

    def warnings(self) -> list[str]:
        out = []
        empty = sum(r.reason == "empty_engine_message" for r in self.rejections)
        if len(self.rejections) > empty:
            out.append(f"{len(self.rejections) - empty} authored fragment(s) proven unable "
                       "to compile were not rendered; originals are kept in "
                       "meta.component_api_final.authored_rejections")
        if empty:
            out.append(f"{empty} authored Unity message(s) with no code in the body were "
                       "not rendered (rule 5: the engine reacts to their presence); "
                       "originals are kept in meta.component_api_final.authored_rejections")
        out.extend(self.unverified)
        unattributed = self.binding.get("unattributed") or []
        if unattributed:
            out.append(f"{len(unattributed)} binding error(s) in authored files could not be "
                       "tied to one fragment and were not rejected; they are left for the "
                       "Unity Editor gate (authored_rejections.binding.unattributed)")
        if self.binding.get("status") == "applied" and not self.binding.get("converged", True):
            out.append("authored binding check stopped after "
                       f"{self.binding.get('rounds')} round(s) while still rejecting; the "
                       "last round's rejections may have exposed more binding errors")
        return out


# ── per-subsystem working state ───────────────────────────────────────────────

@dataclass
class _Fragment:
    channel: str
    index: int
    occurrence: int
    content: str
    value: Any
    path: str = ""
    member: dict | None = None
    declares: tuple[str, ...] = ()
    rejection: Rejection | None = None
    # rule 4: the compiled file this fragment renders into, and the 1-based
    # line span it occupies there (None when it cannot be found exactly once)
    site: str = ""
    span: tuple[int, int] | None = None

    @property
    def label(self) -> str:
        if self.member is not None:
            return str(self.member.get("name") or "")
        if isinstance(self.value, BaseModel) and hasattr(self.value, "name"):
            return str(getattr(self.value, "name"))
        if isinstance(self.value, BaseModel) and hasattr(self.value, "signature"):
            return _method_name(str(getattr(self.value, "signature"))) or str(
                getattr(self.value, "signature"))
        return ""


@dataclass
class _Unit:
    index: int
    key: SubsystemKey
    pipeline: Any
    schema: Any
    fragments: list[_Fragment] = field(default_factory=list)
    # channel -> (host file logical path, host file text)
    host_files: dict[str, tuple[str, str]] = field(default_factory=dict)
    # channel -> host type, as Roslyn reported it in the probe render
    hosts: dict[str, dict] = field(default_factory=dict)
    # names the probe rendered FROM a declaration channel (the probe itself and
    # default_fix's structural entries): not template members of the host
    probe_channel_names: set[str] = field(default_factory=set)
    # default_fix's structural entries in the shipped render: never judged,
    # but they ship, so they count as declared
    structural_names: set[str] = field(default_factory=set)
    scope: str = "micro"

    def reject(self, fragment: _Fragment, reason: str, detail: str) -> None:
        fragment.rejection = Rejection(
            subsystem=self.key, channel=fragment.channel, index=fragment.index,
            occurrence=fragment.occurrence, content=fragment.content,
            member=fragment.label, reason=reason, detail=detail, scope=self.scope)

    def live(self, *channels: str) -> list[_Fragment]:
        return [f for f in self.fragments
                if f.rejection is None and (not channels or f.channel in channels)]


def _channel_names(items: Iterable[Any]) -> set[str]:
    names: set[str] = set()
    for item in items or []:
        name = getattr(item, "name", None) or _method_name(str(getattr(item, "signature", "")))
        if name:
            names.add(str(name))
    return names


def _fragments(schema: Any, structural: Mapping[str, list]) -> list[_Fragment]:
    """The AUTHORED fragments of a resolved micro schema, in render order."""
    out: list[_Fragment] = []
    for channel in CHANNELS:
        value = getattr(schema, channel, None)
        if isinstance(value, list):
            value = value[:len(value) - len(structural.get(channel, []))]
            seen = Counter[str]()
            for index, item in enumerate(value):
                content = fragment_content(item)
                out.append(_Fragment(channel, index, seen[content], content, item))
                seen[content] += 1
        elif isinstance(value, str) and value.strip():
            out.append(_Fragment(channel, 0, 0, fragment_content(value), value))
    return out


# ── rule 1: usings ────────────────────────────────────────────────────────────

_USING_PROBE = "authored-reject/usings.cs"
_TYPE_NOT_NAMESPACE = "CS0138"
_ABSENT_NAMESPACE_CODES = frozenset({"CS0246", "CS0234"})

# A package namespace only ONE major version of its package declares.
# `_KNOWN_NAMESPACES` lists both spellings because it does not know which
# major a project installs; the project does. Live, skydive_rings_v2
# 2026-12-08: two micros authored `using Cinemachine;` (the 2.x namespace) in
# a project that installs com.unity.cinemachine 3.1.7, whose types live in
# `Unity.Cinemachine` — CS0246 twice in the Editor, which rule 1 never judged
# because the name was "known".
_PACKAGE_NAMESPACE_BY_MAJOR: dict[str, dict[int, str]] = {
    "com.unity.cinemachine": {2: "Cinemachine", 3: "Unity.Cinemachine"},
}


def _installed_version(schema: Any, package_id: str, lookups_dir: str) -> str | None:
    """The version of `package_id` the generated manifest pins, or None.

    `schema.packages` first: Step 4 resolved it and the manifest writes exactly
    that. Else the pin `packages.json` holds for `schema.unity_version`, which
    is what a package injected outside `schema.packages` gets.
    """
    for package in getattr(schema, "packages", None) or []:
        if getattr(package, "package_id", None) == package_id and getattr(package, "version", None):
            return str(package.version)
    unity_version = str(getattr(schema, "unity_version", "") or "")
    if not unity_version:
        return None
    from .unity_resolver import _get_version, _load_package_db
    return _get_version(package_id, unity_version, _load_package_db(lookups_dir))


def retired_package_namespaces(schema: Any, lookups_dir: str = "lookups") -> dict[str, str]:
    """{namespace: proof} for each known package namespace this project cannot have.

    A namespace is retired only when the pinned version is known and its major
    declares a DIFFERENT namespace: the proof is the pin, so it needs no
    toolchain (rule 5 is structural the same way). An unknown pin, or a major
    this table does not list, retires nothing.
    """
    retired: dict[str, str] = {}
    if schema is None:
        return retired
    for package_id, by_major in _PACKAGE_NAMESPACE_BY_MAJOR.items():
        version = _installed_version(schema, package_id, lookups_dir)
        hit = re.match(r"\s*(\d+)\.", version or "")
        if not hit or int(hit.group(1)) not in by_major:
            continue
        major = int(hit.group(1))
        declared = by_major[major]
        for other_major, namespace in sorted(by_major.items()):
            if other_major != major and namespace != declared:
                retired[namespace] = (
                    f"names the {package_id} {other_major}.x namespace; this project "
                    f"installs {package_id} {version}, which declares {declared} instead")
    return retired


def _reject_retired_usings(units: Sequence[_Unit], retired: Mapping[str, str]) -> None:
    """Rule 1, structural half: a `using` of a namespace the pinned major lacks."""
    if not retired:
        return
    for unit in units:
        for fragment in unit.live(USING_CHANNEL):
            name = using_namespace(fragment.value)
            proof = retired.get(name or "")
            if proof is not None:
                unit.reject(fragment, "unknown_namespace",
                            f"`using {name};` {proof}; heal_missing_usings re-adds the "
                            "namespace the code needs from its content")


def _reject_invalid_usings(units: Sequence[_Unit], component_api: Any,
                           references: Sequence[Any]) -> list[str]:
    """Rule 1: reject a `using` Roslyn proves names no namespace this project has.

    `_KNOWN_NAMESPACES` is not the judge: a namespace outside it that the Unity
    reference profile resolves (`System.Text.RegularExpressions`,
    `UnityEngine.Networking` ...) is valid and ships. One probe compilation
    holds a `using` line for every authored namespace outside the known set:

    - CS0138: it names a type, not a namespace (`UnityEngine.AudioMixer`).
    - CS0246/CS0234: the Unity engine, the BCL and the configured package
      assemblies do not declare it, and it is not one of the package
      namespaces in `_KNOWN_NAMESPACES` (`Unity.TextMeshPro`).

    A namespace the profile resolves is kept. Without the SDK or the profile
    nothing is proven, so every authored `using` is kept and the gap is
    returned as a note. Limit: a package outside `_KNOWN_NAMESPACES` that the
    project's manifest installs (`com.unity.postprocessing`) is not in the
    profile unless `component_api.package_assemblies` supplies it.
    """
    # The rendered name: Step 6 renders a custom script's `using X;` entry as
    # `X`. An entry that is no dotted name is not a namespace to judge.
    candidates = sorted({name for unit in units for f in unit.live(USING_CHANNEL)
                         for name in [using_namespace(f.value)]
                         if name and name not in _KNOWN_NAMESPACES})
    if not candidates:
        return []
    if component_api is None or not references:
        return [f"{len(candidates)} authored `using` namespace(s) outside the known set "
                f"kept unjudged ({', '.join(candidates)}): proving a namespace absent "
                "needs the Unity reference profile; the Unity Editor gate judges them"]
    from .unity_component_check import check_candidate
    probe = "".join(f"using {name};\n" for name in candidates)
    try:
        check = check_candidate(component_api, {_USING_PROBE: probe},
                                references=tuple(references))
    except ComponentApiError as exc:
        return [f"authored `using` check unavailable ({exc}); "
                f"{', '.join(candidates)} kept for the Unity Editor gate"]
    invalid: dict[str, dict] = {}
    for diagnostic in check.errors:
        line = int(diagnostic.get("line") or 0)
        code = str(diagnostic.get("code") or "")
        if (diagnostic.get("path") == _USING_PROBE and 1 <= line <= len(candidates)
                and (code == _TYPE_NOT_NAMESPACE or code in _ABSENT_NAMESPACE_CODES)):
            invalid.setdefault(candidates[line - 1], diagnostic)
    for unit in units:
        for fragment in unit.live(USING_CHANNEL):
            name = using_namespace(fragment.value)
            found = invalid.get(name)
            if found is None:
                continue
            proof = (f"names a type, not a namespace ({found['code']})"
                     if found.get("code") == _TYPE_NOT_NAMESPACE else
                     f"names no namespace the Unity reference profile declares "
                     f"({found['code']}: {found.get('message')}) and no package "
                     "namespace this pipeline installs")
            unit.reject(fragment, "unknown_namespace",
                        f"`using {name};` {proof}; heal_missing_usings re-adds the "
                        "namespace the code needs from its content")
    return []


# ── rules 2 and 3: Roslyn ─────────────────────────────────────────────────────

def _probe_payload(unit: _Unit) -> dict[str, Any]:
    channels = {f.channel for f in unit.fragments if f.channel != USING_CHANNEL}
    payload: dict[str, Any] = {}
    if FIELD_CHANNEL in channels:
        payload[FIELD_CHANNEL] = [{"name": _PROBE[FIELD_CHANNEL], "type": "int"}]
    if METHOD_CHANNEL in channels:
        payload[METHOD_CHANNEL] = [{"signature": f"private void {_PROBE[METHOD_CHANNEL]}()",
                                    "body": ""}]
    for channel in STATEMENT_CHANNELS:
        if channel in channels:
            payload[channel] = f"int {_PROBE[channel]} = 0;"
    return payload


def _locate_hosts(composer: Any, subsystems: Sequence[Any], units: list[_Unit]) -> None:
    """Probe-render each unit and ask Roslyn which class hosts each channel."""
    probe_sources: dict[str, str] = {}
    for unit in units:
        payload = _probe_payload(unit)
        if not payload:
            continue
        rendered, probe_schema = render_probe_subsystem(composer, subsystems,
                                                        unit.index, payload)
        for channel in _MEMBER_CHANNELS:
            unit.probe_channel_names |= _channel_names(getattr(probe_schema, channel, []))
        for path, text in sorted(rendered.items()):
            probe_sources[f"probe/{path}"] = text
            for channel in payload:
                if channel not in unit.host_files and re.search(
                        rf"\b{re.escape(_PROBE[channel])}\b", text):
                    unit.host_files[channel] = (f"probe/{path}", text)
    if not any(unit.host_files.get(c) for unit in units for c in _MEMBER_CHANNELS):
        return
    declarations = extract_declarations(probe_sources)
    types = declarations["types"]
    for unit in units:
        prefix = f"probe/{unit.index:03d}-"
        for channel in _MEMBER_CHANNELS:
            if channel not in unit.host_files:
                continue
            hosts = [t for t in types
                     if str((t.get("location") or {}).get("path", "")).startswith(prefix)
                     and any(m.get("name") == _PROBE[channel] for m in t.get("members", []))]
            if len(hosts) == 1:
                host = dict(hosts[0])
                host["nested"] = sorted(t["name"] for t in types
                                        if t.get("containing_type") == host["id"])
                unit.hosts[channel] = host


def _usings(unit: _Unit) -> list[str]:
    """The usings the shipped host file will carry: template + surviving authored."""
    names: list[str] = []
    for channel in (FIELD_CHANNEL, METHOD_CHANNEL, *STATEMENT_CHANNELS):
        if channel in unit.host_files:
            names.extend(_TEMPLATE_USING_RE.findall(unit.host_files[channel][1]))
            break
    else:
        names.extend(sorted(getattr(unit.pipeline, "_TEMPLATE_USINGS", ()) or ()))
    names.extend(str(f.value) for f in unit.live(USING_CHANNEL))
    return list(dict.fromkeys(names))


def _wrapper(unit: _Unit, fragment: _Fragment, namespace: str) -> str:
    """The fragment, rendered by its shipping macro, alone in its slot."""
    env = unit.pipeline.jinja()
    if fragment.channel == FIELD_CHANNEL:
        body = env.from_string('{% import "_inject.j2" as inject %}{{ inject.field(f) }}'
                               ).render(f=fragment.value)
        host = unit.hosts[FIELD_CHANNEL]["name"]
    elif fragment.channel == METHOD_CHANNEL:
        body = env.from_string("{{ m.signature }}\n{\n{{ m.body | indent(8, True) }}\n}"
                               ).render(m=fragment.value)
        host = unit.hosts[METHOD_CHANNEL]["name"]
    else:
        body = env.from_string(f"void {_SLOT_METHOD}()\n{{\n{{{{ b | indent(8, True) }}}}\n}}"
                               ).render(b=fragment.value)
        host = _SLOT_CLASS
    usings = "".join(f"using {name};\n" for name in _usings(unit))
    indented = "\n".join(f"        {line}" if line.strip() else line
                         for line in body.split("\n"))
    return (f"{usings}\nnamespace {namespace}\n{{\n    class {host}\n    {{\n"
            f"{indented}\n    }}\n}}\n")


def _check_fragments(units: list[_Unit]) -> None:
    """Rule 3: parse every fragment alone and read what it declares."""
    sources: dict[str, str] = {}
    for unit in units:
        for fragment in unit.live():
            if fragment.channel == USING_CHANNEL or fragment.channel not in unit.host_files:
                continue          # a channel this writer never renders ships nothing
            if fragment.channel in _MEMBER_CHANNELS and fragment.channel not in unit.hosts:
                continue
            namespace = (f"__AuthoredReject_{unit.index:03d}_{fragment.channel}_"
                         f"{fragment.index:03d}")
            fragment.path = f"fragment/{unit.index:03d}/{fragment.channel}/{fragment.index:03d}.cs"
            sources[fragment.path] = _wrapper(unit, fragment, namespace)
    if not sources:
        return
    declarations = extract_declarations(sources)
    diagnostics: dict[str, list[dict]] = {}
    for diagnostic in declarations["diagnostics"]:
        diagnostics.setdefault(str(diagnostic.get("path", "")), []).append(diagnostic)
    types: dict[str, list[dict]] = {}
    for item in declarations["types"]:
        types.setdefault(str((item.get("location") or {}).get("path", "")), []).append(item)
    for unit in units:
        for fragment in unit.live():
            if not fragment.path:
                continue
            found = types.get(fragment.path, [])
            members = [m for t in found for m in t.get("members", [])
                       if not m.get("is_implicit")]
            fragment.declares = tuple(sorted({str(m.get("name")) for m in members}))
            errors = diagnostics.get(fragment.path, [])
            if errors:
                first = errors[0]
                more = f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""
                unit.reject(fragment, "syntax",
                            f"does not parse on its own: {first.get('code')}: "
                            f"{first.get('message')}{more}")
            elif len(found) != 1 or len(members) != 1:
                spilled = sorted({str(m.get("name")) for m in members}
                                 | {str(t.get("name")) for t in found[1:]})
                unit.reject(fragment, "escapes_slot",
                            f"spills out of its {fragment.channel} slot: declares "
                            f"{', '.join(spilled) or 'nothing'}")
            elif fragment.channel in _MEMBER_CHANNELS:
                fragment.member = members[0]


def _member_text(member: Mapping[str, Any]) -> str:
    """A Roslyn member as a one-line C# declaration, for the record."""
    access = str(member.get("accessibility") or "private")
    static = " static" if member.get("is_static") else ""
    kind = str(member.get("kind") or "member")
    name = str(member.get("name") or "?")
    declared = str(member.get("type") or "void")
    if kind in {"method", "indexer"}:
        params = []
        for p in member.get("parameters", []) or []:
            modifier = str(p.get("modifier") or "none")
            prefix = "" if modifier == "none" else f"{modifier} "
            params.append(f"{prefix}{p.get('type', '?')} {p.get('name', '?')}")
        return f"{access}{static} {declared} {name}({', '.join(params)})"
    if kind == "event":
        return f"{access}{static} event {declared} {name}"
    return f"{access}{static} {declared} {name}"


def _norm_type(display: str) -> str:
    text = re.sub(r"\s+", "", str(display or "")).replace("global::", "")
    text = _QUALIFIER_RE.sub("", text)
    return _IDENT_RE.sub(lambda m: _BCL_ALIASES.get(m.group(0), m.group(0)), text)


def _identity(member: Mapping[str, Any]) -> tuple:
    kind = str(member.get("kind") or "")
    params = tuple((_norm_type(p.get("type", "")), str(p.get("modifier") or "none") != "none")
                   for p in member.get("parameters", []) or [])
    if kind == "method":
        return ("method", str(member.get("name")), int(member.get("generic_arity") or 0), params)
    if kind == "indexer":
        return ("indexer", params)
    return ("member", str(member.get("name")))


def _collides(a: tuple, b: tuple) -> bool:
    if a[0] == "indexer" or b[0] == "indexer":
        return a == b
    if a[0] == "member" or b[0] == "member":
        return a[1] == b[1]
    return a == b


def _reject_duplicates(unit: _Unit) -> None:
    """Rule 2: a member the host class or an earlier authored member declares."""
    kept: list[tuple[tuple, _Fragment]] = []
    for fragment in unit.live(*_MEMBER_CHANNELS):
        if fragment.member is None:
            continue
        host = unit.hosts[fragment.channel]
        mine = _identity(fragment.member)
        text = _member_text(fragment.member)
        if fragment.member.get("name") == host["name"]:
            unit.reject(fragment, "duplicate_member",
                        f"`{text}` is named like its class {host['name']} (CS0542)")
            continue
        template = [m for m in host.get("members", [])
                    if not m.get("is_implicit")
                    and m.get("name") not in unit.probe_channel_names]
        clash = next((m for m in template if _collides(mine, _identity(m))), None)
        if clash is not None:
            unit.reject(fragment, "duplicate_member",
                        f"`{text}` collides with template member `{_member_text(clash)}` "
                        f"of {host['name']} (CS0102/CS0111)")
            continue
        if fragment.member.get("name") in host.get("nested", []):
            unit.reject(fragment, "duplicate_member",
                        f"`{text}` collides with nested type {host['name']}."
                        f"{fragment.member.get('name')} (CS0102)")
            continue
        earlier = next((f for ident, f in kept if _collides(mine, ident)), None)
        if earlier is not None:
            unit.reject(fragment, "duplicate_member",
                        f"`{text}` duplicates the earlier authored "
                        f"{earlier.channel}[{earlier.index}] (CS0102/CS0111)")
            continue
        kept.append((mine, fragment))


# ── rule 5: engine messages that carry no code ───────────────────────────────

def _carries_no_code(text: str) -> bool:
    """True when `text` holds nothing but comments and whitespace.

    `_code_mask` zeroes comments AND literals, so a masked run counts as a
    comment only when it opens with `//` or `/*`; a literal is code.
    """
    mask = _code_mask(text)
    i, n = 0, len(text)
    while i < n:
        if mask[i]:
            if not text[i].isspace():
                return False
            i += 1
            continue
        if not text.startswith(("//", "/*"), i):
            return False
        while i < n and not mask[i]:
            i += 1
    return True


def _reject_empty_messages(unit: _Unit) -> None:
    """Rule 5: a MonoBehaviour message method whose body carries no code."""
    for fragment in unit.live(METHOD_CHANNEL):
        signature = str(getattr(fragment.value, "signature", "") or "")
        name = _method_name(signature)
        if not name or not unity_message_method(name):
            continue
        body = str(getattr(fragment.value, "body", "") or "")
        if not _carries_no_code(body):
            continue
        unit.reject(fragment, "empty_engine_message",
                    f"`{signature.strip()}` is a Unity message with no code in its "
                    "body: it adds no behaviour, and the engine still reacts to its "
                    "presence (an OnAudioFilterRead beside two AudioSources logs an "
                    "error every play)")


def _references(text: str, names: set[str], *, own: set[str]) -> set[str]:
    """Names in `names` that `text` uses as identifiers in CODE.

    A name the fragment itself declares (a local, a parameter) is its own, and
    `other.Name` is a member of something else; `this.Name` is ours.
    """
    if not text or not names:
        return set()
    mask = _code_mask(text)
    hits: set[str] = set()
    for name in sorted(names - own):
        for m in re.finditer(rf"(?<![\w@]){re.escape(name)}\b", text):
            if not mask[m.start()]:
                continue
            before = text[:m.start()].rstrip()
            if before.endswith(".") and not re.search(r"\bthis\s*\.$", before):
                continue
            hits.add(name)
            break
    return hits


def _fragment_text(fragment: _Fragment) -> tuple[str, set[str]]:
    value = fragment.value
    if fragment.channel == FIELD_CHANNEL:
        return str(getattr(value, "default", "") or ""), set()
    if fragment.channel == METHOD_CHANNEL:
        signature = str(getattr(value, "signature", "") or "")
        body = str(getattr(value, "body", "") or "")
        return body, _fragment_declares(body) | _signature_param_names(signature)
    text = str(value or "")
    return text, _fragment_declares(text)


def _declared_names(fragment: _Fragment) -> set[str]:
    if fragment.channel not in _MEMBER_CHANNELS:
        return set()
    if fragment.declares:
        return set(fragment.declares)
    return {fragment.label} - {""}


def _reject_orphaned_references(unit: _Unit) -> None:
    """Rule 3's cascade: a fragment naming a member only a rejected one declared."""
    host_names: set[str] = set()
    for host in unit.hosts.values():
        host_names |= {str(m.get("name")) for m in host.get("members", [])}
        host_names |= set(host.get("nested", []))
        host_names.add(str(host.get("name")))
    host_names = (host_names - unit.probe_channel_names) | unit.structural_names
    extension_names = {f.name for f in getattr(unit.schema, "extensions_fields", []) or []}
    extension_names |= {_method_name(m.signature)
                        for m in getattr(unit.schema, "extensions_methods", []) or []}
    while True:
        live = [f for f in unit.fragments if f.rejection is None]
        declared = host_names | extension_names
        for fragment in live:
            declared |= _declared_names(fragment)
        dropped: set[str] = set()
        for fragment in unit.fragments:
            if fragment.rejection is not None:
                dropped |= _declared_names(fragment)
        dropped -= declared
        if not dropped:
            return
        changed = False
        for fragment in live:
            if fragment.channel == USING_CHANNEL:
                continue
            text, own = _fragment_text(fragment)
            hits = _references(text, dropped, own=own)
            if hits:
                unit.reject(fragment, "references_rejected",
                            f"names {', '.join(sorted(hits))}, declared only by a "
                            "rejected fragment (CS0103 in the Editor)")
                changed = True
        if not changed:
            return


# ── rule 4: binding errors ────────────────────────────────────────────────────

BINDING_ROUNDS = 4
# Codes a package assembly absent from the reference profile can explain: the
# name it reports might live in a namespace the file imports but the profile
# cannot resolve (TMPro, UnityEngine.UI, ...). CS0012 names such an assembly.
_PACKAGE_CODES = frozenset({"CS0246", "CS0234", "CS0103"})
_MISSING_ASSEMBLY_CODES = frozenset({"CS0012"})
_UNRESOLVED_USING_CODES = frozenset({"CS0246", "CS0234"})
_NAMESPACE_PROBE = "authored-reject/namespaces.cs"
_QUOTED_RE = re.compile(r"'([^']+)'")
_TYPE_DECL_RE = re.compile(r"\b(?:class|struct|enum|interface)\s+([A-Za-z_]\w*)")
_USING_LINE_RE = re.compile(r"^\s*using\s+([A-Za-z_][\w.]*)\s*;")
_LINE_BREAK_RE = re.compile(r"\r\n|[\r\n\u0085\u2028\u2029]")   # Roslyn's line breaks
# Step 6 renders these outside render_project_scripts; the type names they
# declare are compiled into the project but not into this check.
_LEGACY_ALWAYS_EMITTED = frozenset({"MeshBuilder.cs.j2", "MaterialPalette.cs.j2"})


def _lines(text: str) -> list[str]:
    return _LINE_BREAK_RE.split(text)


def _numbered(text: str) -> list[tuple[int, str]]:
    """(1-based line, stripped text) for every non-blank line, as Roslyn counts."""
    return [(i + 1, line.strip()) for i, line in enumerate(_lines(text)) if line.strip()]


def _pattern(fragment: _Fragment) -> tuple[list[str], bool]:
    """The stripped lines a fragment renders as, and whether to match by suffix.

    A field renders on one line whose attribute prefix the host template owns
    (`_inject.j2` `attrs`, CustomBehaviour's own loop), so it is matched by its
    declaration text. Methods and statements render line for line, indented
    only, so they are matched exactly once stripped.
    """
    value = fragment.value
    if fragment.channel == FIELD_CHANNEL:
        default = str(getattr(value, "default", "") or "")
        text = (f"private {getattr(value, 'type', '')} {getattr(value, 'name', '')}"
                + (f" = {default}" if default else "") + ";")
        lines = [line.strip() for line in _lines(text) if line.strip()]
        return lines, len(lines) == 1
    if fragment.channel == METHOD_CHANNEL:
        text = (f"{getattr(value, 'signature', '')}\n{{\n"
                f"{getattr(value, 'body', '')}\n}}")
    else:
        text = str(value or "")
    return [line.strip() for line in _lines(text) if line.strip()], False


def _suffix_hit(text: str, suffix: str) -> bool:
    return text == suffix or (text.endswith(suffix) and text[-len(suffix) - 1] in " ]")


def _locate(numbered: list[tuple[int, str]], pattern: list[str],
            suffix: bool) -> tuple[int, int] | None:
    """The fragment's line span when its lines occur exactly once, else None."""
    if not pattern:
        return None
    hits: list[tuple[int, int]] = []
    if suffix:
        hits = [(no, no) for no, text in numbered if _suffix_hit(text, pattern[0])]
    else:
        texts = [text for _no, text in numbered]
        size = len(pattern)
        for start in range(len(texts) - size + 1):
            if texts[start] == pattern[0] and texts[start:start + size] == pattern:
                hits.append((numbered[start][0], numbered[start + size - 1][0]))
                if len(hits) > 1:
                    break
    return hits[0] if len(hits) == 1 else None


def _runtime_type_names(template_dir: str | Path) -> frozenset[str]:
    """Types declared by files Step 6 writes OUTSIDE the checked compilation.

    SceneSetup, ModelSwap, EntitySpawner, the atmosphere helpers and the
    vendored runtime need asset resolution, so AuthoredSourceChecker does not
    compile them (see its docstring). A fragment naming one of these types is
    unverified, never rejected.
    """
    from .unity_generator import _LEGACY_SCRIPT_TEMPLATES
    root = Path(template_dir)
    per_script = set(_LEGACY_SCRIPT_TEMPLATES.values()) - _LEGACY_ALWAYS_EMITTED
    paths = [*root.glob("*.cs.j2"),
             *(p for p in root.glob("scripts/*.cs.j2") if p.name not in per_script),
             *root.glob("vendor/**/Runtime/**/*.cs")]
    names: set[str] = set()
    for path in sorted(paths):
        names |= set(_TYPE_DECL_RE.findall(path.read_text(encoding="utf-8", errors="replace")))
    return frozenset(names)


def _unresolved_namespaces(errors: Iterable[Mapping[str, Any]]) -> set[str]:
    """Namespaces some `using` line in the compilation could not resolve.

    Rule 1 already rejected every authored namespace outside
    `_KNOWN_NAMESPACES` that the reference profile cannot resolve, so each one
    left here is a package namespace (or a template's own import) that the
    profile lacks, not an invention.
    """
    names: set[str] = set()
    for diagnostic in errors:
        if diagnostic.get("code") not in _UNRESOLVED_USING_CODES:
            continue
        hit = _USING_LINE_RE.match(str((diagnostic.get("callsite") or {}).get("line_text") or ""))
        if hit:
            names.add(hit.group(1))
    return names


def _package_explanation(diagnostic: Mapping[str, Any], imports: set[str],
                         unresolved: set[str], runtime_types: frozenset[str]) -> str:
    """Why a missing assembly could explain `diagnostic`; "" when nothing could."""
    code = str(diagnostic.get("code") or "")
    if code in _MISSING_ASSEMBLY_CODES:
        return "names a type from an assembly the reference profile does not load"
    if code not in _PACKAGE_CODES:
        return ""
    imported = sorted(imports & unresolved)
    if imported:
        return (f"the file imports {', '.join(imported)}, which the reference profile "
                "cannot resolve")
    quoted = _QUOTED_RE.findall(str(diagnostic.get("message") or ""))
    if not quoted:
        return ""
    name = re.sub(r"<.*$", "", quoted[0])
    qualified = f"{quoted[1]}.{name}" if code == "CS0234" and len(quoted) > 1 else name
    if any(ns == qualified or ns.startswith(qualified + ".") for ns in unresolved):
        return f"names package namespace {qualified}, which the reference profile cannot resolve"
    if name in runtime_types:
        return f"{name} is declared by a Step 6 runtime file this compilation does not include"
    return ""


def _diagnostic_line(diagnostic: Mapping[str, Any], lines: list[str]) -> int:
    """The 1-based line of `diagnostic`, cross-checked against its own line text."""
    line = int(diagnostic.get("line") or 0)
    text = str((diagnostic.get("callsite") or {}).get("line_text") or "").strip()
    if 1 <= line <= len(lines) and (not text or lines[line - 1].strip() == text):
        return line
    return 0


def _clip(text: str, limit: int = 160) -> str:
    """One source line for a message; the record keeps the original fragment."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _record_row(diagnostic: Mapping[str, Any], **extra: Any) -> dict[str, Any]:
    return {"path": diagnostic.get("path"), "line": diagnostic.get("line"),
            "code": diagnostic.get("code"), "message": diagnostic.get("message"),
            "line_text": _clip(str((diagnostic.get("callsite") or {}).get("line_text") or "")),
            **extra}


def _where(unit: _Unit, fragment: _Fragment) -> str:
    kind, name, _target, _variant = unit.key
    owner = f"script/{name}" if unit.scope == "script" else f"{kind}/{name or kind}"
    return f"{owner} {fragment.channel}[{fragment.index}]"


@dataclass
class _Binding:
    """Rule 4's inputs and the findings of its latest round."""

    composer: Any
    subsystems: list[Any]
    schema: Any
    component_api: Any
    references: tuple[Any, ...]
    template_dir: str
    checker: Any = None
    runtime_types: frozenset[str] = frozenset()
    baseline: Counter | None = None
    rounds: int = 0
    converged: bool = True
    unverified: list[dict] = field(default_factory=list)
    unattributed: list[dict] = field(default_factory=list)

    unresolved: list[str] = field(default_factory=list)

    def record(self) -> dict[str, Any]:
        return {"status": "applied", "rounds": self.rounds, "converged": self.converged,
                "scope": "SDK binding with Unity reference profile; Unity Editor "
                         "execution unverified",
                "unresolved_namespaces": list(self.unresolved),
                "unverified": list(self.unverified),
                "unattributed": list(self.unattributed)}


def _script_units(checker: Any, schema: Any, start: int) -> list[_Unit]:
    """One unit per custom script Step 6 will ship, fragments verbatim."""
    project = checker._shipped_scripts(schema)
    units = []
    for offset, script in enumerate(s for s in project.scripts
                                    if getattr(s, "type", "") == "custom"):
        unit = _Unit(index=start + offset, key=("script", str(script.name), "", ""),
                     pipeline=None, schema=script, scope="script",
                     fragments=_fragments(script, {}))
        if unit.fragments:
            units.append(unit)
    return units


def _sites(unit: _Unit) -> dict[str, str]:
    """channel -> compiled logical path of the file that channel renders into."""
    if unit.scope == "script":
        path = f"scripts/{unit.key[1]}.cs"
        return {channel: path for channel in CHANNELS}
    return {channel: path.removeprefix("probe/")
            for channel, (path, _text) in unit.host_files.items()}


def _plan_of(units: Sequence[_Unit], *, status: str, unverified: Sequence[str],
             binding: Mapping[str, Any] | None) -> RejectionPlan:
    order = {channel: i for i, channel in enumerate(CHANNELS)}
    rejections = [f.rejection
                  for unit in units          # already in subsystem order
                  for f in sorted(unit.fragments,
                                  key=lambda f: (order[f.channel], f.index))
                  if f.rejection is not None]
    return RejectionPlan(rejections, status=status, unverified=unverified, binding=binding)


def _compile(binding: _Binding, plan: RejectionPlan) -> Any:
    """Every authored micro and Assets/Scripts file as it ships under `plan`."""
    from .unity_component_api import render_authored_sources
    binding.composer.authored_rejections = plan
    authored, _selection = render_authored_sources(binding.composer, binding.subsystems)
    binding.checker.rejections = plan.record()
    probe = "".join(f"using {name};\n" for name in sorted(_KNOWN_NAMESPACES))
    return binding.checker.project_scripts(authored, extra={_NAMESPACE_PROBE: probe})


def _attribute(binding: _Binding, check: Any, units: Sequence[_Unit]) -> int:
    """Rule 4: reject each fragment the compilation proves does not bind."""
    from .unity_component_check import check_candidate
    if binding.baseline is None:
        baseline = check_candidate(binding.component_api, {}, references=binding.references)
        binding.baseline = Counter((str(d.get("path") or ""), str(d.get("code") or ""),
                                    str(d.get("message") or "")) for d in baseline.errors)
    remaining = Counter(binding.baseline)
    sources = check.sources
    errors: dict[str, list[dict]] = {}
    for diagnostic in check.errors:
        errors.setdefault(str(diagnostic.get("path") or ""), []).append(diagnostic)
    unresolved = _unresolved_namespaces(check.errors)
    binding.unresolved = sorted(unresolved)
    binding.unverified, binding.unattributed = [], []
    rejected = 0
    for unit in units:
        sites = _sites(unit)
        by_path: dict[str, list[_Fragment]] = {}
        for fragment in unit.live():
            fragment.site, fragment.span = "", None
            path = sites.get(fragment.channel, "")
            if fragment.channel == USING_CHANNEL or path not in sources:
                continue
            fragment.site = path
            by_path.setdefault(path, []).append(fragment)
        for path, fragments in sorted(by_path.items()):
            text = sources[path]
            lines = _lines(text)
            numbered = _numbered(text)
            counts = Counter(stripped for _no, stripped in numbered)
            patterns = {id(f): _pattern(f) for f in fragments}
            for fragment in fragments:
                fragment.span = _locate(numbered, *patterns[id(fragment)])
            imports = set(_TEMPLATE_USING_RE.findall(text))
            proven: dict[int, list[dict]] = {}
            for diagnostic in errors.get(path, []):
                using = _USING_LINE_RE.match(
                    str((diagnostic.get("callsite") or {}).get("line_text") or ""))
                if using and using.group(1) in unresolved:
                    continue      # the package gap itself, named once in `unresolved`
                line = _diagnostic_line(diagnostic, lines)
                owner = next((f for f in fragments if f.span is not None and line
                              and f.span[0] <= line <= f.span[1]), None)
                if owner is None and line:
                    # A fragment Step 6 normalized no longer matches line for
                    # line; its unchanged lines still belong to it alone.
                    stripped = lines[line - 1].strip()
                    inside = any(f.span is not None and f.span[0] <= line <= f.span[1]
                                 for f in fragments)
                    if not inside and counts[stripped] == 1 and re.search(r"[A-Za-z_]", stripped):
                        owners = [f for f in fragments if f.span is None and any(
                            (_suffix_hit(stripped, p) if patterns[id(f)][1] else stripped == p)
                            for p in patterns[id(f)][0])]
                        owner = owners[0] if len(owners) == 1 else None
                if owner is None:
                    key = (path, str(diagnostic.get("code") or ""),
                           str(diagnostic.get("message") or ""))
                    if unit.scope == "micro" and remaining[key] > 0:
                        remaining[key] -= 1          # a template error the baseline has too
                        continue
                    binding.unattributed.append(_record_row(diagnostic))
                    continue
                why = _package_explanation(diagnostic, imports, unresolved,
                                           binding.runtime_types)
                if why:
                    binding.unverified.append(_record_row(
                        diagnostic, fragment=_where(unit, owner), why=why))
                    continue
                proven.setdefault(id(owner), []).append(diagnostic)
            for fragment in fragments:
                found = proven.get(id(fragment))
                if not found:
                    continue
                first = found[0]
                line_text = _clip(str((first.get("callsite") or {}).get("line_text") or ""))
                more = f" (+{len(found) - 1} more)" if len(found) > 1 else ""
                unit.reject(fragment, "binding_error",
                            f"does not bind against the Unity reference profile: "
                            f"{first.get('code')}: {first.get('message')}"
                            + (f" — `{line_text}`" if line_text else "") + more)
                rejected += 1
    return rejected


def _script_hosts(binding: _Binding, check: Any, units: Sequence[_Unit]) -> None:
    """Template members of each custom script, for the rule-3 cascade.

    Roslyn reads the shipped file; a member declared inside a located
    fragment span is authored, every other member is the template's.
    """
    wanted = {f"scripts/{u.key[1]}.cs": u for u in units if u.scope == "script"
              and any(f.rejection is not None and f.channel in _MEMBER_CHANNELS
                      for f in u.fragments)}
    sources = {path: check.sources[path] for path in wanted if path in check.sources}
    if not sources:
        return
    types = extract_declarations(sources)["types"]
    for path, unit in wanted.items():
        spans = [f.span for f in unit.fragments if f.span is not None]
        host = next((t for t in types if t.get("name") == unit.key[1]
                     and (t.get("location") or {}).get("path") == path), None)
        if host is None:
            continue
        members = [m for m in host.get("members", []) if not any(
            start <= int((m.get("location") or {}).get("line") or 0) <= end
            for start, end in spans)]
        unit.hosts = {FIELD_CHANNEL: {"name": unit.key[1], "members": members, "nested": [
            str(t.get("name")) for t in types if t.get("containing_type") == host.get("id")]}}


def _binding_rounds(binding: _Binding, units: list[_Unit], *, status: str,
                    unverified: Sequence[str]) -> None:
    """Compile, reject what does not bind, cascade, and repeat until stable."""
    binding.runtime_types = _runtime_type_names(binding.template_dir)
    for round_no in range(1, BINDING_ROUNDS + 1):
        binding.rounds = round_no
        plan = _plan_of(units, status=status, unverified=unverified, binding=None)
        check = _compile(binding, plan)
        if not _attribute(binding, check, units):
            binding.converged = True
            return
        _script_hosts(binding, check, units)
        for unit in units:
            _reject_orphaned_references(unit)
        binding.converged = False


# ── custom-script rejections at Step 6 ────────────────────────────────────────

def apply_recorded_script_rejections(schema: Any) -> list[str]:
    """Drop the custom-script fragments the persisted record rejected.

    Step 6's `prepare_scripts` calls this before any normalizer, so a custom
    script renders without the fragments `final_component_record` proved
    unable to compile. The record is `schema.meta["component_api_final"]
    ["authored_rejections"]`; its `original` text is the content key, so the
    match is exact and nothing is rewritten. Returns one message per recorded
    rejection that matched no fragment (nothing is dropped for it).
    """
    meta = getattr(schema, "meta", None) or {}
    record = ((meta.get("component_api_final") or {}).get("authored_rejections") or {})
    rows = [row for row in record.get("rejections") or [] if row.get("script")]
    if not rows:
        return []
    wanted = {(str(row["script"]), str(row["channel"]), canonical_json(row["original"]),
               int(row.get("occurrence") or 0)): row for row in rows}
    found: set[tuple[str, str, str, int]] = set()
    for script in getattr(schema, "scripts", None) or []:
        if getattr(script, "type", "") != "custom":
            continue
        for channel in CHANNELS:
            value = getattr(script, channel, None)
            if isinstance(value, list):
                kept, seen = [], Counter[str]()
                for item in value:
                    content = fragment_content(item)
                    key = (str(script.name), channel, content, seen[content])
                    seen[content] += 1
                    if key in wanted:
                        found.add(key)
                    else:
                        kept.append(item)
                if len(kept) != len(value):
                    setattr(script, channel, kept)
            elif isinstance(value, str) and value:
                key = (str(script.name), channel, fragment_content(value), 0)
                if key in wanted:
                    found.add(key)
                    setattr(script, channel, "")
    return [f"[authored.reject] recorded rejection of script/{row['script']} "
            f"{row['channel']}[{row.get('index')}] matched no fragment (already removed, "
            "or rewritten after Step 5) — nothing dropped for it"
            for key, row in wanted.items() if key not in found]


def unjudged_script_usings(schema: Any) -> list[str]:
    """Name each custom-script `using` outside the known set that ships unjudged.

    Step 6 never drops a custom script's usings by allowlist; rule 1 judges
    them in `final_component_record`, which records its verdict, or names
    what it could not judge, under `meta.component_api_final
    .authored_rejections`. A schema without that record (built without
    compose, or saved before it existed) had no judge, so `generate()`
    reports each such namespace here and the Unity Editor gate judges it.
    """
    meta = getattr(schema, "meta", None) or {}
    if (meta.get("component_api_final") or {}).get("authored_rejections") is not None:
        return []
    return [f"[authored.reject] script/{script.name} ships `using {name};` unjudged: it is "
            "outside the known namespace set and no authored-rejection record exists "
            "(rule 1 runs in compose's final_component_record against the Unity reference "
            "profile), so the Unity Editor gate judges it"
            for script in getattr(schema, "scripts", None) or []
            if getattr(script, "type", "") == "custom"
            for name in (using_namespace(raw) for raw in script.extra_usings or [])
            if name and name not in _KNOWN_NAMESPACES]


# ── entry point ───────────────────────────────────────────────────────────────

def screen_authored_fragments(composer: Any, subsystems: Sequence[Any], *,
                              schema: Any = None, component_api: Any = None,
                              references: Sequence[Any] = (),
                              binding_check: bool = False) -> RejectionPlan:
    """Decide, bind and return the rejection plan for `subsystems`.

    Never raises for a missing toolchain: what cannot be proven is kept and
    named in the record, never rejected. Rules 2 and 3 need the pinned SDK.
    Rule 1 also needs the fragment-free `component_api` and the Unity
    reference profile (`references`). With `binding_check` and `schema`,
    rule 1 covers the custom scripts' usings too, and names them when the
    profile is missing. With `binding_check`, rule 4 runs over the composed
    micros and, given `schema`, its custom scripts; without its inputs it is
    recorded as not run.
    The plan is bound to `composer.authored_rejections`, which
    `MicroComposer._resolve` applies.
    """
    subs = list(subsystems)
    composer.authored_rejections = None        # judge the verbatim restore
    units: list[_Unit] = []
    for index, sub in enumerate(subs):
        structural: dict[str, list] = {}
        pipeline, resolved, variant, _class_name, _guid = composer._resolve(
            sub, structural=structural)
        unit = _Unit(index=index, key=subsystem_key(sub, variant),
                     pipeline=pipeline, schema=resolved,
                     fragments=_fragments(resolved, structural))
        for items in structural.values():
            unit.structural_names |= _channel_names(items)
        if unit.fragments:
            units.append(unit)
    status, unverified = "applied", []
    binding_record: dict[str, Any] = {"status": "not_run"}
    # Rule 5 first: it is structural, needs no toolchain, and the rule-3
    # cascade below must see what it rejected.
    for unit in units:
        _reject_empty_messages(unit)
    code_units = [u for u in units if any(f.channel != USING_CHANNEL for f in u.fragments)]
    try:
        if code_units:
            _locate_hosts(composer, subs, code_units)
            _check_fragments(code_units)
    except ComponentApiError as exc:
        status = "partial"
        unverified.append(
            f"authored fragment parse and member-collision checks unavailable "
            f"({exc}); left to the Unity Editor gate")
    else:
        for unit in code_units:
            _reject_duplicates(unit)
            _reject_orphaned_references(unit)
    script_units: list[_Unit] = []
    binding: _Binding | None = None
    if binding_check and schema is not None:
        # Built even without the profile rule 4 needs: Step 6 no longer drops a
        # custom script's usings by allowlist, so rule 1 is their only judge,
        # and without the profile its note is what names them.
        from .unity_authored_check import AuthoredSourceChecker
        template_dir = str(((getattr(composer, "_cfg", None) or {}).get("unity_pipeline")
                            or {}).get("unity_template_dir") or "templates/unity")
        checker = AuthoredSourceChecker(
            composer=composer, subsystems=subs, component_api=component_api,
            references=tuple(references), schema=schema, template_dir=template_dir)
        try:
            script_units = _script_units(checker, schema, len(subs))
        except Exception as exc:  # noqa: BLE001 - recorded, never silent
            status = "partial"
            binding_record = {"status": "unavailable",
                              "error": f"{type(exc).__name__}: {exc}"}
            unverified.append(f"custom scripts could not be screened "
                              f"({type(exc).__name__}: {exc}); left to the Unity Editor gate")
        else:
            if component_api is not None and references:
                binding = _Binding(composer=composer, subsystems=subs, schema=schema,
                                   component_api=component_api,
                                   references=tuple(references),
                                   template_dir=template_dir, checker=checker)
        for unit in script_units:
            _reject_empty_messages(unit)
        units.extend(script_units)
    lookups_dir = str(((getattr(composer, "_cfg", None) or {}).get("unity_pipeline")
                       or {}).get("lookups_dir") or "lookups")
    _reject_retired_usings(units, retired_package_namespaces(schema, lookups_dir))
    unverified.extend(_reject_invalid_usings(units, component_api, references))
    if binding_check and binding_record.get("status") != "unavailable":
        reason = ("the parse and member-collision checks did not run" if status != "applied"
                  else "the final selected component contract is unavailable"
                  if component_api is None
                  else "no Unity reference profile resolved" if not references
                  else "no project schema, so Assets/Scripts and GameContext cannot join "
                       "the compilation" if schema is None else "")
        if reason:
            binding_record = {"status": "not_run", "reason": reason}
            unverified.append(f"authored binding check (rule 4) not run: {reason}; binding "
                              "errors are left for the Unity Editor gate")
        elif binding is not None:
            try:
                _binding_rounds(binding, units, status=status, unverified=unverified)
            except Exception as exc:  # noqa: BLE001 - recorded, never silent
                # Rejections an earlier round already proved stay rejected.
                status = "partial"
                error = f"{type(exc).__name__}: {exc}"
                binding_record = {"status": "unavailable", "error": error}
                unverified.append(f"authored binding check (rule 4) unavailable ({error}); "
                                  "binding errors are left for the Unity Editor gate")
            else:
                binding_record = binding.record()
    plan = _plan_of(units, status=status, unverified=unverified, binding=binding_record)
    for rejection in plan.rejections:
        kind, name, _target, _variant = rejection.subsystem
        owner = f"script/{name}" if rejection.scope == "script" else f"{kind}/{name or kind}"
        where = f"{owner} {rejection.channel}[{rejection.index}]"
        member = f" {rejection.member}" if rejection.member else ""
        console.print(f"  [red]ABSTAIN[/]  [authored.reject] {escape(where)}{escape(member)}: "
                      f"{escape(rejection.detail)} — not rendered; original kept in "
                      "meta.component_api_final.authored_rejections")
    composer.authored_rejections = plan
    return plan
