# Mistralko Architecture Review

Status: Approved. Contract foundation and runtime persistence increment complete; boundary refactor remains next.

## Purpose and source of truth

`docs/full-plan.md` remains the source of truth for the overall goal. This review compares the current prototype with that contract; it does not replace it or declare the prototype complete.

No feature code is changed by this review.

## Executive finding

The repository contains a useful deterministic rules subset, SQLite persistence, SRD data, a browser client, and a growing set of regression tests. It does **not** yet implement the agreed party, knowledge, adjudication, durable turn-event, dynamic-world, or spending-cap architecture.

Recent fixes have addressed individual defects in combat, updates, dice handling, and narration. Those fixes are useful, but they have not established the shared boundaries required by the full plan. Further skill-specific or narration-specific patches should pause until the contracts below are approved.

## Implemented baseline

- Pure Python 3.12 stdlib, SQLite, a loopback HTTP server, and a browser UI.
- SRD 5.2.1 data plus legacy SRD 5.1 compatibility data and attribution.
- Character sheets, ability checks, proficiency, equipment, currency, inventory, time, and legacy-save migration.
- A deterministic rules subset covering checks, contests, attacks, saving throws, conditions, combat economy, death saves, movement, and exploration tools.
- SQLite characters, monsters, metadata, turns, and a simple world-memory table.
- A Mistral tool-calling loop with retries, scripted evals, and fallback narration.
- Sandbox verification at review time: **109 unit tests passed; 24/24 eval scenarios passed**.

These are prototype capabilities, not completion of the full goal.

## Target versus current state

| Area | Agreed target | Current state | Required gap closure |
|---|---|---|---|
| Party | Four PCs initially; scalable party; multi-speaker turns with `pc_id` and ordered resolution | One default actor (`ada`) and one PC combat slot | Party schema, speaker attribution, ordered action resolution, party-aware snapshots |
| World | Large normalized campaign seed; regions, cities, factions, NPCs, conflicts, quests; DM expansion tools | Hard-coded five-room map and simple wanderers/discoveries | Normalized world seed, versioned world tools, persistent world events |
| Knowledge | Separate DM truth, per-PC knowledge, public knowledge, optional NPC knowledge; source/confidence/visibility metadata | One `world_memory` table with keyword retrieval and no PC ownership or visibility model | Normalized knowledge records, retrieval policy, per-PC snapshots, source/confidence/visibility fields |
| Adjudication | Structured ordered tool calls selected separately from narration | One `DM` class combines model interpretation, tool execution, turn advancement, and fallback behavior | Explicit adjudicator interface and ordered action queue |
| Rules engine | Deterministic state transitions and emitted events/state diffs | Rules methods exist, but some turn advancement occurs inside the DM loop and results are not a durable event stream | Engine transaction boundary, event schema, state diff, idempotent action IDs |
| Dice and pending actions | Player-supplied PC dice and NPC rolls in a durable, validated protocol | In-memory dice queue and pending calls; process restart can lose pending work | Durable roll/request IDs, participant/mode/advantage metadata, restart recovery |
| Knowledge router | Updates per-PC memory and selects permitted context after engine events | Keyword-based world-memory context only | Event-driven knowledge router and visibility-aware retrieval |
| Narration | Separate narrator receiving engine results and permitted knowledge; unsupported claims rejected | Prompt plus heuristic regex guard and special-case Perception observations | Shared evidence router, claim validation against events/state diffs, deterministic fallback |
| Persistence | SQLite schema, migrations, turns, events, and usage records | Characters/monsters/meta/turns/world_memory; no event or usage ledger | Events, state diffs, roll/request records, migrations, usage records |
| Cost | Hard spending cap, no overflow/auto-top-up, bounded retries, usage logging, deterministic cap response | Timeout and one retry exist; no hard cap or usage ledger; loop can make multiple tool/narration calls | Call budget, usage accounting, cap-reached response, retry policy |
| Delivery | Thin browser/HTTP layer and reliable updates | Raw-file updater and browser UI; update bootstrap required a special fix | Versioned manifest, atomic update/recovery, thin delivery boundary |
| Evaluation | Deterministic rules tests and scripted campaign scenarios | Unit tests and 24 scripted evals; no full campaign acceptance suite or live-API verification in sandbox | Contract tests, multi-PC/knowledge/contest/restart/cap evals, live smoke test |

## Architecture findings

### 1. The turn boundary is not yet a contract

The current loop can request tools, execute them, advance combat, request more model output, and narrate in one class. Pending dice calls are retained in memory rather than in a durable turn record. This makes ordering, retries, restarts, and multi-party resolution difficult to reason about.

A single turn needs an explicit envelope and an engine transaction boundary. Tool calls must have stable IDs so retries cannot duplicate state changes.

### 2. Knowledge is storage, not yet a knowledge architecture

`world_memory` is useful for simple recall, but it does not distinguish what the DM knows, what each PC knows, what the party knows publicly, or what an NPC knows. It also lacks source, confidence, visibility, and per-PC metadata. Keyword retrieval is not a substitute for visibility-aware knowledge routing.

### 3. Narration and evidence need a shared pipeline

