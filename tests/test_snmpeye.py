"""Tests for SNMPeye. Uses a fake snmpget/snmpwalk, so no SNMP device is needed."""

import json
import os
import shutil
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from snmpeye import agent, config as cfg, exporter, snmp
from snmpeye.collector import Collector, Sample, TargetResult, poll_target
from snmpeye.server import AgentStore, make_handler, validate_payload

FAKE_SNMPGET = r'''#!{py}
import os, sys
oid = sys.argv[-1]
if os.environ.get("FAKE_SNMP_FAIL") == "1":
    sys.stderr.write("Timeout: No Response from 127.0.0.1\n"); sys.exit(1)
table = {{"1.3.6.1.2.1.1.3.0": "(12345) 0:02:03.45", "1.3.6.1.2.1.1.5.0": '"router-a"',
          "1.3.6.1.4.1.9.9.109.1.1.1.1.8.1": "42"}}
if oid in table:
    print(table[oid])
else:
    print("No Such Instance currently exists at this OID"); sys.exit(1)
'''

FAKE_SNMPWALK = r'''#!{py}
import os, sys
oid = sys.argv[-1]
if os.environ.get("FAKE_SNMP_FAIL") == "1":
    sys.stderr.write("Timeout: No Response\n"); sys.exit(1)
rows = {{"1.3.6.1.2.1.2.2.1.10": ["1.3.6.1.2.1.2.2.1.10.1 100", "1.3.6.1.2.1.2.2.1.10.2 200",
                                  "1.3.6.1.2.1.2.2.1.10.3 junk"]}}
for line in rows.get(oid, []):
    print(line)
'''


class FakeTools(unittest.TestCase):
    """Create fake snmpget/snmpwalk on PATH for the duration of a test."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="snmpeye-test-")
        for name, body in (("snmpget", FAKE_SNMPGET), ("snmpwalk", FAKE_SNMPWALK)):
            path = os.path.join(self._tmp, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body.format(py=shutil.which("python3") or "/usr/bin/env python3"))
            os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        self._env = mock.patch.dict(os.environ, {"SNMPEYE_SNMP_BACKEND": "cli", "PATH": self._tmp + os.pathsep + os.environ.get("PATH", "")})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self._tmp, ignore_errors=True)


CONFIG_TEXT = """
[server]
listen_port = 9999
interval = 30

[[agent]]
name = "web-1"
token_env = "TEST_AGENT_TOKEN"

[[target]]
name = "router-a"
host = "192.0.2.10"
community_env = "TEST_COMMUNITY"

[[target.metric]]
name = "sys_uptime_seconds"
oid = "1.3.6.1.2.1.1.3.0"
scale = 0.01

