import os
import tempfile
import unittest

from mistralko.dm import DM
from mistralko.evals import make_dm, narration, tool_call
from mistralko.llm import ScriptedLLM
from mistralko.rules import Rules
from mistralko.server import reset_encounter
from mistralko.state import GameState


class RefusingRules(Rules):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.refuse = False

    def exploration_action(self, state, actor_id, name, description, target=None):
        if self.refuse:
            return {"refused": True, "reason": "no usable evidence"}
        return super().exploration_action(state, actor_id, name, description, target)


class RuntimeContractTest(unittest.TestCase):
    def test_action_events_have_stable_ids_and_state_diffs(self):
        dm, state, _ = make_dm(
            [20, 5],
            [tool_call("attack", {"target_id": "skel1"}), narration("Hit.")],
        )
        result = dm.take_turn("I attack")
        action_records = [
            record for record in result["event_records"]
            if record["event_type"] == "attack"
        ]
        self.assertEqual(len(action_records), 1)
        record = action_records[0]
        self.assertTrue(record["action_id"])
        hp_diff = record["state_diff"]["monsters"][0]["fields"]["hp"]
        self.assertEqual(hp_diff, {"before": 10, "after": 3})
        self.assertEqual(state.event_by_action_id(record["action_id"])["payload"]["damage"], 7)

    def test_pending_dice_and_action_resume_after_process_restart(self):
        handle, path = tempfile.mkstemp()
        os.close(handle)
        try:
            state = GameState(path)
            state.setup_map(
                {"waystation": ["gate-hall"], "gate-hall": ["waystation"]},
                ["waystation", "gate-hall"], "waystation",
            )
            state.create_character("ada", "Ada", 20, 15, "waystation", inventory=["potion"])
            first_llm = ScriptedLLM([
                tool_call("investigate", {"description": "search"}),
                narration("Dice needed."),
            ])
            first_dm = DM(state, Rules(enforce_player_dice=True), first_llm)
            first = first_dm.take_turn("I investigate")
            pending_action_id = first_dm.pending_calls[0]["action_id"]
            self.assertEqual(state.turn(first["turn_id"])["status"], "awaiting_dice")
            self.assertEqual(len(state.pending_roll_requests()), 1)
            state.db.close()

            restarted_state = GameState(path)
            restarted_llm = ScriptedLLM([narration("Check resolved.")])
            restarted_dm = DM(restarted_state, Rules(enforce_player_dice=True), restarted_llm)
            self.assertEqual(restarted_dm.pending_dice_purpose, "check")
            self.assertEqual(restarted_dm.pending_calls[0]["action_id"], pending_action_id)
            second = restarted_dm.take_turn("face 13")
            self.assertEqual(second["events"][0]["total"], 13)
            action_records = [
                record for record in second["event_records"]
                if record["event_type"] == "investigate"
            ]
            self.assertEqual(action_records[0]["action_id"], pending_action_id)
            self.assertEqual(restarted_state.pending_roll_requests(), [])
            self.assertEqual(restarted_state.turn(first["turn_id"])["status"], "resumed")
            restarted_state.db.close()
        finally:
            os.unlink(path)

    def test_refused_resume_fails_roll_and_clears_pause(self):
        state = GameState()
        state.setup_map(
            {"waystation": ["gate-hall"], "gate-hall": ["waystation"]},
            ["waystation", "gate-hall"], "waystation",
        )
        state.create_character("ada", "Ada", 20, 15, "waystation", inventory=["potion"])
        rules = RefusingRules(enforce_player_dice=True)
        llm = ScriptedLLM([
            tool_call("investigate", {"description": "search"}),
            narration("Dice needed."),
        ])
        dm = DM(state, rules, llm)
        dm.take_turn("I investigate")
        request = state.pending_roll_requests()[0]
        rules.refuse = True
        llm.responses.append(narration("No usable evidence."))
        result = dm.take_turn("face 13")
        self.assertTrue(result["events"][0]["refused"])
        self.assertEqual(dm.pending_calls, [])
        self.assertIsNone(dm.pending_dice_purpose)
        self.assertEqual(state.roll_request(request["id"])["status"], "failed")
        self.assertEqual(state.pending_roll_requests(), [])

    def test_new_game_clears_in_memory_pending_dice(self):
        dm, state, _ = make_dm(
            [], [tool_call("investigate", {"description": "search"}), narration("Dice needed.")],
            setup=lambda state: state.set_combat(None),
        )
        dm.rules.enforce_player_dice = True
        dm.take_turn("I investigate")
        self.assertTrue(dm.pending_calls)
        reset_encounter(dm)
        self.assertEqual(dm.pending_calls, [])
        self.assertIsNone(dm.pending_dice_purpose)
        self.assertIsNone(dm.pending_turn_id)
        self.assertIsNone(state.latest_pending_turn())


if __name__ == "__main__":
    unittest.main()
