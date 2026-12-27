"""Graph presets over HTTP: built-ins are listed, admins add and remove custom ones, viewers cannot change them."""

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


class PresetApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = DeviceStore(os.path.join(tempfile.mkdtemp(), "p.db"))
        cls.store.set_setting("admin_password_hash", auth.hash_password("admin password 123"))
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, None, None, cls.store, "")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.admin = cls._login("admin password 123")

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.store.close()

    @classmethod
    def _login(cls, pw):
        conn = http.client.HTTPConnection("127.0.0.1", cls.port, timeout=10)
        conn.request("POST", "/api/v1/login", body=json.dumps({"password": pw}).encode(),
                     headers={"Content-Type": "application/json", "X-Requested-With": "snmpeye"})
        r = conn.getresponse(); r.read()
        cookie = r.getheader("Set-Cookie").split(";")[0]
        conn.close()
        return cookie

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
        r = conn.getresponse(); raw = r.read(); conn.close()
        return r.status, (json.loads(raw) if raw[:1] in b"{[" and raw else None)

    def test_builtins_are_listed(self):
        status, body = self.call("GET", "/api/v1/presets")
        self.assertEqual(status, 200)
        names = [p["name"] for p in body]
        self.assertIn("interface-traffic", names)
        self.assertTrue(all("builtin" in p for p in body))

    def test_admin_adds_and_removes_a_custom_preset(self):
        body = {"name": "my-links", "title": "My links", "metrics": ["if_in_octets", "if_out_octets"], "unit": "bytes/s", "rate": True, "description": ""}
        status, _ = self.call("POST", "/api/v1/presets", body, cookie=self.admin)
        self.assertEqual(status, 201)
        status, _ = self.call("POST", "/api/v1/presets", body, cookie=self.admin)
        self.assertEqual(status, 422)  # duplicate name
        self.assertEqual(self.call("DELETE", "/api/v1/presets/my-links", cookie=self.admin)[0], 204)

    def test_built_in_cannot_be_removed(self):
        self.assertEqual(self.call("DELETE", "/api/v1/presets/interface-traffic", cookie=self.admin)[0], 404)

    def test_anonymous_and_bad_names_are_refused(self):
        self.assertEqual(self.call("POST", "/api/v1/presets", {"name": "x"})[0], 401)
        self.assertEqual(self.call("POST", "/api/v1/presets", {"name": "interface-traffic", "title": "x", "metrics": ["if_in_octets"]}, cookie=self.admin)[0], 422)


if __name__ == "__main__":
    unittest.main()
