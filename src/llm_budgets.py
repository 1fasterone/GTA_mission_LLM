"""Per-call completion budgets for the Pipeline LLM's structured calls.

`lm_studio.max_tokens` in config.yaml (88,000 today) is the client-wide
default: a `chat()` that passes no `max_tokens` inherits it. That is no ceiling
worth the name. 88,000 is above LM Studio's loaded context (47,360, see
`lms ps`), so a runaway reply stops only at the context wall.

Three live runaways set the caps here:

- 2026-11-14, Step 3.5: one NPC-dialog call (12 lines, about 700 tokens when
  healthy) generated about 76,000 tokens over 53 minutes at temperature 0
  before it was stopped by hand. The micro-code path learned the same lesson
  earlier (1h54m burned on one subsystem), which is why it already had a cap.
- 2026-11-17, Step 3: the Unity schema fill of neon E2E run 03 looped for 21
  minutes before it was killed by hand. It wrote 118 KB and 235 `scripts`
  entries. 193 of them repeated earlier entries, almost all from a cycle of 9
  `...Manager` scripts, and the reply never reached `missions`.
- 2026-11-18, Step 3: the Unity schema fill of neon E2E wave 2 run 03 ran past
  25,000 tokens in 23 minutes under the first cap of 30,000 and was stopped by
  hand. The Unity fill cap is now 15,000.

Every structured call takes its `max_tokens` from here, so the caps live in
one place. A `Budget` is a fixed overhead plus a per-item allowance times the
item count the caller asks for, clamped to [floor, ceiling]. The sizes are
roughly 3-6x the completions measured in the LM Studio server logs (none of
the measured replies was cut off), so a healthy reply is never truncated and a
degenerate one fails within a bounded time instead of running to the context
wall. The Unity Step 3 fill is an exception, by the user's choice: its cap is
only 1.31x its largest measured healthy fill (see `UNITY_FILL`).

A reply the server cut off at its cap (`finish_reason == "length"`) is never
parsed as complete. `capped_chat` logs it loudly and returns None, and each
Step 3.5 caller already treats None/empty as "this attempt failed". The three
Step 3 schema fills (Unity, GTA5 mission, micro) each have a `FillBudget` and
raise `ReplyTruncatedError` instead, so the cut-off reply is a failed attempt
that never reaches `extract_json`'s bracket-closing repair. That repair is not
hypothetical: a GTA5 fill and an NPC-dialog micro fill cut off in July 2026
both validate as schemas with whole sections missing.

Not every cut-off is the cap's doing. When prompt plus completion fills the
model's loaded context first, LM Studio reports `finish_reason == "length"`
too, with fewer completion tokens than the cap. `context_wall` tells the two
apart from the reply's own usage, and the error then names the loaded context
and the size to load instead of blaming the cap or calling it a runaway.
Only LM Studio's cut-offs were measured to mean that, so another backend's
reply keeps the cap wording (see `CONTEXT_WALL_BACKENDS`).

The Step 2 concept is the one call per pipeline that reasons, so a reasoning
loop there also ran to the context wall. The Unity, GTA5 and micro concepts
each have a `ConceptBudget`, and a concept cut off at its cap raises
`ReplyTruncatedError` too: a brief that stops mid-sentence, or one left empty
because the cap landed inside the reasoning, is never filled as if it were
whole.

Budgets bound generation length only. They never change what a healthy reply
says, so Step 2/3/3.5 output and the deterministic Steps 4-7 are unaffected.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Budget:
    """`overhead + per_item * items`, clamped to `[floor, ceiling]`."""

    overhead: int
    per_item: int
    floor: int
    ceiling: int

    def tokens(self, items: int) -> int:
        count = max(int(items or 0), 0)
        return max(self.floor, min(self.ceiling, self.overhead + self.per_item * count))


# Measured completion tokens (median / max at the usual count) -> budget there.
# NPC dialog, 12 lines: 702 / 784 -> 2,320.
DIALOG_LINES = Budget(overhead=400, per_item=160, floor=1200, ceiling=6000)
# Diegetic audio cues, 10 cues: 315 / 389 -> 1,300.
AUDIO_CUES = Budget(overhead=300, per_item=100, floor=800, ceiling=4000)
# One SA3 prompt sentence per cue (no live samples yet; sized like a cue).
AUDIO_PROMPTS = Budget(overhead=300, per_item=120, floor=800, ceiling=6000)
# Concept Sketchfab collection, 12 briefs: 194 / 217 -> 1,260.
MODEL_BRIEFS = Budget(overhead=300, per_item=80, floor=800, ceiling=4000)
# Per-entity Sketchfab queries, ~15-20 entities: 228 / 274 -> 1,200-1,500.
ENTITY_QUERIES = Budget(overhead=300, per_item=60, floor=800, ceiling=6000)

# Vision candidate pick, {"pick": n, "reason": "..."}: 39 / 48.
VISION_PICK_TOKENS = 600
# Micro-code / custom-script C# bodies (src/unity_micro_code.py): a JSON of a few
# fields and methods. Unchanged from that module's original cap.
MICRO_CODE_TOKENS = 6000

# `extract_dialog_lines(count=0)` asks for the system prompt's default 3-6 lines.
DIALOG_DEFAULT_LINES = 6


@dataclass(frozen=True)
class ContextWall:
    """A cut-off reply that the model's loaded context stopped, not its cap.

    `prompt` and `completion` are the reply's own `usage` counts. Their sum is
    the context the model was loaded with.
    """

    prompt: int
    completion: int

    @property
    def total(self) -> int:
        return self.prompt + self.completion


class ReplyTruncatedError(ValueError):
    """The server cut a reply off (`finish_reason == "length"`).

    Usually at the call's cap. With `wall`, at the model's loaded context
    instead, before the cap was reached. A `ValueError`, so a caller's
    existing "this attempt failed" handling catches it, and that caller
    retries. The reply is never parsed or repaired. A cut-off reply that
    `extract_json` bracket-closes can still validate as a schema with whole
    sections missing.
    """

    def __init__(self, purpose: str, max_tokens: int, chars: int, remedy: str,
                 *, wall: Optional[ContextWall] = None):
        self.purpose = purpose
        self.max_tokens = max_tokens
        self.chars = chars
        self.wall = wall
        if wall is None:
            where = f"at its {max_tokens:,}-token cap"
        else:
            where = (f"by the model's {wall.total:,}-token loaded context at "
                     f"{wall.completion:,} tokens, below its {max_tokens:,}-token cap")
        super().__init__(
            f"{purpose} reply cut off {where} (finish_reason=length) after "
            f"{chars:,} chars; discarded unparsed. {remedy}"
        )


def _positive_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def usage_count(value: Any) -> Optional[int]:
    """A usage count, or None when the backend reported none (or a test double)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


