from . import srd_data


def _action_description(name, fallback):
    text = srd_data.action_text(name)
    return text if text else fallback


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_state",
            "description": "Read the full game state: characters, monsters, combat, conditions, action economy. Free to use.",
            "parameters": {"type": "object", "properties": {}},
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


def execute_tool(rules, state, actor_id, name, args):
    if name == "get_state":
        return rules.get_state_tool(state)
    if name == "wait":
        return {"action": "wait"}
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
    if name == "move":
        room, error = _string_arg(args, "room")
        if error:
            return {"refused": True, "reason": error}
        return rules.move(state, actor_id, room)
    if name == "flee":
        return rules.flee(state, actor_id)
    return {"refused": True, "reason": f"unknown tool: {name}"}
