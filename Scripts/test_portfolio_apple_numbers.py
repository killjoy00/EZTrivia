import contextlib
import datetime as dt
import gzip
import hashlib
import io
import json
import re
import unittest
from urllib.parse import unquote

import portfolio_apple_numbers as numbers
from portfolio_numbers_sheet import SHEETS

APP = "123"
DOWNLOADS = "Date\tApp Name\tApp Apple Identifier\tDownload Type\tSource Type\tTerritory\tCounts\n"
ENGAGEMENT = "Date\tApp Apple Identifier\tEvent\tPage Type\tSource Type\tCounts\n"
PURCHASES = "Date\tApp Apple Identifier\tPurchases\tProceeds in USD\tSales in USD\n"
NAMES = {"downloads": "App Downloads Standard", "engagement": "App Store Discovery and Engagement Standard",
         "purchases": "App Store Purchases Standard"}


def serial(day):
    return (dt.date.fromisoformat(day) - dt.date(1899, 12, 30)).days


class FakeStores:
    """Apple's analytics endpoints and one Google Sheet tab."""

    def __init__(self, instances=None, rows=(), requests=("ONGOING", "ONE_TIME_SNAPSHOT"), grid=1000):
        self.instances = instances or {}  # {(kind, report): [(processingDate, text)]}
        self.cells = {n: list(r) for n, r in enumerate(rows, 2)}
        self.requests, self.grid = requests, grid
        self.posts, self.fail, self.bad_checksum, self.cut_short = [], {}, False, False

    def files(self, url):
        text = self.instances[tuple(url.split("/")[3:5])][int(url.split("/")[5])][1]
        return 200, gzip.compress(text.encode())

    def http(self, url, bearer=None, body=None, form=None):
        for part, status in self.fail.items():
            if part in url:
                return status, None
        if url.startswith(SHEETS):
            return self.sheet(unquote(url), body)
        if body is not None:
            self.posts.append(body["data"]["attributes"]["accessType"])
            return 201, {}
        if "/apps?" in url:
            bundle = next(b for b in numbers.APPS.values() if b in url)
            return 200, {"data": [{"id": APP if bundle == "pro.packone.app" else "999",
                                   "attributes": {"bundleId": bundle}}]}
        if "/apps/" in url:
            if APP not in url:
                return 200, {"data": [{"id": "quiet", "attributes": {"accessType": a}} for a in self.requests]}
            return 200, {"data": [{"id": a, "attributes": {"accessType": a, "stoppedDueToInactivity": False}}
                                  for a in self.requests]}
        found = re.search(r"analyticsReportRequests/(\w+)/reports", url)
        if found:
            if found[1] == "quiet":
                return 200, {"data": []}
            kind = "daily" if found[1] == "ONGOING" else "history"
            return 200, {"data": [{"id": f"{kind}.{k}", "attributes": {"name": n}} for k, n in NAMES.items()]
                         + [{"id": "x", "attributes": {"name": "App Downloads Detailed"}}]}
        found = re.search(r"analyticsReports/(\w+)\.(\w+)/instances", url)
        if found:
            return 200, {"data": [{"id": f"{found[1]}.{found[2]}.{n}", "attributes": {"processingDate": day}}
                                  for n, (day, _) in enumerate(self.instances.get(found.groups(), []))]}
        kind, key, n = re.search(r"analyticsReportInstances/(\w+)\.(\w+)\.(\d+)/segments", url).groups()
        link = f"https://files.example/{kind}/{key}/{n}"
        checksum = "0" * 32 if self.bad_checksum else hashlib.md5(self.files(link)[1]).hexdigest()
        return 200, {"data": [{"attributes": {"url": link, "checksum": checksum}}]}

    def sheet(self, url, body):
        if "values:batchUpdate" in url:
            for block in body["data"]:
                first = int(re.match(r"Data!A(\d+):F\d+", block["range"])[1])
                for n, row in enumerate(block["values"], first):
                    assert n <= self.grid
                    self.cells[n] = row
            return 200, {}
        if url.endswith(":batchUpdate"):
            self.grid += body["requests"][0]["appendDimension"]["length"]
            return 200, {}
        if "fields=" in url:
            return 200, {"sheets": [{"properties": {"title": "Data", "sheetId": 1,
                                                    "gridProperties": {"rowCount": self.grid}}}]}
        if "Settings!" in url:
            return 200, {"range": "Settings!A2:B50"}
        if self.cut_short:
            return 200, None
        last = max(self.cells, default=1)
        return 200, {"range": "Data!A2:F", "values": [self.cells.get(n, []) for n in range(2, last + 1)]}

    def run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            good = numbers.run(numbers.open_sheet("sheet-secret", "t", self.http), "t", self.http, self.files)
        return good, out.getvalue()

    def value(self, day, metric, game="Pack One"):
        found = [r for r in self.cells.values() if r and r[0] == serial(day) and r[2:4] == [game, metric]]
        assert len(found) < 2, "duplicate row"
        return found[0][4] if found else None