# A cap cut and a context-wall cut both report finish_reason=length. Only the
# usage tells them apart. Measured over every LM Studio server log to
# 2026-11-29 (284 replies cut off): a cap cut reports completion_tokens exactly
# equal to its cap (8,192 alone, 144 times). 35 replies instead stopped at one
# of four recurring prompt-plus-completion totals, each with a different
# completion count: 11,008 (x7), 13,056 (x14), 17,152 (x6) and 32,768 (x8).
# Those totals are the context the model was loaded with that day. The six
# 17,152 cuts of 2026-11-26 were Unity fills of 7,753-7,957 tokens, healthy
# sizes, reported as "cut off at its cap" until this check.
#
# That evidence is LM Studio's alone, so only an LM Studio reply is read this
# way. On OpenRouter a provider's own output limit (`max_completion_tokens`
# in its model metadata) can stop a reply below the max_tokens sent, and
# Ollama's behavior at its context (num_ctx) is unmeasured here. For those
# backends a reply below its cap proves nothing about the context, so it
# keeps the cap wording.
CONTEXT_WALL_BACKENDS = frozenset({"lm_studio"})


def context_wall_of(prompt_tokens: Any, completion_tokens: Any, max_tokens: Any,
                    *, backend: Any) -> Optional[ContextWall]:
    """The context wall a cut-off reply hit, or None when that is not proven.

    On a backend in `CONTEXT_WALL_BACKENDS`, the reply stopped at the loaded
    context when it wrote fewer tokens than its cap. Nothing about the context
    size is guessed: another backend, or a missing or non-integer count (a
    backend that reports no usage), returns None, and the caller keeps the cap
    wording.
    """
    if backend not in CONTEXT_WALL_BACKENDS:
        return None
    prompt = _positive_int(prompt_tokens)
    completion = usage_count(completion_tokens)
    cap = _positive_int(max_tokens)
    if prompt is None or completion is None or cap is None or completion >= cap:
        return None
    return ContextWall(prompt=prompt, completion=completion)


