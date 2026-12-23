import unittest

from mistralko.evals import make_dm, narration, tool_call
from mistralko.dice import parse_dice_text
from mistralko.rules import Rules
from mistralko.state import GameState


class GroundingRegressionTest(unittest.TestCase):
    def test_dead_monsters_are_excluded_from_snapshot(self):
        state = GameState()
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.update_monster("skel1", hp=0, alive=False)
        self.assertEqual(state.snapshot()["monsters"], [])
        self.assertEqual(len(state.monsters()), 1)

    def test_unsupported_movement_and_loot_are_not_narrated(self):
        dm, state, _ = make_dm(
            [15],
            [
                tool_call("investigate", {"description": "search the room"}),
                narration("You slip into the dry-well and take 7 gold from the bandit."),
            ],
        )
        result = dm.take_turn("I investigate")
        self.assertEqual(state.character("ada")["room"], "gate-hall")
        self.assertEqual(state.character("ada")["inventory"], ["potion"])
        self.assertNotIn("dry-well", result["narration"])
        self.assertNotIn("take 7 gold", result["narration"])

    def test_engine_discovery_can_be_narrated(self):
        dm, _, _ = make_dm([], [])
        events = [{"event": "discovery", "room": "dry-well", "gold": 11}]
        text = dm._grounded_narration("You find 11 gold in the dry-well.", events)
        self.assertEqual(text, "You find 11 gold in the dry-well.")

    def test_perception_returns_grounded_room_observations(self):
        state = GameState()
        state.setup_map(
            {"guard-post": ["waystation", "gate-hall"], "waystation": ["guard-post"], "gate-hall": ["guard-post"]},
            ["guard-post", "waystation", "gate-hall"], "waystation",
        )
        state.create_character("ada", "Ada", hp=20, ac=15, room="guard-post")
        state.spawn_monster("rat1", "Giant Rat", hp=4, ac=11, room="guard-post")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        rules = Rules()
        rules.queue_player_dice(parse_dice_text("face 18"))
        result = rules.attempt(
            state, "ada", "look for exits", ability="wisdom", skill="perception", dc=12
        )
        self.assertTrue(result["success"])
        self.assertIn("Known exits: waystation, gate-hall", result["observations"])
        self.assertIn("Visible creatures: Giant Rat (rat1)", result["observations"])
        self.assertNotIn("Skeleton", " ".join(result["observations"]))

    def test_perception_observations_override_raw_narration(self):
        dm, _, _ = make_dm([], [])
        events = [{
            "action": "perceive", "ability": "wisdom", "skill": "perception",
            "dc": 12, "total": 18, "success": True,
            "observations": ["Known exits: gate-hall", "Visible creatures: none"],
        }]
        text = dm._grounded_narration("raw faces: [18]", events)
        self.assertIn("Known exits: gate-hall", text)
        self.assertNotIn("raw faces", text)

    def test_empty_recall_has_readable_fallback(self):
        dm, _, _ = make_dm([], [])
        text = dm._fallback_narration([{"action": "recall", "records": []}])
        self.assertIn("no world-memory record", text)
        self.assertNotIn("Recalled 0", text)

    def test_raw_dice_debug_narration_is_replaced(self):
        dm, _, _ = make_dm([], [])
        events = [{
            "action": "attempt", "description": "listen", "ability": "wisdom",
            "dc": 12, "total": 20, "success": True, "dice_mode": "face", "rolls": [20],
        }]
        text = dm._grounded_narration("Player rolled a natural 20. face dice: [20]", events)
        self.assertNotIn("face dice", text)
        self.assertIn("total 20", text)

    def test_unsupported_monster_turn_is_not_narrated(self):
        dm, state, _ = make_dm(
            [15, 4],
            [
                tool_call("attack", {"target_id": "skel1"}),
                narration("The skeleton attacks you for 5 damage in round 2."),
            ],
        )
        result = dm.take_turn("I attack")
        self.assertEqual(state.character("ada")["hp"], 20)
        self.assertNotIn("skeleton attacks", result["narration"])
        self.assertNotIn("round 2", result["narration"])


if __name__ == "__main__":
    unittest.main()
