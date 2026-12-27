"""Checks for the UI: every translation key used in the code exists, and all languages have the same keys."""

import json
import pathlib
import re
import unittest

UI = pathlib.Path(__file__).resolve().parent.parent / "ui"


def load(code):
    return json.loads((UI / "locales" / f"{code}.json").read_text(encoding="utf-8"))


class LocaleTests(unittest.TestCase):
    def test_all_languages_have_same_keys(self):
        en, bn = load("en"), load("bn")
        self.assertEqual(set(en) - {"_name"}, set(bn) - {"_name"})

    def test_every_key_used_in_code_exists(self):
        en = load("en")
        sources = (UI / "app.js").read_text(encoding="utf-8") + (UI / "index.html").read_text(encoding="utf-8")
        used = set(re.findall(r'data-i18n="([^"]+)"', sources))
        used |= set(re.findall(r'\bt\("([^"]+)"', sources))
        missing = sorted(k for k in used if k not in en)
        self.assertEqual(missing, [])

    def test_language_picker_matches_available_locales(self):
        i18n = (UI / "i18n.js").read_text(encoding="utf-8")
        for code in ("en", "bn"):
            self.assertIn(f'{code}:', i18n)
            self.assertTrue((UI / "locales" / f"{code}.json").exists())


if __name__ == "__main__":
    unittest.main()
