import contextlib
import datetime as dt
import io
import unittest

import portfolio_admob_numbers as admob
from portfolio_numbers_sheet import EPOCH

TODAY = dt.date(2026, 12, 28)
APPS = [{"appId": "a~1", "platform": "IOS", "linkedAppInfo": {"appStoreId": "6804526553", "displayName": "EZ Trivia: Daily"}},
        {"appId": "a~2", "platform": "ANDROID", "manualAppInfo": {"displayName": "EZ Trivia"}},
        {"appId": "a~3", "platform": "ANDROID", "linkedAppInfo": {"appStoreId": "com.killjoy00.ultttt"}},
        {"appId": "a~4", "platform": "IOS", "manualAppInfo": {"displayName": "Deep Trouble"}}]


def row(day, app, micros, shown=1, asked=2):
    return {"row": {"dimensionValues": {"DATE": {"value": day}, "APP": {"value": app, "displayLabel": "x"}},
                    "metricValues": {"ESTIMATED_EARNINGS": {"microsValue": micros},
                                     "IMPRESSIONS": {"integerValue": str(shown)}, "AD_REQUESTS": {"integerValue": asked}}}}


class Fake:
    def __init__(self, rows=(), answer=None):
        self.answer = [{"header": {}}, *rows, {"footer": {}}] if answer is None else answer
        self.cells, self.fail, self.spec = {}, {}, None

    def http(self, url, bearer=None, body=None, form=None):
        for part, status in self.fail.items():
            if part in url:
                return status, None
        if url.startswith(admob.ADMOB):
            if "/apps" in url:
                return (200, {"apps": APPS[2:]}) if "pageToken" in url else (200, {"apps": APPS[:2], "nextPageToken": "n"})
            self.spec = body["reportSpec"]
            return 200, self.answer
        if "values:batchUpdate" in url:
            for block in body["data"]:
                first = int(block["range"][6:].split(":")[0])
                self.cells.update({n: r for n, r in enumerate(block["values"], first)})
            return 200, {}
        if "fields=" in url:
            return 200, {"sheets": [{"properties": {"title": "Data", "sheetId": 1, "gridProperties": {"rowCount": 9999}}}]}
        return 200, {"range": "D", "values": [self.cells[n] for n in sorted(self.cells)]}

    def run(self, today=TODAY):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            good = admob.run(admob.open_sheet("sheet-secret", "t", self.http), "t", self.http, today)
        return good, out.getvalue()

    def value(self, day, metric, game="EZ Trivia"):
        serial = (dt.date.fromisoformat(day) - EPOCH).days
        found = [r[4] for r in self.cells.values() if r[0] == serial and r[1:4] == ["AdMob", game, metric]]
        assert len(found) < 2, "duplicate row"
        return found[0] if found else None


class AdMobTests(unittest.TestCase):
    def test_rows_by_game_and_platform(self):
        fake = Fake([row("20261225", "a~1", "4321", 5, 9), row("20261225", "a~2", 6500000),
                     row("20261226", "a~3", 10), row("20261226", "a~4", 20), row("20261226", "a~9", 30)])
        good, out = fake.run()
        self.assertTrue(good, out)
        self.assertEqual(fake.value("2026-12-25", "Ad revenue (USD, iPhone)"), 0.004321)
        self.assertEqual(fake.value("2026-12-25", "Ad impressions (iPhone)"), 5)
        self.assertEqual(fake.value("2026-12-25", "Ad requests (iPhone)"), 9)
        self.assertEqual(fake.value("2026-12-25", "Ad revenue (USD, Android)"), 6.5)
        self.assertEqual(fake.value("2026-12-27", "Ad revenue (USD, Android)"), 0)
        self.assertIsNone(fake.value("2026-12-24", "Ad revenue (USD, Android)"))
        self.assertEqual(fake.value("2026-12-26", "Ad revenue (USD, Android)", "Ultimate Tic/Tac/Toe"), 0.00001)
        self.assertEqual(fake.value("2026-12-26", "Ad revenue (USD, iPhone)", "Deep Trouble"), 0.00002)
        self.assertEqual(fake.value("2026-12-26", "Ad revenue (USD, other)", "x"), 0.00003)
        self.assertEqual(fake.spec["dateRange"]["startDate"], {"year": 2025, "month": 12, "day": 28})
        self.assertEqual(fake.spec["dateRange"]["endDate"], {"year": 2026, "month": 12, "day": 27})
        self.assertEqual(out, "admob apps: ok (HTTP 200)\nadmob report: updated (HTTP 200)\ngoogle sheet write: ok (HTTP 200)\n")

    def test_later_runs_reread_recent_days_and_replace(self):
        fake = Fake([row("20261225", "a~1", 1000000)])
        fake.run()
        fake.answer = [{"header": {}}, row("20261225", "a~1", 900000)]
        self.assertTrue(fake.run(TODAY + dt.timedelta(1))[0])
        self.assertEqual(fake.value("2026-12-25", "Ad revenue (USD, iPhone)"), 0.9)
        self.assertEqual(fake.spec["dateRange"]["startDate"], {"year": 2026, "month": 11, "day": 24})

    def test_no_ads_yet(self):
        good, out = Fake().run()
        self.assertTrue(good)
        self.assertIn("admob report: empty", out)

    def test_problems_write_nothing_and_fail(self):
        for part in ("/apps", "networkReport", "values:batchUpdate", "Data%21"):
            with self.subTest(part):
                fake = Fake([row("20261225", "a~1", 1)])
                fake.fail = {part: 403}
                good, out = fake.run()
                self.assertFalse(good)
                self.assertIn("denied", out)
                self.assertEqual(fake.cells, {})
        for answer in ({}, [], [{"header": {}}, {"row": {}}], [{"header": {}}, row("2026-12-25", "a~1", 1)],
                       [{"header": {}}, row("20261225", "a~1", "many")]):
            with self.subTest(str(answer)[:40]):
                fake = Fake(answer=answer)
                good, out = fake.run()
                self.assertFalse(good)
                self.assertIn("admob report: format", out)

    def test_every_game_has_an_app_store_id(self):
        self.assertEqual(set(admob.APP_STORE_IDS.values()), set(admob.APPS))


if __name__ == "__main__":
    unittest.main()