def context_wall(llm: Any, max_tokens: int) -> Optional[ContextWall]:
    """`context_wall_of` for the client's last reply, if it was cut off."""
    if not reply_truncated(llm):
        return None
    return context_wall_of(getattr(llm, "last_prompt_tokens", None),
                           getattr(llm, "last_completion_tokens", None),
                           max_tokens,
                           backend=getattr(llm, "backend", None))


def context_wall_remedy(wall: ContextWall, max_tokens: int) -> str:
    """How to give a reply that hit `wall` room to reach its cap."""
    need = wall.prompt + max_tokens
    return (
        f"The cap did not stop this reply: its prompt ({wall.prompt:,} tokens) "
        f"plus completion ({wall.completion:,}) filled the {wall.total:,}-token "
        f"context the model was loaded with. Load the model with a context "
        f"length of at least {need:,} (this prompt plus the cap): LM Studio's "
        f"Context Length setting, or `lms load <model> --context-length "
        f"{need}`. Changing max_tokens does not help."
    )


def _raise_configured_cap(tokens: int) -> str:
    """How to raise the configured cap to `tokens`, whichever backend is active.

    The client's max_tokens comes from `active_chat_cfg` (src/backends.py):
    the selected backend's own block when `lm_studio.backend` is ollama or
    openrouter and that block sets `max_tokens`, `lm_studio.max_tokens`
    otherwise. Naming only `lm_studio.max_tokens` would send an Ollama or
    OpenRouter user to a key that the override keeps ignoring.
    """
    return (
        f"Raise lm_studio.max_tokens to {tokens:,}. When lm_studio.backend is "
        f"ollama or openrouter and that block sets its own max_tokens, that "
        f"value wins: raise ollama.max_tokens or openrouter.max_tokens instead."
    )


@dataclass(frozen=True)
class _CallBudget:
    """One Pipeline LLM call's completion cap, sized from its healthy replies.

    `purpose` names the call in a `ReplyTruncatedError`. `healthy_max` is the
    largest completion measured for the call in the LM Studio server logs.
    `tokens` is the cap sized from it.
    """

    purpose: str
    tokens: int
    healthy_max: int

    def cap(self, *, configured: Any = None, extra: tuple[int, ...] = ()) -> int:
        """The call's `max_tokens`: the smallest cap that applies.

        `tokens` always applies, and so does each value in `extra` (the visual
        compile's own fill cap). `configured` is the client-wide max_tokens
        (`lm_studio.max_tokens`, or the selected backend's own, see
        `_raise_configured_cap`), so a config that asks for less keeps it. A
        measured budget lowers the client default and never raises it. A
        `configured` value that is not a positive int (absent, or a test
        double's attribute) adds no cap.
        """
        caps = [self.tokens, *extra]
        client_cap = _positive_int(configured)
        if client_cap is not None:
            caps.append(client_cap)
        return min(caps)

    def _context_wall_error(self, max_tokens: int, chars: int,
                            wall: ContextWall) -> ReplyTruncatedError:
        """The error for this call's reply stopped by the loaded context.

        The cap never fired, so neither the config remedy nor the runaway
        remedy applies, and the reply's length says nothing about a loop.
        """
        return ReplyTruncatedError(self.purpose, max_tokens, chars,
                                   context_wall_remedy(wall, max_tokens), wall=wall)


