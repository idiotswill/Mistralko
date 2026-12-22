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


def narration(text="Done."):
    return {"content": text, "tool_calls": []}


def make_dm(rng_values, responses, setup=None):
    state = GameState()
    state.set_rooms(["gate-hall", "guard-post", "broken-gate", "dry-well"], "broken-gate")
    state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall", inventory=["potion"])
    state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
    state.spawn_monster("skel2", "Skeleton", hp=10, ac=13, room="gate-hall")
    state.set_combat({
        "active": True, "round": 1, "order": ["ada", "skel1", "skel2"],
        "turn_index": 0, "pc_id": "ada", "started": True,
    })
    if setup:
        setup(state)
    llm = ScriptedLLM(responses)
    dm = DM(state, Rules(FixedRng(rng_values)), llm, actor_id="ada")
    return dm, state, llm


def eval_attack_hit_exact_damage():
    dm, state, llm = make_dm(
        [20, 5, 10, 10],
        [tool_call("attack", {"target_id": "skel1"}), narration("You crit the skeleton!")],
    )
    result = dm.take_turn("I attack the skeleton")
    attack = result["events"][0]
    assert attack["hit"] is True and attack["damage"] == 7, attack
    assert state.monster("skel1")["hp"] == 3, state.monster("skel1")
    assert state.monster("skel2")["hp"] == 10
    assert state.combat()["round"] == 2
    engine_message = llm.calls[1]["messages"][-1]
    assert engine_message["role"] == "tool"
    assert '"damage": 7' in engine_message["content"]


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
        [20, 4, 10],
        [tool_call("flee"), narration("You flee!")],
    )
    result = dm.take_turn("I flee to the broken gate")
    flee = result["events"][0]
    assert flee["action"] == "flee"
    attacks = flee["opportunity_attacks"]
    assert len(attacks) == 2 and attacks[0]["damage"] == 5 and attacks[1]["hit"] is False
    ada = state.character("ada")
    assert ada["room"] == "broken-gate" and ada["hp"] == 15, ada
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
    engine_message = llm.calls[1]["messages"][-1]
    assert engine_message["role"] == "tool"
    assert "unknown room" in engine_message["content"]


def eval_death_is_final():
    def weaken(state):
        state.update_character("ada", hp=1)

    dm, state, _ = make_dm(
        [5, 20, 6],
        [tool_call("attack", {"target_id": "skel1"}), narration("You fall...")],
        setup=weaken,
    )
    result = dm.take_turn("I attack")
    assert result["events"][-1] == {"event": "defeat"}
    ada = state.character("ada")
    assert ada["alive"] is False and ada["hp"] == 0
    assert state.combat() is None
    dm.llm.responses.extend([tool_call("attack", {"target_id": "skel1"}), narration()])
    result = dm.take_turn("I attack again")
    assert result["events"][0]["refused"] is True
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
    llm.responses.append(narration("You look around."))
    dm.take_turn("I look around")
    assert state.character("ada")["inventory"] == []
    assert len(state.history()) == 2


SCENARIOS = [
    eval_attack_hit_exact_damage,
    eval_attack_miss_no_damage,
    eval_flee_provokes_opportunity_attacks,
    eval_unknown_room_refused,
    eval_death_is_final,
    eval_inventory_persists_across_turns,
]


def main():
    failures = 0
    for scenario in SCENARIOS:
        try:
            scenario()
            print(f"PASS {scenario.__name__}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL {scenario.__name__}: {e}")
    print(f"{len(SCENARIOS) - failures}/{len(SCENARIOS)} eval scenarios passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
