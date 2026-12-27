"""Device profiles: expansion in the config, unknown names, and the standard OIDs they use."""

import os
import tempfile
import unittest

from snmpeye import config as cfg
from snmpeye import profiles


class ProfileTests(unittest.TestCase):
    def _load(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8") as fh:
            fh.write(text)
        try:
            return cfg.load(fh.name)
        finally:
            os.unlink(fh.name)

    def test_router_profile_expands_to_metrics(self):
        conf = self._load('''
[[target]]
name = "edge"
host = "192.0.2.1"
profile = "standard-router"
''')
        names = [m.name for m in conf.targets[0].metrics]
        self.assertEqual(names, [m["name"] for m in profiles.PROFILES["standard-router"]["metrics"]])
        counters = [m for m in conf.targets[0].metrics if m.type == "counter"]
        self.assertTrue(all(m.walk for m in counters))

    def test_profile_and_own_metrics_are_combined(self):
        conf = self._load('''
[[target]]
name = "server"
host = "192.0.2.20"
profile = "linux-snmpd"

[[target.metric]]
name = "custom_value"
oid = "1.3.6.1.4.1.99999.1.0"
''')
        names = [m.name for m in conf.targets[0].metrics]
        self.assertIn("custom_value", names)
        self.assertIn("cpu_load_percent", names)
        self.assertEqual(names[-1], "custom_value")

    def test_unknown_profile_is_a_clear_error(self):
        with self.assertRaises(cfg.ConfigError) as ctx:
            self._load('''
[[target]]
name = "x"
host = "192.0.2.5"
profile = "nope"
''')
        self.assertIn("unknown profile", str(ctx.exception))
        self.assertIn("standard-router", str(ctx.exception))

    def test_target_without_profile_or_metric_is_rejected(self):
        with self.assertRaises(cfg.ConfigError):
            self._load('''
[[target]]
name = "empty"
host = "192.0.2.6"
''')

    def test_profile_oids_are_standard_numeric_oids(self):
        for name in profiles.names():
            for m in profiles.metrics_for(name):
                with self.subTest(profile=name, metric=m["name"]):
                    self.assertRegex(m["oid"], r"^\d+(\.\d+)+$")
                    self.assertTrue(m["oid"].startswith("1.3.6.1."))
                    self.assertRegex(m["name"], r"^[a-z][a-z0-9_]*$")


if __name__ == "__main__":
    unittest.main()
