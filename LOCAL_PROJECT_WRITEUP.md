# Mistralko — Local Project Writeup

## Purpose of this document

This is a handoff for the local Vibe Desktop session working on Mistralko. It explains
what the project is trying to become, what has actually been implemented, what was
being repaired in the recent conversation, and what still needs work.

**Mistralko is a prototype, not the finished campaign system.** The authoritative
product and architecture contract is [`docs/full-plan.md`](docs/full-plan.md).
The architecture gap analysis is in [`docs/architecture-review.md`](docs/architecture-review.md).
Where older milestone notes differ, the full plan and the later implementation
checkpoints take precedence.

Code baseline covered by this writeup: commit `4148bed` (`feat: persist runtime
events and pending dice`). This document is documentation only.

## 1. The overall goal

Build a local, SRD-2024-compatible AI Dungeon Master with:

- A party of four initially, with support for more or fewer players.
- Multiple speakers in a turn, with each action retaining its `pc_id` and resolving
  in the requested order or combat initiative order.
- A large, dynamic campaign world containing regions, cities, factions, NPCs,
  conflicts, and quests. The world should be initialized from a host-created sketch
  and expanded through explicit DM tools.
- Persistent character, world, quest, faction, inventory, currency, and time state.
- Separate DM truth, public knowledge, per-PC knowledge, and optionally NPC knowledge.
  Learned facts should retain source, confidence, visibility, and validity metadata.
- A deterministic rules engine as the only component allowed to mutate game state.
- Separate adjudication and narration: the adjudicator chooses structured tool calls,
  the engine resolves them, and the narrator describes only permitted results.
- Grounded narration that cannot silently disagree with the sidebar about location,
  gold, inventory, HP, time, or combat state.
- A hard spending cap with overflow and automatic top-up disabled, bounded retries,
  usage logging, and a deterministic cap-reached response.

The intended runtime is local: Python 3.12 standard library, SQLite, a loopback HTTP
server on `127.0.0.1:8000`, and a browser UI. No new application dependencies are
allowed unless the project guidance explicitly changes.

## 2. What is implemented now

### Rules and characters

- Structured SRD 5.2.1 data is present in `srd_2024/`, with legacy SRD 5.1 reference
  data retained separately. SRD content retains CC BY 4.0 attribution.
- Character sheets include ability scores, proficiency, skills, saves, equipment,
  inventory, currency, experience, level, speed, and legacy-save migration.
- Deterministic helpers cover ability modifiers, proficiency bonuses, checks,
  saving throws, contests, passive checks, currency conversion, equipment statistics,
  and XP/level progression.
- PC dice are physical. Players supply raw faces or final totals in chat; NPC dice
  remain engine-controlled.

### Combat and exploration

- Initiative, individual monster turns, action economy, movement, advantage and
  disadvantage, attacks, damage, conditions, reactions, opportunity attacks, and
  victory/defeat are implemented as a rules subset.
- Only **Wait** explicitly ends the player's turn and advances monsters. Ordinary
  attacks and bonus actions do not automatically advance monsters.
- At 0 HP, a PC becomes unconscious and makes death saving throws. There is no
  automatic undeath transformation. Three failures means death; three successes
  means stable; natural 1 and natural 20 have their normal death-save effects.
- Connected-room travel, travel time, random encounters, discovery, gold, generic
  `attempt` checks, and exploration tools for persuasion, intimidation, deception,
  investigation, and perception are present.
- New games start in the peaceful `waystation`, without monsters or active combat.
- `attempt` is check-only. It does not by itself move a PC off-map, complete a
  purchase, rest, or change inventory.

### Persistence and recovery

- SQLite stores characters, monsters, metadata, turns, and simple world memory.
- Contract schema version 2 adds durable records for events, roll requests,
  knowledge records, and usage records.
- Turn records can retain pending ordered tool calls and an `awaiting_dice` status.
- Tool and engine results receive stable action IDs and before/after state diffs.
- Roll requests retain participant, purpose, action ID, supplied values/mode/
  advantage, status, and result metadata.
