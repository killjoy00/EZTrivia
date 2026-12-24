from copy import deepcopy
import unittest
from starrun_remove_ads import configure, PRODUCT, PRICE


class PlayTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.product = None

    def api(self, path, method="GET", data=None):
        self.calls.append(method)
        if path == PRODUCT and method == "GET":
            return deepcopy(self.product)
        if path == "/pricing:convertRegionPrices":
            self.assertEqual(data, {"price": PRICE})
            return {"convertedRegionPrices":{"US":{"regionCode":"US","price": PRICE}},
                    "convertedOtherRegionsPrice":{"usdPrice":PRICE, "eurPrice":{}},
                    "regionVersion":{"version":"2022/02"}}
        if method == "PATCH":
            self.assertIn("allowMissing=true", path)
            self.product = deepcopy(data)
            self.product["purchaseOptions"][0]["state"] = "DRAFT"
            return deepcopy(self.product)
        self.assertEqual(path, PRODUCT + "/purchaseOptions:batchUpdateStates")
        self.product["purchaseOptions"][0]["state"] = "ACTIVE"

    def test_first_purchase_setup_and_retry(self):
        configure(self.api)
        self.assertEqual(self.calls, ["GET","POST","PATCH","POST","GET"])
        self.calls.clear()
        configure(self.api)
        self.assertEqual(self.calls, ["GET","GET"])

    def test_price_mismatch_is_read_only(self):
        configure(self.api)
        self.calls.clear()
        self.product["purchaseOptions"][0]["regionalPricingAndAvailabilityConfigs"][0]["price"]["units"] = "5"
        with self.assertRaises(ValueError):
            configure(self.api)
        self.assertEqual(self.calls, ["GET"])


if __name__ == "__main__":
    unittest.main()
