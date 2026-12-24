import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import poplegends_full_game as game


class Apple:
    """Just enough of App Store Connect to run the setup twice."""

    def __init__(self, price=None):
        self.product = self.version = self.text = self.available = self.shot = None
        self.price = price
        self.writes = []

    def __call__(self, method, path, body=None, params=None):
        path = path.split("?")[0]
        if method == "POST":
            self.writes.append(path)
            data = body["data"]
            if path == "/v2/inAppPurchases":
                self.product = {"id": "P", "attributes": {**data["attributes"], "state": "MISSING_METADATA"}}
                return {"data": self.product}
            if path == "/v1/inAppPurchaseVersions":
                self.version = {"id": "V", "attributes": {"state": "PREPARE_FOR_SUBMISSION"}}
                return {"data": self.version}
            if path == "/v2/inAppPurchaseLocalizations":
                self.text = data["attributes"]
            if path == "/v1/inAppPurchasePriceSchedules":
                point = body["included"][0]["relationships"]["inAppPurchasePricePoint"]["data"]["id"]
                self.price = {"a": "0.99", "b": "4.99"}[point]
            if path == "/v1/inAppPurchaseAvailabilities":
                self.available = data["relationships"]["availableTerritories"]["data"]
            if path == "/v1/inAppPurchaseAppStoreReviewScreenshots":
                self.shot = "AWAITING_UPLOAD"
                return {"data": {"id": "I", "attributes": {"uploadOperations": [{}]}}}
            return {"data": {"id": "X"}}
        if method == "PATCH":
            assert path == "/v1/inAppPurchaseAppStoreReviewScreenshots/I", path
            self.shot = "COMPLETE"
            return {}
        if path == "/v1/apps":
            return {"data": [{"id": "A", "attributes": {"bundleId": game.BUNDLE}}]}
        if path.endswith("/inAppPurchasesV2"):
            return {"data": [self.product] if self.product else []}
        if path.endswith("/versions"):
            return {"data": [self.version] if self.version else []}
        if path.endswith("/localizations"):
            return {"data": [{"attributes": self.text}] if self.text else []}
        if path.endswith("/appStoreReviewScreenshot"):
            return {"data": self.shot and {"attributes": {"assetDeliveryState": {"state": self.shot}}}}
        if path.endswith("/iapPriceSchedule"):
            if not self.price:
                raise SystemExit("Apple GET HTTP 404")
            return {"data": {"id": "S"}}
        if path.endswith("/pricePoints"):
            return {"data": [{"id": "a", "attributes": {"customerPrice": "0.99"}},
                             {"id": "b", "attributes": {"customerPrice": "4.99"}}]}
        if path.endswith("/manualPrices"):
            return {"data": [{"relationships": {
                        "territory": {"data": {"id": "USA"}},
                        "inAppPurchasePricePoint": {"data": {"id": "b"}}}}],
                    "included": [{"id": "b", "type": "inAppPurchasePricePoints",
                                  "attributes": {"customerPrice": self.price}}]}
        if path.endswith("/inAppPurchaseAvailability"):
            if not self.available:
                raise SystemExit("Apple GET HTTP 404")
            return {"data": {"id": "W"}}
        if path.endswith("/availableTerritories"):
            return {"data": self.available}
        if path == "/v1/territories":
            return {"data": [{"id": "USA"}] + [{"id": f"T{n}"} for n in range(174)]}
        if path == "/v2/inAppPurchases/P":
            return {"data": self.product}
        raise AssertionError(path)


def run(apple):
    out = io.StringIO()
    with patch.object(game.store, "apple", apple), \
            patch.object(game, "put"), \
            patch.dict(os.environ, {"ASC_KEY_P8": "BEGIN PRIVATE KEY"}), \
            contextlib.redirect_stdout(out):
        game.main()
    return out.getvalue()


class FullGame(unittest.TestCase):
    def test_creates_once_then_only_checks(self):
        apple = Apple()
        self.assertIn("USD 4.99, 175 countries", run(apple))
        self.assertEqual((len(apple.writes), apple.shot), (6, "COMPLETE"))
        run(apple)
        self.assertEqual(len(apple.writes), 6)

    def test_never_replaces_a_price(self):
        apple = Apple(price="0.99")
        with self.assertRaisesRegex(SystemExit, "Unexpected saved price"):
            run(apple)
        self.assertNotIn("/v1/inAppPurchasePriceSchedules", apple.writes)

    def test_never_replaces_wording(self):
        apple = Apple()
        run(apple)
        apple.text = {**apple.text, "description": "Something else"}
        with self.assertRaisesRegex(SystemExit, "wording is different"):
            run(apple)
        self.assertEqual(len(apple.writes), 6)

    def test_never_replaces_a_screenshot(self):
        apple = Apple()
        apple.shot = "UPLOAD_COMPLETE"
        with self.assertRaisesRegex(SystemExit, "not replacing it"):
            run(apple)
        self.assertEqual(apple.shot, "UPLOAD_COMPLETE")

    def test_wording_fits_and_request_matches(self):
        self.assertLessEqual(len(game.NAME), 30)
        self.assertLessEqual(len(game.DESCRIPTION), 45)
        self.assertEqual(json.loads(Path(".github/poplegends-full-game.json").read_text()), game.REQUEST)


if __name__ == "__main__":
    unittest.main()
