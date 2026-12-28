"""Network discovery: address ranges, vendor detection, probing with a fake SNMP tool, and admin-only API."""

import http.client
import json
import os
import shutil
import stat
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from snmpeye import config as cfg
from snmpeye import discovery as disc
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.store import DeviceStore

ADMIN = "admin-token-for-discovery-tests"

# A fake snmpget: answers only for community "good", as if one device has that community.
FAKE_SNMPGET = r'''#!{py}
import sys
args = sys.argv
community = args[args.index("-c") + 1] if "-c" in args else ""
host = args[-2]
oid = args[-1]
if community != "good" or host.endswith(".99"):
    sys.stderr.write("Timeout: No Response from " + host + "\n"); sys.exit(1)
table = {{
    "1.3.6.1.2.1.1.2.0": ".1.3.6.1.4.1.14988.1",
    "1.3.6.1.2.1.1.1.0": "RouterOS CHR",
    "1.3.6.1.2.1.1.5.0": '"edge-1"',
}}
if oid in table:
    print(table[oid])
else:
    print("No Such Instance"); sys.exit(1)
'''


class RangeTests(unittest.TestCase):
    def test_cidr_skips_network_and_broadcast(self):
        hosts = disc.expand_range("192.0.2.0/30")
        self.assertEqual(hosts, ["192.0.2.1", "192.0.2.2"])

    def test_dash_range(self):
        self.assertEqual(disc.expand_range("192.0.2.10-192.0.2.12"), ["192.0.2.10", "192.0.2.11", "192.0.2.12"])

    def test_limits_and_bad_input(self):
        with self.assertRaises(disc.DiscoveryError):
            disc.expand_range("10.0.0.0/16")  # too many addresses
        with self.assertRaises(disc.DiscoveryError):
            disc.expand_range("192.0.2.40-192.0.2.10")
        with self.assertRaises(disc.DiscoveryError):
            disc.expand_range("not an address")
        with self.assertRaises(disc.DiscoveryError):
            disc.expand_range("")


class DetectionTests(unittest.TestCase):
    def test_vendor_from_object_id(self):
        self.assertEqual(disc.vendor_from_object_id(".1.3.6.1.4.1.14988.1"), "MikroTik")
        self.assertEqual(disc.vendor_from_object_id(".1.3.6.1.4.1.99999.1"), "enterprise 99999")
        self.assertEqual(disc.vendor_from_object_id(""), "")

    def test_profile_and_name_suggestions(self):
        self.assertEqual(disc.suggest_profile("Linux web 5.15"), "linux-snmpd")
        self.assertEqual(disc.suggest_profile("RouterOS CHR"), "mikrotik")
        self.assertEqual(disc.suggest_profile("Some switch"), "standard-router")
        self.assertEqual(disc.suggest_name("192.0.2.5", "edge 1!"), "edge-1")
        self.assertEqual(disc.suggest_name("192.0.2.5", ""), "device-192-0-2-5")


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        path = os.path.join(self.dir, "snmpget")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(FAKE_SNMPGET.format(py=shutil.which("python3") or "/usr/bin/env python3"))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        self._env = mock.patch.dict(os.environ, {"SNMPEYE_SNMP_BACKEND": "cli", "PATH": self.dir + os.pathsep + os.environ.get("PATH", "")})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_finds_device_with_the_matching_community_only(self):
        found = disc.probe("192.0.2.10", ["wrong", "good"], timeout=1)
        self.assertIsNotNone(found)
        self.assertEqual(found.community_index, 1)
        self.assertEqual(found.vendor, "MikroTik")
        self.assertEqual(found.name, "edge-1")
        self.assertEqual(found.profile, "mikrotik")
        self.assertIsNone(disc.probe("192.0.2.10", ["wrong"], timeout=1))

    def test_scan_collects_findings_and_forgets_communities(self):
        mgr = disc.DiscoveryManager(timeout=1)
        job = mgr.start("192.0.2.10-192.0.2.12", ["good"], confirmed=True)
        for _ in range(100):
            if job.finished:
                break
            time.sleep(0.05)
        self.assertTrue(job.finished)
        self.assertEqual([f.host for f in job.findings], ["192.0.2.10", "192.0.2.11", "192.0.2.12"])
        self.assertEqual(job.communities, [])  # forgotten after the scan
        self.assertNotIn("good", json.dumps(job.public()))  # never shown to the browser

    def test_scan_needs_confirmation_and_communities(self):
        mgr = disc.DiscoveryManager()
        with self.assertRaises(disc.DiscoveryError):
            mgr.start("192.0.2.0/30", ["good"], confirmed=False)
        with self.assertRaises(disc.DiscoveryError):
            mgr.start("192.0.2.0/30", [], confirmed=True)


class DiscoveryApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.mkdtemp()
        tools = os.path.join(tmp, "tools")
        os.makedirs(tools)
        path = os.path.join(tools, "snmpget")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(FAKE_SNMPGET.format(py=shutil.which("python3") or "/usr/bin/env python3"))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        cls._env = mock.patch.dict(os.environ, {"SNMPEYE_SNMP_BACKEND": "cli", "PATH": tools + os.pathsep + os.environ.get("PATH", "")})
        cls._env.start()
        cls.store = DeviceStore(os.path.join(tmp, "d.db"))
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, None, None, cls.store, ADMIN)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.store.close()
        cls._env.stop()

    def call(self, method, path, body=None, token=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
        conn.close()
        return r.status, (json.loads(raw) if raw else None)

    def test_only_admins_can_start_a_scan(self):
        body = {"range": "192.0.2.0/30", "communities": ["good"], "confirm": True}
        self.assertEqual(self.call("POST", "/api/v1/discovery", body)[0], 401)
        self.assertEqual(self.call("POST", "/api/v1/discovery", body, token="wrong")[0], 401)

    def test_scan_starts_and_result_is_readable(self):
        body = {"range": "192.0.2.10-192.0.2.11", "communities": ["good"], "confirm": True}
        status, job = self.call("POST", "/api/v1/discovery", body, token=ADMIN)
        self.assertEqual(status, 202)
        self.assertNotIn("good", json.dumps(job))
        for _ in range(100):
            status, current = self.call("GET", "/api/v1/discovery/" + job["id"], token=ADMIN)
            if current["finished"]:
                break
            time.sleep(0.05)
        self.assertTrue(current["finished"])
        self.assertEqual(len(current["findings"]), 2)

    def test_bad_requests_are_422(self):
        status, body = self.call("POST", "/api/v1/discovery",
                                 {"range": "192.0.2.0/30", "communities": ["good"], "confirm": False}, token=ADMIN)
        self.assertEqual(status, 422)
        self.assertIn("confirm", body["error"])


if __name__ == "__main__":
    unittest.main()


class PolicyTests(unittest.TestCase):
    def test_huge_network_is_refused_before_listing(self):
        import time as _t
        t0 = _t.time()
        with self.assertRaises(disc.DiscoveryError):
            disc.expand_range("10.0.0.0/8")
        self.assertLess(_t.time() - t0, 1.0)

    def test_confirm_must_be_real_true(self):
        mgr = disc.DiscoveryManager()
        with self.assertRaises(disc.DiscoveryError):
            mgr.start("192.0.2.0/30", ["good"], confirmed="false")  # a string is not consent
        with self.assertRaises(disc.DiscoveryError):
            mgr.start("192.0.2.0/30", ["good"], confirmed=1)

    def test_concurrent_scans_are_limited(self):
        mgr = disc.DiscoveryManager(timeout=1)
        first = [mgr.start("192.0.2.0/29", ["nope"], confirmed=True) for _ in range(disc.MAX_RUNNING_JOBS)]
        with self.assertRaises(disc.DiscoveryBusy):
            mgr.start("192.0.2.0/29", ["nope"], confirmed=True)
        for _ in range(400):
            if all(j.finished for j in first):
                break
            time.sleep(0.05)


class AllowedNetworksTests(unittest.TestCase):
    def test_scan_outside_allowed_networks_is_refused(self):
        mgr = disc.DiscoveryManager(allowed_networks=("192.0.2.0/24",))
        with self.assertRaises(disc.DiscoveryError) as ctx:
            mgr.start("198.51.100.0/30", ["good"], confirmed=True)
        self.assertIn("outside", str(ctx.exception))

    def test_scan_inside_allowed_networks_is_accepted(self):
        mgr = disc.DiscoveryManager(timeout=1, allowed_networks=("192.0.2.0/24",))
        job = mgr.start("192.0.2.10-192.0.2.11", ["nope"], confirmed=True)
        self.assertEqual(job.total, 2)
