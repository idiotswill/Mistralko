import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from mistralko import srd_data as srd2024
from mistralko.evals import FixedRng
from mistralko.rules import Rules
from mistralko.state import GameState


class Phase1Test(unittest.TestCase):
    def state_with_character(self, **fields):
        state = GameState()
        state.create_character(
            "ada", "Ada", hp=20, ac=15, room="waystation", **fields
        )
        return state

    def test_srd_tables_and_denominations(self):
        self.assertEqual(srd2024.ability_modifier(1), -5)
        self.assertEqual(srd2024.ability_modifier(10), 0)
        self.assertEqual(srd2024.ability_modifier(30), 10)
        self.assertEqual(srd2024.proficiency_bonus(4), 2)
        self.assertEqual(srd2024.proficiency_bonus(5), 3)
        self.assertEqual(srd2024.proficiency_bonus(20), 6)
        self.assertEqual(srd2024.item("rations")["cost_cp"], 50)
        self.assertEqual(srd2024.item("thieves_tools")["cost_cp"], 2500)
        self.assertEqual(srd2024.item("backpack")["cost_cp"], 200)
        self.assertEqual(srd2024.level_1_hp("fighter", 14), 12)
        self.assertEqual(srd2024.standard_array(), [15, 14, 13, 12, 10, 8])
        self.assertEqual(srd2024.point_buy_total([15, 14, 13, 12, 10, 8]), 27)

    def test_compatibility_data_matches_the_versioned_pack(self):
        root = Path(__file__).resolve().parent.parent
        mechanics = json.loads((root / "srd/mechanics.json").read_text(encoding="utf-8"))
        compatibility = mechanics["srd_2024_compat"]
        self.assertEqual(
            compatibility["core"],
            json.loads((root / "srd_2024/core.json").read_text(encoding="utf-8")),
        )
        self.assertEqual(
            compatibility["equipment"],
            json.loads((root / "srd_2024/equipment.json").read_text(encoding="utf-8")),
        )

    def test_skill_proficiency_is_applied_once(self):
        state = self.state_with_character(
            level=5, abilities={"strength": 16},
            proficiencies={"skills": ["athletics"]},
        )
        result = Rules(FixedRng([10])).ability_check(
            state, "ada", "strength", 15, skill="athletics"
        )
        self.assertEqual(result["ability_modifier"], 3)
        self.assertEqual(result["proficiency_bonus"], 3)
        self.assertEqual(result["total"], 16)
        self.assertTrue(result["success"])

    def test_skill_and_tool_proficiency_grant_advantage_without_stacking_bonus(self):
        state = self.state_with_character(
            abilities={"dexterity": 14},
            proficiencies={"skills": ["stealth"], "tools": ["thieves_tools"]},
        )
        result = Rules(FixedRng([4, 17])).ability_check(
            state, "ada", "dexterity", 20,
            skill="stealth", tool="thieves_tools",
        )
        self.assertEqual(result["advantage"], 1)
        self.assertEqual(result["roll"], 17)
        self.assertEqual(result["proficiency_bonus"], 2)
        self.assertEqual(result["total"], 21)

    def test_saving_throw_uses_save_proficiency(self):
        state = self.state_with_character(
            abilities={"constitution": 14},
            proficiencies={"saves": ["constitution"]},
        )
        result = Rules(FixedRng([10])).saving_throw(
            state.character("ada"), "constitution", 15
        )
        self.assertEqual(result["total"], 14)
        self.assertEqual(result["proficiency_bonus"], 2)
        self.assertFalse(result["success"])

    def test_natural_roll_does_not_override_save_dc(self):
        state = self.state_with_character()
        target = state.character("ada")
        self.assertFalse(Rules(FixedRng([20])).saving_throw(target, "constitution", 30)["success"])
        self.assertTrue(Rules(FixedRng([1])).saving_throw(target, "constitution", 1)["success"])

    def test_contest_and_passive_check(self):
        state = self.state_with_character(
            abilities={"wisdom": 16}, proficiencies={"skills": ["perception"]}
        )
        state.create_character(
            "bob", "Bob", hp=20, ac=15, room="waystation",
            abilities={"wisdom": 16}, proficiencies={"skills": ["perception"]},
        )
        rules = Rules(FixedRng([10, 12]))
        contest = rules.contest(state, "ada", "bob", "wisdom", skill="perception")
        self.assertEqual(contest["winner"], "bob")
        passive = Rules(FixedRng([])).passive_check(
            state, "ada", "wisdom", skill="perception"
        )
        self.assertEqual(passive["total"], 15)

    def test_experience_changes_level_and_proficiency(self):
        state = self.state_with_character()
        result = Rules(FixedRng([])).gain_experience(state, "ada", 6500)
        self.assertEqual(result["level"], 5)
        self.assertEqual(result["proficiency_bonus"], 3)
        self.assertEqual(state.character("ada")["experience"], 6500)

    def test_currency_and_inventory_purchase(self):
        state = self.state_with_character(gold=11)
        result = Rules(FixedRng([])).buy_item(state, "ada", "rations")
        self.assertEqual(result["cost_cp"], 50)
        self.assertEqual(state.character("ada")["currency"]["gp"], 10)
        self.assertEqual(state.character("ada")["currency"]["sp"], 5)
        self.assertEqual(state.item_count("ada", "rations"), 1)
        inn = self.state_with_character(gold=11)
        inn.add_currency("ada", sp=-2, cp=-9)
        self.assertEqual(
            inn.character("ada")["currency"],
            {"cp": 1, "sp": 7, "ep": 0, "gp": 10, "pp": 0},
        )

    def test_equipment_drives_attack_and_armor_class(self):
        state = self.state_with_character(
            abilities={"strength": 16, "dexterity": 14},
            proficiencies={"weapons": ["martial_melee"], "armor": ["light", "shield"]},
            inventory=["longsword", "leather_armor", "shield"],
            equipped_weapon="longsword", equipped_armor="leather_armor",
            equipped_shield=True,
        )
        state.spawn_monster("skel", "Skeleton", hp=10, ac=13, room="waystation")
        result = Rules(FixedRng([10, 10, 15, 4])).attack(state, "ada", "skel")
        self.assertEqual(result["attack_bonus"], 5)
        self.assertEqual(result["damage"], 7)
        self.assertEqual(result["target_hp"], 3)
        armor = Rules(FixedRng([])).armor_class(state, "ada")
        self.assertEqual(armor["ac"], 15)

    def test_legacy_save_gets_sheet_defaults(self):
        handle, path = tempfile.mkstemp()
        os.close(handle)
        try:
            db = sqlite3.connect(path)
            db.execute(
                "CREATE TABLE characters(id TEXT PRIMARY KEY, name TEXT, hp INTEGER, "
                "max_hp INTEGER, ac INTEGER, room TEXT, inventory TEXT, alive INTEGER, "
                "conditions TEXT DEFAULT '[]', gold INTEGER DEFAULT 0)"
            )
            db.execute(
                "INSERT INTO characters VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("ada", "Ada", 20, 20, 15, "waystation", '["potion"]', 1, "[]", 7),
            )
            db.commit()
            db.close()
            character = GameState(path).character("ada")
            self.assertEqual(character["gold"], 7)
            self.assertEqual(character["currency"]["gp"], 7)
            self.assertEqual(character["level"], 1)
            self.assertEqual(character["abilities"]["strength"], 10)
            self.assertEqual(character["inventory"], ["potion"])
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
