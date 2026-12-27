"""Devices in the database: validation, storage, admin protection, and the HTTP API."""

import json
import os
import pathlib
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.store import DeviceStore, StoreError, device_to_target, validate_device

from test_snmpeye import FakeTools

GOOD = {"name": "edge-1", "host": "192.0.2.10", "community": "public", "profile": "standard-router"}


class ValidationTests(unittest.TestCase):
    def test_accepts_a_good_device(self):
        out = validate_device(dict(GOOD))
        self.assertEqual(out["name"], "edge-1")
        self.assertEqual(out["port"], 161)

    def test_rejects_bad_fields(self):
        cases = [
            ({"name": "bad name!"}, "name"),
            ({"name": "-lead"}, "name"),
            ({"host": "not valid host!"}, "host"),
            ({"version": "3"}, "version"),
            ({"port": 0}, "port"),
            ({"port": "x"}, "port"),
            ({"community": ""}, "community"),
            ({"community": "a\nb"}, "community"),
            ({"profile": "nope"}, "profile"),
            ({"timeout": 99}, "timeout"),
            ({"retries": 9}, "retries"),
            ({"metrics": "not a list"}, "metrics"),
            ({"metrics": [{"name": "x"}]}, "metrics"),
        ]
        for change, field in cases:
            with self.subTest(change=change):
                with self.assertRaises(StoreError) as ctx:
                    validate_device({**GOOD, **change})
                self.assertIn(field, str(ctx.exception))

    def test_device_needs_a_profile_or_metrics(self):
        with self.assertRaises(StoreError):
            validate_device({**GOOD, "profile": ""})

    def test_accepts_ip_and_hostname(self):
        validate_device({**GOOD, "host": "2001:db8::1"})
        validate_device({**GOOD, "host": "router.example.net"})

    def test_reserved_name_from_config(self):
        with self.assertRaises(StoreError):
            validate_device({**GOOD, "name": "core"}, reserved={"core"})


class StoreTests(FakeTools):
    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "snmpeye.db")
        self.store = DeviceStore(self.path, reserved_names={"core"})

    def tearDown(self):
        self.store.close()
        super().tearDown()

    def test_database_file_is_private(self):
        mode = stat.S_IMODE(os.stat(self.path).st_mode)
        self.assertEqual(mode, 0o600)

    def test_create_list_get_mask_the_community(self):
        self.store.create(dict(GOOD))
        listed = self.store.list()
        self.assertEqual(listed[0]["community"], "set")
        self.assertEqual(self.store.get("edge-1")["community"], "set")
        self.assertEqual(self.store.get("edge-1", reveal=True)["community"], "public")

    def test_duplicate_and_reserved_names_are_refused(self):
        self.store.create(dict(GOOD))
        with self.assertRaises(StoreError):
            self.store.create(dict(GOOD))
        with self.assertRaises(StoreError):
            self.store.create({**GOOD, "name": "core"})

    def test_partial_update_keeps_the_community(self):
        self.store.create(dict(GOOD))
        self.store.update("edge-1", {"timeout": 5, "enabled": False})
        dev = self.store.get("edge-1", reveal=True)
        self.assertEqual(dev["community"], "public")
        self.assertEqual(dev["timeout"], 5.0)
        self.assertFalse(dev["enabled"])

    def test_rename_is_refused_and_missing_device_is_keyerror(self):
        self.store.create(dict(GOOD))
        with self.assertRaises(StoreError):
            self.store.update("edge-1", {"name": "other"})
        with self.assertRaises(KeyError):
            self.store.update("ghost", {"timeout": 3})

    def test_disabled_devices_are_not_polled(self):
        self.store.create(dict(GOOD))
        self.store.create({**GOOD, "name": "edge-2", "enabled": False})
        self.assertEqual([t.name for t in self.store.targets()], ["edge-1"])

    def test_delete(self):
        self.store.create(dict(GOOD))
        self.assertTrue(self.store.delete("edge-1"))
        self.assertFalse(self.store.delete("edge-1"))

    def test_device_becomes_poll_target_with_profile_metrics(self):
        dev = self.store.create({**GOOD, "metrics": [{"name": "custom", "oid": "1.3.6.1.4.1.9.1.0"}]})
        target = device_to_target(self.store.get("edge-1", reveal=True))
        names = [m.name for m in target.metrics]
        self.assertIn("if_in_octets", names)
        self.assertEqual(names[-1], "custom")
        self.assertEqual(target.snmp.community, "public")


class DeviceHttpTests(FakeTools):
    TOKEN = "admin-secret-123"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.store = DeviceStore(os.path.join(cls.tmp, "d.db"), reserved_names={"core"})
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, None, None, cls.store, cls.TOKEN)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.store.close()

    def _call(self, method, path, body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            return e.code, (json.loads(raw) if raw else None)

    def test_reads_are_open_to_the_site_but_writes_need_the_admin_token(self):
        status, _ = self._call("GET", "/api/v1/devices")
        self.assertEqual(status, 200)
        status, body = self._call("POST", "/api/v1/devices", GOOD)
        self.assertEqual(status, 401)
        status, body = self._call("POST", "/api/v1/devices", GOOD, token="wrong")
        self.assertEqual(status, 401)

    def test_create_read_update_delete(self):
        status, body = self._call("POST", "/api/v1/devices", {**GOOD, "name": "api-1"}, token=self.TOKEN)
        self.assertEqual(status, 201)
        self.assertEqual(body["community"], "set")
        status, body = self._call("GET", "/api/v1/devices/api-1")
        self.assertEqual(status, 200)
        self.assertNotIn("public", json.dumps(body))
        status, body = self._call("PUT", "/api/v1/devices/api-1", {"timeout": 4}, token=self.TOKEN)
        self.assertEqual(status, 200)
        self.assertEqual(body["timeout"], 4.0)
        status, body = self._call("DELETE", "/api/v1/devices/api-1", token=self.TOKEN)
        self.assertEqual(status, 204)
        self.assertIsNone(body)
        status, _ = self._call("GET", "/api/v1/devices/api-1")
        self.assertEqual(status, 404)

    def test_validation_error_is_422_with_message(self):
        status, body = self._call("POST", "/api/v1/devices", {**GOOD, "name": "x y"}, token=self.TOKEN)
        self.assertEqual(status, 422)
        self.assertIn("name", body["error"])

    def test_bad_json_is_422(self):
        req = urllib.request.Request(self.base + "/api/v1/devices", data=b"{nope", method="POST",
                                     headers={"Authorization": f"Bearer {self.TOKEN}", "Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 422)

    def test_test_endpoint_polls_the_device(self):
        self._call("POST", "/api/v1/devices", {**GOOD, "name": "probe-1"}, token=self.TOKEN)
        status, body = self._call("POST", "/api/v1/devices/probe-1/test", token=self.TOKEN)
        self.assertEqual(status, 200)
        self.assertTrue(body["up"])
        self.assertGreater(body["samples"], 0)
        self._call("DELETE", "/api/v1/devices/probe-1", token=self.TOKEN)


class NoAdminTokenTests(unittest.TestCase):
    def test_changes_are_refused_when_no_admin_token_is_set(self):
        tmp = tempfile.mkdtemp()
        store = DeviceStore(os.path.join(tmp, "d.db"))
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, None, None, store, "")
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/v1/devices",
                                         data=json.dumps(GOOD).encode(), method="POST",
                                         headers={"Authorization": "Bearer anything", "Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
        finally:
            httpd.shutdown()
            httpd.server_close()
            store.close()


if __name__ == "__main__":
    unittest.main()
