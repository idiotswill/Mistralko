import unittest
from pathlib import Path

from mistralko.dice import parse_dice_text
from mistralko.evals import FixedRng, fresh_combat, make_dm, narration, tool_call, tool_calls
from mistralko.rules import Rules
from mistralko.state import GameState


class DiceParserTest(unittest.TestCase):
    def test_face_total_damage_and_advantage_forms(self):
        self.assertEqual(
            parse_dice_text("attack face 17; damage face 6"),
            [
                {"purpose": "attack", "mode": "face", "values": [17]},
                {"purpose": "damage", "mode": "face", "values": [6]},
            ],
        )
        self.assertEqual(
            parse_dice_text("I got 12 and 15 (faces)")[0]["values"], [12, 15]
        )
        self.assertEqual(parse_dice_text("total 20")[0]["mode"], "total")
        self.assertEqual(parse_dice_text("17 (face + modifier)")[0]["mode"], "total")
        self.assertEqual(parse_dice_text("just the dice 17")[0]["mode"], "face")
        self.assertEqual(parse_dice_text("natural 20")[0]["mode"], "face")
        self.assertEqual(len(parse_dice_text("both nat 20")), 2)
        self.assertTrue(all(spec["mode"] == "face" for spec in parse_dice_text("both nat 20")))
        self.assertEqual(parse_dice_text("18")[0]["mode"], None)
        raw_total = parse_dice_text("19 raw / 19 total")
        self.assertEqual(len(raw_total), 1)
        self.assertEqual(raw_total[0]["values"], [19])
        self.assertEqual(raw_total[0]["natural"], 19)
        attack_damage = parse_dice_text("nat 20 attack roll, 6 dmg die")
        self.assertEqual([spec["purpose"] for spec in attack_damage], ["attack", "damage"])
        self.assertTrue(all(spec["mode"] == "face" for spec in attack_damage))

    def test_unlabeled_values_keep_chat_order(self):
        specs = parse_dice_text("I punch; face 17; face 6")
        self.assertEqual([spec["values"] for spec in specs], [[17], [6]])
        self.assertTrue(all(spec["purpose"] is None for spec in specs))


