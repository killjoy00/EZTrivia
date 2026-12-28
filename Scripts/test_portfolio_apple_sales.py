import contextlib
import datetime as dt
import gzip
import io
import json
import unittest
from urllib.parse import parse_qs, urlsplit

import portfolio_apple_sales as sales
from portfolio_apple_numbers import open_sheet
from portfolio_numbers_access import APPS
from portfolio_numbers_sheet import EPOCH

HEAD = ("Provider\tProvider Country\tSKU\tDeveloper\tTitle\tVersion\tProduct Type Identifier\tUnits\t"
        "Developer Proceeds\tBegin Date\tEnd Date\tCustomer Currency\tCountry Code\tCurrency of Proceeds\t"
        "Apple Identifier\tCustomer Price\tPromo Code\tParent Identifier\n")
TODAY = dt.date(2026, 12, 28)
NONE = 404, json.dumps({"errors": [{"detail": "There were no sales for the date specified."}]}).encode()
LATE = 404, json.dumps({"errors": [{"detail": "Report is not available yet. Daily reports for the Americas are"
                                              " available by 5 am Pacific Time"}]}).encode()


def line(day, kind, units, each=0, app="100", parent=" ", currency="USD", sku="packone"):
    date = dt.date.fromisoformat(day).strftime("%m/%d/%Y")
    return (f'APPLE\tUS\t{sku}\tMe\tPack "One\t1.0\t{kind}\t{units}\t{each}\t{date}\t{date}\tUSD\tUS\t'
            f"{currency}\t{app}\t0\t \t{parent}\n")


class Fake:
    def __init__(self, days=None, vendor="85000000"):
        self.days, self.vendor, self.cells, self.asked = days or {}, vendor, {}, []

    def http(self, url, bearer=None, body=None, form=None):
        if "/apps?" in url:
            return 200, {"data": [{"id": str(100 + n), "attributes": {
                "bundleId": b, "sku": "packone" if b == "pro.packone.app" else f"sku{n}"}}
                for n, b in enumerate(APPS.values())]}
        if "values:batchUpdate" in url:
            for block in body["data"]:
                first = int(block["range"][6:].split(":")[0])
                self.cells.update({n: r for n, r in enumerate(block["values"], first)})
            return 200, {}
        if "Settings" in url:
            return 200, {"range": "S", "values": [["Apple vendor number", self.vendor]] if self.vendor else []}
        if "fields=" in url:
            return 200, {"sheets": [{"properties": {"title": "Data", "sheetId": 1, "gridProperties": {"rowCount": 9999}}}]}
        return 200, {"range": "D", "values": [self.cells[n] for n in sorted(self.cells)]}

    def get(self, url, bearer):
        day = parse_qs(urlsplit(url).query)["filter[reportDate]"][0]
        self.asked.append(day)
        found = self.days.get(day, NONE)
        return found if isinstance(found, tuple) else (200, gzip.compress((HEAD + found).encode()))

    def run(self, today=TODAY):
        out, sheet = io.StringIO(), open_sheet("sheet-secret", "t", self.http)
        with contextlib.redirect_stdout(out):
            assert sheet.load() == 200
            good = sales.run(sheet, "t", self.http, self.get, today)
            assert sheet.save() == 200
        return good, out.getvalue()

    def value(self, day, metric, game="Pack One"):
        serial = (dt.date.fromisoformat(day) - EPOCH).days
        found = [r[4] for r in self.cells.values() if r[0] == serial and r[1:4] == ["App Store", game, metric]]
        assert len(found) < 2, "duplicate row"
        return found[0] if found else None


class SalesTests(unittest.TestCase):
    def test_totals(self):
        d = "2026-12-20"
        fake = Fake({d: line(d, "1F", 3) + line(d, "1", 2) + line(d, "3F", 4) + line(d, "7F", 50)
                     + line(d, "IA1", 2, 0.7, app="555", parent="packone", sku="coins")
                     + line(d, "IA1", -1, 0.7, app="555", parent="packone", sku="coins")
                     + line(d, "IAY", 1, 2, app="556", parent="packone", currency="EUR")
                     + line(d, "IA3", 9, app="555", parent="packone")
                     + line(d, "1F", 90, app="999", sku="other")})
        good, out = fake.run()
        self.assertTrue(good)
        self.assertEqual([fake.value(d, m) for m in (
            "Downloads (sales report)", "Redownloads (sales report)", "Updates (sales report)",
            "In-app purchases (sales report)", "Proceeds (USD, sales report)", "Proceeds (EUR, sales report)")],
            [5, 4, 50, 2, 0.7, 2])
        # Zeros start once a game is out, not before, and not for unseen games.
        self.assertIsNone(fake.value("2026-12-19", "Downloads (sales report)"))
        self.assertEqual(fake.value("2026-12-27", "Downloads (sales report)"), 0)
        self.assertIsNone(fake.value("2026-12-27", "Downloads (sales report)", "Gold Rush"))
        self.assertEqual((min(fake.asked), max(fake.asked), len(fake.asked)), ("2025-12-29", "2026-12-27", 364))
        self.assertNotRegex(out, "85000000|sheet-secret")

    def test_next_run_asks_only_for_new_days(self):
        fake = Fake({"2026-12-20": line("2026-12-20", "1F", 3), "2026-12-27": LATE})
        self.assertEqual(fake.run(), (True, "apple sales: updated (HTTP 404)\n"))
        self.assertIsNone(fake.value("2026-12-27", "Downloads (sales report)"))
        fake.asked = []
        fake.days["2026-12-27"] = line("2026-12-27", "1F", 6)
        self.assertTrue(fake.run()[0])
        self.assertEqual((fake.asked, fake.value("2026-12-27", "Downloads (sales report)")), (["2026-12-27"], 6))
        fake.asked = []
        self.assertIn("current", fake.run()[1])
        self.assertEqual(fake.asked, [])

    def test_a_failed_day_is_retried_not_skipped(self):
        fake = Fake({"2026-12-10": line("2026-12-10", "1F", 3), "2026-12-15": (500, b""),
                     "2026-12-16": line("2026-12-16", "1F", 8)})
        good, out = fake.run()
        self.assertFalse(good)
        self.assertIn("error", out)
        self.assertIsNone(fake.value("2026-12-16", "Downloads (sales report)"))
        del fake.days["2026-12-15"]
        self.assertTrue(fake.run()[0])
        self.assertEqual(fake.value("2026-12-15", "Downloads (sales report)"), 0)
        self.assertEqual(fake.value("2026-12-16", "Downloads (sales report)"), 8)

    def test_problems_are_reported(self):
        d = "2026-12-20"
        for found, word in (((403, b""), "denied"), ((400, b""), "error"), (LATE, "not_found"),
                            ((200, b"<html>"), "format"), ((200, b"\x1f\x8bbroken"), "format"),
                            (line("2026-12-19", "1F", 1), "format"), (line(d, "1F", "many"), "format")):
            with self.subTest(word):
                fake = Fake({d: found})
                good, out = fake.run()
                self.assertFalse(good)
                self.assertIn(word, out)
                self.assertEqual(fake.cells, {})

    def test_vendor_number(self):
        self.assertEqual(Fake(vendor="").run(), (True, "apple sales: needs_id (HTTP 0)\n"))
        self.assertEqual(Fake(vendor="my number").run(), (False, "apple sales: format (HTTP 0)\n"))


if __name__ == "__main__":
    unittest.main()