@dataclass(frozen=True)
class FillBudget(_CallBudget):
    """One Step 3 schema fill's completion cap, sized from its healthy fills.

    `healthy_max` is the largest completion measured for this fill with
    reasoning off. For the GTA5 and micro fills `tokens` is about 3x that, so
    a healthy fill is never cut and a runaway stops below the context wall.
    The Unity fill's is 1.31x, the user's choice, so a runaway stops sooner
    (see `UNITY_FILL`).

    `large_fill_hint`, when set, says how to tell a large healthy fill from a
    runaway. The runaway remedy appends it. Only a cap that sits close to its
    healthy max needs one, so only the Unity fill sets it. The GTA5 and micro
    fills keep their 3x headroom, so theirs is empty.
    """

    large_fill_hint: str = ""

    def truncated(self, max_tokens: int, chars: int, *,
                  wall: Optional[ContextWall] = None) -> ReplyTruncatedError:
        """The error for this fill's reply cut off at `max_tokens`.

        With `wall` (see `context_wall`), the loaded context stopped the reply
        before the cap, and the remedy is a larger context. Otherwise the
        remedy depends on where the cap came from. A cap below the
        measured budget came from the config, and the remedy is to raise the
        config to the budget, which the fill never exceeds. At the budget, the
        reply was longer than any healthy fill measured: about three times
        longer for the GTA5 and micro fills, 1.31x for the Unity fill. That is
        most likely a runaway, or a model that ignored `reasoning_effort=none`
        and spent the cap reasoning (both July 2026 cut-offs were that).
        Raising the cap helps neither. Where the cap sits close to the healthy
        max, `large_fill_hint` names the other possible cause.
        """
        if wall is not None:
            return self._context_wall_error(max_tokens, chars, wall)
        if max_tokens < self.tokens:
            remedy = (
                f"The cap came from the configured max_tokens, which is below "
                f"the measured budget of {self.tokens:,} for this fill (healthy "
                f"fills measure up to {self.healthy_max:,} tokens). "
                f"{_raise_configured_cap(self.tokens)} The fill never uses more "
                f"than that."
            )
        else:
            remedy = (
                f"Healthy fills measure at most {self.healthy_max:,} tokens, so "
                f"this is likely a runaway generation (usually a list repeating "
                f"itself). If the client also warned that the model ignored "
                f"reasoning_effort=none, the cap went on reasoning instead: "
                f"pick a model whose reasoning can be disabled. Raising the cap "
                f"only lengthens the loop. Re-run, or tighten the brief."
            )
            if self.large_fill_hint:
                remedy = f"{remedy} {self.large_fill_hint}"
        return ReplyTruncatedError(self.purpose, max_tokens, chars, remedy)


