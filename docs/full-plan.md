# Mistralko Full Plan and Architecture Contract

Status: living contract. This document is the source of truth for the overall goal and the decisions made during planning. Milestone specs must not silently narrow it.

## Goal

Build a local, SRD-2024-compatible AI Dungeon Master for a party of four initially, with support for more or fewer players. The game must support a large, dynamic campaign world, persistent character and world state, separate DM and PC knowledge, and grounded narration.

The current application is a prototype. It is not the finished goal.

## Agreed decisions

1. **Rules:** target 2024 SRD compatibility. Existing SRD 5.1 files are legacy reference material and must not be silently mixed with 2024 rules.
2. **Party:** support four players initially and scale up or down. A turn may contain multiple speakers; each action retains its `pc_id` and is resolved according to the stated order or combat initiative.
3. **World:** the campaign world is large. The host creates a rough sketch in Colab with an LLM containing countries, cities, factions, NPCs, and initial conflicts. The sketch becomes normalized seed data. The DM can fill gaps, create smaller factions, and change world state through explicit world tools.
4. **DM architecture:** use separate adjudication and narration. The adjudicator selects structured tools; the deterministic engine resolves them; the narrator receives engine results and permitted knowledge and writes prose.
5. **Knowledge:** separate DM truth, per-PC knowledge, public knowledge, and optionally NPC knowledge. Learned facts retain source, confidence, and visibility metadata.
6. **Cost:** treat the spending cap as a hard limit with overflow/auto-top-up disabled. Target two primary LLM calls per turn, bound retries, log usage, and provide deterministic fallback or a clear cap-reached response.

## Architecture invariants

- Only the deterministic rules engine mutates game state.
- The adjudicator produces structured tool calls, not narration or direct state changes.
- The narrator describes engine events and current state; it does not invent rules outcomes.
- DM truth is not automatically visible to PCs. Knowledge retrieval is selective and visibility-aware.
- The browser and HTTP server are delivery layers, not rules owners.
- Large-world background activity may be abstracted; it must not require simulating every individual person.

## Turn flow

```text
party input with optional speaker/pc_id entries
  → adjudicator selects ordered tool calls
  → engine validates, applies player-supplied PC dice and NPC rolls, and applies each action
  → engine emits events, state diff, and knowledge gains
  → knowledge router updates per-PC memory and selects permitted context
  → narrator writes grounded prose labeled by speaker
  → validate narration against the engine result
  → save the turn, update the UI, and record usage
```

If the input is ambiguous or no appropriate tool exists, request clarification or refuse safely. Do not invent a state change.

## World setup and expansion

The host's Colab sketch is an offline setup step. Its output is normalized into a world seed containing regions, cities, factions, NPCs, conflicts, and quest hooks. Runtime DM expansion uses versioned world tools and persistent events. PCs learn about new content only through play.

## Main components

- `content/`: versioned 2024 rules data, world seed data, NPCs, quests, items, and locations
- `engine/`: deterministic rules and state transitions
- `knowledge/`: DM truth, per-PC knowledge, visibility, sources, and confidence
- `dm/`: adjudicator, narrator, and grounded fallback behavior
- `persistence/`: SQLite schema, migrations, turns, events, and usage records
- `app/`: thin browser and HTTP delivery layer
- `evals/`: deterministic rules tests and scripted campaign scenarios

## Milestones

### Phase 0: Contract

Write this contract and record open decisions. No engine behavior is considered complete until it maps to this goal.

Implementation checkpoint: contract schema version 2 preserves legacy saves and durably records turn progress, ordered action events, state diffs, roll requests, knowledge records, and usage records. Pending dice can resume after a process restart. Separate adjudication, visibility-aware knowledge routing, full party flow, and hard cost controls remain incomplete.

### Phase 1: Rules and characters

Import structured 2024 rules data and implement ability scores, proficiency, skills, checks, contests, characters, inventory, currency, and time. Preserve existing combat evals.

Acceptance: checks use the correct modifiers and proficiency; characters and equipment are data-driven.

Implementation checkpoint: the `srd_2024/` pack and deterministic sheet/check/equipment APIs are present, with legacy-save migration and combat eval coverage. The application remains a prototype; full class/spell/monster content and the later party, knowledge, narration, and campaign phases are not complete.

### Phase 2: World and knowledge

Create the normalized world seed and separate DM truth, per-PC knowledge, public knowledge, and visibility rules. Add source and confidence metadata.

Acceptance: two PCs can know different facts about the same NPC or event.

### Phase 3: Party-aware engine flow

Add multi-speaker input, `pc_id` attribution, ordered action resolution, and party-aware state snapshots.

Acceptance: a multi-speaker turn resolves each actor independently and preserves their knowledge.

### Phase 4: Grounded narration

Connect the adjudicator, engine, knowledge router, and narrator. Add unsupported-narration fallback and full campaign eval scenarios.

Acceptance: narration and the sidebar cannot silently disagree about location, gold, inventory, HP, or time.

### Phase 5: Dynamic campaign systems

Add stateful travel, rest, downtime, trade, services, quests, faction changes, and DM world expansion.

Acceptance: travel changes location/time, payment changes gold, rest advances time, and world changes remain persistent.

### Phase 6: Scale and optimization

Add per-PC retrieval, memory summarization/decay, background world abstraction, and cost optimization.

Acceptance: large-world play remains responsive and within the configured usage budget.

## Review rule

At every milestone checkpoint, explicitly report what is implemented, what remains prototype, and how it supports the goal above. Do not describe a demo as the completed full system.

## Research basis

Planning used the SRD 5.1 rule structure as a historical reference and full actual-play archives from Critical Role Campaigns 1 and 2 and The Adventure Zone Balance arc. Campaign analysis emphasized exploration, downtime, social play, persistent consequences, distributed knowledge, and player agency. Implementation now uses SRD 5.2.1; the 2024 rules decision supersedes the historical rules baseline.
