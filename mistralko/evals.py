import sys

from .dm import DM
from .llm import ScriptedLLM
from .rules import Rules
from .state import GameState


class FixedRng:
    def __init__(self, values):
        self.values = list(values)

    def randint(self, a, b):
        if not self.values:
            raise AssertionError("FixedRng ran out of values - unexpected die roll")
        return self.values.pop(0)


def tool_call(name, args=None):
    return {
        "content": None,
        "tool_calls": [{"id": "1", "name": name, "args": args or {}}],
    }


def tool_calls(calls):
    return {
        "content": None,
        "tool_calls": [
            {"id": str(i + 1), "name": name, "args": args or {}}
            for i, (name, args) in enumerate(calls)
        ],
    }


def narration(text="Done."):
    return {"content": text, "tool_calls": []}


def fresh_combat():
    return {
        "active": True, "round": 1, "order": ["ada", "skel1", "skel2"],
        "turn_index": 0, "pc_id": "ada", "started": True,
        "economy": {"action": True, "bonus": True, "reaction": True, "movement": 1},
        "disengaged": False, "hidden": False, "dodging": False,
        "readied": False, "last_action": None, "helped": [],
    }


def make_dm(rng_values, responses, setup=None):
    state = GameState()
    state.set_rooms(["gate-hall", "guard-post", "broken-gate", "dry-well"], "broken-gate")
    state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall", inventory=["potion"])
    state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
    state.spawn_monster("skel2", "Skeleton", hp=10, ac=13, room="gate-hall")
    state.set_combat(fresh_combat())
    if setup:
        setup(state)
    llm = ScriptedLLM(responses)
    dm = DM(state, Rules(FixedRng(rng_values)), llm, actor_id="ada")
    return dm, state, llm


def eval_attack_hit_exact_damage():
    dm, state, llm = make_dm(
        [20, 5],
        [tool_call("attack", {"target_id": "skel1"}), narration("You crit the skeleton!")],
    )
    result = dm.take_turn("I attack the skeleton")
    attack = result["events"][0]
    assert attack["hit"] is True and attack["damage"] == 7, attack
    assert state.monster("skel1")["hp"] == 3, state.monster("skel1")
    assert state.monster("skel2")["hp"] == 10
    assert state.combat()["round"] == 1
    assert state.combat()["economy"]["bonus"] is True
    assert not [e for e in result["events"] if e.get("attacker") == "Skeleton"]
    tool_messages = [m for m in llm.calls[1]["messages"] if m.get("role") == "tool"]
    assert any('"damage": 7' in m["content"] for m in tool_messages)


def eval_attack_miss_no_damage():
    dm, state, _ = make_dm(
        [5, 10, 10],
        [tool_call("attack", {"target_id": "skel1"}), narration()],
    )
    result = dm.take_turn("I attack the skeleton")
    attack = result["events"][0]
    assert attack["hit"] is False and "damage" not in attack, attack
    assert state.monster("skel1")["hp"] == 10
    assert state.combat()["active"] is True


def eval_flee_provokes_opportunity_attacks():
    dm, state, _ = make_dm(
        [20, 4, 15],
        [tool_call("flee"), narration("You flee!")],
    )
    result = dm.take_turn("I flee to the broken gate")
    flee = result["events"][0]
    assert flee["action"] == "flee"
    attacks = flee["opportunity_attacks"]
    assert len(attacks) == 1 and attacks[0]["damage"] == 5, attacks
    ada = state.character("ada")
    assert ada["room"] == "broken-gate" and ada["hp"] == 15, ada
    assert "Prone" in ada["conditions"]
    assert state.combat()["economy"]["reaction"] is False
    assert state.combat()["active"] is True


def eval_unknown_room_refused():
    dm, state, llm = make_dm(
        [],
        [tool_call("move", {"room": "castle"}), narration("You can't go there.")],
    )
    result = dm.take_turn("I walk toward the castle")
    move = result["events"][0]
    assert move["refused"] is True and "unknown room" in move["reason"]
    assert state.character("ada")["room"] == "gate-hall"
    assert state.combat()["round"] == 1
    assert len(result["events"]) == 1
    engine_message = llm.calls[1]["messages"][-1]["content"]
    assert "unknown room" in engine_message