@dataclass(frozen=True)
class ConceptBudget(_CallBudget):
    """One Step 2 concept's completion cap, sized from its healthy concepts.

    The concept reasons (`thinking=True`), so most of each reply is reasoning.
    `healthy_max` is the largest completion measured for this concept,
    reasoning included. `tokens` is about 1.5x that and at least 2x the median.
    The fills get 3x, but qwen3.5-9b generates about 22 tok/s, so 3x of a
    concept would let a runaway run for a quarter of an hour.

    `skip_reasoning`, when set, names how to run this concept without
    reasoning (the Unity pipeline's `--no-think`). The runaway remedy offers
    it. The GTA5 and micro concepts always reason, so theirs is empty.
    """

    skip_reasoning: str = ""

    def truncated(self, max_tokens: int, chars: int, *,
                  wall: Optional[ContextWall] = None) -> ReplyTruncatedError:
        """The error for this concept's reply cut off at `max_tokens`.

        `chars` is 0 when the cut landed inside the reasoning and no brief was
        written. As with the fills, `wall` means the loaded context stopped
        the reply before the cap. Otherwise the remedy depends on where the
        cap came from. A cap below the measured budget came from the config:
        all eight GTA5 concepts ever cut off (2026-05) were cut by a config cap
        of 2,000 or 4,096, below what a healthy concept needs. At the budget,
        the reply outran every healthy concept measured, so it is a runaway, or
        a different model that reasons longer than the one the budget was
        sized for.
        """
        if wall is not None:
            return self._context_wall_error(max_tokens, chars, wall)
        if max_tokens < self.tokens:
            remedy = (
                f"The cap came from the configured max_tokens, which is below "
                f"the measured budget of {self.tokens:,} for this concept "
                f"(healthy concepts measure up to {self.healthy_max:,} tokens, "
                f"reasoning included). {_raise_configured_cap(self.tokens)} The "
                f"concept never uses more than that."
            )
        else:
            rerun = f"Re-run, or {self.skip_reasoning}." if self.skip_reasoning else "Re-run."
            remedy = (
                f"Healthy concepts measure at most {self.healthy_max:,} tokens, "
                f"reasoning included, so this is likely a runaway (usually "
                f"reasoning that loops). Raising the cap only lengthens the "
                f"loop. {rerun} A different model that reasons longer needs "
                f"this budget re-measured in src/llm_budgets.py."
            )
        return ReplyTruncatedError(self.purpose, max_tokens, chars, remedy)


# The three Step 3 schema fills. Measured in every LM Studio server log from
# 2025-07 to 2026-11-17 by one rule. Each "Generated prediction" is paired with
# its "Running chat completion". A reply counts for a fill by its top-level keys:
# Unity has project_name + render_pipeline, GTA5 has mission_name + steps, and a
# micro has variant. A reply counts as healthy when finish_reason is stop and it
# spent at most 1 reasoning token. Fills have sent reasoning_effort=none since
# #109 (2026-07-29). 100 fills reasoned anyway (66 Unity, 28 GTA5, 6 micro;
# median 3,388 reasoning tokens). All but one of them ran before #109, and the
# one after was qwopus3.5-9b-coder-exp, a model that ignores the setting. That
# is not what a fill costs today, so those fills are excluded. All models count.
#
# Unity (src/unity_pipeline.py), re-measured by the same rule over every log to
# 2026-11-29: n=350, median 3,746.5, max 11,418, largest prompt 11,484. To
# 2026-11-17 the rule gives n=330, median 3,666.5, max 10,661. The max is neon
# E2E wave 2 run 04 (2026-11-19), a large healthy fill with every list item
# distinct: 25 entities, 20 scripts, 8 scenes, 3 missions. The 16 fills of
# 2026-11-14 .. 2026-11-19 (qwen3.5-9b, 4.4-7.7 min each) give min 6,608,
# median 7,929, mean 8,139.
#
# 15,000 is the user's choice of 2026-11-19 ("Yes, 15,000"), 1.31x that max,
# made to bound how long a runaway can run. It is not the ~3x the other fills
# get. The first cap, 30,000, still let a runaway run 20-25 minutes before the
# colder retry: on 2026-11-18 neon E2E wave 2 run 03 passed 25,000 tokens in 23
# minutes and was stopped by hand. A cap of 12,000 was tried next, and run 04's
# healthy 11,418 came within 5% of it. At about 25 tokens/s a runaway now ends
# after about 10 minutes. The largest prompt plus the cap (26,484) fits the
# 47,360-token loaded context.
#
# The tradeoff: a healthy fill larger than 15,000 tokens is now cut off too. It
# fails that attempt loudly and the colder retry runs; it is never repaired
# into a schema. None of the 350 was that large, so `large_fill_hint` tells the
# two apart. 45 Unity fills were ever cut off. 39 were runaways. Some repeated
# whole entries. Others counted up names, for example `HealthContextManager11`,
# writing 155-178 `scripts` against a cap of 24. The other 6 (2026-11-26) hit
# no cap at all: each stopped at 7,753-7,957 completion tokens, where prompt
# plus completion reached exactly 17,152, a loaded context that day smaller
# than the 47,360 above.
UNITY_FILL = FillBudget(
    "Step 3 schema fill", tokens=15_000, healthy_max=11_418,
    large_fill_hint=(
        "The cap is only about 1.3x the largest healthy fill: if the raw "
        "response does not repeat, this was a large healthy fill, and a "
        "tighter brief is the remedy."
    ),
)
# GTA5 mission fill (src/pipeline.py): n=53, median 608, max 1,212, largest
# prompt 4,876. 3,600 is 2.97x the max. The two GTA5 fills ever cut off were
# reasoning, not mission: 7,708 of 8,192 tokens on 2026-07-12.
GTA5_FILL = FillBudget("GTA5 Step 3 mission fill", tokens=3_600, healthy_max=1_212)
# Micro fill (src/micro_pipeline.py, inherited by every Unity and GTA5 micro):
# n=142, median 373, max 1,481, largest prompt 2,402. 4,500 is 3.04x the max.
# The one micro fill ever cut off (NPC dialog, 2026-07-08) spent 7,866 of its
# 8,192 tokens reasoning.
MICRO_FILL = FillBudget("micro Step 3 fill", tokens=4_500, healthy_max=1_481)

