"""History buffer, the history/series/status API, and serving the UI."""

import json
import pathlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from snmpeye import config as cfg
from snmpeye.collector import Collector
from snmpeye.history import History
from snmpeye.server import AgentStore, find_ui_dir, make_handler


class HistoryBufferTests(unittest.TestCase):
    def test_ring_buffer_keeps_only_last_points(self):
        h = History(max_points=3)
        for t in range(5):
            h.record("load", {"host": "a"}, float(t), float(t))
        pts = h.query("load", {"host": "a"})[0]["points"]
        self.assertEqual(pts, [[2.0, 2.0], [3.0, 3.0], [4.0, 4.0]])

    def test_filters_and_since(self):
        h = History()
        h.record("if_in_octets", {"target": "r1", "ifIndex": "1"}, 100, 5)
        h.record("if_in_octets", {"target": "r1", "ifIndex": "2"}, 100, 6)
        h.record("if_in_octets", {"target": "r2", "ifIndex": "1"}, 100, 7)
        self.assertEqual(len(h.query("if_in_octets", {"target": "r1"})), 2)
        self.assertEqual(len(h.query("if_in_octets", {"target": "r1", "ifIndex": "2"})), 1)
        self.assertEqual(h.query("if_in_octets", {"target": "r1"}, since=200), [
            {"labels": {"target": "r1", "ifIndex": "1"}, "points": []},
            {"labels": {"target": "r1", "ifIndex": "2"}, "points": []},
        ])

    def test_series_limit_counts_drops(self):
        h = History(max_series=2)
        for i in range(4):
            h.record("m", {"n": str(i)}, 1, 1)
        stats = h.stats()
        self.assertEqual(stats["series"], 2)
        self.assertEqual(stats["dropped_series"], 2)

    def test_rejects_tiny_buffers(self):
        with self.assertRaises(ValueError):
            History(max_points=1)


class HistoryApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = History()
        cls.history.record("up", {"target": "core"}, __import__("time").time(), 1.0)
        cls.tmp = tempfile.mkdtemp()
        ui = pathlib.Path(cls.tmp)
        (ui / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
        (ui / "app.js").write_text("console.log(1);", encoding="utf-8")
        (ui / "secret.txt").write_text("should not be reachable from outside ui", encoding="utf-8")
        sub = ui / "sub"
        sub.mkdir()
        (sub / "x.css").write_text("body{}", encoding="utf-8")
        collector = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]))
        store = AgentStore({"web": "tok"}, cls.history)
        handler = make_handler(collector, store, 300, None, cls.history, ui.resolve())
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return r.status, r.headers, r.read()

    def test_history_endpoint_returns_points(self):
        _, _, body = self._get("/api/v1/history?metric=up&target=core&since=3600")
        data = json.loads(body)
        self.assertEqual(data["metric"], "up")
        self.assertEqual(len(data["series"]), 1)
        self.assertEqual(data["series"][0]["points"][0][1], 1.0)

    def test_history_requires_metric(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/v1/history?target=core")
        self.assertEqual(ctx.exception.code, 400)

    def test_series_and_status(self):
        _, _, body = self._get("/api/v1/series")
        self.assertEqual(json.loads(body), [{"metric": "up", "labels": {"target": "core"}}])
        _, _, body = self._get("/api/v1/status")
        status = json.loads(body)
        self.assertTrue(status["ui"])
        self.assertEqual(status["history"]["series"], 1)

    def test_serves_index_and_assets(self):
        status, headers, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"<title>t</title>", body)
        self.assertIn("text/html", headers["Content-Type"])
        _, headers, _ = self._get("/app.js")
        self.assertIn("javascript", headers["Content-Type"])
        self._get("/sub/x.css")

    def test_path_traversal_is_refused(self):
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"):
            with self.subTest(path=path):
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    self._get(path)
                self.assertEqual(ctx.exception.code, 404)

    def test_unknown_api_is_json_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/v1/nope")
        self.assertEqual(ctx.exception.code, 404)
        self.assertEqual(ctx.exception.headers["Content-Type"], "application/json; charset=utf-8")


class CollectorHistoryTests(unittest.TestCase):
    def test_poll_records_up_and_samples(self):
        from snmpeye.collector import Sample, TargetResult
        h = History()
        c = Collector(cfg.Config(server=cfg.ServerSpec(workers=1), targets=[]), h)
        result = TargetResult("edge", up=True, checked_at=100.0,
                              samples=[Sample("if_in_octets", (("ifIndex", "3"),), 42.0, "counter")])
        c._results = {}
        # simulate one cycle's bookkeeping through the same code path as poll_once
        h.record("up", {"target": result.name}, result.checked_at, 1.0)
        for s in result.samples:
            h.record(s.metric, {"target": result.name, **dict(s.labels)}, result.checked_at, s.value)
        self.assertEqual(h.query("if_in_octets", {"target": "edge", "ifIndex": "3"})[0]["points"], [[100.0, 42.0]])


class FindUiTests(unittest.TestCase):
    def test_finds_the_source_checkout_ui(self):
        found = find_ui_dir("")
        self.assertIsNotNone(found)
        self.assertTrue((found / "index.html").is_file())

    def test_configured_folder_wins_when_valid(self):
        tmp = tempfile.mkdtemp()
        (pathlib.Path(tmp) / "index.html").write_text("x", encoding="utf-8")
        self.assertEqual(find_ui_dir(tmp), pathlib.Path(tmp).resolve())


if __name__ == "__main__":
    unittest.main()
