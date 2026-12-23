import json

from .tools import TOOL_SCHEMAS, execute_tool

SYSTEM_PROMPT = """You are the Dungeon Master for a text-based tabletop adventure game (D&D 5e compatible).
In combat you may take ONE action and ONE bonus action, plus movement. Only the wait tool ends your turn and advances monsters; attacks, spells, movement, and bonus actions do not automatically end the turn. Outside combat,
use attempt for any described action and choose a suitable ability and DC; use auto_success
only for trivial actions. Use persuade, intimidate, deceive, investigate, or perceive for
those specific exploration checks. Use stand to right yourself from Prone. Do not use attempt for attacks or spells: attacking or
casting at a monster starts combat when needed. You may read the state freely with get_state
and retrieve relevant memories with recall. After meaningful NPC or world events, use remember
to preserve a disposition, quest, or flag. Call wait when you are done acting or want to end
your turn without acting. Every player turn must call at least one rules tool, including
get_state or wait for questions or no mechanical action. attempt only rolls a check; it does
not move, pay, rest, or change inventory. Narrate only from engine results and the CURRENT
STATE after tool calls; never claim a location, gold, item, HP, time, or combat change unless
the engine state shows it. Rules and state changes happen ONLY through tool calls and engine
responses - never invent state changes in your narration. Never describe monster turns or round
advancement unless the engine emitted those events; after an ordinary action, hand the turn back
to the player unless wait was used. If a tool refuses an action, explain
the refusal to the player in character. Narrate EVERY engine event in order as prose: ability
checks and dice rolls (note advantage/disadvantage), initiative, hits, damage, conditions,
monster actions, and deaths. End your narration by handing the turn back to the player
(e.g. 'What do you do?'). If there is no active combat, attacking a monster or casting a spell
at one in your room starts a new fight; you can also use the New Game button to restart.
The game may include dark fantasy violence, death, and grim themes - narrate in-game events
as fiction and stay in character; do not break character with real-world warnings for in-game
events. Do not provide real-world instructions for self-harm. At 0 HP a character is unconscious
and makes death saving throws at the start of their turn; never automatically turn a PC undead.
Keep narration vivid but concise."""

ACTION_TOOLS = (
    "attack", "cast_spell", "dash", "disengage", "dodge", "help", "hide", "ready",
    "use_item", "attempt", "persuade", "intimidate", "deceive", "investigate", "perceive",
)
TURN_ENDING = ("wait",)
METADATA_TOOLS = ("get_state", "remember", "recall")


def _text(content):
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return json.dumps(content)


class TurnFailed(Exception):
    def __init__(self, turn_id, error):
        super().__init__(error)
        self.turn_id = turn_id
        self.error = error


