# Playable reset plan — game kits before atoms

Status: DRAFT for owner review (2026-12-11). Nothing here is implemented.

Owner decisions so far (2026-12-11):
- Decision 1 APPROVED: Kit 1 = Arena Action.
- Decision 2: the owner wrote 10 briefs and pasted them into chat labelled
  "Training Set", so they are the DEV set (`evals/playable/briefs/dev.json`,
  verbatim). A separate sealed held-out set is still to come; the engineer
  must not read it.
- Decision 3 APPROVED: R4/S6 and all atom work completely paused.
- Decision 4 APPROVED: a hosted model may be used (M3, and Step 3 if it wins).
  Provider/key come from config.yaml; the engineer never copies keys elsewhere.

## Why

After six months the pipeline emits Unity projects that compile and pass
structural checks, but do not resemble the brief and are not a game a person
would call playable. Evidence from the repo itself:

- `docs/PLAYABLE_GAME_GAP.md`: "the compiler composes mechanisms, never a
  game" — no step owns rules, progression or instructions.
- The TowerControl report scores `PLAYABILITY 93/100 PLAYABLE` with 22 checks
  not graded, no camera script and a script with no body.
- `evals/playability` replays schemas through Steps 4-6 only; `evals/intent`
  grades whether the brief's words were classified. Nothing grades what a
  human sees and does in Play Mode.
- The last ~80 commits are mostly R4 provider plumbing (Reload ... Dash),
  token caps and batch tooling. None changes what a player experiences.

Root cause: open-ended composition (LLM fills a schema -> generic templates
are glued together) with a "success" definition of *compiles + structurally
sane*. The fix is a product definition of playable plus a closed design space
in which that definition can be met.

## Principle

> The LLM chooses and names. The kit plays.

A **game kit** is a hand-verified, human-playable vertical slice for one
archetype: player, camera, laid-out world, opposition, rules, win/lose, HUD,
instructions. The Pipeline LLM (Steps 2-3.5) selects a kit and fills its
declared parameters (theme, names, counts, difficulty, asset choices from a
short per-role list). It never authors structure. Steps 4-7 stay
deterministic and LLM-free; the freeze boundary is unchanged.

A brief that matches no kit **abstains loudly** with the nearest kit and what
differs. It does not fall back to a generic composition.

## Definition of "playable" (the only success metric)

A build is PLAYABLE only if all hold in a real Play Mode capture:

| # | Criterion | How it is checked |
|---|---|---|
| 1 | Player avatar visible from a sensible camera at start | screenshot at t=0, vision-model + human |
| 2 | Player input moves/acts; camera follows without clipping | scripted input, position/frame deltas |
| 3 | Brief's named entities are recognisably present | screenshot + entity listing vs brief nouns |
| 4 | A stated objective exists and is shown to the player | HUD text capture |
| 5 | The objective can be completed by scripted play | playtest script reaches WIN |
| 6 | Failure state exists and triggers | playtest script reaches LOSE |
| 7 | Layout is structured (not a pile at origin) | spatial spread + overlap metrics |
| 8 | Zero console errors/exceptions during a 60 s run | Editor log |

The existing structural score is demoted to a diagnostic. Compile gate stays
as a precondition, not a result.

## Scope

### Kit 1 — Arena Action (build first)
Third-person walk, enemies that chase/attack, a weapon (projectile or melee),
pickups, wave/clear win condition, health loss condition. Chosen because the
existing controller, firing/melee/grenade/block/dodge/dash providers (R3-R4)
are exactly its action set — that work is reused, not discarded — and because
"arena shooter / dungeon crawler / rock-throw" cover many of the 30 intent
cases.

### Kits 2-4 (only after Kit 1 passes the gate)
2. Circuit racing (drive, track, laps, rivals) — existing course/path work.
3. 2D side platformer (collect, hazards, exit).
4. Free flight / swim course (rings or collectables, bounded volume).

Board/UI, VR, isometric RPG are out of scope until a kit exists for them.

## Freeze list (stop work, do not delete)

- R4/S6 remaining atoms (Grab and the 15 others). No new provider contracts.
- New atom vocabulary, new micros, new layout archetypes.
- Token-cap and batch tuning except to unblock a milestone.

