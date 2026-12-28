"""require_login: nothing in the API can be read without a sign-in, and the visitor's address behind a local proxy."""

import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from snmpeye import auth
from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.store import DeviceStore

PW = "admin password 123"
TOKEN = "script-token"
SERVER = Path(__file__).resolve().parent.parent / "snmpeye" / "server.py"


class RequireLoginTests(unittest.TestCase):
    def start(self, setup_done=True, require_login=True, admin_token=""):
        store = DeviceStore(os.path.join(tempfile.mkdtemp(), "login.db"))
        if setup_done:
            store.set_setting("admin_password_hash", auth.hash_password(PW, 1000))
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, devices=store, admin_token=admin_token,
                               require_login=require_login)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(store.close)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.port, self.store = httpd.server_address[1], store

    def call(self, method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        r = conn.getresponse()
        raw, cookie = r.read(), (r.getheader("Set-Cookie") or "").split(";")[0]
        conn.close()
        return r.status, raw, cookie

    def login(self, password=PW, **headers):
        return self.call("POST", "/api/v1/login", {"password": password}, **headers)

    def test_every_read_route_is_closed_until_sign_in(self):
        self.start()
        paths = set(re.findall(r'"(/api/v1/[a-z./-]+)"', SERVER.read_text())) - {"/api/v1/setup"}
        self.assertGreater(len(paths), 15)
        for path in sorted(paths):
            with self.subTest(path=path):
                status, raw, _ = self.call("GET", path)
                self.assertEqual(status, 401)
                self.assertEqual(json.loads(raw)["code"], "login_required")
        _, _, cookie = self.login()
        for path in ("/api/v1/targets", "/api/v1/devices", "/api/v1/reports/devices.csv"):
            self.assertEqual(self.call("GET", path, Cookie=cookie)[0], 200)
        self.assertEqual(self.call("GET", "/api/v1/devices", Cookie="snmpeye_session=made-up")[0], 401)

    def test_open_routes(self):
        self.start()
        self.assertEqual(self.call("GET", "/healthz")[0], 200)
        status, raw, _ = self.call("GET", "/api/v1/setup")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["login_required"])

    def test_admin_token_reads(self):
        self.start(admin_token=TOKEN)
        self.assertEqual(self.call("GET", "/api/v1/devices", Authorization="Bearer " + TOKEN)[0], 200)
        self.assertEqual(self.call("GET", "/api/v1/devices", Authorization="Bearer wrong")[0], 401)

    def test_wizard_can_check_the_database_before_setup(self):
        self.start(setup_done=False)
        self.assertEqual(self.call("GET", "/api/v1/status")[0], 200)
        self.assertEqual(self.call("GET", "/api/v1/devices")[0], 401)

    def test_off_by_default(self):
        self.start(require_login=False)
        self.assertEqual(self.call("GET", "/api/v1/devices")[0], 200)

    def test_one_visitor_does_not_lock_out_another(self):
        self.start()
        for _ in range(auth.LOGIN_MAX_FAILURES):
            self.assertEqual(self.login("wrong", X_Forwarded_For="198.51.100.7")[0], 401)
        self.assertEqual(self.login(X_Forwarded_For="198.51.100.7")[0], 429)
        # Entries the visitor added himself come first and do not count.
        self.assertEqual(self.login(X_Forwarded_For="203.0.113.9, 198.51.100.7")[0], 429)
        self.assertEqual(self.login(X_Forwarded_For="203.0.113.9")[0], 200)
        self.assertEqual(self.store.list_audit(1)[0]["address"], "203.0.113.9")

    def test_config_needs_a_database(self):
        path = os.path.join(tempfile.mkdtemp(), "c.toml")
        Path(path).write_text("[server]\nrequire_login = true\n")
        with self.assertRaises(cfg.ConfigError):
            cfg.load(path)
        Path(path).write_text('[server]\nrequire_login = true\ndatabase = "x.db"\n')
        self.assertTrue(cfg.load(path).server.require_login)


if __name__ == "__main__":
    unittest.main()