class PlayerDiceTest(unittest.TestCase):
    def test_missing_check_dice_is_requested_then_face_is_used(self):
        dm, _, _ = make_dm(
            [],
            [
                tool_call("investigate", {"description": "search"}),
                narration("Dice needed."),
                tool_call("investigate", {"description": "search"}),
                narration("Check resolved."),
            ],
        )
        dm.rules.enforce_player_dice = True
        missing = dm.take_turn("I investigate")
        self.assertEqual(missing["events"][0]["dice_required"], "check")
        result = dm.take_turn("face 13")
        check = result["events"][0]
        self.assertEqual(check["total"], 13)
        self.assertTrue(check["success"])
        self.assertEqual(check["dice_mode"], "face")

    def test_unlabeled_dice_are_rejected_without_losing_retry(self):
        dm, _, _ = make_dm(
            [],
            [
                tool_call("investigate", {"description": "search"}),
                narration("Dice needed."),
                tool_call("investigate", {"description": "search"}),
                narration("Check resolved."),
            ],
        )
        dm.rules.enforce_player_dice = True
        missing = dm.take_turn("I investigate; check 13")
        self.assertEqual(missing["events"][0]["dice_required"], "check")
        result = dm.take_turn("face 13")
        self.assertEqual(result["events"][0]["total"], 13)

    def test_two_exploration_checks_accept_both_nat_twenty(self):
        dm, state, _ = make_dm(
            [],
            [
                tool_calls([
                    ("attempt", {"description": "sneak out", "ability": "dexterity", "skill": "stealth", "dc": 10}),
                    ("attempt", {"description": "listen", "ability": "wisdom", "skill": "perception", "dc": 12}),
                ]),
                narration("Both checks resolved."),
            ],
        )
        state.set_combat(None)
        dm.rules.enforce_player_dice = True
        result = dm.take_turn("I sneak out and listen; both nat 20")
        checks = [event for event in result["events"] if event.get("action") == "attempt"]
        self.assertEqual(len(checks), 2)
        self.assertTrue(all(not event.get("refused") for event in checks))
        self.assertEqual([event["skill"] for event in checks], ["stealth", "perception"])
        self.assertTrue(all(event["total"] == 20 for event in checks))

    def test_pending_attack_resumes_without_another_tool_call(self):
        dm, state, llm = make_dm(
            [], [tool_call("attack", {"target_id": "skel1"}), narration("Dice needed.")]
        )
        dm.rules.enforce_player_dice = True
        dm.take_turn("I punch")
        llm.responses.append(narration("Attack resolved."))
        result = dm.take_turn("nat 20 attack roll, 6 dmg die")
        attack = result["events"][0]
        self.assertTrue(attack["hit"])
        self.assertEqual(attack["damage"], 8)
        self.assertEqual(state.monster("skel1")["hp"], 2)
        self.assertEqual(dm.pending_calls, [])
        self.assertIsNone(dm.pending_dice_purpose)

    def test_initiative_raw_total_pair_and_retry(self):
        dm, state, llm = make_dm(
            [5, 6], [tool_call("attack", {"target_id": "skel1"}), narration("Dice needed.")]
        )
        state.set_combat(None)
        dm.rules.enforce_player_dice = True
        dm.take_turn("I attack")
        self.assertEqual(dm.pending_dice_purpose, "initiative")
        llm.responses.append(narration("Initiative recorded; attack dice needed."))
        dm.take_turn("19 raw / 19 total")
        self.assertEqual(state.combat()["initiative"]["ada"], 19)
        self.assertEqual(dm.pending_dice_purpose, "attack")
        llm.responses.append(narration("Attack resolved."))
        result = dm.take_turn("nat 20 attack roll, 6 dmg die")
        self.assertTrue(result["events"][0]["hit"])
        self.assertEqual(state.monster("skel1")["hp"], 2)

    def test_random_encounter_initiative_resumes_combat_start(self):
        dm, state, llm = make_dm(
            [1, 1], [tool_call("move", {"room": "gate-hall"}), narration("Dice needed.")]
        )
        state.set_combat(None)
        state.db.execute("DELETE FROM monsters")
        state.db.commit()
        state.update_character("ada", room="waystation")
        state.setup_map(
            {"waystation": ["gate-hall"], "gate-hall": ["waystation"]},
            ["waystation", "gate-hall"], "waystation",
        )
        dm.rules.enforce_player_dice = True
        dm.take_turn("I move")
        self.assertEqual(dm.pending_dice_purpose, "initiative")
        self.assertEqual(dm.pending_calls[0]["name"], "begin_combat")
        self.assertIsNone(state.combat())
        dm.rules.rng = FixedRng([5])
        llm.responses.append(narration("Combat started."))
        result = dm.take_turn("initiative total 19")
        self.assertIsNotNone(state.combat())
        self.assertEqual(state.combat()["initiative"]["ada"], 19)
        self.assertEqual(dm.pending_calls, [])
        self.assertIsNone(dm.pending_dice_purpose)

    def test_pending_request_names_the_missing_roll(self):
        dm, state, _ = make_dm(
            [], [tool_call("attack", {"target_id": "skel1"}), narration("Dice needed.")]
        )
        state.set_combat(None)
        dm.rules.enforce_player_dice = True
        dm.take_turn("I attack")
        result = dm.take_turn("what dice are you waiting for")
        self.assertIn("initiative", result["narration"])

    def test_pending_exploration_batch_resumes_in_order(self):
        dm, state, llm = make_dm(
            [],
            [
                tool_calls([
                    ("attempt", {"description": "sneak", "ability": "dexterity", "skill": "stealth", "dc": 10}),
                    ("attempt", {"description": "listen", "ability": "wisdom", "skill": "perception", "dc": 12}),
                    ("move", {"room": "gate-hall"}),
                ]),
                narration("Dice needed."),
            ],
        )
        state.set_combat(None)
        state.update_character("ada", room="waystation")
        state.setup_map(
            {"waystation": ["gate-hall"], "gate-hall": ["waystation"]},
            ["waystation", "gate-hall"], "waystation",
        )
        dm.rules.rng = FixedRng([20])
        dm.rules.enforce_player_dice = True
        dm.take_turn("I sneak and listen")
        self.assertEqual(state.character("ada")["room"], "waystation")
        self.assertEqual(len(dm.pending_calls), 3)
        llm.responses.append(narration("Both checks and movement resolved."))
        result = dm.take_turn("stealth face 12, perception face 15")
        self.assertEqual(state.character("ada")["room"], "gate-hall")
        checks = [event for event in result["events"] if event.get("action") == "attempt"]
        self.assertEqual(len(checks), 2)
        self.assertTrue(all(not event.get("refused") for event in checks))
        self.assertTrue(any(event.get("action") == "move" for event in result["events"]))

    def test_pending_death_save_resumes_with_wait(self):
        def unconscious(state):
            state.update_character("ada", hp=0, alive=True)
            state.add_condition("ada", "Unconscious")

        dm, state, llm = make_dm(
            [10, 10], [tool_call("wait"), narration("Dice needed.")], setup=unconscious
        )
        dm.rules.enforce_player_dice = True
        dm.take_turn("I wait")
        self.assertEqual(dm.pending_dice_purpose, "death_save")
        self.assertEqual(dm.pending_calls[0]["name"], "wait")
        llm.responses.append(narration("Death save resolved."))
        result = dm.take_turn("death save face 12")
        self.assertTrue(state.character("ada")["death_successes"] == 1)
        self.assertEqual(dm.pending_calls, [])
        self.assertIsNone(dm.pending_dice_purpose)

    def test_perception_resume_returns_observations(self):
        dm, state, llm = make_dm(
            [], [tool_call("perceive", {"description": "look for exits"}), narration("Dice needed.")]
        )
        state.set_combat(None)
        state.setup_map(
            {"gate-hall": ["waystation", "guard-post"], "waystation": ["gate-hall"], "guard-post": ["gate-hall"]},
            ["gate-hall", "waystation", "guard-post"], "waystation",
        )
        dm.rules.enforce_player_dice = True
        dm.take_turn("I look for exits")
        llm.responses.append(narration("Perception resolved."))
        result = dm.take_turn("nat 18")
        self.assertIn("Known exits:", result["narration"])
        self.assertIn("Visible creatures:", result["narration"])
        self.assertEqual(dm.pending_calls, [])
        self.assertIsNone(dm.pending_dice_purpose)

    def test_total_check_does_not_add_modifier_again(self):
        state = GameState()
        state.create_character(
            "ada", "Ada", hp=20, ac=15, room="gate-hall",
            abilities={"wisdom": 14}, proficiencies={"skills": ["perception"]},
        )
        rules = Rules(FixedRng([]), enforce_player_dice=True)
        rules.queue_player_dice(parse_dice_text("total 15"))
        result = rules.ability_check(
            state, "ada", "wisdom", 12, skill="perception"
        )
        self.assertEqual(result["total"], 15)
        self.assertEqual(result["ability_modifier"], 2)
        self.assertEqual(result["proficiency_bonus"], 2)
        self.assertEqual(result["dice_mode"], "total")

    def test_attack_and_damage_come_from_chat(self):
        dm, state, _ = make_dm(
            [], [tool_call("attack", {"target_id": "skel1"}), narration("Attack resolved.")]
        )
        dm.rules.enforce_player_dice = True
        result = dm.take_turn("I punch; face 17; face 6")
        attack = result["events"][0]
        self.assertEqual(attack["total"], 20)
        self.assertEqual(attack["damage"], 8)
        self.assertEqual(state.monster("skel1")["hp"], 2)
        self.assertFalse(state.combat()["economy"]["action"])

    def test_miss_does_not_require_a_damage_die(self):
        dm, state, _ = make_dm(
            [], [tool_call("attack", {"target_id": "skel1"}), narration("Attack missed.")]
        )
        dm.rules.enforce_player_dice = True
        result = dm.take_turn("I punch; face 1")
        self.assertFalse(result["events"][0]["hit"])
        self.assertNotIn("refused", result["events"][0])
        self.assertEqual(state.monster("skel1")["hp"], 10)
        self.assertFalse(state.combat()["economy"]["action"])

    def test_missing_damage_preserves_attack_die_for_retry(self):
        dm, state, _ = make_dm(
            [],
            [
                tool_call("attack", {"target_id": "skel1"}), narration("Dice needed."),
                tool_call("attack", {"target_id": "skel1"}), narration("Attack resolved."),
            ],
        )
        dm.rules.enforce_player_dice = True
        missing = dm.take_turn("I punch; face 17")
        self.assertEqual(missing["events"][0]["dice_required"], "damage")
        self.assertTrue(state.combat()["economy"]["action"])
        result = dm.take_turn("I punch; face 6")
        self.assertEqual(result["events"][0]["damage"], 8)
        self.assertEqual(state.monster("skel1")["hp"], 2)

    def test_attack_total_derives_natural_face(self):
        state = GameState()
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.set_combat(fresh_combat())
        rules = Rules(FixedRng([]), enforce_player_dice=True)
        rules.queue_player_dice(parse_dice_text("attack total 23; damage total 9"))
        result = rules.attack(state, "ada", "skel1")
        self.assertEqual(result["attack_roll"], 20)
        self.assertEqual(result["total"], 23)
        self.assertTrue(result["critical"])
        self.assertEqual(result["damage"], 9)

    def test_initiative_uses_player_total(self):
        state = GameState()
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        rules = Rules(FixedRng([5]), enforce_player_dice=True)
        rules.queue_player_dice(parse_dice_text("initiative total 18"))
        rules.start_combat(state, "ada")
        combat = state.combat()
        self.assertEqual(combat["initiative"]["ada"], 18)
        self.assertEqual(combat["initiative"]["skel1"], 5)
        self.assertEqual(combat["order"][0], "ada")

    def test_death_save_pauses_then_uses_player_die(self):
        state = GameState()
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall")
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.spawn_monster("skel2", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.update_character("ada", hp=0, alive=True)
        state.add_condition("ada", "Unconscious")
        combat = fresh_combat()
        combat["turn_index"] = 2
        state.set_combat(combat)
        rules = Rules(FixedRng([]), enforce_player_dice=True)
        missing = rules.advance_to_player_turn(state)
        self.assertEqual(missing[0]["event"], "dice_required")
        self.assertTrue(state.combat()["pending_death_save"])
        rules.queue_player_dice(parse_dice_text("death save face 12"))
        result = rules.advance_to_player_turn(state)
        self.assertEqual(result[0]["event"], "death_save")
        self.assertTrue(result[0]["success"])
        self.assertEqual(state.character("ada")["death_successes"], 1)


class UpdateBootstrapTest(unittest.TestCase):
    def test_runtime_modules_do_not_require_a_separate_dice_download(self):
        root = Path(__file__).resolve().parents[1]
        for filename in ("rules.py", "dm.py"):
            source = (root / "mistralko" / filename).read_text(encoding="utf-8")
            self.assertNotIn("from .dice", source)


if __name__ == "__main__":
    unittest.main()