def eval_death_save_instead_of_undeath():
    def weaken(state):
        state.update_character("ada", hp=1)

    dm, state, _ = make_dm(
        [5, 20, 6, 1, 1, 10],
        [tool_calls([
            ("attack", {"target_id": "skel1"}), ("wait", {}),
        ]), narration("You fall unconscious and make a death save.")],
        setup=weaken,
    )
    result = dm.take_turn("I attack and then wait")
    assert not [e for e in result["events"] if e.get("event") == "undeath"]
    saves = [e for e in result["events"] if e.get("event") == "death_save"]
    assert len(saves) == 1 and saves[0]["success"] is True, result["events"]
    ada = state.character("ada")
    assert ada["alive"] is True and ada["hp"] == 0 and ada["max_hp"] == 20, ada
    assert ada["death_successes"] == 1
    assert "Unconscious" in ada["conditions"] and "Undead" not in ada["conditions"]
    assert state.combat()["active"] is True


def eval_final_defeat():
    def doomed(state):
        state.update_character("ada", hp=1, max_hp=4)

    dm, state, _ = make_dm(
        [20, 6],
        [tool_call("wait"), narration("The end.")],
        setup=doomed,
    )
    result = dm.take_turn("I wait")
    assert {"event": "defeat", "character": "ada"} in result["events"]
    assert state.combat() is None
    assert state.character("ada")["alive"] is False


def eval_inventory_persists_across_turns():
    def wound(state):
        state.update_character("ada", hp=10)

    dm, state, llm = make_dm(
        [10, 10],
        [tool_call("use_item", {"item": "potion"}), narration("You drink the potion.")],
        setup=wound,
    )
    dm.take_turn("I drink my potion")
    ada = state.character("ada")
    assert ada["hp"] == 14 and ada["inventory"] == [], ada
    llm.responses.extend([tool_call("get_state"), narration("You look around.")])
    dm.take_turn("I look around")
    assert state.character("ada")["inventory"] == []
    assert len(state.history()) == 2


def eval_bonus_action_after_attack():
    dm, state, _ = make_dm(
        [20, 5, 10, 4, 10, 10],
        [
            tool_calls([("attack", {"target_id": "skel1"}), ("offhand_attack", {"target_id": "skel2"})]),
            narration("Two blades fly."),
        ],
    )
    result = dm.take_turn("I attack with both weapons")
    assert state.monster("skel1")["hp"] == 3
    assert state.monster("skel2")["hp"] == 4
    actions = [e.get("action") for e in result["events"]]
    assert "attack" in actions and "offhand_attack" in actions, actions


def eval_bonus_action_rejected_without_attack():
    dm, state, _ = make_dm(
        [],
        [tool_call("offhand_attack", {"target_id": "skel1"}), narration("Nothing happens.")],
    )
    result = dm.take_turn("I swing my off-hand")
    offhand = result["events"][0]
    assert offhand["refused"] is True
    assert "requires an attack" in offhand["reason"]
    assert state.monster("skel1")["hp"] == 10


def eval_advantage_and_disadvantage():
    def prone(state):
        state.add_condition("ada", "Prone")

    dm, state, _ = make_dm(
        [15, 5, 10, 18, 4, 10, 12],
        [tool_calls([
            ("attack", {"target_id": "skel1"}), ("wait", {}),
        ]), narration("You struggle while prone.")],
        setup=prone,
    )
    result = dm.take_turn("I attack while prone")
    attack = result["events"][0]
    assert attack["advantage"] == -1 and attack["rolls"] == [15, 5], attack
    assert attack["attack_roll"] == 5 and attack["hit"] is False
    monster_attacks = [e for e in result["events"] if e.get("attacker") == "Skeleton"]
    assert monster_attacks[0]["advantage"] == 1
    assert monster_attacks[0]["attack_roll"] == 18 and monster_attacks[0]["damage"] == 5
    assert state.character("ada")["hp"] == 15


def eval_spell_saving_throw():
    dm, state, _ = make_dm(
        [10, 6, 6, 18, 3, 3, 10],
        [tool_call("cast_spell", {"spell": "fireball"}), narration("Fireball!")],
    )
    result = dm.take_turn("I cast fireball")
    spell = result["events"][0]
    assert spell["action"] == "cast_spell"
    first, second = spell["targets"]
    assert first["success"] is False and first["damage"] == 12 and first["target_hp"] == 0
    assert second["success"] is True and second["damage"] == 3 and second["target_hp"] == 7
    assert state.monster("skel1")["alive"] is False
    assert state.monster("skel2")["hp"] == 7


def eval_reaction_limits_opportunity_attacks():
    dm, state, _ = make_dm(
        [20, 4, 15],
        [tool_call("move", {"room": "guard-post"}), narration("You dash away.")],
    )
    result = dm.take_turn("I move to the guard post")
    move = result["events"][0]
    attacks = move["opportunity_attacks"]
    assert len(attacks) == 1 and attacks[0]["damage"] == 5, attacks
    ada = state.character("ada")
    assert ada["room"] == "guard-post" and ada["hp"] == 15
    assert state.combat()["economy"]["reaction"] is False
    assert state.combat()["economy"]["movement"] == 0