# The three Step 2 concepts. Until these caps each passed no `max_tokens`, so
# it inherited lm_studio.max_tokens (88,000 in the E2E config) and a reasoning
# loop stopped only at the context wall.
#
# Unity concept (src/unity_pipeline.py): every Unity concept reply in the LM
# Studio server logs of 2026-10-04 .. 2026-11-19 (qwen3.5-9b, n=64, all
# finish_reason=stop): median 3,300 / max 8,302 completion tokens, reasoning
# included (reasoning is most of each reply). The largest prompt was 2,348
# tokens. 12,000 is 1.45x that max and 3.6x the median; at about 25 tok/s a
# runaway ends after roughly 8 minutes instead of running to the wall. Over
# every log, by the rule below, qwen3.5-9b's max is 9,238 (n=316): 1.30x.
UNITY_CONCEPT = ConceptBudget("Step 2 concept", tokens=12_000, healthy_max=8_302,
                              skip_reasoning="pass --no-think to skip Step 2 reasoning")
# The GTA5 and micro concepts. Measured in
# every LM Studio server log from 2025-07 to 2026-11-25 by one rule. A reply
# counts as a concept when it spent more than 1 reasoning token
# (`reasoning_effort=none` reports exactly 1) and answered in prose, not JSON
# or C#. It counts for a pipeline by the role the model restates in its
# reasoning: "GTA5 mission writer" (src/prompts.py), or "Senior Unity
# Engineer" / "Senior GTA5 ScriptHookVDotNet (SHVDN3) scripter"
# (src/micro/unity_base.py, src/micro/gta5_base.py). Healthy means
# finish_reason is stop. Sized for qwen3.5-9b, the configured model. The logs of
# 2026-10/11 alone hold no GTA5 concept and only 12 micro concepts, so the whole
# history is used.
#
# GTA5 mission concept (src/pipeline.py): n=60 (2026-05-14 .. 2026-09-13),
# median 4,299, max 6,389, largest prompt 948. 9,500 is 1.49x the max and 2.2x
# the median. At the 22.4 tok/s the server logged for a GTA5 concept on
# 2026-05-14, a runaway ends after about 7 minutes. The 8
# GTA5 concepts ever cut off were cut inside their reasoning by config caps of
# 2,000 and 4,096 (2026-05-14/15), while healthy concepts those two days ran
# to 5,211. A different model, qwythos-9b (n=8, 2026-09), once wrote 11,201.
GTA5_CONCEPT = ConceptBudget("GTA5 Step 2 mission concept", tokens=9_500, healthy_max=6_389)
# Micro concept (src/micro_pipeline.py, every standalone Unity and GTA5 micro):
# n=52 (2026-05-28 .. 2026-10-26), median 2,765.5, max 5,299, largest prompt
# 602.
# 8,000 is 1.51x the max and 2.9x the median, so a runaway ends after about 6
# minutes. No micro concept was ever cut off. phi-4-reasoning-plus (n=5,
# 2026-06) peaked at 2,503.
MICRO_CONCEPT = ConceptBudget("micro Step 2 concept", tokens=8_000, healthy_max=5_299)

