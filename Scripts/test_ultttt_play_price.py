import copy
import unittest

import ultttt_play_price as tool


def money(currency, units, nanos=0):
    return {"currencyCode": currency, "units": str(units), "nanos": nanos}


def region(code, price):
    return {"regionCode": code, "price": price, "availability": "AVAILABLE"}


class Play:
    def __init__(self):
        self.writes = []
        self.spoil = lambda product: None
        self.product = {
            "packageName": "com.killjoy00.ultttt", "productId": tool.PRODUCT,
            "listings": [{"languageCode": "en-US", "title": "Remove Ads", "description": "Remove ads from Ultimate Tic Tac Toe."}],
            "taxAndComplianceSettings": {"isTokenizedDigitalAsset": False}, "regionsVersion": {"version": "old"},
            "purchaseOptions": [{
                "purchaseOptionId": "buy", "state": "ACTIVE", "buyOption": {"legacyCompatible": True},
                "regionalPricingAndAvailabilityConfigs": [region("US", tool.OLD), region("JP", money("JPY", 300))],
                "newRegionsConfig": {"availability": "AVAILABLE", "usdPrice": tool.OLD, "eurPrice": money("EUR", 2)}}]}
        self.converted = {
            "regionVersion": {"version": "2025/03"},
            "convertedRegionPrices": {c: {"regionCode": c, "price": p} for c, p in
                                      {"US": tool.NEW, "JP": money("JPY", 480), "ZZ": money("USD", 3)}.items()},
            "convertedOtherRegionsPrice": {"usdPrice": tool.NEW, "eurPrice": money("EUR", 3)}}

    def __call__(self, method, url, payload=None):
        if method == "GET":
            assert "/oneTimeProducts/" in url
            return copy.deepcopy(self.product)
        if url.endswith("convertRegionPrices"):
            return copy.deepcopy(self.converted)
        assert method == "PATCH" and "/onetimeproducts/" in url
        self.writes.append(url)
        if "updateMask=listings&" in url:
            self.product["listings"] = copy.deepcopy(payload["listings"])
            return self.spoil(self.product)
        self.product["purchaseOptions"] = [dict(copy.deepcopy(o), state="ACTIVE") for o in payload["purchaseOptions"]]
        self.spoil(self.product)


class PriceTests(unittest.TestCase):
    def test_changes_only_prices_and_is_safe_to_repeat(self):
        play = Play()
        before = tool.untouched(play.product)
        tool.run(play, "apply")
        _, rows = tool.prices(play.product)
        self.assertEqual([tool.amount(rows[c]["price"]) for c in ("US", "JP")], [2.99, 480])
        self.assertEqual(sorted(rows), ["JP", "US"])  # No new country is added.
        self.assertEqual(tool.untouched(play.product), before)
        self.assertIn("updateMask=purchaseOptions&regionsVersion.version=2025%2F03", play.writes[0])
        tool.run(play, "apply")
        self.assertEqual(len(play.writes), 1)

    def test_removes_the_slashes_and_nothing_else(self):
        play = Play()
        tool.run(play, "apply")
        play.writes.clear()
        play.product["listings"][0]["description"] = "Remove ads from Ultimate Tic/Tac/Toe."
        before = copy.deepcopy(play.product)
        tool.run(play, "plan")
        self.assertEqual(play.writes, [])
        tool.run(play, "apply")
        self.assertEqual(play.product["listings"][0]["description"], "Remove ads from Ultimate Tic Tac Toe.")
        self.assertEqual({**play.product, "listings": 0}, {**before, "listings": 0})
        self.assertIn("updateMask=listings&regionsVersion.version=old", play.writes[0])
        tool.run(play, "apply")
        self.assertEqual(len(play.writes), 1)

    def test_reports_wrong_saved_text(self):
        play = Play()
        tool.run(play, "apply")
        play.product["listings"][0]["description"] = "Ultimate Tic/Tac/Toe"
        play.spoil = lambda p: p["listings"][0].update(title="Other")
        self.assertRaises(RuntimeError, tool.run, play, "apply")

    def test_plan_saves_nothing(self):
        play = Play()
        tool.run(play, "plan")
        self.assertEqual(play.writes, [])

    def test_stops_before_saving(self):
        def inactive(p): p.product["purchaseOptions"][0]["state"] = "INACTIVE"
        def other_price(p): p.product["purchaseOptions"][0]["regionalPricingAndAvailabilityConfigs"][0]["price"] = money("USD", 5)
        def missing(p): del p.converted["convertedRegionPrices"]["JP"]
        def huge(p): p.converted["convertedRegionPrices"]["JP"]["price"] = money("JPY", 48000)
        for spoil in (inactive, other_price, missing, huge):
            with self.subTest(spoil.__name__):
                play = Play()
                spoil(play)
                self.assertRaises(RuntimeError, tool.run, play, "apply")
                self.assertEqual(play.writes, [])

    def test_reports_a_wrong_readback(self):
        def text(p): p["listings"][0]["title"] = "Other"
        def price(p): p["purchaseOptions"][0]["regionalPricingAndAvailabilityConfigs"][1]["price"] = money("JPY", 1)
        for spoil in (text, price):
            with self.subTest(spoil.__name__):
                play = Play()
                play.spoil = spoil
                self.assertRaises(RuntimeError, tool.run, play, "apply")


if __name__ == "__main__":
    unittest.main()
