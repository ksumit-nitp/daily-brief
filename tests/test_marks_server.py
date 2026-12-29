import http.client
import importlib.machinery
import importlib.util
import json
import os
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from sandbox import REPO

sys.path.insert(0, os.path.join(REPO, "bin"))
loader = importlib.machinery.SourceFileLoader("marks_server", os.path.join(REPO, "bin", "marks-server"))
marks_server = importlib.util.module_from_spec(importlib.util.spec_from_loader("marks_server", loader))
loader.exec_module(marks_server)

TODAY = time.strftime("%Y-%m-%d")


class ServerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        for name, value in (("OUT", self.out), ("CONFIG", self.out / ".marks-server.json")):
            patch = mock.patch.object(marks_server, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def start(self):
        (self.out / TODAY).mkdir()
        (self.out / TODAY / "brief.json").write_text(json.dumps({"todos": [{"task_id": "rollout-plan", "title": "Reply to Asha"}]}), encoding="utf-8")
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        self.port = listener.getsockname()[1]
        marks_server.CONFIG.write_text(json.dumps({"port": self.port, "token": "secret"}), encoding="utf-8")
        server = marks_server.Server(listener)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def post(self, body, **headers):
        if not isinstance(body, bytes):
            body = json.dumps(dict({"token": "secret", "day": TODAY}, **body)).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request("POST", "/", body, dict({"Origin": "null"}, **headers))
        answer = connection.getresponse()
        data = json.loads(answer.read().decode("utf-8"))
        connection.close()
        self.assertEqual(answer.getheader("Access-Control-Allow-Origin"), "null")
        return answer.status, data

    def saved(self):
        return (self.out / ".marks.json").exists()

    def test_click_is_saved_and_the_page_gets_all_marks(self):
        self.start()
        self.assertEqual(self.post({}), (200, {}))
        self.assertEqual(self.post({"task": "rollout-plan", "state": "done"}), (200, {"rollout-plan": {"state": "done"}}))
        self.assertEqual(self.post({}), (200, {"rollout-plan": {"state": "done"}}))
        self.assertEqual(self.post({"task": "rollout-plan", "state": "open"}), (200, {}))

    def test_only_the_page_can_save(self):
        self.start()
        done = {"task": "rollout-plan", "state": "done"}
        for name, answer in (("wrong token", self.post(dict(done, token="guess"))), ("no token", self.post(dict(done, token=None))),
                             ("a web site", self.post(done, Origin="https://example.com")), ("another host name", self.post(done, Host="example.com"))):
            with self.subTest(name):
                self.assertEqual(answer, (403, {}))
        self.assertFalse(self.saved())

    def test_bad_request_is_refused(self):
        self.start()
        big = json.dumps({"token": "secret", "day": TODAY, "task": "x" * 3000}).encode("utf-8")
        for name, body in (("no JSON", b"{"), ("not an object", b"[]"), ("not UTF-8", b"\xff"), ("too large", big), ("empty", b"")):
            with self.subTest(name):
                self.assertEqual(self.post(body), (400, {}))
        for state in ("done", "open"):
            status, answer = self.post({"task": "other", "state": state})
            self.assertEqual((status, "Reload it" in answer["error"]), (400, True))
        self.assertEqual(self.post({"day": "../" + TODAY, "task": "rollout-plan", "state": "done"})[0], 400)
        self.assertFalse(self.saved())

    def test_check_uses_the_same_way_as_the_page(self):
        self.start()
        marks_server.check()
        marks_server.CONFIG.write_text(json.dumps({"port": self.port, "token": "old"}), encoding="utf-8")
        with self.assertRaises(OSError):
            marks_server.check()

    def test_port_and_token_stay_the_same_and_are_private(self):
        port = marks_server.configure()
        first = marks_server.CONFIG.read_text(encoding="utf-8")
        self.assertEqual(marks_server.configure(), port)
        self.assertEqual(marks_server.CONFIG.read_text(encoding="utf-8"), first)
        self.assertEqual(stat.S_IMODE(marks_server.CONFIG.stat().st_mode), 0o600)

    def test_damaged_settings_are_made_again(self):
        for damaged in ("", "null", "[1]"):
            with self.subTest(damaged=damaged):
                marks_server.CONFIG.write_text(damaged, encoding="utf-8")
                port = marks_server.configure(patience=0)
                self.assertEqual(json.loads(marks_server.CONFIG.read_text(encoding="utf-8"))["port"], port)

    def test_port_of_another_program_is_not_used(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen(1)
            taken = other.getsockname()[1]
            marks_server.CONFIG.write_text(json.dumps({"port": taken, "token": "secret"}), encoding="utf-8")
            self.assertNotEqual(marks_server.configure(patience=0), taken)
        self.assertEqual(json.loads(marks_server.CONFIG.read_text(encoding="utf-8"))["token"], "secret")


if __name__ == "__main__":
    unittest.main()