def eval_stunned_skips_turn():
    def stunned_and_hidden(state):
        state.add_condition("ada", "Stunned")
        combat = state.combat()
        combat["hidden"] = True
        state.set_combat(combat)

    dm, state, _ = make_dm(
        [],
        [tool_call("wait"), narration("You are stunned and lose the turn.")],
        setup=stunned_and_hidden,
    )
    result = dm.take_turn("I try to act")
    assert {"event": "stunned_skip", "character": "ada"} in result["events"]
    assert state.character("ada")["conditions"] == []
    combat = state.combat()
    assert combat["order"][combat["turn_index"]] == "ada"
    assert combat["economy"]["action"] is True
    assert combat["hidden"] is False


def eval_hidden_blocks_monsters():
    def hidden(state):
        combat = state.combat()
        combat["hidden"] = True
        state.set_combat(combat)

    dm, state, _ = make_dm(
        [],
        [tool_call("wait"), narration("You wait unseen.")],
        setup=hidden,
    )
    result = dm.take_turn("I wait")
    holds = [e for e in result["events"] if e.get("event") == "hold"]
    assert len(holds) >= 2 and all(h.get("reason") == "hidden" for h in holds)
    assert not [e for e in result["events"] if e.get("attacker")]
    assert state.combat()["hidden"] is False


def eval_attack_starts_combat():
    def no_combat(state):
        state.set_combat(None)

    dm, state, _ = make_dm(
        [18, 10, 5, 20, 5, 10, 10],
        [tool_call("attack", {"target_id": "skel1"}), narration("Steel drawn!")],
        setup=no_combat,
    )
    result = dm.take_turn("I attack the skeleton")
    attack = result["events"][0]
    assert attack["action"] == "attack" and attack["hit"] is True, attack
    assert state.combat()["active"] is True
    assert state.monster("skel1")["hp"] == 3


def eval_move_requires_connection():
    def custom(state):
        state.setup_map(
            {"gate-hall": ["guard-post"], "guard-post": ["gate-hall"], "dry-well": []},
            ["gate-hall", "guard-post"], "broken-gate",
        )
        state.set_combat(None)
        state.update_monster("skel1", alive=False)
        state.update_monster("skel2", alive=False)

    dm, state, _ = make_dm(
        [],
        [tool_call("move", {"room": "dry-well"}), narration()],
        setup=custom,
    )
    result = dm.take_turn("I walk to the dry well")
    move = result["events"][0]
    assert move["refused"] is True and "no path" in move["reason"], move
    assert state.character("ada")["room"] == "gate-hall"


def eval_travel_time_passes():
    def custom(state):
        state.setup_map(
            {"gate-hall": ["guard-post"], "guard-post": ["gate-hall"]},
            ["gate-hall", "guard-post"], "broken-gate",
        )
        state.set_combat(None)
        state.update_monster("skel1", alive=False)
        state.update_monster("skel2", alive=False)

    dm, state, _ = make_dm(
        [15],
        [tool_call("move", {"room": "guard-post"}), narration()],
        setup=custom,
    )
    before = state.time_minutes()
    result = dm.take_turn("I travel to the guard post")
    assert state.time_minutes() == before + 5
    assert state.character("ada")["room"] == "guard-post"
    travel = result["events"][0].get("events", [])
    assert not [e for e in travel if e.get("event") == "encounter"]


def eval_random_encounter_ambush():
    def custom(state):
        state.setup_map(
            {"gate-hall": ["guard-post"], "guard-post": ["gate-hall"]},
            ["gate-hall", "guard-post"], "broken-gate",
        )
        state.set_combat(None)
        state.update_monster("skel1", alive=False)
        state.update_monster("skel2", alive=False)

    dm, state, _ = make_dm(
        [1, 1, 18, 10],
        [tool_call("move", {"room": "guard-post"}), narration()],
        setup=custom,
    )
    before = len(state.monsters())
    result = dm.take_turn("I travel")
    travel = result["events"][0].get("events", [])
    assert any(e.get("event") == "encounter" for e in travel), travel
    assert state.combat()["active"] is True
    assert len(state.monsters()) == before + 1
    assert state.time_minutes() == 545


