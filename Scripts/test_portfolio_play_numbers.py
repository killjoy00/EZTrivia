import contextlib
import datetime as dt
import io
import json
import re
import unittest
import zipfile
from urllib.parse import parse_qs, unquote, urlsplit

import portfolio_play_numbers as play
from portfolio_numbers_sheet import SHEETS

PKG = "pro.packone.app"
INSTALLS = ("Date,Package Name,Daily Device Installs,Daily Device Uninstalls,Daily Device Upgrades,"
            "Total User Installs,Daily User Installs,Daily User Uninstalls,Active Device Installs\n")
LISTING = "Date,Package name,Country / region,Store listing acquisitions,Store listing visitors,Store listing conversion rate\n"
SOURCES = ("Date,Package name,Traffic source,Search term,UTM source,UTM campaign,"
           "Store listing acquisitions,Store listing visitors,Store listing conversion rate\n")
SALES = "Order Number,Order Charged Date,Financial Status,Product ID,Currency of Sale,Item Price,Charged Amount,City of Buyer\n"


def serial(day):
    return (dt.date.fromisoformat(day) - dt.date(1899, 12, 30)).days


def zipped(text):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as packed:
        packed.writestr("salesreport_202612.csv", text)
    return out.getvalue()


class FakeGoogle:
    def __init__(self, files=None, rows=(), bucket="gs://private-bucket/"):
        self.files = files or {}  # {name: (updated, bytes)}
        self.cells = {n: list(r) for n, r in enumerate(rows, 2)}
        self.bucket, self.grid, self.fail, self.reads = bucket, 1000, {}, []

    def http(self, url, bearer=None, body=None, form=None):
        for part, status in self.fail.items():
            if part in url:
                return status, None
        if url.startswith(play.STORAGE):
            assert "/b/private-bucket/o?" in url
            query = parse_qs(urlsplit(url).query)
            names = sorted(n for n in self.files if n.startswith(query["prefix"][0]))
            start = int(query.get("pageToken", ["0"])[0])
            more = {"nextPageToken": str(start + 2)} if start + 2 < len(names) else {}
            return 200, {"items": [{"name": n, "updated": self.files[n][0]} for n in names[start:start + 2]], **more}
        url = unquote(url)
        assert url.startswith(SHEETS)
        if "values:batchUpdate" in url:
            for block in body["data"]:
                for n, row in enumerate(block["values"], int(re.match(r"Data!A(\d+)", block["range"])[1])):
                    self.cells[n] = row
            return 200, {}
        if "Settings!" in url:
            return 200, {"range": "Settings", "values": [["Google Play reports bucket", self.bucket]] if self.bucket else []}
        if "fields=" in url:
            return 200, {"sheets": [{"properties": {"title": "Data", "sheetId": 1, "gridProperties": {"rowCount": self.grid}}}]}
        last = max(self.cells, default=1)
        return 200, {"range": "Data", "values": [self.cells.get(n, []) for n in range(2, last + 1)]}

    def get(self, name):
        self.reads.append(name)
        return 200, self.files[name][1]

    def run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            good = play.run(play.open_sheet("sheet-secret", "t", self.http), "t", self.http, self.get)
        return good, out.getvalue()

    def value(self, day, metric, game="Pack One"):
        found = [r for r in self.cells.values() if r and r[0] == serial(day) and r[1:4] == ["Google Play", game, metric]]
        assert len(found) < 2, "duplicate row"
        return found[0][4] if found else None


def full(updated="2026-12-28T10:00:00.000Z", users=5):
    return {
        f"stats/installs/installs_{PKG}_202612_overview.csv": (updated, (
            INSTALLS + f"2026-12-26,{PKG},7,1,2,40,{users},3,29\n2026-12-27,{PKG},0,0,0,40,0,0,29\n").encode("utf-16")),
        f"stats/installs/installs_{PKG}_202612_country.csv": (updated, b"not used"),
        f"stats/store_performance/store_performance_{PKG}_202612_country.csv": (updated, (
            LISTING + f"2026-12-26,{PKG},US,4,20,0.2\n2026-12-26,{PKG},Other,1,11,0.09\n").encode("utf-16")),
        f"stats/store_performance/store_performance_{PKG}_202612_traffic_source.csv": (updated, (
            SOURCES + f"2026-12-26,{PKG},Google Play search,mtg draft,,,2,8,0.25\n"
            f"2026-12-26,{PKG},Google Play search,Other,,,1,3,0.33\n"
            f"2026-12-26,{PKG},Third-party referrals,,,,2,20,0.1\n"
            f"2026-12-25,{PKG},Google Play explore,,,,0,1,0\n").encode("utf-16")),
        "sales/salesreport_202612.zip": (updated, zipped(
            SALES + f'A1,2026-12-26,Charged,{PKG},USD,4.99,"1,005.39",Springfield\n'
            f"A1,2026-12-26,Refund,{PKG},USD,4.99,-5.39,Springfield\n"
            f"A2,2026-12-26,Charged,{PKG},EUR,4.00,4.40,Paris\n"
            "A3,2026-12-26,Charged,other.app,USD,9.99,9.99,Rome\n")),
    }


