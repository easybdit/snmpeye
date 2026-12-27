"""Setup wizard, admin sign-in, sessions, CSRF header and login rate limiting."""

import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from snmpeye import auth
from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.store import DeviceStore

GOOD = {"name": "edge-1", "host": "192.0.2.10", "community": "public", "profile": "standard-router"}
PASSWORD = "correct horse battery"


class PasswordTests(unittest.TestCase):
    def test_hash_and_verify(self):
        stored = auth.hash_password(PASSWORD, iterations=1000)
        self.assertTrue(stored.startswith("pbkdf2_sha256$1000$"))
        self.assertTrue(auth.verify_password(PASSWORD, stored))
        self.assertFalse(auth.verify_password("wrong password!!", stored))
        self.assertFalse(auth.verify_password(PASSWORD, "garbage"))

    def test_same_password_gives_different_hashes(self):
        self.assertNotEqual(auth.hash_password(PASSWORD, 1000), auth.hash_password(PASSWORD, 1000))

    def test_new_password_rules(self):
        self.assertIn("match", auth.check_new_password("aaaaaaaaaaaa", "bbbbbbbbbbbb"))
        self.assertIn("at least", auth.check_new_password("short", "short"))
        self.assertEqual(auth.check_new_password(PASSWORD, PASSWORD), "")


class SessionTests(unittest.TestCase):
    def test_session_valid_then_revoked(self):
        s = auth.Sessions()
        sid = s.create()
        self.assertTrue(s.valid(sid))
        s.revoke(sid)
        self.assertFalse(s.valid(sid))
        self.assertFalse(s.valid(""))

    def test_session_expires(self):
        s = auth.Sessions(lifetime=-1)
        sid = s.create()
        self.assertFalse(s.valid(sid))

    def test_limiter_blocks_after_failures_and_resets_on_success(self):
        lim = auth.LoginLimiter(max_failures=3, window=60)
        for _ in range(3):
            lim.failed("10.0.0.1")
        self.assertTrue(lim.blocked("10.0.0.1"))
        self.assertFalse(lim.blocked("10.0.0.2"))
        lim.succeeded("10.0.0.1")
        self.assertFalse(lim.blocked("10.0.0.1"))


class AuthHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.store = DeviceStore(os.path.join(cls.tmp, "a.db"))
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, None, None, cls.store, "")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.store.close()

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=hdrs)
        r = conn.getresponse()
        raw = r.read()
        cookie = r.getheader("Set-Cookie")
        conn.close()
        return r.status, (json.loads(raw) if raw else None), cookie

    @staticmethod
    def session_of(cookie):
        return cookie.split(";")[0] if cookie else ""

    def test_01_wizard_status_then_setup(self):
        status, body, _ = self.call("GET", "/api/v1/setup")
        self.assertEqual(status, 200)
        self.assertTrue(body["needs_setup"])
        status, body, _ = self.call("POST", "/api/v1/setup", {"password": "short", "confirm": "short"})
        self.assertEqual(status, 422)
        status, body, cookie = self.call("POST", "/api/v1/setup", {"password": PASSWORD, "confirm": PASSWORD})
        self.assertEqual(status, 201)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertNotIn("Secure", cookie)  # plain HTTP locally
        status, body, _ = self.call("GET", "/api/v1/setup")
        self.assertFalse(body["needs_setup"])

    def test_02_setup_cannot_run_twice(self):
        status, body, _ = self.call("POST", "/api/v1/setup", {"password": "another long password", "confirm": "another long password"})
        self.assertEqual(status, 409)
        stored = self.store.get_setting("admin_password_hash")
        self.assertTrue(auth.verify_password(PASSWORD, stored))

    def test_03_wrong_password_refused_then_right_password_works(self):
        status, _, _ = self.call("POST", "/api/v1/login", {"password": "not the password"})
        self.assertEqual(status, 401)
        status, _, cookie = self.call("POST", "/api/v1/login", {"password": PASSWORD})
        self.assertEqual(status, 200)
        self.assertTrue(cookie.startswith("snmpeye_session="))

    def test_04_writes_need_session_and_csrf_header(self):
        status, body, _ = self.call("POST", "/api/v1/devices", GOOD)
        self.assertEqual(status, 401)
        self.assertEqual(body["code"], "login_required")
        _, _, cookie = self.call("POST", "/api/v1/login", {"password": PASSWORD})
        sid = self.session_of(cookie)
        status, body, _ = self.call("POST", "/api/v1/devices", GOOD, headers={"Cookie": sid})
        self.assertEqual(status, 403)  # missing X-Requested-With: a cross-site form cannot set it
        status, body, _ = self.call("POST", "/api/v1/devices", GOOD,
                                    headers={"Cookie": sid, "X-Requested-With": "snmpeye"})
        self.assertEqual(status, 201)
        self.assertEqual(body["community"], "set")
        self.call("DELETE", "/api/v1/devices/edge-1", headers={"Cookie": sid, "X-Requested-With": "snmpeye"})

    def test_05_logout_ends_the_session(self):
        _, _, cookie = self.call("POST", "/api/v1/login", {"password": PASSWORD})
        sid = self.session_of(cookie)
        status, _, cleared = self.call("POST", "/api/v1/logout", headers={"Cookie": sid})
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", cleared)
        status, _, _ = self.call("POST", "/api/v1/devices", GOOD,
                                 headers={"Cookie": sid, "X-Requested-With": "snmpeye"})
        self.assertEqual(status, 401)

    def test_06_repeated_failures_are_rate_limited(self):
        for _ in range(5):
            self.call("POST", "/api/v1/login", {"password": "guess-guess-guess"})
        status, body, _ = self.call("POST", "/api/v1/login", {"password": PASSWORD})
        self.assertEqual(status, 429)


if __name__ == "__main__":
    unittest.main()