def downloads(*rows):
    return DOWNLOADS + "".join(f"{d}\tPack One\t{app}\t{kind}\t{source}\tUS\t{n}\n" for d, app, kind, source, n in rows)


class FlowTests(unittest.TestCase):
    def test_totals_by_day(self):
        fake = FakeStores({
            ("daily", "downloads"): [("2026-12-30", downloads(
                ("2026-12-29", APP, "First-time download", "App Store search", 4),
                ("2026-12-29", APP, "First-Time Download", "Web referrer", 3),
                ("2026-12-29", APP, "Redownload", "App Store search", 2),
                ("2026-12-29", APP, "Auto-update", "Unavailable", 500),
                ("2026-12-29", "777", "First-time download", "App Store search", 90),
                ("2026-12-28", APP, "Auto-update", "Unavailable", 9)))],
            ("daily", "engagement"): [("2026-12-30", ENGAGEMENT
                + f"2026-12-29\t{APP}\tImpression\tNo page\tApp Store search\t70\n"
                + f"2026-12-29\t{APP}\tImpression\tNo page\tApp Store browse\t30\n"
                + f"2026-12-29\t{APP}\tPage view\tProduct page\tApp Store search\t9\n"
                + f"2026-12-29\t{APP}\tPage view\tStore sheet\tApp referrer\t1\n"
                + f"2026-12-29\t{APP}\tPage view\tDeveloper page\tApp referrer\t8\n"
                + f"2026-12-29\t{APP}\tTap\tProduct page\tApp referrer\t8\n")],
            ("daily", "purchases"): [("2026-12-30", PURCHASES
                + f"2026-12-29\t{APP}\t1\t4.25\t4.99\n2026-12-29\t{APP}\t-1\t-2.10\t-2.99\n")]})
        good, out = fake.run()
        self.assertTrue(good, out)
        got = {m: fake.value("2026-12-29", m) for m in (
            "Downloads", "Downloads from search", "Redownloads", "Impressions", "Impressions from search",
            "Store page views", "Revenue (USD)", "Proceeds (USD)")}
        self.assertEqual(list(got.values()), [7, 4, 2, 100, 70, 10, 2.0, 2.15])
        self.assertEqual(fake.value("2026-12-28", "Downloads"), 0)
        self.assertNotRegex(out, r"sheet-secret|files\.example|\b(70|100|2\.15)\b")

    def test_later_file_replaces_and_reruns_change_nothing(self):
        day = "2026-12-29"
        fake = FakeStores({("daily", "downloads"): [
            ("2026-12-31", downloads((day, APP, "First-time download", "Web referrer", 6))),
            ("2026-12-30", downloads((day, APP, "First-time download", "Web referrer", 5)))]})
        fake.run()
        self.assertEqual(fake.value(day, "Downloads"), 6)
        before = json.dumps(fake.cells)
        good, out = fake.run()
        self.assertTrue(good)
        self.assertEqual(json.dumps(fake.cells), before)
        self.assertIn("apple pack-one daily downloads: current", out)
        fake.instances[("daily", "downloads")].append(
            ("2027-01-01", downloads((day, APP, "First-time download", "Web referrer", 8))))
        fake.run()
        self.assertEqual(fake.value(day, "Downloads"), 8)

    def test_history_fills_gaps_but_never_beats_newer_daily_figures(self):
        fake = FakeStores({
            ("daily", "downloads"): [("2026-12-31", downloads(
                ("2026-12-29", APP, "First-time download", "Web referrer", 6)))],
            ("history", "downloads"): [("2026-12-30", downloads(
                ("2026-12-29", APP, "First-time download", "Web referrer", 1),
                ("2026-10-01", APP, "First-time download", "Web referrer", 2)))]})
        fake.run()
        self.assertEqual(fake.value("2026-12-29", "Downloads"), 6)
        self.assertEqual(fake.value("2026-10-01", "Downloads"), 2)

    def test_other_rows_are_untouched_and_the_tab_grows(self):
        play = [46000, "Google Play", "Pack One", "Downloads", 27, "Play installs"]
        fake = FakeStores({("daily", "downloads"): [("2026-12-30", downloads(
            ("2026-12-29", APP, "First-time download", "Web referrer", 6)))]}, rows=[play, [], play], grid=4)
        self.assertTrue(fake.run()[0])
        self.assertEqual((fake.cells[2], fake.cells[4]), (play, play))
        self.assertEqual(fake.value("2026-12-29", "Downloads"), 6)
        self.assertGreater(fake.grid, 4)

    def test_waiting_for_first_reports_is_not_a_failure(self):
        good, out = FakeStores().run()
        self.assertTrue(good)
        self.assertIn("apple pack-one daily downloads: waiting", out)

    def test_history_is_requested_once(self):
        fake = FakeStores(requests=("ONGOING",))
        fake.run()
        self.assertEqual(fake.posts, ["ONE_TIME_SNAPSHOT"] * len(numbers.APPS))
        fake = FakeStores()
        fake.run()
        self.assertEqual(fake.posts, [])

    def test_problems_write_nothing_and_fail(self):
        day = {("daily", "downloads"): [("2026-12-30", downloads(
            ("2026-12-29", APP, "First-time download", "Web referrer", 6)))]}
        cases = {"changed columns": {("daily", "downloads"): [("2026-12-30", "Date\tCounts\n2026-12-29\t5\n")]},
                 "short row": {("daily", "downloads"): [("2026-12-30", DOWNLOADS + "2026-12-29\tx\n")]}}
        for name, instances in cases.items():
            with self.subTest(name):
                fake = FakeStores(instances)
                good, out = fake.run()
                self.assertFalse(good)
                self.assertIn("downloads: format", out)
                self.assertEqual(fake.cells, {})
        fake = FakeStores(day)
        fake.bad_checksum = True
        self.assertFalse(fake.run()[0])
        self.assertEqual(fake.cells, {})
        for part in ("sheets.googleapis", "analyticsReportInstances", "values:batchUpdate"):
            with self.subTest(part):
                fake = FakeStores(day)
                fake.fail = {part: 403}
                self.assertFalse(fake.run()[0])
                self.assertEqual(fake.cells, {})

    def test_cut_short_sheet_is_never_overwritten(self):
        fake = FakeStores({("daily", "downloads"): [("2026-12-30", downloads(
            ("2026-12-29", APP, "First-time download", "Web referrer", 6)))]}, rows=[["keep"]])
        fake.cut_short = True
        self.assertFalse(fake.run()[0])
        self.assertEqual(fake.cells, {2: ["keep"]})

    def test_stopped_daily_reports_need_attention(self):
        good, out = FakeStores(requests=("ONE_TIME_SNAPSHOT",)).run()
        self.assertFalse(good)
        self.assertIn("daily: stopped", out)


class DetailTests(unittest.TestCase):
    def test_comma_files_and_moved_columns(self):
        raw = f"Counts,Source Type,Download Type,App Apple Identifier,Date\n3,Web referrer,First-time download,{APP},2026-12-29\n"
        self.assertEqual(numbers.parse("downloads", [raw.encode()], APP)["2026-12-29"]["Downloads"], 3)

    def test_games_match_the_checked_apps(self):
        self.assertEqual(set(numbers.GAMES), set(numbers.APPS))

    def test_unencrypted_links_are_refused(self):
        self.assertEqual(numbers.fetch("http://files.example/a"), (0, b""))


if __name__ == "__main__":
    unittest.main()
