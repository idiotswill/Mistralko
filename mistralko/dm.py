import json

from .tools import TOOL_SCHEMAS, execute_tool

SYSTEM_PROMPT = """You are the Dungeon Master for a text-based tabletop combat game.
Interpret the player's action, use the provided tools to interact with the game state,
and narrate what happens. Take only ONE action per turn (attack, move, flee, or use an
item); you may read the state freely before acting. Rules and state changes happen ONLY
through tool calls and the engine's responses - never invent state changes in your
narration. If a tool refuses an action, explain the refusal to the player in character.
After your action, narrate EVERY engine event in order: initiative, dice rolls, hits,
damage, monster actions, and deaths. Keep narration vivid but concise."""

ACTION_TOOLS = ("attack", "move", "flee", "use_item")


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
                "content": SYSTEM_PROMPT + "\n\nGAME STATE:\n" + json.dumps(self.state.snapshot()),
            }
        ]
        for turn in self.state.history():
            messages.append({"role": "user", "content": turn["player_input"]})
            messages.append({"role": "assistant", "content": turn["narration"]})
        events = list(initial_events)
        if events:
            messages.append({"role": "user", "content": "ENGINE RESULT: " + json.dumps(events)})
        messages.append({"role": "user", "content": player_input})
        acted = False
        for _ in range(6):
            response = self.llm.complete(messages, TOOL_SCHEMAS)
            if not response["tool_calls"]:
                return _text(response["content"]), events
            messages.append(self._assistant_tool_message(response))
            for call in response["tool_calls"]:
                if acted and call["name"] in ACTION_TOOLS:
                    result = {"refused": True, "reason": "one action per turn"}
                else:
                    try:
                        result = execute_tool(
                            self.rules, self.state, self.actor_id, call["name"], call["args"]
                        )
                    except Exception as e:
                        result = {"refused": True, "reason": f"engine error: {e}"}
                events.append(result)
                follow_up = []
                if result.get("action") in ACTION_TOOLS and not result.get("refused"):
                    acted = True
                    end_event = self.rules.check_end(self.state)
                    if end_event:
                        follow_up = [end_event]
                    else:
                        follow_up = self.rules.advance_to_player_turn(self.state)
                    events.extend(follow_up)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps({"result": result, "events": follow_up}),
                })
            if acted:
                break
        response = self.llm.complete(messages)
        return _text(response["content"]), events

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
