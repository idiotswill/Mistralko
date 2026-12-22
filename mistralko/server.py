import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from .dm import DM, TurnFailed
from .llm import MistralLLM
from .rules import Rules
from .state import GameState


def create_dm(db_path="mistralko.db"):
    state = GameState(db_path)
    if not state.characters():
        state.set_rooms(["gate-hall", "guard-post", "broken-gate", "dry-well"], "broken-gate")
        state.create_character("ada", "Ada", hp=20, ac=15, room="gate-hall", inventory=["potion"])
        state.spawn_monster("skel1", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.spawn_monster("skel2", "Skeleton", hp=10, ac=13, room="gate-hall")
        state.set_combat({"active": True, "round": 1, "current_turn": "ada"})
    llm = MistralLLM(os.environ["MISTRAL_API_KEY"])
    return DM(state, Rules(), llm)


class Handler(BaseHTTPRequestHandler):
    dm = None

    def _json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/state":
            self._json(200, self.dm.state.snapshot())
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
        else:
            self._json(404, {"error": "not found"})

    def log_message(self, *args):
        pass


def main():
    Handler.dm = create_dm()
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()


if __name__ == "__main__":
    main()
