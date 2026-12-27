import csv
import io
import unittest

from snmpeye.reports import csv_filename, inventory_csv

HEADER = (
    "name,host,profile,enabled,state,last_poll_utc,interfaces,"
    "cpu_percent,uptime_hours,availability_percent,error"
)

# 2026-12-27T10:00:00Z
TS = 1798365600


def _parse(text):
    return list(csv.reader(io.StringIO(text)))


class InventoryCsvTests(unittest.TestCase):
    def test_header_order_exact(self):
        out = inventory_csv([])
        first_line = out.split("\r\n")[0]
        self.assertEqual(first_line, HEADER)
        self.assertTrue(out.endswith("\r\n"))

    def test_up_device(self):
        rows = [{
            "name": "core-1", "host": "10.0.0.1", "profile": "mikrotik",
            "enabled": True, "polled": True, "up": True, "last_poll": TS,
            "error": "", "interfaces": [1, 2, 3], "cpu_percent": 12.345,
            "uptime_seconds": 7200, "availability_percent": 99.96,
        }]
        table = _parse(inventory_csv(rows))
        self.assertEqual(table[1], [
            "core-1", "10.0.0.1", "mikrotik", "true", "up",
            "2026-12-27T10:00:00Z", "3", "12.3", "2.0", "100.0", "",
        ])

    def test_down_device_with_comma_and_quotes_in_error(self):
        rows = [{
            "name": "sw-2", "host": "10.0.0.2", "profile": "cisco",
            "enabled": True, "polled": True, "up": False, "last_poll": TS,
            "error": 'timeout, retry "later"', "interfaces": 0,
            "cpu_percent": None, "uptime_seconds": None,
            "availability_percent": 0,
        }]
        out = inventory_csv(rows)
        self.assertIn('"timeout, retry ""later"""', out)
        table = _parse(out)
        self.assertEqual(table[1][4], "down")
        self.assertEqual(table[1][10], 'timeout, retry "later"')
        self.assertEqual(len(table[1]), 11)

    def test_not_polled_device(self):
        rows = [{
            "name": "ap-3", "host": "10.0.0.3", "profile": "ubiquiti",
            "enabled": False, "polled": False, "up": None, "last_poll": 0,
            "error": None, "interfaces": None, "cpu_percent": None,
            "uptime_seconds": None, "availability_percent": None,
        }]
        table = _parse(inventory_csv(rows))
        self.assertEqual(table[1], [
            "ap-3", "10.0.0.3", "ubiquiti", "false", "not polled",
            "", "", "", "", "", "",
        ])

    def test_formula_injection_neutralised(self):
        rows = [{
            "name": '=HYPERLINK("x")', "host": "10.0.0.4",
            "profile": "+cmd", "enabled": True, "polled": True,
            "up": False, "last_poll": TS, "error": "-2+3",
            "interfaces": 1,
        }]
        out = inventory_csv(rows)
        table = _parse(out)
        self.assertEqual(table[1][0], '\'=HYPERLINK("x")')
        self.assertEqual(table[1][2], "'+cmd")
        self.assertEqual(table[1][10], "'-2+3")
        self.assertNotIn(",=HYPERLINK", out)
        self.assertNotIn(",-2+3", out)

    def test_numbers_are_not_prefixed(self):
        rows = [{"name": "n", "cpu_percent": -0.0, "availability_percent": 5}]
        table = _parse(inventory_csv(rows))
        self.assertEqual(table[1][7], "-0.0")
        self.assertEqual(table[1][9], "5.0")

    def test_none_and_missing_keys_give_empty_cells(self):
        rows = [{"name": None, "host": None}, {}]
        table = _parse(inventory_csv(rows))
        self.assertEqual(len(table), 3)
        self.assertEqual(table[1], [""] * 11)
        self.assertEqual(table[2], [""] * 11)

    def test_crlf_line_endings(self):
        out = inventory_csv([{"name": "a"}])
        self.assertEqual(out.count("\r\n"), 2)

    def test_csv_filename_utc(self):
        self.assertEqual(csv_filename(TS), "snmpeye-devices-20261227-1000.csv")
        self.assertEqual(csv_filename(0), "snmpeye-devices-19700101-0000.csv")


if __name__ == "__main__":
    unittest.main()