The current guard catches some unsupported claims, but it is heuristic. Perception observations are a narrow example of the missing general mechanism. Other skills and contests must use a common evidence/result pipeline rather than individual narration special cases.

A check may produce only a mechanical result. It must not manufacture lore when no supporting world fact or handler exists.

### 4. Cost controls are absent

The current LLM loop can make multiple tool and narration calls. There is no hard usage budget, usage ledger, overflow behavior, or deterministic cap-reached response. This violates an explicit full-plan invariant.

### 5. Documentation has drifted

Some older milestone specs conflict with the later 2024 rules decisions and current migration behavior. For example, older text describes automatic natural-1/natural-20 results for ordinary checks and old-save invalidation, while the current contract requires 2024 rules and legacy-save preservation. The full plan must remain authoritative, and milestone specs need reconciliation.

## Required shared contracts

### A. Turn envelope

- `turn_id`, party input, speaker/`pc_id` entries, and requested order
- ordered action IDs and tool calls
- engine result/events and state diff
- knowledge gains and permitted retrieval
- narration input, validation result, and final prose
- usage/cost record and persistence status

### B. Tool and event schema

- stable action/tool IDs and idempotency keys
- actor/`pc_id`, arguments, target, and ordered sequence
- structured success, refusal, events, observations, and state changes
- no direct state mutation by the adjudicator or narrator

### C. Dice protocol

- roll/request ID and participant (`pc_id` or NPC ID)
- purpose, raw-face/final-total mode, values, advantage, modifiers, and natural face where required
- physical-player versus engine/NPC source
- durable pending request and restart recovery
- contests resolve both participants, including ties and margins

### D. Knowledge records

- subject, fact, source, confidence, and visibility
- DM truth, public knowledge, per-PC knowledge, and optional NPC knowledge
- owning `pc_id`, valid turn/time, and optional decay/summarization metadata

### E. Narration validation

- claims mapped to engine events or current permitted state
- unsupported movement, inventory, HP, time, combat, or lore claims trigger deterministic fallback
- no regex-only or skill-specific narration exceptions

### F. Persistence and usage

- durable turns, events, state diffs, roll requests, and usage records
- explicit migrations preserving existing saves
- hard call/cost budget with no overflow or automatic top-up

## Recommended recovery sequence

1. **Approve this review and the shared contracts.** No new game content or skill-specific handlers during this step.
2. **Add contract tests and schemas.** Cover turn envelopes, event ordering, dice requests, knowledge visibility, and usage records. Preserve existing saves through migrations.
3. **Refactor boundaries without expanding scope.** Separate engine transitions, adjudication, knowledge routing, narration, persistence, and delivery while keeping current behavior covered.
4. **Complete Phase 1 acceptance.** Finish deterministic 2024 checks/contests, characters, inventory, currency, time, and a generic check/evidence router. Perception is one handler, not a pattern to duplicate.
5. **Phase 2: world and knowledge.** Add normalized seed data and prove that two PCs can know different facts about the same event.
6. **Phase 3: party flow.** Add multi-speaker input, `pc_id` attribution, ordered resolution, and party-aware snapshots.
7. **Phase 4: grounded narration.** Connect the separate adjudicator, engine, knowledge router, and narrator; add full campaign eval scenarios.
8. **Phases 5–6:** dynamic campaign systems, scale, retrieval, background abstraction, and hard cost optimization.

## Verification and release criteria

The current unit/eval pass is useful but insufficient for architecture approval. Before calling later phases complete, require:

- two PCs with different knowledge of the same NPC/event
- multi-speaker ordered actions with independent `pc_id` state
- contested rolls with both participants, advantage, ties, and margins
- dice-request recovery across a process restart
- narration/sidebar consistency for location, gold, inventory, HP, and time
- hard cap, bounded retries, usage logging, and deterministic cap response
- legacy-save migration and a live browser/Mistral API smoke test

## Decisions requested

- Approve the target boundaries and recovery sequence above.
- Confirm that the existing PR branch and legacy-save migration remain the delivery path.
- Confirm that checks and contests will use a shared evidence/result pipeline rather than skill-specific narration patches.

## Implementation checkpoint

- Added `contract_schema_version = 1` and durable tables for events, roll requests, knowledge records, and usage records.
- Added record and query APIs with validation, JSON payload handling, filtering, and usage totals.
- Added legacy-save migration coverage and New Game cleanup for all new record tables.
- Gameplay behavior is unchanged in this increment. Runtime event emission, durable pending-roll integration, knowledge routing, and boundary refactoring remain the next implementation steps.
- Verification: **113 unit tests and 24/24 eval scenarios passed**.
- Advanced `contract_schema_version` to **2** with backward-compatible migrations for turn progress, event state diffs, and roll-request action/result metadata.
- The DM now records stable action IDs, durable engine/tool event records, and before/after state diffs. Dice pauses are saved as `awaiting_dice` turns with ordered pending calls; a fresh DM instance can recover and resume them from the same SQLite file.
- Roll requests retain participant, purpose, action ID, supplied values/mode/advantage, status, and result metadata. New Game clears both durable and in-memory pending state.
- Verification after runtime persistence: **118 unit tests and 24/24 eval scenarios passed**. Knowledge routing, separate adjudicator/narrator boundaries, and full HTTP retry idempotency remain prototype work.
