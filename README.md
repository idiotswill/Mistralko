# Mistralko

Milestone 1: **One Fight, Start to Finish** — a text-based tabletop combat prototype.

One player character (Ada) vs two skeletons. A deterministic rules engine and SQLite
game state, with a Mistral-powered Dungeon Master that interprets player actions,
calls rules tools, and narrates the outcome. Pure Python 3.12 stdlib — no dependencies.

## Architecture

- `mistralko/state.py` — SQLite-backed game state: characters, monsters, combat, turns
- `mistralko/rules.py` — deterministic rules engine: initiative rolls and turn order,
  dice, attacks, damage, movement, opportunity attacks, items, victory/defeat
- `mistralko/tools.py` — tool schemas exposed to the LLM + dispatch
- `mistralko/llm.py` — Mistral API client (45s timeout, one retry) + `ScriptedLLM` for tests
- `mistralko/dm.py` — DM turn loop: interpret → tools → engine → narrate.
  Failed turns are marked and excluded from history; stale running turns auto-release
- `mistralko/server.py` — loopback HTTP API on `127.0.0.1:8000`
- `mistralko/evals.py` — offline eval suite with scripted model responses

State changes happen ONLY through rules-engine tool calls. The LLM never mutates
state in narration; engine refusals are fed back to the narrator so it can explain
them instead of retconning around them.

## Run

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

## M1 scope

In: one combat encounter, text input/output, SQLite persistence, failure handling.
Out: voice, multiple players, long-term campaign memory, full D&D 5e rules.