# Names the Unity fill and its tests import.
SCHEMA_FILL_TOKENS = UNITY_FILL.tokens
SCHEMA_FILL_HEALTHY_MAX_TOKENS = UNITY_FILL.healthy_max
# The visual compile's own fill cap, older than SCHEMA_FILL_TOKENS. Its
# cardinality is closed, so it is never allowed to exceed this.
VISUAL_COMPILE_FILL_TOKENS = 32_000


def schema_fill_tokens(*, visual_compile: bool, configured: Any = None) -> int:
    """The Unity Step 3 fill's `max_tokens` (see `FillBudget.cap`)."""
    extra = (VISUAL_COMPILE_FILL_TOKENS,) if visual_compile else ()
    return UNITY_FILL.cap(configured=configured, extra=extra)


def schema_fill_truncated(max_tokens: int, chars: int, *,
                          wall: Optional[ContextWall] = None) -> ReplyTruncatedError:
    """The error for a Unity Step 3 fill reply cut off at `max_tokens`."""
    return UNITY_FILL.truncated(max_tokens, chars, wall=wall)


# Names the Unity concept and its tests import.
CONCEPT_TOKENS = UNITY_CONCEPT.tokens
CONCEPT_HEALTHY_MAX_TOKENS = UNITY_CONCEPT.healthy_max


def concept_tokens(*, configured: Any = None) -> int:
    """The Unity Step 2 concept's `max_tokens` (see `_CallBudget.cap`)."""
    return UNITY_CONCEPT.cap(configured=configured)


def concept_truncated(max_tokens: int, chars: int, *,
                      wall: Optional[ContextWall] = None) -> ReplyTruncatedError:
    """The error for a Unity Step 2 concept reply cut off at `max_tokens`.

    A cut-off concept is never handed to Step 3: a brief that stops
    mid-sentence, or one that is empty because the cut landed inside the
    reasoning, would be filled as if it were whole (see `ConceptBudget`).
    """
    return UNITY_CONCEPT.truncated(max_tokens, chars, wall=wall)


def reply_truncated(llm: Any) -> bool:
    """True when the client reports the last reply was cut off.

    At its max_tokens, or at the loaded context (see `context_wall`).
    """
    return getattr(llm, "last_finish_reason", None) == "length"


def capped_chat(llm: Any, *, purpose: str, max_tokens: int, **kwargs: Any) -> Optional[str]:
    """`llm.chat(..., max_tokens=max_tokens)`, or None when the reply was cut off.

    A cut-off reply is discarded loudly rather than handed to a parser that
    might salvage part of it. Exceptions from `llm.chat` propagate unchanged,
    so every caller keeps its own failure handling.
    """
    raw = llm.chat(max_tokens=max_tokens, **kwargs)
    if reply_truncated(llm):
        wall = context_wall(llm, max_tokens)
        if wall is not None:
            log.warning(
                "[llm.budget] %s: reply cut off by the model's %d-token loaded "
                "context at %d tokens, below its %d-token cap "
                "(finish_reason=length), and discarded, never parsed as "
                "complete. %s",
                purpose, wall.total, wall.completion, max_tokens,
                context_wall_remedy(wall, max_tokens),
            )
            return None
        log.warning(
            "[llm.budget] %s: reply cut off at its %d-token cap "
            "(finish_reason=length) and discarded, never parsed as complete. "
            "A healthy reply is several times smaller, so this is usually a "
            "runaway generation.",
            purpose, max_tokens,
        )
        return None
    return raw
