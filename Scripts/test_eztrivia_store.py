import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import eztrivia_store as game

REQUEST = {**json.loads(game.REQUEST.read_text()), "build": "42", "mode": "submit"}


class Apple:
    """Just enough of App Store Connect for one version, its images and one purchase."""

    def __init__(self):
        self.versions = {"L": {"platform": "IOS", "versionString": "1.4.1", "appStoreState": "READY_FOR_SALE"},
                         "V": {"platform": "IOS", "versionString": "1.4.2", "appStoreState": "PREPARE_FOR_SUBMISSION"}}
        self.records = {"/v1/appStoreVersionLocalizations/T": {"locale": "en-US", "keywords": "old"},
                        "/v1/appInfoLocalizations/N": {"locale": "en-US", "name": "EZ Trivia"}}
        self.groups = {"APP_IPHONE_67": [f"old{i}" for i in range(10)], "APP_IPAD_PRO_3GEN_129": ["pad"]}
        self.sums, self.made, self.writes = {}, 0, []
        self.build_state, self.attached, self.submission, self.items = "VALID", None, None, []
        self.image_state, self.price, self.hand_priced = "COMPLETE", "0.99", ["USA"]

    def __call__(self, method, path, body=None, params=None):
        if method != "GET":
            self.writes.append((method, path))
            return self.write(method, path, (body or {}).get("data"), body)
        parts = path.split("/")
        tail, owner = parts[-1], parts[-2]
        if path in self.records:
            return {"data": {"id": tail, "attributes": self.records[path]}}
        if owner == "appStoreVersions" and tail in self.versions:
            return {"data": {"id": tail, "attributes": self.versions[tail]}}
        if tail == "items":
            return {"data": [{"id": "x", "relationships": {"appStoreVersion": {"data": {"id": i}}}} for i in self.items]}
        if tail == "manualPrices":
            return {"data": [{"id": t, "attributes": {"startDate": None, "endDate": None}, "relationships": {
                "territory": {"data": {"id": t}}, "inAppPurchasePricePoint": {"data": {"id": "P"}}}} for t in self.hand_priced],
                "included": [{"type": "inAppPurchasePricePoints", "id": "P", "attributes": {"customerPrice": self.price}}]}
        one = lambda i, **a: {"id": i, "attributes": a}
        return {"data": {
            game.APP: lambda: one("A", bundleId=game.BUNDLE),
            "appStoreVersions": lambda: [one(i, **a) for i, a in self.versions.items()],
            "builds": lambda: [one("B", processingState=self.build_state, expired=False)],
            "preReleaseVersion": lambda: one("R", version=REQUEST["version"]),
            "reviewSubmissions": lambda: [one("S", state=self.submission)] if self.submission else [],
            "S": lambda: one("S", state=self.submission),
            "appStoreVersionLocalizations": lambda: [one("T", locale="en-US")],
            "appInfoLocalizations": lambda: [one("N", locale="en-US")],
            "appInfos": lambda: [one("live", appStoreState="READY_FOR_SALE"), one("I", appStoreState="PREPARE_FOR_SUBMISSION")],
            "appStoreReviewDetail": lambda: one("D", contactFirstName="a", contactLastName="b", contactPhone="1", contactEmail="c"),
            "appScreenshotSets": lambda: [one(k, screenshotDisplayType=k) for k in self.groups],
            "appScreenshots": lambda: [one(i, sourceFileChecksum=self.sums.get(i), assetDeliveryState={"state": self.image_state})
                                       for i in self.groups[owner]],
            "build": lambda: {"id": self.attached},
            "inAppPurchasesV2": lambda: [one("Q", productId=game.SKU)],
            "iapPriceSchedule": lambda: one("Z"),
            "pricePoints": lambda: [one("P1", customerPrice="1.99"), one("P2", customerPrice="2.99")],
        }[tail]()}

    def write(self, method, path, data, body):
        tail = path.rsplit("/", 1)[-1]
        if method == "DELETE":
            for shots in self.groups.values():
                if tail in shots:
                    shots.remove(tail)
            raise json.JSONDecodeError("empty", "", 0)
        if path == "/v1/appScreenshots":
            self.made += 1
            ident = f"new{self.made}"
            group = self.groups[data["relationships"]["appScreenshotSet"]["data"]["id"]]
            group.append(ident)
            assert len(group) <= 10, "Apple allows ten images"
            return {"data": {"id": ident, "attributes": {"uploadOperations": []}}}
        if path.startswith("/v1/appScreenshots/"):
            self.sums[tail] = data["attributes"]["sourceFileChecksum"]
        elif tail == "appScreenshots":
            self.groups[path.split("/")[3]] = [d["id"] for d in data]
        elif path.startswith("/v1/appStoreVersions/") and tail in self.versions:
            self.versions[tail].update(data["attributes"])
        elif path == "/v1/appStoreVersions":
            self.versions["V"] = {**data["attributes"], "appStoreState": "PREPARE_FOR_SUBMISSION"}
            return {"data": {"id": "V"}}
        elif tail == "build":
            self.attached = data["id"]
        elif path == "/v1/reviewSubmissions":
            self.submission = "READY_FOR_REVIEW"
            return {"data": {"id": "S"}}
        elif path == "/v1/reviewSubmissionItems":
            self.items.append(data["relationships"]["appStoreVersion"]["data"]["id"])
        elif tail == "S":
            self.submission = "WAITING_FOR_REVIEW"
        elif tail == "appStoreVersionReleaseRequests":
            self.versions["V"]["appStoreState"] = "PROCESSING_FOR_APP_STORE"
        elif tail == "inAppPurchasePriceSchedules":
            point = body["included"][0]["relationships"]["inAppPurchasePricePoint"]["data"]["id"]
            self.price = {"P1": "1.99", "P2": "2.99"}[point]
        else:
            self.records[path].update(data["attributes"])
        return {}


