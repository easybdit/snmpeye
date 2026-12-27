"""Saved metric templates: validation, use as a device profile, refusal to delete a template in use."""

import os
import tempfile
import unittest

from snmpeye.store import DeviceStore, StoreError

METRICS = [{"name": "uptime", "oid": "1.3.6.1.2.1.1.3.0", "scale": 0.01},
           {"name": "in_octets", "oid": "1.3.6.1.2.1.31.1.1.1.6", "type": "counter", "walk": True, "label": "ifIndex"}]


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.store = DeviceStore(os.path.join(tempfile.mkdtemp(), "t.db"))

    def tearDown(self):
        self.store.close()

    def test_create_list_and_reject_bad_metrics(self):
        self.store.create_template({"name": "my-switch", "description": "edge", "metrics": METRICS})
        self.assertEqual([x["name"] for x in self.store.list_templates()], ["my-switch"])
        with self.assertRaises(StoreError):
            self.store.create_template({"name": "bad", "metrics": [{"name": "x"}]})
        with self.assertRaises(StoreError):
            self.store.create_template({"name": "standard-router", "metrics": METRICS})  # built-in name
        with self.assertRaises(StoreError):
            self.store.create_template({"name": "empty", "metrics": []})

    def test_device_can_use_template_and_gets_its_metrics(self):
        self.store.create_template({"name": "my-switch", "metrics": METRICS})
        self.store.create({"name": "sw-1", "host": "192.0.2.5", "community": "c", "profile": "my-switch"})
        target = self.store.device_target("sw-1")
        self.assertEqual([m.name for m in target.metrics], ["uptime", "in_octets"])
        self.assertEqual(target.metrics[0].scale, 0.01)
        self.assertEqual([t.name for t in self.store.targets()], ["sw-1"])

    def test_unknown_profile_still_refused(self):
        with self.assertRaises(StoreError):
            self.store.create({"name": "sw-2", "host": "192.0.2.6", "community": "c", "profile": "nope"})

    def test_template_in_use_cannot_be_deleted(self):
        self.store.create_template({"name": "my-switch", "metrics": METRICS})
        self.store.create({"name": "sw-3", "host": "192.0.2.7", "community": "c", "profile": "my-switch"})
        with self.assertRaises(StoreError):
            self.store.delete_template("my-switch")
        self.store.delete("sw-3")
        self.assertTrue(self.store.delete_template("my-switch"))


if __name__ == "__main__":
    unittest.main()
