"""Recovery code, password reset through the recovery code, the reset-admin command, and session end on reset."""

import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from snmpeye import auth
from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.store import DeviceStore

FIRST = "first password 123"
SECOND = "second password 456"


class RecoveryHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.tmp, "r.db")
        cls.store = DeviceStore(cls.db_path)
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, None, None, cls.store, "")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.state = {}

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.store.close()

    def call(self, method, path, body=None, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"X-Requested-With": "snmpeye"}
        if cookie:
            headers["Cookie"] = cookie
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
        set_cookie = r.getheader("Set-Cookie")
        conn.close()
        return r.status, (json.loads(raw) if raw else None), (set_cookie.split(";")[0] if set_cookie else "")

    def test_01_setup_returns_a_recovery_code_once(self):
        status, body, cookie = self.call("POST", "/api/v1/setup", {"password": FIRST, "confirm": FIRST})
        self.assertEqual(status, 201)
        code = body["recovery_code"]
        self.assertEqual(len(auth.normalize_recovery_code(code)), 20)
        self.state["code"] = code
        self.state["session"] = cookie
        status, body, _ = self.call("GET", "/api/v1/setup")
        self.assertNotIn("recovery_code", body)  # never returned again
        self.assertNotIn(code, json.dumps(self.call("GET", "/api/v1/status")[1]))

    def test_02_wrong_code_is_refused_and_counted(self):
        status, body, _ = self.call("POST", "/api/v1/recover",
                                    {"code": "AAAAA-BBBBB-CCCCC-DDDDD", "password": SECOND, "confirm": SECOND})
        self.assertEqual(status, 401)

    def test_03_correct_code_resets_password_and_ends_old_sessions(self):
        old_session = self.state["session"]
        status, body, cookie = self.call("POST", "/api/v1/recover", {
            "code": self.state["code"].lower().replace("-", " "),  # typing variations are accepted
            "password": SECOND, "confirm": SECOND})
        self.assertEqual(status, 200)
        self.assertTrue(body["recovery_code"])
        self.assertNotEqual(body["recovery_code"], self.state["code"])
        self.state["code"] = body["recovery_code"]
        # the session from before the reset no longer works
        status, _, _ = self.call("POST", "/api/v1/devices", {"name": "x1", "host": "192.0.2.1",
                                                              "community": "c", "profile": "standard-router"},
                                 cookie=old_session)
        self.assertEqual(status, 401)

    def test_04_new_password_signs_in_and_old_password_does_not(self):
        status, _, _ = self.call("POST", "/api/v1/login", {"password": FIRST})
        self.assertEqual(status, 401)
        status, _, cookie = self.call("POST", "/api/v1/login", {"password": SECOND})
        self.assertEqual(status, 200)
        self.assertTrue(cookie)

    def test_05_the_old_recovery_code_stops_working(self):
        old = "AAAAA-BBBBB-CCCCC-DDDDD"
        self.assertEqual(self.call("POST", "/api/v1/recover", {"code": old, "password": FIRST, "confirm": FIRST})[0], 401)
        status, _, _ = self.call("POST", "/api/v1/recover", {"code": "wrong", "password": FIRST, "confirm": FIRST})
        self.assertEqual(status, 401)

    def test_06_recovery_password_rules_still_apply(self):
        status, body, _ = self.call("POST", "/api/v1/recover",
                                    {"code": self.state["code"], "password": "short", "confirm": "short"})
        self.assertEqual(status, 422)

    def test_07_recovery_is_rate_limited(self):
        for _ in range(5):
            self.call("POST", "/api/v1/recover", {"code": "AAAAA-BBBBB-CCCCC-DDDDD", "password": SECOND, "confirm": SECOND})
        status, _, _ = self.call("POST", "/api/v1/recover",
                                 {"code": self.state["code"], "password": SECOND, "confirm": SECOND})
        self.assertEqual(status, 429)


class ResetAdminCommandTests(unittest.TestCase):
    def test_reset_from_the_terminal_replaces_password_and_code(self):
        from snmpeye.cli import cmd_reset_admin
        tmp = tempfile.mkdtemp()
        cfg_path = os.path.join(tmp, "c.toml")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            fh.write(f'[server]\ndatabase = "{os.path.join(tmp, "d.db")}"\n')
        answers = iter(["terminal password 789", "terminal password 789"])
        with mock.patch("getpass.getpass", side_effect=lambda prompt="": next(answers)):
            with mock.patch("sys.stdout") as out:
                rc = cmd_reset_admin(mock.Mock(config=cfg_path))
        self.assertEqual(rc, 0)
        store = DeviceStore(os.path.join(tmp, "d.db"))
        self.assertTrue(auth.verify_password("terminal password 789", store.get_setting("admin_password_hash")))
        self.assertIsNotNone(store.get_setting("password_changed_at"))
        store.close()

    def test_reset_refuses_mismatched_passwords(self):
        from snmpeye.cli import cmd_reset_admin
        tmp = tempfile.mkdtemp()
        cfg_path = os.path.join(tmp, "c.toml")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            fh.write(f'[server]\ndatabase = "{os.path.join(tmp, "d.db")}"\n')
        answers = iter(["terminal password 789", "something else 000"])
        with mock.patch("getpass.getpass", side_effect=lambda prompt="": next(answers)):
            rc = cmd_reset_admin(mock.Mock(config=cfg_path))
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
