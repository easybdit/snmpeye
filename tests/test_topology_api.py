"""Topology map API: links come from the LLDP cache; unknown neighbours still appear as nodes."""

import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.server import AgentStore, make_handler
from snmpeye.topology_cache import TopologyCache


class TopologyApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cache = TopologyCache()
        cls.cache.update("core", [{"local_port": "1", "remote_sys_name": "edge-sw", "remote_port": "Gi0/1",
                                   "remote_chassis": "", "remote_port_desc": ""}])
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        handler = make_handler(collector, AgentStore({}), 300, None, None, None, None, "", topology=cls.cache)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_edges_and_unknown_neighbour_node(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/api/v1/topology")
        data = json.loads(conn.getresponse().read())
        conn.close()
        self.assertEqual(len(data["edges"]), 1)
        self.assertEqual(data["edges"][0]["from"], "core")
        self.assertEqual(data["edges"][0]["to"], "edge-sw")
        names = [n["name"] for n in data["nodes"]]
        self.assertIn("edge-sw", names)


if __name__ == "__main__":
    unittest.main()
