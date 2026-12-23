import unittest
from types import SimpleNamespace
from unittest.mock import mock_open, patch

from mistralko import srd_data
from mistralko.rules import Rules
from mistralko.server import reset_encounter, setup_encounter
from mistralko.state import GameState


class EncodingRegressionTest(unittest.TestCase):
    def test_legacy_json_loader_explicitly_uses_utf8(self):
        with patch("builtins.open", mock_open(read_data='{"text": "\\u201c"}')) as opened:
            srd_data._load("mechanics.json")
        self.assertEqual(opened.call_args.kwargs["encoding"], "utf-8")

    def test_fallback_data_loads_without_versioned_directory(self):
        old_dir = srd_data._SRD2024_DIR
        try:
            srd_data._SRD2024_DIR = "/tmp/mistralko-no-srd-2024"
            srd_data._load_2024.cache_clear()
            self.assertEqual(srd_data.core()["source"]["name"], "System Reference Document 5.2.1")
            self.assertEqual(srd_data.item("rations")["cost_cp"], 50)
            state = GameState()
            setup_encounter(state, Rules())
            self.assertTrue(state.character("ada")["alive"])
        finally:
            srd_data._SRD2024_DIR = old_dir
            srd_data._load_2024.cache_clear()


class ResetRegressionTest(unittest.TestCase):
    def test_new_game_creates_a_living_character(self):
        state = GameState()
        setup_encounter(state, Rules())
        dm = SimpleNamespace(state=state, rules=Rules())
        snapshot = reset_encounter(dm)
        self.assertEqual(len(snapshot["characters"]), 1)
        self.assertTrue(snapshot["characters"][0]["alive"])
        self.assertEqual(snapshot["characters"][0]["room"], "waystation")
        self.assertIsNone(snapshot["combat"])

    def test_failed_reset_restores_previous_save(self):
        state = GameState()
        setup_encounter(state, Rules())
        before = state.snapshot()
        dm = SimpleNamespace(state=state, rules=Rules())
        with patch("mistralko.server.setup_encounter", side_effect=RuntimeError("setup failed")):
            with self.assertRaisesRegex(RuntimeError, "setup failed"):
                reset_encounter(dm)
        self.assertEqual(state.snapshot(), before)
        self.assertTrue(state.character("ada")["alive"])


if __name__ == "__main__":
    unittest.main()