[[target.metric]]
name = "if_out_octets"
oid = "1.3.6.1.2.1.2.2.1.10"
type = "counter"
walk = true
label = "ifIndex"
"""


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8")
        self.tmp.write(CONFIG_TEXT)
        self.tmp.close()
        self._env = mock.patch.dict(os.environ, {"TEST_COMMUNITY": "s3cret", "TEST_AGENT_TOKEN": "tok-web-1"})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        os.unlink(self.tmp.name)

    def test_loads_targets_and_secrets_from_env(self):
        conf = cfg.load(self.tmp.name)
        self.assertEqual(conf.server.listen_port, 9999)
        self.assertEqual(conf.server.agent_tokens, {"web-1": "tok-web-1"})
        target = conf.targets[0]
        self.assertEqual(target.snmp.community, "s3cret")
        self.assertEqual(len(target.metrics), 2)
        self.assertEqual(target.metrics[1].walk, True)

    def test_missing_env_secret_is_an_error(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(cfg.ConfigError):
                cfg.load(self.tmp.name)

    def test_bad_metric_type_is_rejected(self):
        bad = CONFIG_TEXT.replace('type = "counter"', 'type = "text"')
        with open(self.tmp.name, "w", encoding="utf-8") as fh:
            fh.write(bad)
        with self.assertRaises(cfg.ConfigError):
            cfg.load(self.tmp.name)

    def test_duplicate_target_names_rejected(self):
        with open(self.tmp.name, "w", encoding="utf-8") as fh:
            fh.write(CONFIG_TEXT + "\n" + CONFIG_TEXT[CONFIG_TEXT.index("[[target]]"):])
        with self.assertRaises(cfg.ConfigError):
            cfg.load(self.tmp.name)


class SnmpTests(FakeTools):
    def test_parse_number_handles_timeticks_and_quotes(self):
        self.assertEqual(snmp.parse_number("(12345) 0:02:03.45"), 12345.0)
        self.assertEqual(snmp.parse_number('"42"'), 42.0)
        with self.assertRaises(snmp.SnmpError):
            snmp.parse_number("router-a")

    def test_get_and_walk_against_fake_tools(self):
        target = snmp.SnmpTarget(host="192.0.2.10", community="public")
        self.assertEqual(snmp.get(target, "1.3.6.1.2.1.1.5.0"), "router-a")
        self.assertEqual(snmp.walk(target, "1.3.6.1.2.1.2.2.1.10"),
                         {"1": "100", "2": "200", "3": "junk"})

    def test_timeout_is_reported_as_snmp_error(self):
        target = snmp.SnmpTarget(host="192.0.2.10")
        with mock.patch.dict(os.environ, {"FAKE_SNMP_FAIL": "1"}):
            with self.assertRaises(snmp.SnmpError) as ctx:
                snmp.get(target, "1.3.6.1.2.1.1.3.0")
        self.assertIn("Timeout", str(ctx.exception))

    def test_missing_tool_is_reported(self):
        target = snmp.SnmpTarget(host="192.0.2.10")
        with mock.patch.dict(os.environ, {"PATH": "/nonexistent", "SNMPEYE_SNMP_BACKEND": "cli"}):
            with self.assertRaises(snmp.SnmpError):
                snmp.get(target, "1.3.6.1.2.1.1.3.0")

    def test_v3_arguments(self):
        target = snmp.SnmpTarget(host="h", version="3", user="ops", auth_pass="a", priv_pass="p")
        args = target.auth_args()
        self.assertIn("authPriv", args)
        self.assertEqual(args[args.index("-u") + 1], "ops")


class PollTests(FakeTools):
    def test_poll_target_success_scales_and_walks(self):
        target = cfg.TargetSpec(
            name="router-a",
            snmp=snmp.SnmpTarget(host="192.0.2.10"),
            metrics=[
                cfg.MetricSpec("sys_uptime_seconds", "1.3.6.1.2.1.1.3.0", scale=0.01),
                cfg.MetricSpec("if_out_octets", "1.3.6.1.2.1.2.2.1.10", type="counter", walk=True, label="ifIndex"),
            ],
        )
        result = poll_target(target)
        self.assertTrue(result.up)
        values = {(s.metric, s.labels): s.value for s in result.samples}
        self.assertAlmostEqual(values[("sys_uptime_seconds", ())], 123.45)
        self.assertEqual(values[("if_out_octets", (("ifIndex", "1"),))], 100.0)
        self.assertEqual(len(result.samples), 3)  # "junk" row skipped

    def test_poll_target_down_is_data_not_crash(self):
        target = cfg.TargetSpec(
            name="dead",
            snmp=snmp.SnmpTarget(host="192.0.2.99"),
            metrics=[cfg.MetricSpec("sys_uptime_seconds", "1.3.6.1.2.1.1.3.0")],
        )
        with mock.patch.dict(os.environ, {"FAKE_SNMP_FAIL": "1"}):
            result = poll_target(target)
        self.assertFalse(result.up)
        self.assertIn("Timeout", result.error)


class ExporterTests(unittest.TestCase):
    def test_render_contains_up_and_escaped_labels(self):
        results = [TargetResult(
            name='edge "1"', up=True, checked_at=1.0,
            samples=[Sample("if_out_octets", (("ifIndex", "1"),), 100.0, "counter")],
        )]
        body = exporter.render(results)
        self.assertIn('snmpeye_up{target="edge \\"1\\""} 1', body)
        self.assertIn('snmpeye_if_out_octets{target="edge \\"1\\"",ifIndex="1"} 100', body)
        self.assertIn("# TYPE snmpeye_if_out_octets counter", body)

    def test_metric_name_is_sanitised(self):
        self.assertEqual(exporter.metric_name("cpu.load-1m"), "snmpeye_cpu_load_1m")


class AgentPayloadTests(unittest.TestCase):
    def test_valid_payload(self):
        self.assertEqual(validate_payload({"metrics": {"load1": 0.5}}), {"load1": 0.5})

    def test_rejects_bad_payloads(self):
        for bad in ({"metrics": []}, {"metrics": {"bad name": 1}}, {"metrics": {"x": "1"}},
                    {"metrics": {"x": float("nan")}}, {"metrics": {"x": True}}, []):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_payload(bad)

    def test_collect_reads_proc_files(self):
        tmp = tempfile.mkdtemp()
        try:
            with open(os.path.join(tmp, "loadavg"), "w") as fh:
                fh.write("0.10 0.20 0.30 1/200 999\n")
            with open(os.path.join(tmp, "meminfo"), "w") as fh:
                fh.write("MemTotal: 1000 kB\nMemAvailable: 400 kB\n")
            metrics = agent.collect(root="/", proc=tmp)
            self.assertEqual(metrics["load1"], 0.1)
            self.assertEqual(metrics["memory_available_bytes"], 400 * 1024)
            self.assertIn("disk_used_bytes", metrics)
        finally:
            shutil.rmtree(tmp)


class HttpTests(unittest.TestCase):
    """Start the real HTTP handler on a free port and call it."""

    @classmethod
    def setUpClass(cls):
        tokens = {"web-1": "tok-web-1"}
        cls.store = AgentStore(tokens)
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, cls.store, stale_after=300)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _post(self, token, body):
        req = urllib.request.Request(self.base + "/api/ingest", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {token}",
                                              "Content-Type": "application/json"})
        return urllib.request.urlopen(req, timeout=5)

    def test_ingest_requires_valid_token(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post("wrong", b'{"metrics": {"load1": 1}}')
        self.assertEqual(ctx.exception.code, 401)

    def test_ingest_then_metrics_and_api(self):
        resp = self._post("tok-web-1", json.dumps({"metrics": {"load1": 0.75}}).encode())
        self.assertEqual(resp.status, 200)
        with urllib.request.urlopen(self.base + "/metrics", timeout=5) as r:
            body = r.read().decode()
        self.assertIn('snmpeye_host_load1{host="web-1"} 0.75', body)
        with urllib.request.urlopen(self.base + "/api/v1/agents", timeout=5) as r:
            agents = json.loads(r.read().decode())
        self.assertEqual(agents[0]["host"], "web-1")
        self.assertFalse(agents[0]["stale"])

    def test_bad_json_is_400(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post("tok-web-1", b"not json")
        self.assertEqual(ctx.exception.code, 400)

    def test_unknown_path_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.base + "/nope", timeout=5)
        self.assertEqual(ctx.exception.code, 404)




class SecurityHeaderTests(HttpTests):
    """Every response carries the basic security headers; API responses are not cached."""

    def test_headers_on_health_and_api(self):
        with urllib.request.urlopen(self.base + "/healthz", timeout=5) as r:
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        with urllib.request.urlopen(self.base + "/api/v1/agents", timeout=5) as r:
            self.assertEqual(r.headers["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()
