# M3 Spec: "Travel & Exploration"

## Goal

Turn the single-room fight into a small explorable world: a connected map of locations,
travel that takes time, random encounters on the road, and discovery of new places
with loot. Attacks already start combat; travel can too.

## In scope

1. **Connected map** — rooms have exits; you can only move to connected rooms
   (legacy saves get a fully-connected fallback map)
2. **Travel time** — each room move advances game time by 5 minutes (start 09:00)
3. **Random encounters** — 20% chance (d20 ≤ 4) per room move: a wanderer
   (Wolf / Bandit / Giant Rat) appears in the destination room; if no combat is
   active, the ambush starts a new fight
4. **Discovery** — moving into an undiscovered room adds it to your known map and
   finds gold (5–15 coins)
5. **Gold** — characters carry gold (shown in state; used by M4 trade)
6. **Web UI** — show game time and gold in the sidebar
7. **All M1/M2 robustness preserved**

## Out of scope

- Trade/merchants (M4), dynamic NPCs/quests (M5), voice, multiplayer

## Architecture changes

- `state.py` — `gold` column on characters (with migration); meta: `room_graph`,
  `known_rooms`, `time`; `setup_map()` for the new map format (legacy `set_rooms`
  keeps working as a fully-connected fallback)
- `rules.py` — `move` validates connections, advances time, handles discovery and
  random encounters; wanderer spawn table
- `server.py` — encounter setup uses the M3 map
- `evals.py` — new travel scenarios; existing move evals gain encounter rolls
- `web/index.html` — time and gold display

## Eval suite additions

- Move to non-connected room is refused
- Travel advances time by 5 minutes
- Random encounter spawns a wanderer and starts combat
- Discovery adds room to known map and grants gold
- Encounter during active combat adds a monster without restarting initiative

## Rollout

One consolidated update on the PR branch; tests and evals first. Existing saves keep
working via legacy map fallback; **New Game** starts on the M3 map.
