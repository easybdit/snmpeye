"""Graph presets: built-ins, validation of custom presets, and lookup."""

import unittest

from snmpeye.graph_presets import BUILTIN_PRESETS, all_presets, find_preset, validate_preset

KNOWN = {"if_in_octets", "if_out_octets", "sys_uptime_seconds"}


def good(**overrides):
    data = {
        "name": "my-preset.1_a",
        "title": "My preset",
        "description": "Custom preset",
        "metrics": ["if_in_octets", "host_load1"],
        "unit": "bytes/s",
        "rate": True,
    }
    data.update(overrides)
    return data


class BuiltinPresetTests(unittest.TestCase):
    def test_builtins(self):
        self.assertEqual(len(BUILTIN_PRESETS), 5)
        for key, preset in BUILTIN_PRESETS.items():
            self.assertEqual(key, preset["name"])
            self.assertIn(preset["kind"], ("line", "area"))


class ValidatePresetTests(unittest.TestCase):
    def test_accepts_good_preset(self):
        clean = validate_preset(good(), KNOWN)
        self.assertEqual(clean["name"], "my-preset.1_a")
        self.assertEqual(clean["metrics"], ["if_in_octets", "host_load1"])
        self.assertIs(clean["rate"], True)
        self.assertEqual(clean["kind"], "line")

    def test_rejects_builtin_name(self):
        with self.assertRaisesRegex(ValueError, "^name:"):
            validate_preset(good(name="interface-traffic"), KNOWN)

    def test_rejects_bad_name(self):
        for bad in ["has space", "", "x" * 64, "slash/name"]:
            with self.subTest(name=bad), self.assertRaisesRegex(ValueError, "^name:"):
                validate_preset(good(name=bad), KNOWN)

    def test_rejects_uppercase_metric(self):
        with self.assertRaisesRegex(ValueError, "^metrics:"):
            validate_preset(good(metrics=["If_In_Octets"]), KNOWN)

    def test_rejects_metric_with_space(self):
        with self.assertRaisesRegex(ValueError, "^metrics:"):
            validate_preset(good(metrics=["if in octets"]), KNOWN)

    def test_rejects_empty_metric_list(self):
        with self.assertRaisesRegex(ValueError, "^metrics:"):
            validate_preset(good(metrics=[]), KNOWN)

    def test_rejects_thirteen_metrics(self):
        with self.assertRaisesRegex(ValueError, "^metrics:"):
            validate_preset(good(metrics=[f"m{i}" for i in range(13)]), KNOWN)

    def test_rejects_long_title(self):
        with self.assertRaisesRegex(ValueError, "^title:"):
            validate_preset(good(title="t" * 81), KNOWN)

    def test_rejects_empty_title(self):
        with self.assertRaisesRegex(ValueError, "^title:"):
            validate_preset(good(title="   "), KNOWN)

    def test_empty_description_is_allowed(self):
        self.assertEqual(validate_preset(good(description=""), KNOWN)["description"], "")

    def test_rejects_non_bool_rate(self):
        with self.assertRaisesRegex(ValueError, "^rate:"):
            validate_preset(good(rate=1), KNOWN)


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.custom = [{**validate_preset(good(), KNOWN)}]

    def test_all_presets_order_and_flags(self):
        presets = all_presets(self.custom)
        self.assertEqual(len(presets), 6)
        self.assertEqual([p["builtin"] for p in presets], [True] * 5 + [False])
        self.assertEqual(presets[-1]["name"], "my-preset.1_a")

    def test_find_builtin_and_custom(self):
        found = find_preset("system-uptime", self.custom)
        self.assertEqual(found["title"], "Uptime")
        self.assertTrue(found["builtin"])
        found = find_preset("my-preset.1_a", self.custom)
        self.assertFalse(found["builtin"])

    def test_find_unknown_returns_none(self):
        self.assertIsNone(find_preset("nope", self.custom))


if __name__ == "__main__":
    unittest.main()
