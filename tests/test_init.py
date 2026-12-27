"""snmpeye init writes a loadable starter configuration and never overwrites silently."""

import os
import tempfile
import unittest

from snmpeye import config as cfg
from snmpeye.cli import main


class InitTests(unittest.TestCase):
    def test_creates_a_loadable_config_with_database(self):
        d = tempfile.mkdtemp()
        out = os.path.join(d, "snmpeye.toml")
        self.assertEqual(main(["init", "-o", out, "--database", os.path.join(d, "x.db")]), 0)
        conf = cfg.load(out)
        self.assertEqual(conf.server.listen_port, 9810)
        self.assertTrue(conf.server.database.endswith("x.db"))
        self.assertEqual(oct(os.stat(out).st_mode)[-3:], "640")

    def test_refuses_to_overwrite_without_force(self):
        d = tempfile.mkdtemp()
        out = os.path.join(d, "snmpeye.toml")
        open(out, "w").close()
        self.assertEqual(main(["init", "-o", out]), 1)
        self.assertEqual(main(["init", "-o", out, "--force"]), 0)


if __name__ == "__main__":
    unittest.main()
