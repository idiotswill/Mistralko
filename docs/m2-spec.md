# M2 Spec: "Combat, Done Right"

## Foundation (from research)

- **SRD gap analysis:** Mistralko has ~15% of 5e combat. Missing: action economy (bonus action/reaction), full action list, advantage/disadvantage, saving throws, conditions.
- **Transcript analysis (520 sessions, ~15M words, TAZ + Critical Role):** the DM spends ~40–50% of words narrating, only **6–12% adjudicating rules**, and **constantly returns agency** ("your move" / "what do you do?"). Combat is communicated as *tactical prose*, not stat dumps.
- **Conclusion:** mechanics must be correct on common cases, rules content should come from **SRD data (CC BY 4.0 JSON), not hardcoding**, and narration + agency are first-class features — not polish.

## Goal

One combat encounter that feels like real D&D 5e: proper action economy, conditions with real effects, advantage/disadvantage, saving throws — narrated as tactics, ending with the turn handed back to the player.

## In scope

1. **Action economy** — action + bonus action + reaction + movement per turn; one action per turn enforced
2. **Full action list** — Attack, Dash, Disengage, Dodge, Help, Hide, Ready, Use an Object, Cast a Spell (minimal subset)
3. **Advantage/disadvantage** — roll twice, take higher/lower
4. **Saving throws** — as the alternative resolution to attack rolls
5. **Conditions** — start with prone, poisoned, stunned; real mechanical effects, data-driven
6. **SRD data layer** — rules content imported as JSON with attribution
7. **Narration layer** — every engine event narrated in order as tactical prose
8. **Agency loop** — every turn ends by handing back to the player
9. **All M1 robustness preserved** — timeouts, retries, refusals, safety nets, stale-turn recovery

## Out of scope

- Full spell list, character creation/classes, travel/trade/economy (M3), dynamic world/NPCs (M4), multiplayer, voice

## Architecture changes

- `srd/` — imported rules data (JSON + attribution notice)
- `rules.py` — action-economy tracking, advantage resolution, saving throws, condition registry
- `state.py` — combat schema gains action economy + active conditions
- `tools.py` — new tools: dash, disengage, dodge, help, hide, ready, cast_spell
- `dm.py` — narration prompt for tactical prose + agency hand-back
- Old save format invalidated → fresh DB on update (migration note in README)

## Eval suite additions

- Bonus action rejected when action economy doesn't allow it
- Advantage rolls twice and takes higher; disadvantage takes lower
- Prone grants advantage on melee attacks against, disadvantage on prone attacker's
- Spell resolves via saving throw, not attack roll
- Narration events list complete and ordered
- Turn ends with agency hand-back (soft check)

## Rollout

One consolidated update on the existing PR branch — tests and evals first, then a single download for the user, fresh fight.
