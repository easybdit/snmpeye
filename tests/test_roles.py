"""Admin and viewer roles: sign-in, what each role may do, users management, and the reserved admin account."""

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

ADMIN_PW = "admin password 123"
VIEWER_PW = "viewer password 123"


class RolesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = DeviceStore(os.path.join(tempfile.mkdtemp(), "roles.db"))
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

    def call(self, method, path, body=None, cookie=None, xrw=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if cookie:
            headers["Cookie"] = cookie
        if xrw:
            headers["X-Requested-With"] = "snmpeye"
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

    def test_01_admin_creates_a_viewer(self):
        RolesTests.admin = self.sign_in(ADMIN_PW)[2]
        status, body, _ = self.call("POST", "/api/v1/users", {"username": "ops", "role": "viewer", "password": VIEWER_PW}, cookie=RolesTests.admin)
        self.assertEqual(status, 201)
        self.assertEqual(body["role"], "viewer")

    def test_02_viewer_signs_in_and_reads(self):
        status, body, cookie = self.sign_in(VIEWER_PW, "ops")
        self.assertEqual(status, 200)
        self.assertEqual(body["role"], "viewer")
        RolesTests.viewer = cookie
        self.assertEqual(self.call("GET", "/api/v1/devices", cookie=cookie)[0], 200)
        self.assertEqual(self.call("GET", "/api/v1/inventory", cookie=cookie)[0], 200)
        self.assertEqual(self.call("GET", "/api/v1/reports/devices.csv", cookie=cookie)[0], 200)
        status, setup, _ = self.call("GET", "/api/v1/setup", cookie=cookie)
        self.assertEqual(setup["role"], "viewer")

    def test_03_viewer_cannot_change_anything(self):
        device = {"name": "x1", "host": "192.0.2.9", "community": "c", "profile": "standard-router"}
        self.assertEqual(self.call("POST", "/api/v1/devices", device, cookie=RolesTests.viewer)[0], 403)
        self.assertEqual(self.call("POST", "/api/v1/registered-agents", {"name": "a1"}, cookie=RolesTests.viewer)[0], 403)
        self.assertEqual(self.call("POST", "/api/v1/templates", {"name": "t1", "metrics": []}, cookie=RolesTests.viewer)[0], 403)
        self.assertEqual(self.call("POST", "/api/v1/discovery", {"range": "192.0.2.0/30", "communities": ["c"], "confirm": True}, cookie=RolesTests.viewer)[0], 403)
        self.assertEqual(self.call("GET", "/api/v1/users", cookie=RolesTests.viewer)[0], 403)

    def test_04_viewer_cannot_create_users_or_reach_the_admin_account(self):
        status, body, _ = self.call("POST", "/api/v1/users", {"username": "hacker", "role": "admin", "password": VIEWER_PW}, cookie=RolesTests.viewer)
        self.assertEqual(status, 403)
        self.assertIsNone(self.store.get_user("hacker"))

    def test_05_admin_can_still_write(self):
        status, _, _ = self.call("POST", "/api/v1/devices", {"name": "a-dev", "host": "192.0.2.10", "community": "c", "profile": "standard-router"}, cookie=RolesTests.admin)
        self.assertEqual(status, 201)

    def test_06_disabled_viewer_cannot_sign_in(self):
        self.call("PUT", "/api/v1/users/ops", {"disabled": True}, cookie=RolesTests.admin)
        self.assertEqual(self.sign_in(VIEWER_PW, "ops")[0], 401)
        self.call("PUT", "/api/v1/users/ops", {"disabled": False}, cookie=RolesTests.admin)
        self.assertEqual(self.sign_in(VIEWER_PW, "ops")[0], 200)

    def test_07_wrong_password_and_unknown_user_look_the_same(self):
        self.assertEqual(self.sign_in("wrong password here", "ops")[0], 401)
        self.assertEqual(self.sign_in("wrong password here", "nobody")[0], 401)

    def test_08_admin_account_name_is_reserved_and_protected(self):
        status, _, _ = self.call("POST", "/api/v1/users", {"username": "admin", "role": "viewer", "password": VIEWER_PW}, cookie=RolesTests.admin)
        self.assertEqual(status, 422)
        self.assertEqual(self.call("DELETE", "/api/v1/users/admin", cookie=RolesTests.admin)[0], 422)

    def test_09_viewer_cannot_be_promoted_by_a_viewer(self):
        self.assertEqual(self.call("PUT", "/api/v1/users/ops", {"role": "admin"}, cookie=RolesTests.viewer)[0], 403)
        self.assertEqual(self.store.get_user("ops")["role"], "viewer")

    def test_10_admin_can_remove_a_viewer(self):
        self.assertEqual(self.call("DELETE", "/api/v1/users/ops", cookie=RolesTests.admin)[0], 204)
        self.assertIsNone(self.store.get_user("ops"))


if __name__ == "__main__":
    unittest.main()
