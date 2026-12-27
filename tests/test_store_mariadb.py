"""The device store on MariaDB. Runs only when SNMPEYE_TEST_MYSQL_URL points at a TEST database.

    export SNMPEYE_TEST_MYSQL_URL='mysql://user:password@127.0.0.1:3306/snmpeye_test'
    python3 -m unittest tests.test_store_mariadb

The test drops and recreates the snmpeye tables in that database. Never point it at production.
"""

import json
import os
import unittest

from snmpeye.store import DeviceStore, StoreError, resolve_database

URL = os.environ.get("SNMPEYE_TEST_MYSQL_URL", "")
GOOD = {"name": "edge-1", "host": "192.0.2.10", "community": "public", "profile": "standard-router"}
METRICS = [{"name": "uptime", "oid": "1.3.6.1.2.1.1.3.0", "scale": 0.01}]


@unittest.skipUnless(URL.startswith(("mysql://", "mariadb://")), "set SNMPEYE_TEST_MYSQL_URL to run")
class MariaDbStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Start from empty tables so every run is the same.
        import pymysql
        u = resolve_database(URL)
        from urllib.parse import unquote, urlsplit
        p = urlsplit(u)
        conn = pymysql.connect(host=p.hostname, port=p.port or 3306, user=unquote(p.username or ""),
                               password=unquote(p.password or ""), database=unquote(p.path.lstrip("/")))
        with conn.cursor() as cur:
            for t in ("devices", "settings", "agents", "templates", "availability", "traps"):
                cur.execute(f"DROP TABLE IF EXISTS {t}")
        conn.commit()
        conn.close()

    def setUp(self):
        self.store = DeviceStore(URL)
        self.assertEqual(self.store.dialect, "mysql")

    def tearDown(self):
        self.store.close()

    def test_device_crud_and_secrets_are_masked(self):
        self.store.create(dict(GOOD))
        self.assertEqual(self.store.get("edge-1")["community"], "set")
        self.assertEqual(self.store.get("edge-1", reveal=True)["community"], "public")
        self.store.update("edge-1", {"timeout": 5, "enabled": False})
        dev = self.store.get("edge-1", reveal=True)
        self.assertEqual(dev["timeout"], 5.0)
        self.assertFalse(dev["enabled"])
        self.assertTrue(self.store.delete("edge-1"))
        self.assertIsNone(self.store.get("edge-1"))

    def test_duplicates_are_refused(self):
        self.store.create(dict(GOOD))
        with self.assertRaises(StoreError):
            self.store.create(dict(GOOD))
        self.store.delete("edge-1")

    def test_settings_upsert_and_insert_once(self):
        self.store.set_setting("probe", "one")
        self.store.set_setting("probe", "two")
        self.assertEqual(self.store.get_setting("probe"), "two")
        self.assertFalse(self.store.set_setting_if_absent("probe", "three"))
        self.assertTrue(self.store.set_setting_if_absent("fresh", "x"))

    def test_availability_and_traps(self):
        self.store.record_availability("2026-12-28", {"m1": True, "m2": False})
        self.store.record_availability("2026-12-28", {"m1": False}, oldest_day="2026-01-01")
        rows = {r["target"]: (r["samples"], r["up"]) for r in self.store.list_availability("2026-12-28")}
        self.assertEqual((rows["m1"], rows["m2"]), ((2, 1), (1, 0)))
        self.store.record_trap("192.0.2.1", "m1", "linkDown", "1.3.6.1.6.3.1.1.5.3", "x=1")
        self.assertEqual(self.store.list_traps(device="m1")[0]["name"], "linkDown")

    def test_agents_store_only_hashes(self):
        token = self.store.create_agent("web-1")
        self.assertEqual(self.store.agent_for_token(token), "web-1")
        self.assertIsNone(self.store.agent_for_token("wrong"))
        self.assertIn("web-1", [a["name"] for a in self.store.list_agents()])
        self.assertTrue(self.store.delete_agent("web-1"))
        self.assertIsNone(self.store.agent_for_token(token))

    def test_template_used_by_device_cannot_be_deleted(self):
        self.store.create_template({"name": "my-switch", "metrics": METRICS})
        self.store.create({**GOOD, "profile": "my-switch"})
        with self.assertRaises(StoreError):
            self.store.delete_template("my-switch")
        self.store.delete("edge-1")
        self.assertTrue(self.store.delete_template("my-switch"))

    def test_targets_use_template_metrics(self):
        self.store.create_template({"name": "my-switch", "metrics": METRICS})
        self.store.create({**GOOD, "profile": "my-switch"})
        target = self.store.device_target("edge-1")
        self.assertEqual([m.name for m in target.metrics], ["uptime"])
        self.store.delete("edge-1")
        self.store.delete_template("my-switch")


class ResolveDatabaseTests(unittest.TestCase):
    def test_env_reference_is_read_and_missing_is_an_error(self):
        os.environ["SNMPEYE_TEST_DB_URL"] = "mysql://u:p@h/d"
        try:
            self.assertEqual(resolve_database("env:SNMPEYE_TEST_DB_URL"), "mysql://u:p@h/d")
        finally:
            del os.environ["SNMPEYE_TEST_DB_URL"]
        with self.assertRaises(StoreError):
            resolve_database("env:SNMPEYE_DEFINITELY_NOT_SET_XYZ")

    def test_plain_path_is_unchanged(self):
        self.assertEqual(resolve_database("/var/lib/snmpeye/snmpeye.db"), "/var/lib/snmpeye/snmpeye.db")


if __name__ == "__main__":
    unittest.main()