class FlowTests(unittest.TestCase):
    def test_monthly_files_become_daily_rows(self):
        fake = FakeGoogle(full())
        good, out = fake.run()
        self.assertTrue(good, out)
        want = {"Downloads": 5, "Device installs": 7, "Uninstalls": 3, "Active devices": 29,
                "Store page views": 31, "Downloads from store page": 5, "Store page views (Google Play search)": 11,
                "Downloads from store page (Google Play search)": 3,
                "Store page views (Third-party referrals)": 20, "Store page views (Google Play explore)": 0, "Revenue (USD)": 1000, "Revenue (EUR)": 4.4}
        self.assertEqual({m: fake.value("2026-12-26", m) for m in want}, want)
        self.assertEqual(fake.value("2026-12-27", "Downloads"), 0)
        self.assertEqual(fake.value("2026-12-25", "Store page views (Google Play search)"), 0)
        self.assertEqual(fake.value("2026-12-25", "Store page views (Google Play explore)"), 1)
        self.assertNotIn("mtg", json.dumps(fake.cells))
        self.assertNotIn("Springfield", json.dumps(fake.cells))
        self.assertNotRegex(out, r"private-bucket|sheet-secret|Springfield|1000|mtg")

    def test_unchanged_files_are_not_read_again_and_newer_ones_replace(self):
        fake = FakeGoogle(full())
        fake.run()
        before, fake.reads = json.dumps(fake.cells), []
        good, out = fake.run()
        self.assertTrue(good)
        self.assertEqual((json.dumps(fake.cells), fake.reads), (before, []))
        self.assertIn("play pack-one installs: current", out)
        fake.files = full("2026-12-29T10:00:00.000Z", users=6)
        fake.run()
        self.assertEqual(fake.value("2026-12-26", "Downloads"), 6)

    def test_app_store_rows_are_untouched(self):
        apple = [serial("2026-12-26"), "App Store", "Pack One", "Downloads", 99, "Apple downloads daily 2026-12-28"]
        fake = FakeGoogle(full(), rows=[apple])
        fake.run()
        self.assertEqual(fake.cells[2], apple)
        self.assertEqual(fake.value("2026-12-26", "Downloads"), 5)

    def test_country_file_stands_in_for_a_missing_overview(self):
        name = f"stats/installs/installs_{PKG}_202611_country.csv"
        head = INSTALLS.replace("Package Name,", "Package Name,Country,")
        fake = FakeGoogle({name: ("2026-12-01T00:00:00Z", (
            head + f"2026-11-30,{PKG},US,1,0,0,9,1,0,5\n2026-11-30,{PKG},CA,2,0,0,9,2,0,4\n").encode("utf-16"))})
        self.assertTrue(fake.run()[0])
        self.assertEqual(fake.value("2026-11-30", "Downloads"), 3)
        self.assertEqual(fake.value("2026-11-30", "Active devices"), 9)

    def test_no_files_yet_is_not_a_failure(self):
        good, out = FakeGoogle().run()
        self.assertTrue(good)
        self.assertIn("play sales: empty", out)

    def test_missing_bucket_setting(self):
        good, out = FakeGoogle(bucket="").run()
        self.assertFalse(good)
        self.assertIn("play reports: needs_id", out)

    def test_problems_write_nothing_and_fail(self):
        for part in ("/b/private-bucket", "values:batchUpdate", "Settings!", "Data!"):
            with self.subTest(part):
                fake = FakeGoogle(full())
                fake.fail = {part.replace("!", "%21"): 403}
                self.assertFalse(fake.run()[0])
                self.assertEqual(fake.cells, {})
        name = f"stats/installs/installs_{PKG}_202612_overview.csv"
        for raw in (b"Date,Package Name\n2026-12-26," + PKG.encode() + b"\n", b"<html>no</html>", b"",
                    (INSTALLS + f"12/26/26,{PKG},1,1,1,1,1,1,1\n").encode()):
            with self.subTest(raw[:20]):
                fake = FakeGoogle({name: ("2026-12-28T00:00:00Z", raw)})
                good, out = fake.run()
                self.assertFalse(good)
                self.assertIn("play pack-one installs: format", out)
                self.assertEqual(fake.cells, {})
        fake = FakeGoogle({"sales/salesreport_202612.zip": ("2026-12-28T00:00:00Z", b"not a zip")})
        good, out = fake.run()
        self.assertFalse(good)
        self.assertIn("play sales: format", out)


if __name__ == "__main__":
    unittest.main()
