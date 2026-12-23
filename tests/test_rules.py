import unittest

from mistralko.rules import Rules
from mistralko.state import GameState

from mistralko.evals import FixedRng, make_dm, tool_call, narration


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.dm, self.state, self.llm = make_dm([], [])
        self.rules = self.dm.rules

    def test_no_action_left_after_action(self):
        self.rules.rng = FixedRng([5])
        self.rules.attack(self.state, "ada", "skel1")
        result = self.rules.dash(self.state, "ada")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "no action left this turn")

    def test_movement_is_limited(self):
        self.rules.rng = FixedRng([10, 15])
        self.rules.move(self.state, "ada", "guard-post")
        result = self.rules.move(self.state, "ada", "broken-gate")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "no movement left this turn")

    def test_dash_grants_extra_movement(self):
        self.rules.rng = FixedRng([10, 15])
        self.rules.dash(self.state, "ada")
        result = self.rules.move(self.state, "ada", "guard-post")
        self.assertNotIn("refused", result)
        self.assertEqual(self.state.combat()["economy"]["movement"], 1)

    def test_disengage_prevents_opportunity_attacks(self):
        self.rules.rng = FixedRng([15])
        self.rules.disengage(self.state, "ada")
        result = self.rules.move(self.state, "ada", "guard-post")
        self.assertEqual(result["opportunity_attacks"], [])
        self.assertEqual(self.state.combat()["economy"]["reaction"], True)

    def test_ready_triggers_when_monster_chases(self):
        from mistralko.dm import DM
        from mistralko.llm import ScriptedLLM

        state = GameState()
        state.set_rooms(["gate-hall", "guard-post"], "broken-gate")
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="guard-post")
        rules = Rules(FixedRng([18, 10, 20, 5, 10]))
        rules.start_combat(state, "ada")
        combat = state.combat()
        combat["started"] = True
        combat["turn_index"] = combat["order"].index("ada")
        state.set_combat(combat)
        rules.ready(state, "ada")
        dm = DM(state, rules, ScriptedLLM([tool_call("wait"), narration("Readied!")]))
        result = dm.take_turn("I wait")
        actions = [e.get("action") for e in result["events"]]
        self.assertIn("readied_attack", actions)
        self.assertIn("chase", [e.get("event") for e in result["events"]])
        self.assertEqual(state.monster("skel1")["hp"], 3)

    def test_stunned_auto_fails_strength_save(self):
        self.state.add_condition("skel1", "Stunned")
        result = self.rules.saving_throw(self.state.monster("skel1"), "dexterity", 15)
        self.assertTrue(result["auto_fail"])
        self.assertFalse(result["success"])

    def test_attack_refused_when_not_your_turn(self):
        combat = self.state.combat()
        combat["turn_index"] = combat["order"].index("skel1")
        self.state.set_combat(combat)
        result = self.rules.attack(self.state, "ada", "skel1")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "not your turn")

    def test_attack_refused_for_target_in_other_room(self):
        self.state.update_monster("skel1", room="guard-post")
        result = self.rules.attack(self.state, "ada", "skel1")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "target is not in your room")

    def test_attack_starts_combat_when_none_active(self):
        self.state.set_combat(None)
        self.rules.rng = FixedRng([18, 10, 5, 5])
        result = self.rules.attack(self.state, "ada", "skel1")
        self.assertNotIn("refused", result)
        self.assertEqual(result["action"], "attack")
        self.assertTrue(self.state.combat()["active"])

    def test_attack_refused_for_dead_target_without_combat(self):
        self.state.set_combat(None)
        self.state.update_monster("skel1", alive=False)
        result = self.rules.attack(self.state, "ada", "skel1")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "target is not alive")

    def test_flee_refused_outside_combat(self):
        self.state.set_combat(None)
        result = self.rules.flee(self.state, "ada")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "not in combat")

    def test_potion_refused_when_not_in_inventory(self):
        result = self.rules.use_item(self.state, "ada", "rope")
        self.assertTrue(result["refused"])
        self.assertIn("no rope in inventory", result["reason"])

    def test_potion_heal_capped_at_max_hp(self):
        result = self.rules.use_item(self.state, "ada", "potion")
        self.assertEqual(result["hp"], 20)
        self.assertEqual(self.state.character("ada")["inventory"], [])

    def test_victory_when_all_monsters_dead(self):
        self.state.update_monster("skel1", hp=0, alive=False)
        self.state.update_monster("skel2", hp=0, alive=False)
        event = self.rules.check_end(self.state)
        self.assertEqual(event, {"event": "victory"})
        self.assertIsNone(self.state.combat())

    def test_start_combat_rolls_initiative(self):
        state = GameState()
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.spawn_monster("skel2", "Skeleton", hp=10, ac=13, room="gate-hall")
        rules = Rules(FixedRng([10, 18, 5]))
        rules.start_combat(state, "ada")
        combat = state.combat()
        self.assertEqual(combat["order"], ["skel1", "ada", "skel2"])
        self.assertEqual(combat["round"], 0)
        self.assertFalse(combat["started"])

    def test_leading_monster_acts_before_player(self):
        from mistralko.dm import DM
        from mistralko.llm import ScriptedLLM

        state = GameState()
        state.set_rooms(["gate-hall", "broken-gate"], "broken-gate")
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        rules = Rules(FixedRng([10, 18, 15, 3]))
        rules.start_combat(state, "ada")
        dm = DM(state, rules, ScriptedLLM([tool_call("get_state"), narration("The skeleton lunges first.")]))
        result = dm.take_turn("I ready my blade")
        self.assertEqual(state.character("ada")["hp"], 16)
        self.assertEqual(result["events"][0]["attacker"], "Skeleton")
        combat = state.combat()
        self.assertEqual(combat["order"][combat["turn_index"]], "ada")
        self.assertTrue(combat["started"])
        self.assertEqual(combat["round"], 1)