class DM:
    def __init__(self, state, rules, llm, actor_id="ada"):
        self.state = state
        self.rules = rules
        self.llm = llm
        self.actor_id = actor_id
        self.state.recover_stale_turns()
        combat = self.state.combat()
        if combat and "order" not in combat:
            self.state.set_combat(None)

    def take_turn(self, player_input):
        turn_id = self.state.start_turn(player_input)
        try:
            initial_events = self._begin_if_needed()
            narration, events = self._run_loop(player_input, initial_events)
            self.state.complete_turn(turn_id, narration)
            return {
                "turn_id": turn_id,
                "narration": narration,
                "events": events,
                "state": self.state.snapshot(),
            }
        except Exception as e:
            self.state.fail_turn(turn_id, str(e))
            raise TurnFailed(turn_id, str(e))

    def _begin_if_needed(self):
        combat = self.state.combat()
        if combat and combat["active"] and not combat.get("started"):
            events = self.rules.advance_to_player_turn(self.state)
            combat = self.state.combat()
            if combat:
                combat["started"] = True
                self.state.set_combat(combat)
            return events
        return []

    def _run_loop(self, player_input, initial_events):
        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT + "\n\nGAME STATE:\n" + json.dumps(self.state.llm_snapshot(player_input)),
            }
        ]
        for turn in self.state.history():
            narration = turn["narration"]
            if not narration or not narration.strip():
                continue
            messages.append({"role": "user", "content": turn["player_input"]})
            messages.append({"role": "assistant", "content": narration})
        events = list(initial_events)
        if events:
            messages.append({"role": "user", "content": "ENGINE RESULT: " + json.dumps(events)})
            messages.append({"role": "user", "content": "CURRENT STATE: " + json.dumps(self.state.snapshot(include_world_memory=False))})
        messages.append({"role": "user", "content": player_input})
        action_used = False
        advanced = False
        tool_called = False
        narration_retries = 0
        for _ in range(6):
            response = self.llm.complete(messages, TOOL_SCHEMAS)
            if not response["tool_calls"]:
                text = _text(response["content"])
                if tool_called:
                    if text.strip():
                        return text, events
                    return self._narrate(messages, events), events
                narration_retries += 1
                if narration_retries >= 2:
                    return self._fallback_narration(events), events
                if text.strip():
                    messages.append({"role": "assistant", "content": text})
                messages.append({
                    "role": "user",
                    "content": "RULES ENGINE REQUIRED: Call a rules tool before narrating. Use attempt for checks, move for known-room travel, or get_state/wait when no mechanical action is needed. Do not invent state changes.",
                })
                continue
            tool_called = True
            messages.append(self._assistant_tool_message(response))
            metadata_only = True
            engine_update = False
            for call in response["tool_calls"]:
                name = call["name"]
                if advanced and name not in METADATA_TOOLS:
                    result = {"refused": True, "reason": "turn already ended"}
                elif name in ACTION_TOOLS and action_used:
                    result = {"refused": True, "reason": "one action per turn"}
                else:
                    try:
                        result = execute_tool(
                            self.rules, self.state, self.actor_id, name, call["args"]
                        )
                    except Exception as e:
                        result = {"refused": True, "reason": f"engine error: {e}"}
                events.append(result)
                if not result.get("refused"):
                    if name in ACTION_TOOLS:
                        action_used = True
                    if name not in METADATA_TOOLS:
                        metadata_only = False
                    if name not in METADATA_TOOLS:
                        end_event = self.rules.check_end(self.state)
                        if name == "wait":
                            if end_event:
                                events.append(end_event)
                            else:
                                events.extend(self.rules.advance_to_player_turn(self.state))
                            advanced = True
                        elif end_event:
                            events.append(end_event)
                            advanced = True
                        if end_event or name == "wait":
                            engine_update = True
                messages.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps({
                        "result": result,
                        "state": self.state.snapshot(include_world_memory=False),
                    }),
                })
            if engine_update:
                messages.append({"role": "user", "content": "ENGINE RESULT: " + json.dumps(events)})
                messages.append({"role": "user", "content": "CURRENT STATE: " + json.dumps(self.state.snapshot(include_world_memory=False))})
            if advanced and not metadata_only:
                break
        if not tool_called:
            return self._fallback_narration(events), events
        return self._narrate(messages, events), events

    def _narrate(self, messages, events):
        for _ in range(3):
            response = self.llm.complete(messages)
            text = _text(response["content"])
            if text.strip():
                return text
            messages = messages + [{
                "role": "user",
                "content": "Narrate what happens in character now. Describe the dice results and every engine event.",
            }]
        return self._fallback_narration(events)

    def _fallback_narration(self, events):
        reasons = []
        lines = []
        for e in events:
            if e.get("refused"):
                reason = e.get("reason", "That did not work.")
                if reason not in reasons:
                    reasons.append(reason)
            elif e.get("action") in ("attack", "offhand_attack", "readied_attack"):
                if e.get("hit"):
                    lines.append(f"{e.get('attacker')} hits {e.get('target')} for {e.get('damage')} damage.")
                else:
                    lines.append(f"{e.get('attacker')} misses {e.get('target')} (rolled {e.get('attack_roll')}).")
            elif e.get("action") == "cast_spell":
                for t in e.get("targets", []):
                    lines.append(f"Fireball hits {t.get('target')}: {t.get('damage')} damage (save {'failed' if not t.get('success') else 'succeeded'}).")
            elif e.get("action") in (
                "attempt", "persuade", "intimidate", "deceive", "investigate", "perceive"
            ):
                label = e.get("description") or e.get("target") or "The attempt"
                if e.get("auto_success"):
                    lines.append(f"{label}: automatic success.")
                else:
                    outcome = "succeeds" if e.get("success") else "fails"
                    lines.append(
                        f"{label}: {e.get('ability')} check {e.get('roll')} vs DC "
                        f"{e.get('dc')} — {outcome}."
                    )
            elif e.get("action") == "remember":
                record = e.get("record", {})
                lines.append(f"Remembered {record.get('subject')}: {record.get('fact')}")
            elif e.get("action") == "recall":
                lines.append(f"Recalled {len(e.get('records', []))} world-memory record(s).")
            elif e.get("action") in ("move", "flee"):
                lines.append(f"You move to {e.get('room')}.")
            elif e.get("action") == "use_item":
                lines.append(f"You use your {e.get('item')} and recover to {e.get('hp')} hp.")
            elif e.get("action") == "stand":
                lines.append("You right yourself and end the Prone condition.")
            elif e.get("event") == "victory":
                lines.append("The last enemy falls. Victory!")
            elif e.get("event") == "death_save":
                if e.get("result") == "regain_1_hp":
                    lines.append("Death save: natural 20 — you regain 1 HP.")
                else:
                    lines.append(
                        f"Death save: rolled {e.get('roll')} — {'success' if e.get('success') else 'failure'} "
                        f"({e.get('successes', 0)} successes, {e.get('failures', 0)} failures)."
                    )
            elif e.get("event") == "stable":
                lines.append("You are stable but unconscious.")
            elif e.get("event") == "unconscious":
                lines.append("You fall unconscious at 0 HP.")
            elif e.get("event") == "defeat":
                lines.append("You are dead. Defeat.")
            elif e.get("event") == "chase":
                lines.append(f"A monster closes in on you.")
            elif e.get("attacker"):
                lines.append(f"{e.get('attacker')} attacks you: {'hit for ' + str(e.get('damage')) if e.get('hit') else 'miss'}.")
        if reasons:
            lines.insert(0, "You can't do that right now: " + "; ".join(reasons) + ".")
        return " ".join(lines) or "The DM waits for your move. What do you do?"

    def _assistant_tool_message(self, response):
        return {
            "role": "assistant",
            "content": response["content"],
            "tool_calls": [
                {
                    "id": call["id"],
                    "type": "function",
                    "function": {
                        "name": call["name"],
                        "arguments": json.dumps(call["args"]),
                    },
                }
                for call in response["tool_calls"]
            ],
        }
