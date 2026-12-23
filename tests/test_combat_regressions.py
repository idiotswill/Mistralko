import unittest

from mistralko.evals import FixedRng, fresh_combat, make_dm, narration, tool_call
from mistralko.rules import Rules
from mistralko.state import GameState


class CombatTurnRegressionTest(unittest.TestCase):
    def test_attack_leaves_turn_open_until_wait(self):
        dm, state, _ = make_dm(
            [15, 4],
            [tool_call("attack", {"target_id": "skel1"}), narration("Attack resolved.")],
        )
        result = dm.take_turn("I attack")
        self.assertFalse([e for e in result["events"] if e.get("attacker") == "Skeleton"])
        combat = state.combat()
        self.assertEqual(combat["round"], 1)
        self.assertEqual(combat["order"][combat["turn_index"]], "ada")
        self.assertFalse(combat["economy"]["action"])
        self.assertTrue(combat["economy"]["bonus"])

        dm.rules.rng = FixedRng([10, 10])
        dm.llm.responses.extend([tool_call("wait"), narration("Monsters act.")])
        waited = dm.take_turn("I wait")
        self.assertEqual(
            len([e for e in waited["events"] if e.get("attacker") == "Skeleton"]), 2
        )
        self.assertEqual(state.combat()["order"][state.combat()["turn_index"]], "ada")

    def test_engine_updates_follow_all_tool_results(self):
        dm, _, llm = make_dm(
            [10, 10], [tool_call("wait"), narration("Monsters acted.")]
        )
        dm.take_turn("I wait")
        messages = llm.calls[1]["messages"]
        tool_indexes = [i for i, message in enumerate(messages) if message["role"] == "tool"]
        self.assertTrue(tool_indexes)
        for index in tool_indexes:
            previous = messages[index - 1]
            self.assertIn(previous["role"], ("assistant", "tool"))
            if previous["role"] == "assistant":
                self.assertTrue(previous.get("tool_calls"))
        self.assertEqual(messages[tool_indexes[-1] + 1]["role"], "user")
        self.assertTrue(messages[tool_indexes[-1] + 1]["content"].startswith("ENGINE RESULT"))

    def test_stand_spends_movement_without_ending_turn(self):
        def prone(state):
            state.add_condition("ada", "Prone")

        dm, state, _ = make_dm(
            [], [tool_call("stand"), narration("You stand.")], setup=prone
        )
        result = dm.take_turn("I stand up")
        self.assertFalse([e for e in result["events"] if e.get("attacker")])
        self.assertNotIn("Prone", state.character("ada")["conditions"])
        self.assertEqual(state.combat()["economy"]["movement"], 0.5)
        self.assertEqual(state.combat()["order"][state.combat()["turn_index"]], "ada")

    def test_unconscious_character_cannot_take_actions(self):
        state = GameState()
        state.create_character("ada", "Ada", hp=0, ac=15, room="gate-hall")
        state.update_character("ada", alive=True)
        state.add_condition("ada", "Unconscious")
        result = Rules(FixedRng([])).attempt(state, "ada", "Attack")
        self.assertTrue(result["refused"])
        self.assertEqual(result["reason"], "character is unconscious")


class DeathSaveRegressionTest(unittest.TestCase):
    def state_at_zero(self, successes=0, failures=0):
        state = GameState()
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.spawn_monster("skel2", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.update_character(
            "ada", hp=0, alive=True, death_successes=successes,
            death_failures=failures,
        )
        state.add_condition("ada", "Unconscious")
        combat = fresh_combat()
        combat["turn_index"] = 2
        state.set_combat(combat)
        return state

    def test_zero_hp_is_unconscious_not_undead(self):
        state = self.state_at_zero()
        events = Rules(FixedRng([10])).advance_to_player_turn(state)
        ada = state.character("ada")
        self.assertTrue(ada["alive"])
        self.assertEqual(ada["hp"], 0)
        self.assertEqual(ada["death_successes"], 1)
        self.assertIn("Unconscious", ada["conditions"])
        self.assertNotIn("Undead", ada["conditions"])
        self.assertEqual(events[0]["event"], "death_save")

    def test_natural_twenty_restores_one_hp(self):
        state = self.state_at_zero()
        Rules(FixedRng([20])).advance_to_player_turn(state)
        ada = state.character("ada")
        self.assertEqual(ada["hp"], 1)
        self.assertNotIn("Unconscious", ada["conditions"])
        self.assertEqual(ada["death_successes"], 0)
        self.assertEqual(ada["death_failures"], 0)

    def test_natural_one_can_cause_death(self):
        state = self.state_at_zero(failures=1)
        events = Rules(FixedRng([1])).advance_to_player_turn(state)
        ada = state.character("ada")
        self.assertFalse(ada["alive"])
        self.assertEqual(ada["death_failures"], 3)
        self.assertIsNone(state.combat())
        self.assertEqual(events[-1]["event"], "defeat")

    def test_third_success_stabilizes_without_undeath(self):
        state = self.state_at_zero(successes=2)
        events = Rules(FixedRng([10])).advance_to_player_turn(state)
        ada = state.character("ada")
        self.assertTrue(ada["alive"])
        self.assertTrue(ada["stable"])
        self.assertEqual(ada["hp"], 0)
        self.assertNotIn("Undead", ada["conditions"])
        self.assertIsNone(state.combat())
        self.assertEqual(events[-1]["event"], "stable")

    def test_massive_damage_can_kill_outright(self):
        state = self.state_at_zero()
        state.update_character("ada", hp=5, max_hp=10)
        Rules(FixedRng([]))._damage_character(state, "ada", 15)
        ada = state.character("ada")
        self.assertFalse(ada["alive"])
        self.assertNotIn("Undead", ada["conditions"])


if __name__ == "__main__":
    unittest.main()
