# Mistralko

Mistralko is a text-based tabletop adventure with a deterministic rules engine,
SQLite game state, and a Mistral-powered Dungeon Master. New games start at a peaceful
`waystation`; travel, exploration, roleplay, and combat are available from there.
Pure Python 3.12 stdlib — no dependencies.

## Project handoff

See [LOCAL_PROJECT_WRITEUP.md](LOCAL_PROJECT_WRITEUP.md) for the full goal,
implemented baseline, known limitations, and local Vibe Desktop setup and test steps.

## Architecture

- `mistralko/state.py` — SQLite-backed game state: characters, monsters, combat, turns,
  and persistent NPC/world memory with selective retrieval
- `mistralko/rules.py` — deterministic rules engine: initiative and turn order,
  action economy (action / bonus action / reaction / movement), advantage and
  disadvantage, saving throws, conditions (prone, poisoned, stunned), attacks,
  damage, movement, opportunity attacks, items, generic ability checks, exploration,
  and victory/defeat
- `mistralko/dice.py` — compatibility exports for chat dice parsing (implemented in
  `rules.py` so older updaters do not need a separate new-file download)
- `mistralko/srd_data.py` + `srd/` — legacy SRD 5.1 reference data plus the namespaced
  SRD 5.2.1 compatibility fallback; `srd_2024/` contains the versioned 2024 data pack.
  See `srd/ATTRIBUTION.md` and `srd_2024/ATTRIBUTION.md` (CC BY 4.0, Wizards of the Coast)
- `mistralko/tools.py` — tool schemas exposed to the LLM + dispatch for combat,
  generic attempts, exploration checks, and world-memory recall/recording
- `mistralko/llm.py` — Mistral API client (45s timeout, one retry) + `ScriptedLLM` for tests
- `mistralko/dm.py` — DM turn loop: interpret → tools → engine → narrate.
  Failed turns are marked and excluded from history; stale running turns auto-release
- `mistralko/server.py` — loopback HTTP API on `127.0.0.1:8000`
- `mistralko/evals.py` — offline eval suite with scripted model responses

State changes happen ONLY through rules-engine tool calls. Narration is checked for
unsupported state claims and falls back to engine-only results when necessary; engine
refusals are fed back to the narrator so it can explain them instead of retconning.

PC dice are physical. Type what you rolled in chat and label the result:
`face 17` or `just the dice 17` for a raw die, `total 20` or `17 (face + modifier)`
for a final total, `faces 4, 17` for advantage/disadvantage, and `damage face 6` for
damage. You can label the purpose with `attack`, `damage`, `initiative`, `check`, or
`death save`. For multiple requested rolls, `both nat 20` is also accepted. You can write
`19 raw / 19 total` for one roll with both representations, or `nat 20 attack roll, 6 dmg die`
for an attack and its damage. Supplying the requested dice resumes the pending action. NPC dice
remain engine-rolled.

## Play

1. Double-click `start.bat` (or a desktop shortcut to it). It asks for your Mistral
   API key once and saves it locally in `mistralko.key` (gitignored, never committed).
2. Your browser opens at <http://localhost:8000> — chat-style play with a live
   game-state panel and a **New Game** button.

## Updates

Click **Update App** in the app sidebar — it downloads the latest files from this
repository itself. Then restart Mistralko via the desktop icon and refresh the page.
No PowerShell needed after the initial setup.

## Run (API only)

```bash
export MISTRAL_API_KEY=...
python3 -m mistralko.server
```

```bash
curl localhost:8000/state
curl -X POST localhost:8000/turn -H 'Content-Type: application/json' \
  -d '{"input": "I attack the skeleton"}'
```

A failed LLM call returns HTTP 502 with `{error, turn_id, retry: true}` — resend the
input to retry; the failed turn stays out of the model's history.

## Test

```bash
python3 -m unittest discover -s tests -t .
python3 -m mistralko.evals
```

The eval suite covers: exact damage on hit, no damage on miss, flee provoking
opportunity attacks, unknown-room refusal, death saves, inventory persistence
across turns, generic attempts, exploration checks, and selective world memory.

## Phase 1: rules and characters

In: structured SRD 5.2.1 ability, proficiency, skill, class, equipment, currency, and
XP data; data-driven character sheets; ability checks, saving throws, contests, passive
checks, inventory trading, equipment statistics, and legacy-save migration. Existing
combat evals remain covered. Full class/spell/monster coverage, party knowledge, and
stateful campaign services remain later phases.

## M2 scope

In: action economy, full combat action list (attack, offhand attack, cast a spell
(fireball subset), dash, disengage, dodge, help, hide, ready, use an object), movement,
advantage/disadvantage, saving throws, conditions, reaction-limited opportunity attacks,
initiative with individual monster turns (including pursuit), tactical narration with
agency hand-back. **Death rules:** at 0 HP the PC is unconscious and makes death saving
throws at the start of their turn; three failures means death, three successes means stable,
and natural 1/20 have their normal death-save effects. There is no automatic undeath
transformation. Only **Wait** ends the player's turn and advances monsters.

## M3 scope

In: connected map of locations with real exits, travel time (5 min per room move),
random encounters on the road (20% ambush chance spawning wolves/bandits/giant rats,
starting combat if needed), discovery of undiscovered rooms with gold loot (5–15 coins),
gold on characters, time and gold in the web UI. Pure Python 3.12 stdlib — no dependencies.

Out: voice, multiple players, full D&D 5e rules and spell list.

## M4 scope

In: generic `attempt` ability checks for free-form player actions, exploration tools
(`persuade`, `intimidate`, `deceive`, `investigate`, `perceive`), persistent NPC
dispositions and world flags, selective memory retrieval, and a peaceful `waystation`
starting location with no monsters or active combat. In combat, attempts use an action;
outside combat they do not use combat action economy. Successful Perception checks return
known exits and visible creatures from the current room. Every turn requires a rules tool,
and narrators receive current engine state; `attempt` is check-only, so off-map arrival,
inn services, and rest need dedicated state-changing tools in a later rules milestone.

**Save migration:** existing saves keep their current progress. Use **New Game** after
updating to start at the peaceful M4 location.
