import unittest

from mistralko.rules import Rules
from mistralko.state import GameState

from mistralko.evals import FixedRng, make_dm, tool_call, narration


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.dm, self.state, self.llm = make_dm([], [])
        self.rules = self.dm.rules

    def test_attack_refused_when_not_your_turn(self):
        combat = self.state.combat()
        combat["current_turn"] = "skel1"
        self.state.set_combat(combat)
        result = self.rules.attack(self.state, "ada", "skel1")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "not your turn")

    def test_attack_refused_for_target_in_other_room(self):
        self.state.update_monster("skel1", room="guard-post")
        result = self.rules.attack(self.state, "ada", "skel1")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "target is not in your room")

    def test_attack_refused_without_combat(self):
        self.state.set_combat(None)
        result = self.rules.attack(self.state, "ada", "skel1")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "no active combat")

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
        events = self.rules.monster_turn(self.state, "ada")
        self.assertIn({"event": "victory"}, events)
        self.assertIsNone(self.state.combat())


class FixedRngTest(unittest.TestCase):
    def test_unexpected_roll_raises(self):
        rng = FixedRng([])
        with self.assertRaises(AssertionError):
            rng.randint(1, 20)


class TurnLoopTest(unittest.TestCase):
    def test_plain_narration_without_tools(self):
        dm, state, _ = make_dm([], [narration("You hesitate.")])
        result = dm.take_turn("I wait")
        self.assertEqual(result["narration"], "You hesitate.")
        self.assertEqual(result["events"], [])
        self.assertEqual(len(state.history()), 1)

    def test_failed_turn_excluded_from_history_and_retry_works(self):
        dm, state, llm = make_dm([], [])
        with self.assertRaises(Exception) as ctx:
            dm.take_turn("I attack")
        self.assertEqual(ctx.exception.turn_id, 1)
        self.assertEqual(state.history(), [])
        llm.responses.append(narration("Recovered."))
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
        dm, state, _ = make_dm([], [{"content": [{"text": "Hi"}], "tool_calls": []}])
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
