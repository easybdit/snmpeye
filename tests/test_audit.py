"""Audit log: what gets recorded, that secrets never reach it, and who may read it."""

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

ADMIN_PW = "AdminPw-Secret-4471"
VIEWER_PW = "ViewerPw-Secret-8820"
COMMUNITY = "CommSecret-Xq7731"
NEW_COMMUNITY = "CommSecret-Zr9904"


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = DeviceStore(os.path.join(tempfile.mkdtemp(), "audit.db"))
        cls.store.set_setting("admin_password_hash", auth.hash_password(ADMIN_PW))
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
        return r.status, (json.loads(raw) if raw and raw[:1] in b"{[" else raw), (set_cookie.split(";")[0] if set_cookie else "")

    def sign_in(self, password, username=None):
        body = {"password": password}
        if username:
            body["username"] = username
        return self.call("POST", "/api/v1/login", body)

    def rows(self, limit=500):
        return self.store.list_audit(limit)

    def actions(self):
        return [r["action"] for r in self.rows()]

    def test_01_admin_signs_in_and_is_audited(self):
        status, body, cookie = self.sign_in(ADMIN_PW)
        self.assertEqual(status, 200)
        AuditTests.admin = cookie
        login = [r for r in self.rows() if r["action"] == "auth.login"]
        self.assertTrue(login, "no auth.login row recorded")
        self.assertEqual(login[0]["target"], "admin")
        self.assertEqual(login[0]["role"], "admin")

    def test_02_admin_creates_device_and_community_stays_out_of_audit(self):
        device = {"name": "aud-dev", "host": "192.0.2.40", "community": COMMUNITY, "profile": "standard-router"}
        status, _, _ = self.call("POST", "/api/v1/devices", device, cookie=AuditTests.admin)
        self.assertEqual(status, 201)
        created = [r for r in self.rows() if r["action"] == "device.create"]
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["target"], "aud-dev")
        self.assertNotIn(COMMUNITY, created[0]["detail"])

    def test_03_updating_device_records_update_without_community(self):
        status, _, _ = self.call("PUT", "/api/v1/devices/aud-dev",
                                 {"host": "192.0.2.41", "community": NEW_COMMUNITY}, cookie=AuditTests.admin)
        self.assertEqual(status, 200)
        updated = [r for r in self.rows() if r["action"] == "device.update"]
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]["target"], "aud-dev")
        for row in self.rows():
            for value in row.values():
                self.assertNotIn(COMMUNITY, str(value))
                self.assertNotIn(NEW_COMMUNITY, str(value))

    def test_04_wrong_password_records_auth_failed_without_password(self):
        status, _, _ = self.sign_in("not-the-password-" + VIEWER_PW, "ghost")
        self.assertEqual(status, 401)
        failed = [r for r in self.rows() if r["action"] == "auth.failed"]
        self.assertTrue(failed, "no auth.failed row recorded")
        self.assertEqual(failed[0]["target"], "ghost")
        for value in failed[0].values():
            self.assertNotIn(VIEWER_PW, str(value))
            self.assertNotIn("not-the-password", str(value))

    def test_05_successful_viewer_sign_in_records_auth_login(self):
        self.assertEqual(self.call("POST", "/api/v1/users",
                                   {"username": "watcher", "role": "viewer", "password": VIEWER_PW},
                                   cookie=AuditTests.admin)[0], 201)
        status, body, cookie = self.sign_in(VIEWER_PW, "watcher")
        self.assertEqual(status, 200)
        AuditTests.viewer = cookie
        login = [r for r in self.rows() if r["action"] == "auth.login" and r["target"] == "watcher"]
        self.assertEqual(len(login), 1)
        self.assertEqual(login[0]["role"], "viewer")

    def test_06_audit_route_access_by_role(self):
        self.assertIn(self.call("GET", "/api/v1/audit")[0], (401, 403))
        self.assertEqual(self.call("GET", "/api/v1/audit", cookie=AuditTests.viewer)[0], 403)
        status, body, _ = self.call("GET", "/api/v1/audit", cookie=AuditTests.admin)
        self.assertEqual(status, 200)
        self.assertIsInstance(body, list)
        self.assertGreater(len(body), 0)
        # newest first: the most recent recorded action is the viewer sign-in
        self.assertEqual(body[0]["action"], "auth.login")
        self.assertEqual(body[0]["target"], "watcher")
        stamps = [r["ts"] for r in body]
        self.assertEqual(stamps, sorted(stamps, reverse=True))

    def test_07_limit_parameter(self):
        status, body, _ = self.call("GET", "/api/v1/audit?limit=1", cookie=AuditTests.admin)
        self.assertEqual(status, 200)
        self.assertEqual(len(body), 1)
        self.assertEqual(self.call("GET", "/api/v1/audit?limit=abc", cookie=AuditTests.admin)[0], 422)

    def test_08_no_secret_text_anywhere_in_audit(self):
        rows = self.rows()
        self.assertGreater(len(rows), 0)
        for row in rows:
            text = json.dumps(row)
            self.assertNotIn(COMMUNITY, text)
            self.assertNotIn(NEW_COMMUNITY, text)
            self.assertNotIn(ADMIN_PW, text)
            self.assertNotIn(VIEWER_PW, text)


if __name__ == "__main__":
    unittest.main()