- A fresh DM instance can recover a saved dice pause from the same SQLite file and
  resume the pending action when the player supplies the die.
- New Game clears the durable contract records and the DM's in-memory pending state.
- Legacy saves are migrated without intentionally discarding existing characters
  or contract rows.

### DM loop and browser delivery

- The Mistral tool-calling loop requires engine-backed turns and feeds current state
  back to narration.
- Tool results are ordered before engine updates, avoiding the previous Mistral
  HTTP 400 message-ordering failure.
- Chat dice parsing supports raw faces, final totals, advantage pairs, labeled
  purposes, `both nat 20`, `19 raw / 19 total`, and attack/damage input.
- Missing dice pause and resume pending actions; damage dice are required only on
  a hit, not on a miss.
- Dead monsters are excluded from snapshots and defensively hidden by the browser UI.
- Successful Perception checks return engine-backed known exits and visible creatures.
- The server is loopback-only. `start.bat` starts the server, waits briefly, and opens
  the browser. The API key is read from the environment or the gitignored
  `mistralko.key` file.

## 3. Current component map

| Path | Responsibility | Current status |
|---|---|---|
| `mistralko/rules.py` | Deterministic rules, combat, checks, dice parsing, and engine rolls | Working prototype subset |
| `mistralko/state.py` | SQLite schema, migrations, snapshots, turns, events, roll requests, knowledge and usage records | Working persistence foundation |
| `mistralko/tools.py` | LLM tool schemas and dispatch | Working, but not a separate adjudicator interface |
| `mistralko/dm.py` | Model interpretation, tool loop, pending-action resume, narration guard, fallback | Combined prototype boundary |
| `mistralko/llm.py` | Mistral HTTP client and scripted test client | Working; live API playtest still required |
| `mistralko/server.py` | Loopback HTTP API, encounter setup, New Game, updater endpoint | Working prototype delivery layer |
| `mistralko/web/index.html` | Browser chat and state sidebar | Working prototype UI |
| `mistralko/evals.py` | Deterministic scripted scenarios | 24 scenarios passing at baseline |
| `tests/` | Unit, regression, contract, dice, restart, and migration tests | 118 tests passing at baseline |

## 4. Important rules and interaction decisions

- Target rules are **SRD 5.2.1 / 2024-compatible rules**, not a silent mixture of
  the old SRD 5.1 behavior.
- Ordinary ability checks do not automatically fail on a natural 1 or succeed on a
  natural 20. Automatic natural-1 misses and natural-20 hits apply to attack rolls.
- PC dice come from the player. Do not generate, infer, or claim PC dice in the
  engine or narration.
- Players should label dice as `face 17`/`raw 17` for a die face or `total 20` for
  a final total. Advantage uses two faces, such as `faces 4, 17`.
- NPC dice remain engine/DM-controlled.
- A check may produce a mechanical result without inventing lore. Observations must
  come from engine events or permitted world state.
- Only the deterministic engine may mutate game state. Narration is not a rules
  system and must not retcon failed actions.

## 5. What was being repaired in the recent conversation

The user reported several connected problems: narration and engine state drifting
apart, monsters acting at the wrong time, an incorrect automatic-undeath result at
0 HP, confusing dice requests and retries, missing or stale sidebar information,
and startup/browser-cache problems on Windows.

The recovery work addressed those reports in layers:

1. Corrected combat turn ownership and replaced automatic undeath with unconsciousness
   and death saves.
2. Fixed Mistral tool-result ordering and required tool-backed turns.
3. Added physical-player dice parsing, pending-action resume, and hit-only damage
   dice requests.
4. Grounded Perception observations and excluded dead monsters from snapshots/UI.
5. Made the dice implementation available through the existing updater bootstrap.
6. Established the full architecture contract and approved gap review.
7. Added contract persistence, schema migrations, runtime event/state-diff records,
   and durable pending-dice recovery.

These are meaningful fixes, but they do not make the whole architecture complete.

## 6. What remains unfinished or prototype-only