class Store(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in game.IMAGES.values():
            (Path(folder.name) / name).mkdir()
            for i in range(6):
                (Path(folder.name) / name / f"0{i}.png").write_bytes(f"{name}{i}".encode())
        self.source = folder.name

    def run_mode(self, action, apple, request=REQUEST):
        out = io.StringIO()
        with patch.object(game.store, "apple", apple), patch.object(game.time, "sleep"), contextlib.redirect_stdout(out), \
                patch.dict(os.environ, {"SCREENSHOT_SOURCE": self.source}):
            action(request)
        return out.getvalue()

    def test_submits_the_approved_listing_images_and_build(self):
        apple = Apple()
        printed = self.run_mode(game.submit, apple)
        self.assertIn("submitted: WAITING_FOR_REVIEW", printed)
        self.assertEqual(apple.versions["V"]["versionString"], REQUEST["version"])
        self.assertEqual(apple.versions["V"]["releaseType"], "MANUAL")
        self.assertEqual(apple.records["/v1/appInfoLocalizations/N"]["subtitle"], REQUEST["subtitle"])
        self.assertEqual(apple.records["/v1/appStoreVersionLocalizations/T"]["keywords"], REQUEST["keywords"])
        self.assertIn("eighteen", apple.records["/v1/appStoreVersionLocalizations/T"]["promotionalText"])
        self.assertEqual(apple.groups["APP_IPHONE_67"], [f"new{i}" for i in range(1, 7)])
        self.assertEqual(len(apple.groups["APP_IPAD_PRO_3GEN_129"]), 6)
        self.assertEqual((apple.attached, apple.items), ("B", ["V"]))
        self.assertEqual(apple.price, "0.99")

    def test_creates_the_version_when_apple_has_no_draft(self):
        apple = Apple()
        del apple.versions["V"]
        self.run_mode(game.submit, apple)
        self.assertEqual(apple.versions["V"]["versionString"], REQUEST["version"])

    def test_changes_nothing_until_everything_is_ready(self):
        for name, value in (("build_state", "PROCESSING"), ("submission", "IN_REVIEW")):
            apple = Apple()
            setattr(apple, name, value)
            with self.subTest(name), self.assertRaises(SystemExit):
                self.run_mode(game.submit, apple)
            self.assertEqual(apple.writes, [])

    def test_refuses_missing_or_overlong_keywords(self):
        game.check_request(REQUEST)
        for keywords in ("", "a" * 101):
            with self.subTest(keywords), self.assertRaisesRegex(SystemExit, "keywords"):
                game.check_request({**REQUEST, "keywords": keywords})

    def test_does_not_submit_when_an_image_fails(self):
        apple = Apple()
        apple.image_state = "FAILED"
        with self.assertRaisesRegex(SystemExit, "rejected an image"):
            self.run_mode(game.submit, apple)
        self.assertIsNone(apple.submission)
        self.assertIn("old0", apple.groups["APP_IPHONE_67"])

    def test_releases_only_an_approved_version_then_sets_the_price(self):
        apple = Apple()
        apple.versions["V"].update(versionString=REQUEST["version"], appStoreState="IN_REVIEW")
        with self.assertRaisesRegex(SystemExit, "Not released"):
            self.run_mode(game.release, apple)
        self.assertEqual((apple.writes, apple.price), ([], "0.99"))
        apple.versions["V"]["appStoreState"] = "PENDING_DEVELOPER_RELEASE"
        self.run_mode(game.release, apple)
        self.assertEqual(apple.price, "2.99")

    def test_keeps_hand_set_prices_in_other_countries(self):
        apple = Apple()
        apple.versions["V"].update(versionString=REQUEST["version"], appStoreState="READY_FOR_SALE")
        apple.hand_priced = ["USA", "CAN"]
        with self.assertRaisesRegex(SystemExit, "CAN"):
            self.run_mode(game.release, apple)
        self.assertEqual(apple.price, "0.99")

    def test_inspect_changes_nothing(self):
        apple = Apple()
        self.run_mode(lambda _: game.inspect(), apple)
        self.assertEqual(apple.writes, [])

    def test_request_needs_an_exact_build_and_text_that_fits(self):
        game.check_request(REQUEST)
        for wrong in ({"build": "PENDING"}, {"subtitle": "x" * 31}, {"ownerApproved": False}, {"mode": "publish"}):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                game.check_request({**REQUEST, **wrong})


if __name__ == "__main__":
    unittest.main()
