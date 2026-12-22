# Mistralko

Milestone 1: **One Fight, Start to Finish** — a text-based tabletop combat prototype.

One player character (Ada) vs two skeletons. A deterministic rules engine and SQLite
game state, with a Mistral-powered Dungeon Master that interprets player actions,
calls rules tools, and narrates the outcome. Pure Python 3.12 stdlib — no dependencies.

## Architecture

- `mistralko/state.py` — SQLite-backed game state: characters, monsters, combat, turns
- `mistralko/rules.py` — deterministic rules engine: initiative and turn order,
  action economy (action / bonus action / reaction / movement), advantage and
  disadvantage, saving throws, conditions (prone, poisoned, stunned), dice, attacks,
  damage, movement, opportunity attacks, items, victory/defeat
- `mistralko/srd_data.py` + `srd/` — D&D 5e SRD rules data (conditions, combat actions,
  mechanics) imported as JSON; see `srd/ATTRIBUTION.md` (CC BY 4.0, Wizards of the Coast)
- `mistralko/tools.py` — tool schemas exposed to the LLM + dispatch
- `mistralko/llm.py` — Mistral API client (45s timeout, one retry) + `ScriptedLLM` for tests
- `mistralko/dm.py` — DM turn loop: interpret → tools → engine → narrate.
  Failed turns are marked and excluded from history; stale running turns auto-release
- `mistralko/server.py` — loopback HTTP API on `127.0.0.1:8000`
- `mistralko/evals.py` — offline eval suite with scripted model responses

State changes happen ONLY through rules-engine tool calls. The LLM never mutates
state in narration; engine refusals are fed back to the narrator so it can explain
them instead of retconning around them.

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
opportunity attacks, unknown-room refusal, death being final, and inventory
persistence across turns.

## M2 scope

In: action economy, full combat action list (attack, offhand attack, cast a spell
(fireball subset), dash, disengage, dodge, help, hide, ready, use an object), movement,
advantage/disadvantage, saving throws, conditions, reaction-limited opportunity attacks,
initiative with individual monster turns (including pursuit), tactical narration with
agency hand-back. **Undeath mechanic:** when the PC would die, they rise with half
max HP and the Undead condition, but max HP is permanently reduced by 2; final defeat
only when max HP is nearly gone.

## M3 scope

In: connected map of locations with real exits, travel time (5 min per room move),
random encounters on the road (20% ambush chance spawning wolves/bandits/giant rats,
starting combat if needed), discovery of undiscovered rooms with gold loot (5–15 coins),
gold on characters, time and gold in the web UI. Pure Python 3.12 stdlib — no dependencies.

Out: voice, multiple players, long-term campaign memory, full D&D 5e rules and spell list.

**Save migration:** M2 changes the combat schema. Delete `mistralko.db` before starting
the server to begin a fresh encounter with the new rules.