- **Party:** one default actor (`ada`) and one PC combat slot; no multi-speaker
  `pc_id` attribution or ordered party resolution.
- **World:** a hard-coded five-room prototype map and simple wanderers/discoveries;
  no normalized large campaign seed or DM world-expansion system.
- **Knowledge:** `world_memory` is simple keyword retrieval. `knowledge_records`
  storage exists, but visibility-aware routing and proof that two PCs can know
  different facts about the same event are not complete.
- **Adjudication and narration:** `DM` still combines model interpretation, tool
  execution, turn advancement, and narration. Separate adjudicator, knowledge-router,
  and narrator boundaries remain.
- **Narration validation:** the current guard is heuristic, with a specific Perception
  path. It is not the planned generic evidence/claim-validation pipeline.
- **State-changing services:** off-map arrival, purchases, rest, downtime, trade,
  services, quests, faction changes, and DM world expansion need dedicated tools.
- **Retries:** stable saved-action resume exists, but full HTTP retry idempotency is
  not complete. Resending input after a failure must not be assumed to be harmless
  for every possible partial action.
- **Cost controls:** usage-record storage exists, but there is no enforced hard
  spending cap, overflow prevention, automatic top-up control, or deterministic
  cap-reached response yet.
- **Content:** full 2024 classes, spells, monsters, and magic-item coverage is not
  complete.
- **Verification:** the sandbox has deterministic tests and scripted evals, but no
  completed live Windows browser/Mistral API playtest. Do not describe later phases
  as complete without that smoke test.

The architecture review also contains an earlier gap table and earlier checkpoint
entries. Read its later checkpoints together with this document; some “current state”
wording is historical.

## 7. Local setup and verification

### Open the project in Vibe Desktop

1. Open Vibe Desktop and switch to **Code**.
2. Start a **local session** against the Mistralko checkout.
3. If your checkout is the one used in the Windows workflow, its path is:

   ```text
   C:\temp\mistralko\Mistralko-vibe-m1-one-fight-b4d637
   ```

   Use the actual checkout path if it differs. The repository root is the folder
   containing `mistralko/`, `tests/`, and `start.bat`.
4. Trust the folder and approve commands when Vibe asks.

This local session is separate from the GitHub-based chat session. It does not
automatically inherit that chat's sandbox tools.

### Run the baseline checks

From the repository root in PowerShell:

```powershell
python -m unittest discover -s tests -t .
python -m mistralko.evals
```

Expected baseline at the code covered by this writeup:

- `Ran 118 tests` with `OK`.
- `24/24 eval scenarios passed`.

### Start and play

```powershell
.\start.bat
```

`start.bat` prompts for a Mistral API key only if `mistralko.key` is absent, starts
`python -m mistralko.server`, waits four seconds, and opens
`http://localhost:8000`.

If the minimized terminal appears to crash or the page does not load, run this from
the repository root in a visible terminal so the actual error is visible:

```powershell
python -m mistralko.server
```

Then open `http://localhost:8000` in the browser. Keep the server loopback-only;
do not expose it publicly.

Do not paste the API key into chat, this document, commits, logs, or pull requests.
`mistralko.key` and `mistralko.db` are gitignored.

## 8. Recommended next work

1. Read `docs/full-plan.md`, `docs/architecture-review.md`, and this writeup.
2. Run the baseline tests and evals in the local environment.
3. Perform a live browser/API smoke test and record any Windows-specific failure.
4. Continue the approved boundary refactor: separate engine transitions, adjudication,
   knowledge routing, narration, persistence, and delivery without expanding scope.
5. Build the generic check/evidence/result pipeline rather than adding more
   skill-specific narration hacks.
6. Complete the remaining phase acceptance tests: distributed PC knowledge, ordered
   multi-PC actions, contests, restart recovery, narration/sidebar consistency, hard
   cost controls, and legacy-save preservation.

The existing delivery path is [draft PR #1](https://github.com/idiotswill/Mistralko/pull/1)
on branch `vibe/m1-one-fight-b4d637`.