Kept and used as foundations: compile gate, Roslyn checks, freeze boundary,
asset catalog + resolver, scene compiler, the R3/R4 providers, `unity-batch`.

## Milestones

### M0 — Measure honestly (1 week)
- Extend the existing Play Mode harness (`src/unity_playtest.py` smoke test
  with spawn-count expectations and render-health screenshot,
  `src/unity_mechanics_playtest.py`, `e2e-verify --playtest`; correction:
  PLAYABLE_GAME_GAP.md lists a playtest as missing but a smoke-level one
  exists). Add what it lacks: scripted input, screenshots at t=0 / t=10 s /
  end, console capture, WIN/LOSE reach.
- Score the 10 held-out briefs (below) on the *current* pipeline using the
  8 criteria. This is the baseline; expect near zero. Record it in
  `eval_runs/`.
- Exit: baseline numbers exist and a human has looked at the screenshots.

### M1 — Hand-build Kit 1 (2-3 weeks)
- Author the kit as a template set plus a manifest declaring: required roles
  (player, enemy, pickup, arena), parameter slots with ranges, per-role asset
  shortlist (5-10 vetted models each, correct scale/pivot), camera rig,
  rules (win/lose), HUD/instructions text slots.
- Produce one kit instance **with no LLM at all** from fixed parameters.
  A human plays it for 5 minutes. If this is not fun/coherent, stop and fix
  the kit — no pipeline work can rescue it.
- Exit: kit instance passes criteria 1-8 and the owner signs off by playing.

### M2 — Connect the LLM to the kit (1-2 weeks)
- Step 2 brief and Step 3 schema become: pick kit, fill manifest slots.
  Schema extensions stay sandboxed; no new free-form fields.
- Asset choice = ranked pick from the role's shortlist by brief nouns, with
  the brief's unmatched nouns reported (concept-fidelity ledger), never
  silently globbed.
- Run the 10 held-out briefs. Exit: >= 7/10 PLAYABLE by the 8 criteria,
  judged from screenshots and playtest logs, not the structural score.

### M3 — Model-size experiment (parallel with M2, 2 days)
Run Step 3 for the held-out briefs once with a strong hosted model and once
with qwen3.5-9b. If the gap is large, the local model is the ceiling and the
default should change; if small, the kit design is the lever.

### M4 — Kit 2, then 3, then 4
Repeat M1-M2 per kit. Each kit gets its own 10 held-out briefs. Only then
reopen atoms, as variations inside working kits.

## Held-out brief set (owner writes; sealed)

- 10 plain-English briefs for Kit 1, written by the owner, varying theme,
  setting and enemy type (e.g. "zombie cats in a junkyard", "robots in a
  neon parking garage").
- Stored under `evals/playable/briefs/` and never edited after the first run.
- Per CLAUDE.md eval discipline: any transformation of a brief before the
  pipeline sees it is declared in the run record and the PR. Engineers
  (including Claude) do not tune kits against these briefs; a separate dev
  set of 10 is used for iteration.

## Roles and rules unchanged

- Pipeline LLM: Steps 2-3.5 only, then frozen.
- Compiler Engineer: authors kits, tests and fixtures; never fills a schema.
- Fixes land in generators/templates, with a regression test and a
  regenerated project, as today.

## Risks

| Risk | Mitigation |
|---|---|
| Kits feel samey ("same game, new skins") | Parameter slots for mechanics (weapon, enemy behaviour, arena shape) not only theme; measure variety across the held-out set |
| Hand-built kit is expensive per archetype | Limit to four kits; reuse providers, camera and layout code |
| Vision-model grading is noisy | Combine with scripted playtest facts; human reviews every M2 run |
| Briefs outside the kits | Loud abstain with nearest kit; list is the product's honest scope |
| Sunk-cost pressure to resume atoms | Freeze list is explicit; reopen only after M2 gate |

## Decisions needed from the owner

1. Approve Kit 1 = Arena Action, or pick another first archetype.
2. Write the 10 held-out briefs (and a separate 10 dev briefs).
3. Confirm the freeze list, especially pausing R4/S6.
4. Allow a hosted model for the M3 experiment, and for Step 3 if it wins.
