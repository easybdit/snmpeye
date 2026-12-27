"""Agents created in the UI/API: token shown once, stored as a hash, accepted by ingest, removed on delete."""

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.store import DeviceStore

ADMIN = "admin-token-for-tests-123"


class AgentApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.mkdtemp()
        cls.store = DeviceStore(os.path.join(tmp, "g.db"))
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        agents = AgentStore({}, None, cls.store)
        handler = make_handler(collector, agents, 300, None, None, None, cls.store, ADMIN)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.store.close()

    def _req(self, method, path, body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, self._decode(r.read())
        except urllib.error.HTTPError as e:
            return e.code, self._decode(e.read())

    @staticmethod
    def _decode(raw):
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return raw.decode("utf-8", "replace")

    def test_create_requires_admin_and_returns_token_once(self):
        status, _ = self._req("POST", "/api/v1/registered-agents", {"name": "web-9"})
        self.assertEqual(status, 401)
        status, body = self._req("POST", "/api/v1/registered-agents", {"name": "web-9"}, token=ADMIN)
        self.assertEqual(status, 201)
        token = body["token"]
        self.assertGreater(len(token), 30)
        status, listed = self._req("GET", "/api/v1/registered-agents")
        self.assertIn("web-9", [a["name"] for a in listed])
        self.assertNotIn(token, json.dumps(listed))  # listing never shows the token
        # the agent can push with its token
        status, _ = self._req("POST", "/api/ingest", {"metrics": {"load1": 0.3}}, token=token)
        self.assertEqual(status, 200)

    def test_delete_revokes_the_token(self):
        status, body = self._req("POST", "/api/v1/registered-agents", {"name": "temp-1"}, token=ADMIN)
        token = body["token"]
        self.assertEqual(self._req("DELETE", "/api/v1/registered-agents/temp-1", token=ADMIN)[0], 204)
        status, _ = self._req("POST", "/api/ingest", {"metrics": {"load1": 0.3}}, token=token)
        self.assertEqual(status, 401)

    def test_bad_names_and_duplicates(self):
        status, body = self._req("POST", "/api/v1/registered-agents", {"name": "bad name!"}, token=ADMIN)
        self.assertEqual(status, 422)
        self._req("POST", "/api/v1/registered-agents", {"name": "dup-1"}, token=ADMIN)
        status, _ = self._req("POST", "/api/v1/registered-agents", {"name": "dup-1"}, token=ADMIN)
        self.assertEqual(status, 422)

    def test_wrong_token_is_refused(self):
        status, _ = self._req("POST", "/api/ingest", {"metrics": {"load1": 0.3}}, token="not-a-token")
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
