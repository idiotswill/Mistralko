import json
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer

from mistralko import server
from mistralko.evals import make_dm, narration, tool_call


class ServerTest(unittest.TestCase):
    def setUp(self):
        dm, self.state, _ = make_dm([], [tool_call("get_state"), narration("Hello from the DM!")])
        server.Handler.dm = dm
        self.httpd = HTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        import threading

        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def test_get_state(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/state") as response:
            snapshot = json.loads(response.read())
        self.assertEqual(snapshot["characters"][0]["name"], "Ada")
        self.assertEqual(len(snapshot["monsters"]), 2)

    def test_post_turn(self):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/turn",
            data=json.dumps({"input": "hello"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request) as response:
            result = json.loads(response.read())
        self.assertEqual(result["narration"], "Hello from the DM!")
        self.assertEqual(len(self.state.history()), 1)

    def test_get_index(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as response:
            body = response.read().decode()
        self.assertIn("Mistralko", body)
        self.assertIn("<html", body)

    def test_reset_starts_fresh_game(self):
        from mistralko.evals import FixedRng

        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/turn",
            data=json.dumps({"input": "hello"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(request).read()
        self.assertEqual(len(self.state.history()), 1)
        self.state.db.execute("UPDATE characters SET hp=5 WHERE id='ada'")
        self.state.db.commit()
        dm = server.Handler.dm
        dm.rules.rng = FixedRng([18, 10, 5])
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/reset", data=b"{}")
        with urllib.request.urlopen(request) as response:
            snapshot = json.loads(response.read())
        self.assertEqual(snapshot["characters"][0]["hp"], 20)
        self.assertEqual(len(self.state.history()), 0)
        self.assertEqual(len(snapshot["monsters"]), 0)
        self.assertEqual(snapshot["characters"][0]["room"], "waystation")
        self.assertEqual(snapshot["safe_room"], "waystation")
        self.assertIsNone(snapshot["combat"])

    def test_api_key_from_file(self):
        import os
        import tempfile
        from unittest import mock
        from mistralko import server as srv

        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "mistralko.key"), "w") as f:
                f.write("test-key-123")
            with mock.patch("os.getcwd", return_value=d), mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(srv._api_key(), "test-key-123")

    def test_unknown_path_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/nope")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