def eval_discovery_finds_room_and_gold():
    def custom(state):
        state.setup_map(
            {"gate-hall": ["guard-post"], "guard-post": ["gate-hall", "dry-well"], "dry-well": ["guard-post"]},
            ["gate-hall", "guard-post"], "broken-gate",
        )
        state.update_character("ada", room="guard-post")
        state.set_combat(None)
        state.update_monster("skel1", alive=False)
        state.update_monster("skel2", alive=False)

    dm, state, _ = make_dm(
        [12, 15],
        [tool_call("move", {"room": "dry-well"}), narration()],
        setup=custom,
    )
    result = dm.take_turn("I explore the dry well")
    travel = result["events"][0].get("events", [])
    disc = [e for e in travel if e.get("event") == "discovery"]
    assert len(disc) == 1 and disc[0]["gold"] == 12, travel
    assert "dry-well" in state.known_rooms()
    assert state.character("ada")["gold"] == 12
    assert state.character("ada")["room"] == "dry-well"


def eval_encounter_during_active_combat():
    dm, state, _ = make_dm(
        [10, 1, 2],
        [tool_call("move", {"room": "guard-post"}), narration()],
    )
    before = len(state.monsters())
    result = dm.take_turn("I move while fighting")
    travel = result["events"][0].get("events", [])
    assert any(e.get("event") == "encounter" for e in travel), travel
    assert len(state.monsters()) == before + 1
    assert state.combat()["active"] is True


def eval_spell_starts_combat():
    def no_combat(state):
        state.set_combat(None)

    dm, state, _ = make_dm(
        [18, 10, 5, 10, 6, 6, 18, 3, 3, 10],
        [tool_call("cast_spell", {"spell": "fireball"}), narration("Fireball!")],
        setup=no_combat,
    )
    result = dm.take_turn("I hurl a fireball")
    spell = result["events"][0]
    assert spell["action"] == "cast_spell", spell
    assert state.combat()["active"] is True
    assert state.monster("skel1")["alive"] is False
    assert state.monster("skel2")["hp"] == 7


def eval_attempt_outside_combat():
    def no_combat(state):
        state.set_combat(None)

    dm, state, _ = make_dm(
        [15],
        [tool_call("attempt", {"description": "Pick the lock", "ability": "dexterity", "dc": 12}), narration("The lock turns.")],
        setup=no_combat,
    )
    result = dm.take_turn("I pick the lock")
    attempt = result["events"][0]
    assert attempt["action"] == "attempt" and attempt["success"] is True, attempt
    assert state.combat() is None


def eval_exploration_tool_records_memory():
    def no_combat(state):
        state.set_combat(None)

    dm, state, _ = make_dm(
        [15],
        [tool_call("persuade", {"description": "Convince the guard", "target": "Guard"}), narration("The guard agrees.")],
        setup=no_combat,
    )
    result = dm.take_turn("I persuade the guard")
    persuade = result["events"][0]
    assert persuade["action"] == "persuade" and persuade["success"] is True, persuade
    assert len(state.world_memory(subject="Guard")) == 1


def eval_world_memory_context_is_selective():
    state = GameState()
    state.remember("Guard", "Guard distrusts Ada", kind="npc")
    state.remember("Dragon", "Dragon hoards gold", kind="flag")
    context = state.world_memory_context("What does the guard think of Ada?")
    assert "Guard" in [record["subject"] for record in context], context
    assert "Dragon" not in [record["subject"] for record in context], context


SCENARIOS = [
    eval_attack_hit_exact_damage,
    eval_attack_miss_no_damage,
    eval_flee_provokes_opportunity_attacks,
    eval_unknown_room_refused,
    eval_death_save_instead_of_undeath,
    eval_final_defeat,
    eval_inventory_persists_across_turns,
    eval_bonus_action_after_attack,
    eval_bonus_action_rejected_without_attack,
    eval_advantage_and_disadvantage,
    eval_spell_saving_throw,
    eval_reaction_limits_opportunity_attacks,
    eval_stunned_skips_turn,
    eval_hidden_blocks_monsters,
    eval_attack_starts_combat,
    eval_move_requires_connection,
    eval_travel_time_passes,
    eval_random_encounter_ambush,
    eval_discovery_finds_room_and_gold,
    eval_encounter_during_active_combat,
    eval_spell_starts_combat,
    eval_attempt_outside_combat,
    eval_exploration_tool_records_memory,
    eval_world_memory_context_is_selective,
]


def main():
    failures = 0
    for scenario in SCENARIOS:
        try:
            scenario()
            print(f"PASS {scenario.__name__}")
        except Exception as e:
            failures += 1
            print(f"FAIL {scenario.__name__}: {e}")
    print(f"{len(SCENARIOS) - failures}/{len(SCENARIOS)} eval scenarios passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
