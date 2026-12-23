import unittest

from mistralko.evals import FixedRng, make_dm, narration, tool_call
from mistralko.rules import Rules
from mistralko.server import setup_encounter
from mistralko.state import GameState
from mistralko.tools import execute_tool


def exploration_state():
    state = GameState()
    state.set_rooms(["waystation", "gate-hall"], "waystation")
    state.create_character("ada", "Ada", hp=20, ac=15, room="waystation")
    return state


class AttemptTest(unittest.TestCase):
    def test_attempt_rolls_and_succeeds_outside_combat(self):
        state = exploration_state()
        result = Rules(FixedRng([15])).attempt(
            state, "ada", "Pick the lock", ability="dexterity", dc=12
        )
        self.assertEqual(result["action"], "attempt")
        self.assertEqual(result["roll"], 15)
        self.assertTrue(result["success"])
        self.assertIsNone(state.combat())

    def test_natural_one_uses_the_modified_total_on_ability_checks(self):
        state = exploration_state()
        result = Rules(FixedRng([1])).attempt(
            state, "ada", "Climb the wall", dc=1
        )
        self.assertTrue(result["success"])

    def test_auto_success_skips_the_roll(self):
        state = exploration_state()
        result = Rules(FixedRng([])).attempt(
            state, "ada", "Open the unlocked door", auto_success=True
        )
        self.assertTrue(result["success"])
        self.assertIsNone(result["roll"])
        self.assertEqual(result["rolls"], [])

    def test_invalid_check_parameters_are_refused(self):
        state = exploration_state()
        rules = Rules(FixedRng([]))
        self.assertTrue(rules.attempt(state, "ada", "Look", ability="luck")["refused"])
        self.assertTrue(rules.attempt(state, "ada", "Look", dc=0)["refused"])
        self.assertTrue(rules.attempt(state, "ada", "Look", advantage=2)["refused"])

    def test_attempt_uses_action_during_combat(self):
        dm, state, _ = make_dm([10], [])
        result = dm.rules.attempt(state, "ada", "Intimidate the skeleton")
        self.assertEqual(result["action"], "attempt")
        self.assertFalse(state.combat()["economy"]["action"])


class ExplorationTest(unittest.TestCase):
    def test_persuade_uses_configured_check_and_records_npc(self):
        state = exploration_state()
        result = execute_tool(
            Rules(FixedRng([15])), state, "ada", "persuade",
            {"description": "Convince the guard", "target": "Guard"},
        )
        self.assertEqual(result["action"], "persuade")
        self.assertEqual(result["ability"], "charisma")
        self.assertEqual(result["dc"], 13)
        self.assertTrue(result["success"])
        self.assertEqual(result["memory"]["disposition"], 1)
        self.assertEqual(len(state.world_memory(subject="guard")), 1)

    def test_failed_social_check_does_not_record_memory(self):
        state = exploration_state()
        result = execute_tool(
            Rules(FixedRng([2])), state, "ada", "intimidate",
            {"description": "Threaten the guard", "target": "Guard"},
        )
        self.assertFalse(result["success"])
        self.assertEqual(state.world_memory(), [])

    def test_remember_and_recall_tools(self):
        state = exploration_state()
        rules = Rules(FixedRng([]))
        remembered = execute_tool(
            rules, state, "ada", "remember",
            {"subject": "Guard", "fact": "Guard distrusts Ada", "kind": "npc", "disposition": -1},
        )
        self.assertEqual(remembered["action"], "remember")
        recalled = execute_tool(
            rules, state, "ada", "recall", {"query": "guard"}
        )
        self.assertEqual(recalled["action"], "recall")
        self.assertEqual(recalled["records"][0]["subject"], "Guard")


class WorldMemoryTest(unittest.TestCase):
    def test_context_excludes_unrelated_records(self):
        state = exploration_state()
        state.remember("Guard", "Guard distrusts Ada", kind="npc", disposition=-1)
        state.remember("Dragon", "Dragon hoards gold", kind="flag")
        context = state.world_memory_context("What does the guard think of Ada?")
        self.assertIn("Guard", [record["subject"] for record in context])
        self.assertNotIn("Dragon", [record["subject"] for record in context])

    def test_dm_receives_only_relevant_memory(self):
        dm, state, llm = make_dm([], [tool_call("get_state"), narration("The guard listens.")])
        state.remember("Guard", "Guard distrusts Ada", kind="npc")
        state.remember("Dragon", "Dragon hoards gold", kind="flag")
        dm.take_turn("Ask the guard about the gate")
        system_message = llm.calls[0]["messages"][0]["content"]
        self.assertIn("Guard distrusts Ada", system_message)
        self.assertNotIn("Dragon hoards gold", system_message)

    def test_memory_can_be_recorded_after_an_attempt(self):
        dm, state, _ = make_dm(
            [15],
            [
                tool_call("attempt", {"description": "Open the gate", "auto_success": True}),
                tool_call("remember", {"subject": "Gate", "fact": "Gate is open", "kind": "flag"}),
                narration("The gate is open."),
            ],
            setup=lambda state: state.set_combat(None),
        )
        dm.take_turn("I open the gate")
        self.assertEqual(len(state.world_memory(subject="Gate")), 1)

    def test_peaceful_start_has_no_enemies_or_combat(self):
        state = GameState()
        setup_encounter(state, Rules(FixedRng([])))
        snapshot = state.snapshot()
        self.assertEqual(snapshot["characters"][0]["room"], "waystation")
        self.assertEqual(snapshot["safe_room"], "waystation")
        self.assertEqual(snapshot["monsters"], [])
        self.assertIsNone(snapshot["combat"])


if __name__ == "__main__":
    unittest.main()
