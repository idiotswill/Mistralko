# M4 Spec: "A Living World"

## Goal

Make exploration and roleplay as flexible as the existing combat system. The player
should be able to describe an action without first finding a matching combat tool,
and the DM should retain useful NPC and world facts across turns.

## In scope

1. **Generic attempts** — `attempt(description, ability, dc, advantage, auto_success)`
   resolves an ability check. The DM chooses the ability and DC, or marks a trivial
   action as an automatic success. Unknown action descriptions are not rejected.
   Natural 1 fails and natural 20 succeeds. In combat, an attempt uses the action;
   outside combat it does not use combat action economy.
2. **Exploration tools** — data-driven wrappers for `persuade` (Charisma DC 13),
   `intimidate` (Charisma DC 13), `deceive` (Charisma DC 13), `investigate`
   (Intelligence DC 12), and `perceive` (Wisdom DC 12). They share the same roll
   and validation path as `attempt`.
3. **World memory** — SQLite records for NPC dispositions, quests, and world flags.
   Exploration success can record a relevant NPC/flag fact. The DM can also use
   `remember` and `recall` tools. LLM context contains only records relevant to the
   current input, with recent records as a fallback; the web state can show recent
   records without sending the whole table to the model.
4. **Peaceful test start** — new games begin at `waystation`, a safe room with no
   monsters and no active combat. The existing map remains connected through it.
5. **Robustness** — all M1/M2/M3 behavior and deterministic RNG tests remain intact.
   Every player turn must call a rules tool; narration-only action replies are corrected
   and then fall back without inventing state. Narrators receive the current engine state
   after tools. `attempt` is check-only: off-map arrival, purchases, and rest require
   dedicated state-changing rules tools in a later rules milestone.

## Architecture changes

- `state.py` — `world_memory` table, memory insert/query/context methods, selective
  LLM snapshots, and recent memory in the web snapshot.
- `rules.py` — validated generic ability checks and exploration wrappers. Combat
  action economy is consumed only when combat is active.
- `tools.py` — schemas and validated dispatch for attempts, exploration, and memory.
- `dm.py` — exploration-aware turn flow, memory-aware system prompt, and fallback
  narration for check results.
- `server.py` — peaceful `waystation` setup and memory cleanup on New Game.
- `web/index.html` — recent world-memory display.

## Eval suite additions

- Generic attempt succeeds or fails from the rolled d20 outside combat.
- Exploration wrapper uses its configured ability and records a successful NPC
  interaction.
- Relevant world memory reaches the LLM while unrelated memory stays out of context.
- New games start at `waystation` with no monsters and no combat.

## Rollout

One consolidated update on the PR branch. Existing saves keep their current map and
characters; **New Game** creates the peaceful M4 start. Tests and evals run before
the branch is pushed.
