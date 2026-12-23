import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace

from mistralko.rules import Rules
from mistralko.server import reset_encounter, setup_encounter
from mistralko.state import GameState


class ContractSchemaTest(unittest.TestCase):
    def test_fresh_schema_and_record_round_trips(self):
        state = GameState()
        self.assertEqual(state.contract_version(), 2)
        turn_id = state.start_turn("contract test")
        state.record_event(turn_id, "action-1", "check", {"total": 18})
        self.assertEqual(state.events(turn_id)[0]["payload"], {"total": 18})

        state.record_roll_request(
            "roll-1", turn_id, "ada", "check", [18], mode="face", advantage=0
        )
        self.assertEqual(state.roll_request("roll-1")["values"], [18])
        resolved = state.resolve_roll_request("roll-1")
        self.assertEqual(resolved["status"], "resolved")
        self.assertIsNotNone(resolved["resolved_at"])

        state.record_knowledge(
            "Guard", "watches the gate", "engine-event", 0.8, "pc", "pc", pc_id="ada"
        )
        self.assertEqual(len(state.knowledge_records(pc_id="ada")), 1)
        self.assertEqual(state.knowledge_records(scope="dm_truth"), [])

        state.record_usage(turn_id, "test-model", 2, 10, 5, 3)
        self.assertEqual(
            state.usage_totals(turn_id),
            {"calls": 2, "prompt_tokens": 10, "completion_tokens": 5, "cost_cp": 3},
        )

    def test_contract_validation(self):
        state = GameState()
        with self.assertRaises(ValueError):
            state.record_roll_request("bad", 1, "ada", "check", [18], mode="unknown")
        with self.assertRaises(ValueError):
            state.record_knowledge(
                "Guard", "fact", "source", 1.2, "public", "public"
            )
        with self.assertRaises(ValueError):
            state.record_usage(1, "model", -1)

    def test_legacy_save_gains_contract_tables_without_losing_character(self):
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
            state = GameState(path)
            self.assertEqual(state.character("ada")["gold"], 7)
            self.assertEqual(state.contract_version(), 2)
            for table in ("events", "roll_requests", "knowledge_records", "usage_records"):
                self.assertIsNotNone(
                    state.db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
                    ).fetchone()
                )
        finally:
            os.unlink(path)

    def test_contract_v1_rows_survive_schema_upgrade(self):
        handle, path = tempfile.mkstemp()
        os.close(handle)
        try:
            db = sqlite3.connect(path)
            db.executescript(
                """
                CREATE TABLE characters(id TEXT PRIMARY KEY, name TEXT, hp INTEGER,
                    max_hp INTEGER, ac INTEGER, room TEXT, inventory TEXT, alive INTEGER,
                    conditions TEXT DEFAULT '[]', gold INTEGER DEFAULT 0);
                CREATE TABLE turns(id INTEGER PRIMARY KEY AUTOINCREMENT, player_input TEXT,
                    narration TEXT, status TEXT, error TEXT, created_at REAL);
                CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id INTEGER,
                    action_id TEXT NOT NULL, event_type TEXT NOT NULL,
                    payload TEXT NOT NULL, created_at REAL);
                CREATE TABLE roll_requests(id TEXT PRIMARY KEY, turn_id INTEGER,
                    participant_id TEXT NOT NULL, purpose TEXT NOT NULL, mode TEXT,
                    dice_values TEXT NOT NULL, advantage INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending', created_at REAL, resolved_at REAL);
                CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
                INSERT INTO characters VALUES('ada','Ada',20,20,15,'waystation','["potion"]',1,'[]',7);
                INSERT INTO turns(player_input,narration,status,created_at)
                    VALUES('old','old narration','completed',1);
                INSERT INTO events(turn_id,action_id,event_type,payload,created_at)
                    VALUES(1,'old-action','check','{"total": 18}',1);
                INSERT INTO roll_requests(id,turn_id,participant_id,purpose,dice_values,created_at)
                    VALUES('old-roll',1,'ada','check','[18]',1);
                INSERT INTO meta VALUES('contract_schema_version','1');
                """
            )
            db.commit()
            db.close()
            state = GameState(path)
            self.assertEqual(state.contract_version(), 2)
            self.assertEqual(state.character("ada")["gold"], 7)
            self.assertEqual(state.turn(1)["pending_calls"], [])
            self.assertEqual(state.events(1)[0]["payload"], {"total": 18})
            self.assertIsNone(state.roll_request("old-roll")["action_id"])
        finally:
            os.unlink(path)

    def test_new_game_clears_contract_records(self):
        state = GameState()
        setup_encounter(state, Rules())
        turn_id = state.start_turn("old turn")
        state.record_event(turn_id, "action-1", "check", {})
        state.record_roll_request("roll-1", turn_id, "ada", "check", [10])
        state.record_knowledge("Guard", "fact", "source", 0.5, "public", "public")
        state.record_usage(turn_id, "model", 1)
        dm = SimpleNamespace(state=state, rules=Rules())
        reset_encounter(dm)
        self.assertEqual(state.events(), [])
        self.assertIsNone(state.roll_request("roll-1"))
        self.assertEqual(state.knowledge_records(), [])
        self.assertEqual(state.usage_totals()["calls"], 0)
        self.assertEqual(len(state.characters()), 1)


if __name__ == "__main__":
    unittest.main()
