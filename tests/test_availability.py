"""Availability (uptime) from the device's up history."""

import json
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.history import History
from snmpeye.server import AgentStore, make_handler


class AvailabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = History(max_points=100)
        now = time.time()
        for i, v in enumerate([1, 1, 1, 0]):
            cls.history.record("up", {"target": "edge"}, now - 100 + i, float(v))
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, cls.history, None)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return json.loads(r.read())

    def test_percent_is_up_samples_over_all_samples(self):
        data = self.get("/api/v1/availability?target=edge&since=3600")
        self.assertEqual(data["samples"], 4)
        self.assertEqual(data["up"], 3)
        self.assertEqual(data["percent"], 75.0)

    def test_unknown_device_has_no_percentage(self):
        data = self.get("/api/v1/availability?target=nobody&since=3600")
        self.assertIsNone(data["percent"])
        self.assertEqual(data["samples"], 0)


if __name__ == "__main__":
    unittest.main()
