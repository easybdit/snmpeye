"""Inventory JSON and CSV download over HTTP."""

import http.client
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.store import DeviceStore


class InventoryApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = DeviceStore(os.path.join(tempfile.mkdtemp(), "i.db"))
        cls.store.create({"name": "sw-1", "host": "192.0.2.10", "community": "c", "profile": "standard-router"})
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

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path)
        r = conn.getresponse()
        body = r.read()
        headers = dict(r.getheaders())
        conn.close()
        return r.status, headers, body

    def test_inventory_lists_the_device_as_not_polled(self):
        status, _, body = self.get("/api/v1/inventory")
        self.assertEqual(status, 200)
        import json
        data = json.loads(body)
        self.assertEqual(data["summary"]["total"], 1)
        self.assertEqual(data["devices"][0]["name"], "sw-1")
        self.assertFalse(data["devices"][0]["polled"])

    def test_csv_download_has_attachment_headers_and_no_secret(self):
        status, headers, body = self.get("/api/v1/reports/devices.csv")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertTrue(headers["Content-Disposition"].endswith('.csv"'))
        text = body.decode("utf-8")
        self.assertTrue(text.startswith("name,host,profile,enabled,state"))
        self.assertIn("sw-1", text)
        self.assertNotIn(",c,", text)  # the community is never exported


if __name__ == "__main__":
    unittest.main()