class FixedRngTest(unittest.TestCase):
    def test_unexpected_roll_raises(self):
        rng = FixedRng([])
        with self.assertRaises(AssertionError):
            rng.randint(1, 20)


class TurnLoopTest(unittest.TestCase):
    def test_empty_content_retries_then_narrates(self):
        dm, state, _ = make_dm(
            [],
            [{"content": "", "tool_calls": []}, tool_call("get_state"), narration("Real narration")],
        )
        result = dm.take_turn("hello")
        self.assertEqual(result["narration"], "Real narration")

    def test_empty_narration_after_action_retries(self):
        dm, state, _ = make_dm(
            [5, 10, 10],
            [
                tool_call("attack", {"target_id": "skel1"}),
                {"content": "", "tool_calls": []},
                narration("Recovered narration"),
            ],
        )
        result = dm.take_turn("I attack")
        self.assertEqual(result["narration"], "Recovered narration")

    def test_fallback_narration_when_model_silent(self):
        dm, state, _ = make_dm(
            [],
            [{"content": "", "tool_calls": []}] * 4,
        )
        result = dm.take_turn("hello")
        self.assertEqual(result["narration"], "The DM waits for your move. What do you do?")

    def test_fallback_dedupes_refusals(self):
        dm, state, _ = make_dm([], [])
        text = dm._fallback_narration([
            {"refused": True, "reason": "no active combat"},
            {"refused": True, "reason": "no active combat"},
        ])
        self.assertEqual(text, "You can't do that right now: no active combat.")

    def test_empty_history_narration_skipped(self):
        dm, state, _ = make_dm([], [tool_call("get_state"), narration("Hello")])
        turn_id = state.start_turn("old empty turn")
        state.complete_turn(turn_id, "")
        dm.take_turn("hi")
        messages = dm.llm.calls[0]["messages"]
        assistant_contents = [m["content"] for m in messages if m["role"] == "assistant"]
        self.assertNotIn("", assistant_contents)
        user_contents = [m["content"] for m in messages if m["role"] == "user"]
        self.assertNotIn("old empty turn", user_contents)

    def test_plain_narration_after_state_read(self):
        dm, state, _ = make_dm([], [tool_call("get_state"), narration("You hesitate.")])
        result = dm.take_turn("I wait")
        self.assertEqual(result["narration"], "You hesitate.")
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(len(state.history()), 1)

    def test_narration_only_action_is_not_accepted(self):
        dm, state, _ = make_dm([], [narration("You travel to the city."), narration("You pay for a room.")])
        result = dm.take_turn("I go to the city and pay for a room")
        self.assertEqual(result["narration"], "The DM waits for your move. What do you do?")
        self.assertEqual(result["events"], [])
        self.assertEqual(state.character("ada")["room"], "gate-hall")
        self.assertEqual(state.character("ada")["gold"], 0)

    def test_failed_turn_excluded_from_history_and_retry_works(self):
        dm, state, llm = make_dm([], [])
        with self.assertRaises(Exception) as ctx:
            dm.take_turn("I attack")
        self.assertEqual(ctx.exception.turn_id, 1)
        self.assertEqual(state.history(), [])
        llm.responses.extend([tool_call("get_state"), narration("Recovered.")])
        result = dm.take_turn("I attack")
        self.assertEqual(result["narration"], "Recovered.")
        history = state.history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["player_input"], "I attack")

    def test_one_action_per_turn(self):
        dm, state, llm = make_dm(
            [20, 5, 10, 10],
            [
                {"content": None, "tool_calls": [
                    {"id": "1", "name": "attack", "args": {"target_id": "skel1"}},
                    {"id": "2", "name": "attack", "args": {"target_id": "skel2"}},
                ]},
                narration("One swing."),
            ],
        )
        result = dm.take_turn("I attack both skeletons")
        self.assertEqual(state.monster("skel1")["hp"], 3)
        self.assertEqual(state.monster("skel2")["hp"], 10)
        refused = [e for e in result["events"] if e.get("refused")]
        self.assertEqual(len(refused), 1)
        self.assertIn("one action per turn", refused[0]["reason"])
        self.assertEqual(result["narration"], "One swing.")
        self.assertEqual(len(llm.calls), 2)

    def test_list_target_id_refused_without_crash(self):
        dm, state, _ = make_dm(
            [],
            [
                tool_call("attack", {"target_id": ["skel1", "skel2"]}),
                narration("One target at a time."),
            ],
        )
        result = dm.take_turn("I attack both skeletons")
        attack = result["events"][0]
        self.assertTrue(attack["refused"])
        self.assertIn("target_id", attack["reason"])
        self.assertEqual(state.monster("skel1")["hp"], 10)
        self.assertEqual(state.monster("skel2")["hp"], 10)
        self.assertEqual(result["narration"], "One target at a time.")

    def test_single_item_list_target_id_coerced(self):
        dm, state, _ = make_dm(
            [20, 5, 10, 10],
            [
                tool_call("attack", {"target_id": ["skel1"]}),
                narration("Hit!"),
            ],
        )
        result = dm.take_turn("I attack the skeleton")
        self.assertNotIn("refused", result["events"][0])
        self.assertEqual(state.monster("skel1")["hp"], 3)

    def test_malformed_tool_args_do_not_fail_turn(self):
        dm, state, _ = make_dm(
            [],
            [
                {"content": None, "tool_calls": [{"id": "1", "name": "attack", "args": ["skel1"]}]},
                narration("That did not work."),
            ],
        )
        result = dm.take_turn("I attack")
        self.assertTrue(result["events"][0]["refused"])
        self.assertIn("engine error", result["events"][0]["reason"])
        self.assertEqual(result["narration"], "That did not work.")

    def test_list_content_narration_is_stringified(self):
        dm, state, _ = make_dm([], [tool_call("get_state"), {"content": [{"text": "Hi"}], "tool_calls": []}])
        result = dm.take_turn("hello")
        self.assertIsInstance(result["narration"], str)

    def test_stale_running_turn_released_on_init(self):
        dm, state, _ = make_dm([], [])
        turn_id = state.start_turn("stuck turn")
        state.db.execute("UPDATE turns SET created_at=0 WHERE id=?", (turn_id,))
        state.db.commit()
        from mistralko.dm import DM

        DM(state, dm.rules, dm.llm)
        row = state.db.execute("SELECT status, error FROM turns WHERE id=?", (turn_id,)).fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error"], "stale turn released")


if __name__ == "__main__":
    unittest.main()
