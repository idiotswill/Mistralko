TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_state",
            "description": "Read the full game state: characters, monsters, combat, rooms.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "attack",
            "description": "Attack a monster in your room. Requires active combat and your turn.",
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
            "name": "move",
            "description": "Move to another known room. Leaving monsters provokes opportunity attacks.",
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
            "description": "Flee combat to the safe room, provoking opportunity attacks.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "use_item",
            "description": "Use a consumable from your inventory. A potion heals 4 hp.",
            "parameters": {
                "type": "object",
                "properties": {"item": {"type": "string"}},
                "required": ["item"],
            },
        },
    },
]


def execute_tool(rules, state, actor_id, name, args):
    if name == "get_state":
        return rules.get_state_tool(state)
    if name == "attack":
        return rules.attack(state, actor_id, args.get("target_id"))
    if name == "move":
        return rules.move(state, actor_id, args.get("room"))
    if name == "flee":
        return rules.flee(state, actor_id)
    if name == "use_item":
        return rules.use_item(state, actor_id, args.get("item"))
    return {"refused": True, "reason": f"unknown tool: {name}"}
