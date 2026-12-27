"""Checks for the UI build: translation keys match across languages, every key used in the Vue source exists, and the built page only points at files that exist."""

import html.parser
import json
import pathlib
import re
import unittest
from urllib.parse import urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEBUI = ROOT / "webui"
SRC = WEBUI / "src"
LOCALES = SRC / "locales"
UI = ROOT / "ui"

# t("key") or t('key') in Vue and JS source. The key is a quoted literal.
T_CALL = re.compile(r"""\bt\(\s*["']([^"']+)["']""")
# Comments are removed first, so an example such as t("key") in a comment is not checked.
COMMENT = re.compile(r"/\*.*?\*/|^\s*//.*$", re.S | re.M)


def used_keys(text):
    return set(T_CALL.findall(COMMENT.sub("", text)))


def load(code):
    return json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))


def source_files():
    return sorted(p for p in SRC.rglob("*") if p.suffix in (".vue", ".js"))


class _RefCollector(html.parser.HTMLParser):
    """Collects src and href attributes of the built page."""

    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("src", "href") and value:
                self.refs.append((tag, value))


class LocaleTests(unittest.TestCase):
    def test_all_languages_have_same_keys(self):
        en, bn = load("en"), load("bn")
        self.assertEqual(set(en) - {"_name"}, set(bn) - {"_name"})

    def test_every_key_used_in_code_exists(self):
        en = load("en")
        used = set()
        files = source_files()
        self.assertTrue(files, "no .vue or .js files found under webui/src")
        for path in files:
            used |= used_keys(path.read_text(encoding="utf-8"))
        self.assertTrue(used, "no t(\"...\") calls found; the pattern may be wrong")
        missing = sorted(k for k in used if k not in en)
        self.assertEqual(missing, [])


class BuiltPageTests(unittest.TestCase):
    def test_index_html_exists(self):
        self.assertTrue((UI / "index.html").is_file(), "ui/index.html is missing; run the build in webui/")

    def test_index_html_references_existing_files(self):
        collector = _RefCollector()
        collector.feed((UI / "index.html").read_text(encoding="utf-8"))
        self.assertTrue(collector.refs, "ui/index.html references no files")
        missing = []
        for tag, value in collector.refs:
            parts = urlsplit(value)
            # Skip absolute URLs, protocol-relative URLs, data: URIs and in-page anchors.
            if parts.scheme or parts.netloc or not parts.path or value.startswith("#"):
                continue
            target = (UI / parts.path).resolve()
            if not target.is_file() or UI.resolve() not in target.parents:
                missing.append(f"<{tag}> {value}")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
