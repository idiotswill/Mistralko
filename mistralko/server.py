import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer

from .dm import DM, TurnFailed
from .llm import MistralLLM
from .rules import Rules
from .state import GameState
from .updater import update_package

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _api_key():
    key = os.environ.get("MISTRAL_API_KEY")
    if key:
        return key
    key_file = os.path.join(os.getcwd(), "mistralko.key")
    if os.path.exists(key_file):
        with open(key_file, encoding="utf-8") as f:
            return f.read().strip()
    raise RuntimeError("Mistral API key not found. Set MISTRAL_API_KEY or create mistralko.key.")


def setup_encounter(state, rules):
    state.setup_map(
        {
            "waystation": ["gate-hall", "guard-post"],
            "gate-hall": ["waystation", "guard-post", "broken-gate"],
            "guard-post": ["waystation", "gate-hall", "dry-well"],
            "broken-gate": ["gate-hall", "dry-well"],
            "dry-well": ["guard-post", "broken-gate"],
        },
        ["waystation", "gate-hall", "guard-post", "broken-gate"],
        "waystation",
    )
    state.set_combat(None)
    state.create_character("ada", "Ada", hp=20, ac=15, room="waystation", inventory=["potion"])


def create_dm(db_path="mistralko.db"):
    state = GameState(db_path)
    rules = Rules(enforce_player_dice=True)
    if not state.characters():
        setup_encounter(state, rules)
    llm = MistralLLM(_api_key())
    return DM(state, rules, llm)


def reset_encounter(dm):
    pending_memory = None
    if hasattr(dm, "pending_calls"):
        pending_memory = (
            dm.pending_calls, dm.pending_dice_purpose, dm.pending_turn_id, dm.resume_pending
        )
        dm.pending_calls = []
        dm.pending_dice_purpose = None
        dm.pending_turn_id = None
        dm.resume_pending = False
    db = dm.state.db
    backup = sqlite3.connect(":memory:")
    try:
        db.backup(backup)
        try:
            for table in (
                "turns", "characters", "monsters", "world_memory", "meta",
                "events", "roll_requests", "knowledge_records", "usage_records",
            ):
                db.execute(f"DELETE FROM {table}")
            db.commit()
            setup_encounter(dm.state, dm.rules)
            if pending_memory is not None:
                dm.rules.clear_player_dice()
            snapshot = dm.state.snapshot()
        except Exception:
            backup.backup(db)
            db.commit()
            if pending_memory is not None:
                (
                    dm.pending_calls, dm.pending_dice_purpose,
                    dm.pending_turn_id, dm.resume_pending,
                ) = pending_memory
            raise
    finally:
        backup.close()
    return snapshot


class Handler(BaseHTTPRequestHandler):
    dm = None

    def _json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html(self, code, content):
        body = content.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(WEB_DIR, "index.html"), encoding="utf-8") as f:
                self._html(200, f.read())
        elif self.path == "/state":
            try:
                self._json(200, self.dm.state.snapshot())
            except Exception as e:
                self._json(500, {"error": f"State unavailable: {e}"})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/turn":
            player_input = body.get("input", "")
            if not isinstance(player_input, str):
                player_input = json.dumps(player_input)
            try:
                self._json(200, self.dm.take_turn(player_input))
            except TurnFailed as e:
                self._json(502, {"error": e.error, "turn_id": e.turn_id, "retry": True})
        elif self.path == "/reset":
            try:
                self._json(200, reset_encounter(self.dm))
            except Exception as e:
                self._json(500, {"error": f"Reset failed; previous game restored: {e}"})
        elif self.path == "/update":
            try:
                count = update_package(REPO_ROOT)
                self._json(200, {"updated": True, "files": count})
            except Exception as e:
                self._json(500, {"error": f"Update failed: {e}"})
        else:
            self._json(404, {"error": "not found"})

    def log_message(self, *args):
        pass


def main():
    Handler.dm = create_dm()
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()


if __name__ == "__main__":
    main()
