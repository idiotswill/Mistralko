import json
import re

from .rules import DiceError, DiceRequired, parse_dice_text
from .state import snapshot_diff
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
not move, pay, rest, or change inventory. PC dice are physical: never generate, infer, or claim
dice for a PC. Use only dice values supplied in the player's current or prior chat input. When
the engine requests dice, ask the player to type the raw face(s) or final total and label face/raw
or total/final, for example 'face 17', 'total 20', 'faces 4, 17', or 'damage face 6'.
For multiple requested rolls, 'both nat 20' is accepted. For an attack using a final total, the engine derives the natural face from the total and
attack bonus. If combat is starting, include an initiative face or total as well. NPC dice
may be engine-rolled.
Narrate only from engine results and the CURRENT
STATE after tool calls; never claim a location, gold, item, HP, time, or combat change unless
the engine state shows it. For questions, answer plainly from engine results and state; if there
is no record, say so directly. Never output raw tool JSON, engine-result labels, or dice debug text.
Rules and state changes happen ONLY through tool calls and engine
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
        self.pending_dice_purpose = None
        self.pending_calls = []
        self.pending_turn_id = None
        self.resume_pending = False
        self._current_turn_id = None
        self._action_counter = 0
        self.state.recover_stale_turns()
        self._recover_pending()
        combat = self.state.combat()
        if combat and "order" not in combat:
            self.state.set_combat(None)

    def _recover_pending(self):
        pending = self.state.latest_pending_turn()
        if not pending:
            return
        self.pending_calls = list(pending.get("pending_calls") or [])
        self.pending_dice_purpose = pending.get("pending_dice_purpose") or None
        self.pending_turn_id = pending["id"]

    def _sync_progress(self):
        if self._current_turn_id is None:
            return
        self.state.update_turn_progress(
            self._current_turn_id,
            pending_calls=self.pending_calls,
            pending_dice_purpose=self.pending_dice_purpose or "",
            resume_pending=self.resume_pending,
        )

    def _clear_pending(self):
        if self.pending_turn_id is not None:
            self.state.cancel_turn(self.pending_turn_id)
        self.pending_calls = []
        self.pending_dice_purpose = None
        self.pending_turn_id = None
        self.resume_pending = False
        self.rules.clear_player_dice()

    def take_turn(self, player_input):
        if self.pending_turn_id is None:
            self._recover_pending()
        if (self.pending_calls or self.pending_dice_purpose) and re.search(
            r"\b(cancel|never mind|new action)\b", player_input, re.IGNORECASE
        ):
            self._clear_pending()
        if not self.pending_calls and not self.pending_dice_purpose:
            self.rules.clear_player_dice()
        specs = parse_dice_text(player_input)
        if self.pending_dice_purpose:
            for spec in specs:
                if not spec.get("purpose"):
                    spec["purpose"] = self.pending_dice_purpose
        self._supply_roll_requests(specs)
        self.rules.queue_player_dice(specs)
        self.resume_pending = bool(specs and (self.pending_calls or self.pending_dice_purpose))
        if self.pending_turn_id is not None:
            self.state.resume_turn(self.pending_turn_id)
        turn_id = self.state.start_turn(
            player_input,
            pending_calls=self.pending_calls,
            pending_dice_purpose=self.pending_dice_purpose or "",
            resume_pending=self.resume_pending,
        )
        self.pending_turn_id = turn_id
        self._current_turn_id = turn_id
        self._action_counter = 0
        turn_before = self.state.snapshot(include_world_memory=False)
        try:
            engine_before = self.state.snapshot(include_world_memory=False)
            initial_events = self._begin_if_needed()
            engine_after = self.state.snapshot(include_world_memory=False)
            self._record_engine_events(
                initial_events, f"{turn_id}:engine:begin", engine_before, engine_after
            )
            self._track_dice_events(initial_events, action_id=f"{turn_id}:engine:begin")
            self._sync_progress()
            narration, events = self._run_loop(player_input, initial_events)
            final_diff = snapshot_diff(turn_before, self.state.snapshot(include_world_memory=False))
            if self.pending_calls or self.pending_dice_purpose:
                self.state.pause_turn(
                    turn_id, narration, self.pending_calls,
                    self.pending_dice_purpose or "", final_diff,
                )
            else:
                self.state.complete_turn(turn_id, narration, final_diff)
                self.pending_turn_id = None
            return {
                "turn_id": turn_id,
                "narration": narration,
                "events": events,
                "event_records": self.state.events(turn_id),
                "state_diff": final_diff,
                "state": self.state.snapshot(),
            }
        except Exception as e:
            final_diff = snapshot_diff(turn_before, self.state.snapshot(include_world_memory=False))
            if self.pending_calls or self.pending_dice_purpose:
                self.state.pause_turn(
                    turn_id, str(e), self.pending_calls,
                    self.pending_dice_purpose or "", final_diff,
                )
            else:
                self.state.fail_turn(turn_id, str(e))
            raise TurnFailed(turn_id, str(e))
        finally:
            self._current_turn_id = None
            if not self.pending_calls and not self.pending_dice_purpose:
                self.rules.clear_player_dice()

    def _ensure_roll_request(self, action_id, purpose, participant_id=None):
        if not self._current_turn_id or not action_id:
            return None
        request_id = f"{action_id}:roll:{purpose}"
        if self.state.roll_request(request_id):
            return request_id
        values = []
        mode = None
        advantage = 0
        for spec in self.rules.player_dice:
            if spec.get("purpose") == purpose or (
                not spec.get("purpose") and self.pending_dice_purpose == purpose
            ):
                values = list(spec.get("values") or [])
                mode = spec.get("mode")
                advantage = spec.get("advantage", 0)
                break
        self.state.record_roll_request(
            request_id, self._current_turn_id, participant_id or self.actor_id,
            purpose, values, mode=mode, advantage=advantage, action_id=action_id,
        )
        return request_id

    def _supply_roll_requests(self, specs):
        for spec in specs:
            purpose = spec.get("purpose")
            if not purpose:
                continue
            for request in self.state.pending_roll_requests(self.actor_id):
                if request["purpose"] == purpose:
                    self.state.resolve_roll_request(
                        request["id"], status="pending", values=spec.get("values"),
                        mode=spec.get("mode"), advantage=spec.get("advantage", 0),
                    )
                    break

    def _resolve_action_roll(self, action_id, result):
        for request in self.state.pending_roll_requests(self.actor_id):
            if request.get("action_id") == action_id:
                values = result.get("rolls")
                if values is None and result.get("dice_roll") is not None:
                    values = [result["dice_roll"]]
                self.state.resolve_roll_request(
                    request["id"], status="failed" if result.get("refused") else "resolved",
                    values=values, result=result,
                )
                return

    def _record_action_result(self, action_id, result, before, after, dice_request=False):
        diff = snapshot_diff(before, after)
        if dice_request:
            self.state.record_event(
                self._current_turn_id, f"{action_id}:dice", "dice_required", result, diff
            )
            return
        event_type = result.get("event") or result.get("action") or "tool_result"
        self.state.record_event(
            self._current_turn_id, action_id, event_type, result, diff
        )
        if self._has_dice_request(result):
            self.state.record_event(
                self._current_turn_id, f"{action_id}:dice", "dice_required", result, diff
            )

    def _record_engine_events(self, events, action_id, before=None, after=None):
        diff = snapshot_diff(before, after) if before is not None and after is not None else None
        for index, event in enumerate(events):
            event_type = event.get("event") or event.get("action") or "engine_event"
            self.state.record_event(
                self._current_turn_id, f"{action_id}:event:{index}", event_type,
                event, diff if index == 0 else None,
            )

    def _track_dice_events(self, events, action_id=None):
        for event in self._flatten_events(events):
            if event.get("event") == "dice_required" or event.get("dice_required"):
                purpose = event.get("purpose") or event.get("dice_required") or "dice"
                self.pending_dice_purpose = purpose
                request_action_id = action_id or f"{self._current_turn_id}:auto:{purpose}"
                if purpose == "death_save" and not self.pending_calls:
                    request_action_id = f"{request_action_id}:death_save"
                    self.pending_calls = [{
                        "name": "wait", "args": {}, "action_id": request_action_id,
                        "call_id": request_action_id,
                    }]
                if event.get("pending_combat") and not self.pending_calls:
                    request_action_id = f"{request_action_id}:begin_combat"
                    self.pending_calls = [{
                        "name": "begin_combat", "args": {}, "action_id": request_action_id,
                        "call_id": request_action_id,
                    }]
                self._ensure_roll_request(request_action_id, purpose)
                self._sync_progress()

    def _has_dice_request(self, event):
        return any(
            item.get("event") == "dice_required" or item.get("dice_required")
            for item in self._flatten_events([event])
        )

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

    def _take_pending_response(self):
        if not self.pending_calls:
            return None
        calls = self.pending_calls
        self.pending_calls = []
        return {
            "content": None,
            "tool_calls": [
                {
                    "id": call.get("call_id") or call.get("action_id") or f"resume-{index}",
                    "action_id": call.get("action_id") or f"resume-{index}",
                    "name": call["name"], "args": dict(call["args"]),
                }
                for index, call in enumerate(calls)
            ],
        }

    def _normalize_tool_response(self, response):
        calls = []
        for index, call in enumerate(response["tool_calls"]):
            item = dict(call)
            item["call_id"] = item.get("id") or item.get("action_id") or f"call-{index}"
            if not item.get("action_id"):
                if str(item.get("id") or "").startswith("resume-"):
                    item["action_id"] = f"{self._current_turn_id}:resume:{index}"
                else:
                    self._action_counter += 1
                    item["action_id"] = f"{self._current_turn_id}:action:{self._action_counter}"
            calls.append(item)
        normalized = dict(response)
        normalized["tool_calls"] = calls
        return normalized

    def _run_loop(self, player_input, initial_events):
        if (self.pending_calls or self.pending_dice_purpose) and not self.resume_pending:
            event = {
                "event": "dice_required",
                "purpose": self.pending_dice_purpose or "dice",
                "reason": "waiting for player dice",
            }
            return self._fallback_narration([event]), [event]
        pending_response = self._take_pending_response() if self.resume_pending else None
        self.resume_pending = False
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
            response = pending_response or self.llm.complete(messages, TOOL_SCHEMAS)
            pending_response = None
            if not response["tool_calls"]:
                text = _text(response["content"])
                if tool_called:
                    if text.strip():
                        return self._grounded_narration(text, events), events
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
            response = self._normalize_tool_response(response)
            messages.append(self._assistant_tool_message(response))
            metadata_only = True
            engine_update = False
            dice_paused = False
            for call_index, call in enumerate(response["tool_calls"]):
                name = call["name"]
                action_id = call["action_id"]
                scheduler_refusal = False
                dice_request = False
                before = None
                after = None
                if dice_paused:
                    scheduler_refusal = True
                    result = {
                        "refused": True, "reason": "waiting for player dice",
                        "dice_required": self.pending_dice_purpose or "dice",
                    }
                elif advanced and name not in METADATA_TOOLS:
                    result = {"refused": True, "reason": "turn already ended"}
                elif (
                    name in ACTION_TOOLS and action_used
                    and self.state.combat() and self.state.combat().get("active")
                ):
                    result = {"refused": True, "reason": "one action per turn"}
                else:
                    existing = self.state.event_by_action_id(action_id)
                    if existing is not None:
                        result = existing["payload"]
                        self._resolve_action_roll(action_id, result)
                    else:
                        before = self.state.snapshot(include_world_memory=False)
                        try:
                            result = execute_tool(
                                self.rules, self.state, self.actor_id, name, call["args"]
                            )
                        except DiceError as e:
                            if not isinstance(e, DiceRequired):
                                self.rules.clear_player_dice()
                            result = {
                                "refused": True, "reason": str(e),
                                "dice_required": e.purpose or "dice",
                            }
                            self.pending_dice_purpose = result["dice_required"]
                            self.pending_calls = response["tool_calls"][call_index:]
                            dice_paused = True
                            dice_request = True
                            self._ensure_roll_request(action_id, result["dice_required"])
                        except Exception as e:
                            result = {"refused": True, "reason": f"engine error: {e}"}
                        after = self.state.snapshot(include_world_memory=False)
                        self._record_action_result(
                            action_id, result, before, after, dice_request=dice_request
                        )
                        if not dice_request:
                            self._resolve_action_roll(action_id, result)
                events.append(result)
                if not scheduler_refusal:
                    self._track_dice_events([result], action_id=action_id)
                self._sync_progress()
                if (
                    not scheduler_refusal and result.get("refused")
                    and not self._has_dice_request(result)
                    and (self.pending_calls or self.pending_dice_purpose)
                ):
                    self.pending_calls = []
                    self.pending_dice_purpose = None
                    self._sync_progress()
                if not result.get("refused"):
                    if name in ACTION_TOOLS:
                        action_used = True
                    if name not in METADATA_TOOLS:
                        metadata_only = False
                        if not self._has_dice_request(result):
                            self.pending_dice_purpose = None
                            self.pending_calls = []
                            self._sync_progress()
                    if name not in METADATA_TOOLS:
                        engine_before = self.state.snapshot(include_world_memory=False)
                        end_event = self.rules.check_end(self.state)
                        if name == "wait":
                            if end_event:
                                events.append(end_event)
                                self._record_engine_events(
                                    [end_event], f"{action_id}:engine:check_end",
                                    engine_before, self.state.snapshot(include_world_memory=False),
                                )
                            else:
                                follow_up = self.rules.advance_to_player_turn(self.state)
                                events.extend(follow_up)
                                self._record_engine_events(
                                    follow_up, f"{action_id}:engine:wait",
                                    engine_before, self.state.snapshot(include_world_memory=False),
                                )
                                self._track_dice_events(follow_up, action_id=f"{action_id}:wait")
                            advanced = True
                        elif end_event:
                            events.append(end_event)
                            self._record_engine_events(
                                [end_event], f"{action_id}:engine:check_end",
                                engine_before, self.state.snapshot(include_world_memory=False),
                            )
                            advanced = True
                        if end_event or name == "wait":
                            engine_update = True
                        self._sync_progress()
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

    def _flatten_events(self, events):
        for event in events:
            yield event
            for key in ("events", "opportunity_attacks", "targets", "participants"):
                nested = event.get(key)
                if isinstance(nested, list):
                    yield from self._flatten_events(nested)

    def _unsupported_narration(self, text, events):
        flattened = list(self._flatten_events(events))
        lower = text.lower()
        if re.search(r"\bplayer rolled\b|\bface dice:|\braw faces:|\bfinal totals:|\bengine result:|\bcurrent state:", lower):
            return True
        if re.search(
            r"\b(no path|no road|closed loop|whole world|no hidden|no concealed|"
            r"no map|no rope|no key|no city|no merchant|no footprints|no loose stones)\b",
            lower,
        ):
            return True
        moved = any(
            event.get("action") in ("move", "flee") and not event.get("refused")
            for event in flattened
        )
        if re.search(
            r"\byou(?:'re| are)? now (?:in|at)\b|"
            r"\byou (?:move|moved|slip|slid|travel|travelled|enter|entered|go|went|walk|walked|step|stepped)\b",
            lower,
        ) and not moved:
            return True
        changed_inventory = any(
            event.get("action") in ("purchase", "sale", "equip", "loot", "use_item")
            or event.get("event") == "discovery"
            for event in flattened
        )
        if re.search(
            r"\byou (?:take|took|loot|looted|found|picked up|acquired|equip|equipped|buy|bought|purchase|purchased)\b|"
            r"\b(?:gold|coins?|items?|inventory) (?:now|increased|added)\b",
            lower,
        ) and not changed_inventory:
            return True
        monster_attacked = any(
            event.get("attacker") and event.get("attacker") != "Ada"
            for event in flattened
        )
        if re.search(
            r"\b(wolf|bandit|rat|skeleton|monster|enemy)\b[^.!?]*\b(attacks?|hits?|misses?|lunges?|slashes?|bites?)\b",
            lower,
        ) and not monster_attacked:
            return True
        combat_event = any(
            event.get("event") in ("encounter", "victory", "defeat", "death_save", "stable")
            or event.get("action") in ("attack", "offhand_attack", "cast_spell", "wait")
            or event.get("combat_started")
            for event in flattened
        )
        if re.search(r"\b(combat begins|initiative|round \d+)\b", lower) and not combat_event:
            return True
        damage_event = any(
            event.get("attacker") or event.get("action") in ("attack", "offhand_attack", "cast_spell")
            or event.get("event") in ("victory", "defeat", "death_save", "stable")
            for event in flattened
        )
        if re.search(r"\b(damage|dead|death|victory|killed)\b", lower) and not damage_event:
            return True
        return False

    def _grounded_narration(self, text, events):
        if any(event.get("observations") for event in self._flatten_events(events)):
            return self._fallback_narration(events)
        if self._unsupported_narration(text, events):
            return self._fallback_narration(events)
        return text

    def _narrate(self, messages, events):
        for _ in range(3):
            response = self.llm.complete(messages)
            text = _text(response["content"])
            if text.strip():
                return self._grounded_narration(text, events)
            messages = messages + [{
                "role": "user",
                "content": "Narrate what happens in character now. Describe the dice results and every engine event.",
            }]
        return self._fallback_narration(events)

    def _fallback_narration(self, events):
        reasons = []
        lines = []
        dice_requests = []
        for e in events:
            if e.get("refused"):
                if e.get("dice_required"):
                    dice_requests.append(e)
                    continue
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
                if e.get("skill"):
                    label = f"{e.get('ability', '').title()} ({e.get('skill').title()})"
                if e.get("auto_success"):
                    lines.append(f"{label}: automatic success.")
                else:
                    outcome = "succeeds" if e.get("success") else "fails"
                    lines.append(
                        f"{label}: total {e.get('total')} vs DC {e.get('dc')} — {outcome}."
                    )
                lines.extend(e.get("observations", []))
                if e.get("skill") == "perception" and not e.get("observations"):
                    lines.append("The engine has no additional details to report.")
            elif e.get("action") == "remember":
                record = e.get("record", {})
                lines.append(f"Remembered {record.get('subject')}: {record.get('fact')}")
            elif e.get("action") == "recall":
                records = e.get("records", [])
                if records:
                    for record in records[:3]:
                        lines.append(f"{record.get('subject')}: {record.get('fact')}")
                else:
                    lines.append("I have no world-memory record of that. What do you do?")
            elif e.get("action") in ("move", "flee"):
                nested = list(self._flatten_events(e.get("opportunity_attacks", [])))
                stopped = any(
                    event.get("event") in ("unconscious", "defeat") for event in nested
                )
                lines.append(
                    f"You remain in {e.get('room')}." if stopped else f"You move to {e.get('room')}."
                )
                for attack in nested:
                    if attack.get("attacker"):
                        lines.append(
                            f"{attack.get('attacker')} attacks you: "
                            f"{'hit for ' + str(attack.get('damage')) if attack.get('hit') else 'miss'}."
                        )
                    elif attack.get("event") == "unconscious":
                        lines.append("You fall unconscious at 0 HP.")
                    elif attack.get("event") == "defeat":
                        lines.append("You are dead. Defeat.")
                for event in self._flatten_events(e.get("events", [])):
                    if event.get("event") == "discovery":
                        lines.append(f"You find {event.get('gold')} gold in {event.get('room')}.")
                    elif event.get("event") == "encounter":
                        lines.append(f"A {event.get('monster')} appears in {event.get('room')}.")
                    elif event.get("event") == "dice_required":
                        dice_requests.append(event)
            elif e.get("action") == "use_item":
                lines.append(f"You use your {e.get('item')} and recover to {e.get('hp')} hp.")
            elif e.get("action") == "stand":
                lines.append("You right yourself and end the Prone condition.")
            elif e.get("action") == "combat_started":
                lines.append("Combat begins.")
            elif e.get("event") == "dice_required":
                dice_requests.append(e)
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
        if not dice_requests and self.pending_dice_purpose:
            dice_requests.append({"purpose": self.pending_dice_purpose})
        if dice_requests:
            purposes = list(dict.fromkeys(
                request.get("purpose") or request.get("dice_required") or "dice"
                for request in dice_requests
            ))
            label = " and ".join(purpose.replace("_", " ") for purpose in purposes)
            lines.insert(
                0,
                f"Dice needed for {label}: type what you physically rolled, labeled face/raw "
                "or total/final (for example: face 17, total 20, or damage face 6).",
            )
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
