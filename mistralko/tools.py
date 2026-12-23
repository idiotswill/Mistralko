from . import srd_data
from .rules import EXPLORATION_ACTIONS


def _action_description(name, fallback):
    text = srd_data.action_text(name)
    return text if text else fallback


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_state",
            "description": "Read the game state: characters, monsters, combat, conditions, action economy. Use recall for world memory. Free to use.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "attempt",
            "description": "Resolve any described action with an ability check. Outside combat this is free-form exploration; in combat it uses your action. Choose an appropriate ability and DC, or use auto_success for a trivial action. This only rolls a check: it does not move, pay, rest, or change inventory. Do not use this for attacks or spells.",
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "ability": {"type": "string", "enum": ["strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma"]},
                    "dc": {"type": "integer", "minimum": 1, "maximum": 30},
                    "advantage": {"type": "integer", "enum": [-1, 0, 1]},
                    "skill": {"type": "string", "description": "Optional SRD skill name, such as stealth or persuasion."},
                    "tool": {"type": "string", "description": "Optional proficient tool, such as thieves_tools."},
                    "bonus": {"type": "integer", "description": "Optional circumstantial modifier."},
                    "auto_success": {"type": "boolean"},
                },
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "attack",
            "description": "Take the Attack action: " + _action_description("Attack", "Attack a monster in your room."),
            "parameters": {
                "type": "object",
                "properties": {"target_id": {"type": "string"}},
                "required": ["target_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "offhand_attack",
            "description": "Bonus action: attack with your off-hand after an Attack action this turn (two-weapon fighting).",
            "parameters": {
                "type": "object",
                "properties": {"target_id": {"type": "string"}},
                "required": ["target_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cast_spell",
            "description": "Take the Cast a Spell action. M2 subset: only 'fireball' (Dexterity saving throw, DC 15, 2d6 damage, half on success) against all monsters in your room.",
            "parameters": {
                "type": "object",
                "properties": {"spell": {"type": "string"}},
                "required": ["spell"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stand",
            "description": "Right yourself from Prone, spending half your Speed of movement. Does not end your turn.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dash",
            "description": "Take the Dash action: " + _action_description("Dash", "Gain extra movement."),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "disengage",
            "description": "Take the Disengage action: " + _action_description("Disengage", "Your movement doesn't provoke opportunity attacks."),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dodge",
            "description": "Take the Dodge action: " + _action_description("Dodge", "Defend yourself; incoming attack rolls have disadvantage until your next turn."),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "help",
            "description": "Take the Help action: " + _action_description("Help", "Impose disadvantage on a monster's next attack."),
            "parameters": {
                "type": "object",
                "properties": {"target_id": {"type": "string"}},
                "required": ["target_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "hide",
            "description": "Take the Hide action: " + _action_description("Hide", "Become hidden; monsters cannot target you until your next turn or until you act."),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ready",
            "description": "Take the Ready action: " + _action_description("Ready", "Readies an attack that triggers when a monster enters your room (uses your reaction)."),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "use_item",
            "description": "Use an object: drink a potion to heal 4 hp. Costs your action in combat.",
            "parameters": {
                "type": "object",
                "properties": {"item": {"type": "string"}},
                "required": ["item"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buy_item",
            "description": "Purchase SRD equipment or adventuring gear with the character's currency.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string"},
                    "quantity": {"type": "integer", "minimum": 1},
                },
                "required": ["item_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sell_item",
            "description": "Sell equipment or adventuring gear for half its SRD value.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string"},
                    "quantity": {"type": "integer", "minimum": 1},
                },
                "required": ["item_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "equip_item",
            "description": "Equip a weapon, suit of armor, or shield already in the character's inventory.",
            "parameters": {
                "type": "object",
                "properties": {"item_id": {"type": "string"}},
                "required": ["item_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move",
            "description": "Move to another known room (uses movement, not your action). Leaving monsters provokes one opportunity attack (your reaction).",
            "parameters": {
                "type": "object",
                "properties": {"room": {"type": "string"}},
                "required": ["room"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "flee",
            "description": "Flee to the safe room (uses movement). Provokes opportunity attacks unless you disengaged.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "persuade",
            "description": "Attempt a Charisma (DC 13) persuasion check. Optionally name an NPC to remember the outcome.",
            "parameters": {
                "type": "object",
                "properties": {"description": {"type": "string"}, "target": {"type": "string"}},
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "intimidate",
            "description": "Attempt a Charisma (DC 13) intimidation check. Optionally name an NPC to remember the outcome.",
            "parameters": {
                "type": "object",
                "properties": {"description": {"type": "string"}, "target": {"type": "string"}},
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "deceive",
            "description": "Attempt a Charisma (DC 13) deception check. Optionally name an NPC or world flag to remember the outcome.",
            "parameters": {
                "type": "object",
                "properties": {"description": {"type": "string"}, "target": {"type": "string"}},
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "investigate",
            "description": "Attempt an Intelligence (DC 12) investigation check to examine a person, place, or clue.",
            "parameters": {
                "type": "object",
                "properties": {"description": {"type": "string"}, "target": {"type": "string"}},
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "perceive",
            "description": "Attempt a Wisdom (DC 12) perception check to notice something in the environment.",
            "parameters": {
                "type": "object",
                "properties": {"description": {"type": "string"}, "target": {"type": "string"}},
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": "Record a durable NPC disposition, quest, or world flag after a meaningful event. Use kind npc, quest, flag, or fact.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string"}, "fact": {"type": "string"},
                    "kind": {"type": "string"}, "disposition": {"type": "integer"},
                },
                "required": ["subject", "fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall",
            "description": "Retrieve relevant world-memory records by NPC/subject or a search query. Free to use.",
            "parameters": {
                "type": "object",
                "properties": {"subject": {"type": "string"}, "query": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wait",
            "description": "End your turn without taking an action. Monsters then take their turns.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def _string_arg(args, name):
    value = args.get(name)
    if isinstance(value, list):
        if len(value) == 1:
            value = value[0]
        else:
            return None, f"{name} must be one value at a time, got {value}"
    if not isinstance(value, str):
        return None, f"{name} must be a string"
    return value, None


def _optional_string_arg(args, name, default=None):
    if name not in args or args[name] is None:
        return default, None
    return _string_arg(args, name)


def execute_tool(rules, state, actor_id, name, args):
    if not isinstance(args, dict):
        return {"refused": True, "reason": "engine error: tool arguments must be an object"}
    if name == "get_state":
        return rules.get_state_tool(state)
    if name == "attempt":
        description, error = _string_arg(args, "description")
        if error:
            return {"refused": True, "reason": error}
        ability, error = _optional_string_arg(args, "ability", "dexterity")
        if error:
            return {"refused": True, "reason": error}
        skill, error = _optional_string_arg(args, "skill")
        if error:
            return {"refused": True, "reason": error}
        tool, error = _optional_string_arg(args, "tool")
        if error:
            return {"refused": True, "reason": error}
        return rules.attempt(
            state, actor_id, description, ability=ability,
            dc=args.get("dc", 12), advantage=args.get("advantage", 0),
            auto_success=args.get("auto_success", False), skill=skill,
            tool=tool, bonus=args.get("bonus", 0),
        )
    if name in EXPLORATION_ACTIONS:
        description, error = _string_arg(args, "description")
        if error:
            return {"refused": True, "reason": error}
        target, error = _optional_string_arg(args, "target")
        if error:
            return {"refused": True, "reason": error}
        return rules.exploration_action(state, actor_id, name, description, target)
    if name == "remember":
        subject, error = _string_arg(args, "subject")
        if error:
            return {"refused": True, "reason": error}
        fact, error = _string_arg(args, "fact")
        if error:
            return {"refused": True, "reason": error}
        kind, error = _optional_string_arg(args, "kind", "fact")
        if error:
            return {"refused": True, "reason": error}
        try:
            record = state.remember(
                subject, fact, kind=kind, disposition=args.get("disposition", 0)
            )
        except (TypeError, ValueError) as e:
            return {"refused": True, "reason": str(e)}
        return {"action": "remember", "record": record}
    if name == "recall":
        subject, error = _optional_string_arg(args, "subject")
        if error:
            return {"refused": True, "reason": error}
        query, error = _optional_string_arg(args, "query")
        if error:
            return {"refused": True, "reason": error}
        try:
            records = state.world_memory(subject=subject, query=query, limit=20)
        except (TypeError, ValueError) as e:
            return {"refused": True, "reason": str(e)}
        return {"action": "recall", "records": records}
    if name == "wait":
        return {"action": "wait"}
    if name == "begin_combat":
        return rules.begin_combat(state, actor_id)
    if name == "attack":
        target_id, error = _string_arg(args, "target_id")
        if error:
            return {"refused": True, "reason": error}
        return rules.attack(state, actor_id, target_id)
    if name == "offhand_attack":
        target_id, error = _string_arg(args, "target_id")
        if error:
            return {"refused": True, "reason": error}
        return rules.offhand_attack(state, actor_id, target_id)
    if name == "cast_spell":
        spell, error = _string_arg(args, "spell")
        if error:
            return {"refused": True, "reason": error}
        return rules.cast_spell(state, actor_id, spell)
    if name == "stand":
        return rules.stand(state, actor_id)
    if name == "dash":
        return rules.dash(state, actor_id)
    if name == "disengage":
        return rules.disengage(state, actor_id)
    if name == "dodge":
        return rules.dodge(state, actor_id)
    if name == "help":
        target_id, error = _string_arg(args, "target_id")
        if error:
            return {"refused": True, "reason": error}
        return rules.help(state, actor_id, target_id)
    if name == "hide":
        return rules.hide(state, actor_id)
    if name == "ready":
        return rules.ready(state, actor_id)
    if name == "use_item":
        item, error = _string_arg(args, "item")
        if error:
            return {"refused": True, "reason": error}
        return rules.use_item(state, actor_id, item)
    if name in ("buy_item", "sell_item", "equip_item"):
        item_id, error = _string_arg(args, "item_id")
        if error:
            return {"refused": True, "reason": error}
        if name == "buy_item":
            return rules.buy_item(state, actor_id, item_id, args.get("quantity", 1))
        if name == "sell_item":
            return rules.sell_item(state, actor_id, item_id, args.get("quantity", 1))
        return rules.equip_item(state, actor_id, item_id)
    if name == "move":
        room, error = _string_arg(args, "room")
        if error:
            return {"refused": True, "reason": error}
        return rules.move(state, actor_id, room)
    if name == "flee":
        return rules.flee(state, actor_id)
    return {"refused": True, "reason": f"unknown tool: {name}"}
