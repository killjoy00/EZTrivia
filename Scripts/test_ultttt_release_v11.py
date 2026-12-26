import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import ultttt_release_v11 as release
from test_ultttt_listing_v11 import LISTING

release.SAMPLE_WAIT = 0
REQUEST = {"repository": "killjoy00/Ultttt", "bundleID": release.BUNDLE, "version": "1.1", "sha": "a" * 40,
           "ownerApproved": True, "stage": "draft", "build": "100021", "screenshotsRun": "5"}
SCENES = [{"scene": s, "title": s} for s in ("nearwin", "board", "tutorial")]
FULL = {**LISTING, "whatsNew": "New", "screenshots": SCENES}
PARENTS = {"appStoreVersionLocalizations": "appStoreVersion", "appInfoLocalizations": "appInfo",
           "appScreenshotSets": "appStoreVersionLocalization", "appScreenshots": "appScreenshotSet",
           "gameCenterAppVersions": "appStoreVersion", "inAppPurchaseLocalizations": "version",
           "inAppPurchaseVersions": "inAppPurchase", "reviewSubmissionItems": "reviewSubmission"}


class FakeApple:
    """A small in-memory App Store Connect."""

    def __init__(self, live="1.0.2"):
        self.t, self.n, self.writes, self.build, self.price = {}, 0, [], None, "1.99"
        self.add("apps", {"bundleId": release.BUNDLE, "name": "Ultimate Tic/Tac/Toe"}, ident=release.APP)
        self.add("appStoreVersions", {"platform": "IOS", "versionString": live, "appStoreState": "READY_FOR_SALE"}, ident="live")
        for old in ("1.0.1", "1.0"):  # Apple keeps every released version READY_FOR_SALE.
            self.add("appStoreVersions", {"platform": "IOS", "versionString": old, "appStoreState": "READY_FOR_SALE"})
        self.add("gameCenterAppVersions", {"enabled": True}, "live")
        self.add("appInfos", {"state": "PREPARE_FOR_SUBMISSION"}, ident="info")
        self.add("appInfoLocalizations", {"locale": "en-US", "name": "Ultimate Tic/Tac/Toe", "privacyPolicyUrl": "p"}, "info")
        self.add("inAppPurchasesV2", {"productId": release.SKU, "state": "APPROVED"}, ident="iap")
        self.add("inAppPurchaseVersions", {"state": "APPROVED"}, "iap")
        self.add("builds", {"version": "100021", "processingState": "VALID", "expired": False}, ident="b1")

    def add(self, kind, attributes, parent=None, ident=None):
        self.n += 1
        row = {"type": kind, "id": ident or f"{kind}-{self.n}", "attributes": attributes, "parent": parent}
        self.t.setdefault(kind, []).append(row)
        return row

    def rows(self, kind, parent=None):
        return [copy.deepcopy(r) for r in self.t.get(kind, []) if parent is None or r["parent"] == parent]

    def find(self, kind, ident):
        return next(r for r in self.t[kind] if r["id"] == ident)

    def __call__(self, method, path, body=None, params=None):
        p = path.strip("/").split("/")[1:]
        if method != "GET":
            self.writes.append((method, "/".join(p)))
        if p[-1] == "preReleaseVersion":
            return {"data": {"id": "pre", "attributes": {"version": "1.1"}}}
        if p[-2:] == ["relationships", "build"]:
            if method == "PATCH":
                self.build = body["data"]["id"]
                return {}
            return {"data": {"id": self.build} if self.build else None}
        if p[-1] == "pricePoints":
            return {"data": [{"id": x, "attributes": {"customerPrice": x}} for x in ("1.99", "2.99", "12.99")]}
        if p[-1] == "iapPriceSchedule":
            return {"data": {"id": "schedule"}}
        if p[-1] == "manualPrices":
            return {"data": [{"id": "m", "attributes": {}, "relationships": {
                        "territory": {"data": {"id": "USA"}}, "inAppPurchasePricePoint": {"data": {"id": "pp"}}}}],
                    "included": [{"type": "inAppPurchasePricePoints", "id": "pp", "attributes": {"customerPrice": self.price}}]}
        if p[0] == "inAppPurchasePriceSchedules":
            self.price = body["included"][0]["relationships"]["inAppPurchasePricePoint"]["data"]["id"]
            return {"data": {"id": "schedule"}}
        if p[-1] == "gameCenterAppVersion":
            found = self.rows("gameCenterAppVersions", p[1])
            if not found:
                raise SystemExit("Apple GET HTTP 404")
            return {"data": found[0]}
        if method == "PATCH" and p[-2] == "relationships":
            ids = [r["id"] for r in body["data"]]
            self.t["appScreenshots"].sort(key=lambda r: ids.index(r["id"]) if r["id"] in ids else -1)
            return {}
        if method == "POST":
            data = body["data"]
            attributes, relations = dict(data.get("attributes", {})), data.get("relationships", {})
            parent = relations.get(PARENTS.get(data["type"]), {}).get("data", {}).get("id")
            if data["type"] == "appStoreVersions":
                attributes["appStoreState"] = "PREPARE_FOR_SUBMISSION"
            if data["type"] == "inAppPurchaseVersions":
                attributes["state"] = "PREPARE_FOR_SUBMISSION"
            if data["type"] == "reviewSubmissions":
                attributes["state"] = "READY_FOR_REVIEW"
            if data["type"] == "appScreenshots":
                attributes["uploadOperations"] = [{"offset": 0, "length": attributes["fileSize"], "url": "u", "method": "PUT"}]
            row = self.add(data["type"], attributes, parent)
            row["relationships"] = relations
            if data["type"] == "appStoreVersions":  # Apple copies the live listing, images included.
                text = self.add("appStoreVersionLocalizations", {"locale": "en-US", "supportUrl": "s"}, row["id"])
                group = self.add("appScreenshotSets", {"screenshotDisplayType": "APP_IPHONE_67"}, text["id"])
                self.add("appScreenshots", {"fileName": "old.png", "sourceFileChecksum": "x"}, group["id"])
            if data["type"] == "appInfoLocalizations":  # Apple adds an empty text entry for a new language.
                version = next(v for v in self.t["appStoreVersions"] if v["attributes"]["versionString"] == "1.1")
                self.add("appStoreVersionLocalizations", {"locale": attributes["locale"]}, version["id"])
            return {"data": copy.deepcopy(row)}
        if method == "DELETE":
            self.t[p[0]] = [r for r in self.t[p[0]] if r["id"] != p[1]]
            return {}
        if len(p) == 2:
            row = self.find(p[0], p[1])
            if method == "PATCH":
                row["attributes"].update(body["data"]["attributes"])
                if body["data"]["attributes"].get("uploaded"):
                    row["attributes"]["assetDeliveryState"] = {"state": "COMPLETE"}
                if body["data"]["attributes"].get("submitted"):
                    row["attributes"]["state"] = "WAITING_FOR_REVIEW"
            return {"data": copy.deepcopy(row)}
        if len(p) == 1:
            return {"data": self.rows(p[0])}
        if p[0] == "apps":
            return {"data": self.rows(p[2])}
        kind = {"versions": "inAppPurchaseVersions", "items": "reviewSubmissionItems",
                "localizations": "inAppPurchaseLocalizations"}.get(p[2], p[2])
        found = self.rows(kind, p[1])
        if kind == "reviewSubmissionItems":
            for row in found:
                row["relationships"].pop("reviewSubmission")
        return {"data": found}


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.images = tempfile.TemporaryDirectory()
        for locale in ("en-US", "en-GB"):
            for device in release.SETS:
                folder = Path(self.images.name, locale, device)
                folder.mkdir(parents=True)
                for i, item in enumerate(SCENES, 1):
                    (folder / f"ultttt-11-{i:02d}-{item['scene']}.png").write_bytes(f"{locale}{device}{i}".encode())
        self.puts = []

    def tearDown(self):
        self.images.cleanup()

    def store(self, apple):
        return release.Store(apple, lambda operation, blob: self.puts.append(blob))

    def draft(self, apple):
        release.make_draft(self.store(apple), REQUEST, FULL, self.images.name)

    def test_request_must_be_exact_and_approved(self):
        release.check_request(REQUEST)
        for key, bad in (("ownerApproved", False), ("version", "1.2"), ("stage", "release"), ("sha", "main"),
                         ("build", ""), ("bundleID", "x"), ("screenshotsRun", "")):
            with self.assertRaises(RuntimeError, msg=key):
                release.check_request({**REQUEST, key: bad})

    def test_draft_is_complete_and_repeatable_and_never_submits(self):
        apple = FakeApple()
        self.draft(apple)
        version = next(r for r in apple.t["appStoreVersions"] if r["attributes"]["versionString"] == "1.1")
        texts = apple.rows("appStoreVersionLocalizations", version["id"])
        self.assertEqual({t["attributes"]["locale"]: t["attributes"]["whatsNew"] for t in texts}, {"en-US": "New", "en-GB": "New"})
        groups = [(t["attributes"]["locale"], g) for t in texts for g in apple.rows("appScreenshotSets", t["id"])]
        self.assertEqual(len(groups), 4)
        for locale, group in groups:
            full = (locale, group["attributes"]["screenshotDisplayType"]) == ("en-US", "APP_IPHONE_67")
            self.assertEqual([s["attributes"]["fileName"] for s in apple.rows("appScreenshots", group["id"])],
                             ["ultttt-11-01-nearwin.png", "ultttt-11-02-board.png"]
                             + ["ultttt-11-03-tutorial.png"] * full)
        self.assertEqual(apple.build, "b1")
        self.assertTrue(apple.rows("gameCenterAppVersions", version["id"])[0]["attributes"]["enabled"])
        self.assertEqual(apple.rows("inAppPurchaseLocalizations")[0]["attributes"]["description"], release.IAP_DESCRIPTION)
        self.assertEqual(apple.price, "1.99")
        self.assertNotIn("reviewSubmissions", apple.t)
        apple.writes.clear()
        self.draft(apple)
        self.assertEqual(apple.writes, [])
        self.assertEqual(len(self.puts), 9)

    def test_draft_stops_before_writing_when_a_picture_is_missing(self):
        Path(self.images.name, "en-GB", "ipad", "ultttt-11-02-board.png").unlink()
        apple = FakeApple()
        with self.assertRaises(RuntimeError):
            self.draft(apple)
        self.assertEqual(apple.writes, [])

    def test_submit_sends_exactly_the_version_and_purchase(self):
        apple = FakeApple()
        with self.assertRaises(RuntimeError):
            release.submit(self.store(apple), REQUEST)
        self.draft(apple)
        release.submit(self.store(apple), REQUEST)
        self.assertEqual(len(apple.t["reviewSubmissionItems"]), 2)
        links = {t["attributes"]["locale"]: t["attributes"].get("supportUrl")
                 for t in apple.t["appStoreVersionLocalizations"]}
        self.assertEqual(links, {"en-US": "s", "en-GB": "s"})
        self.assertEqual(apple.t["reviewSubmissions"][0]["attributes"]["state"], "WAITING_FOR_REVIEW")
        with self.assertRaises(RuntimeError):
            release.submit(self.store(apple), REQUEST)
        self.assertEqual(len(apple.t["reviewSubmissions"]), 1)

    def test_nothing_is_submitted_without_a_support_link(self):
        apple = FakeApple()
        self.draft(apple)
        for text in apple.t["appStoreVersionLocalizations"]:
            text["attributes"].pop("supportUrl", None)
        with self.assertRaises(RuntimeError):
            release.submit(self.store(apple), REQUEST)
        self.assertNotIn("reviewSubmissions", apple.t)

    def test_price_waits_for_the_live_version(self):
        early = FakeApple()
        with self.assertRaises(RuntimeError):
            release.set_price(self.store(early))
        self.assertEqual((early.price, early.writes), ("1.99", []))
        apple = FakeApple(live="1.1")
        release.set_price(self.store(apple))
        self.assertEqual(apple.price, "2.99")
        apple.writes.clear()
        release.set_price(self.store(apple))
        self.assertEqual(apple.writes, [])
        apple.price = "4.99"
        with self.assertRaises(RuntimeError):
            release.set_price(self.store(apple))


if __name__ == "__main__":
    unittest.main()
