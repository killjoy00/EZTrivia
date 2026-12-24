"""Configure only Star/Run's single permanent Play purchase after a billing AAB upload."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

PACKAGE = "com.rsm.starrun"
SKU = "remove_ads"
BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/" + PACKAGE
PRODUCT = "/oneTimeProducts/" + SKU
PRICE = {"currencyCode": "USD", "units": "1", "nanos": 990000000}
LISTING = {"languageCode": "en-US", "title": "Remove Ads",
           "description": "Permanently remove banner ads from Star/Run."}


def call(path, method="GET", data=None):
    request = urllib.request.Request(BASE + path, method=method,
        headers={"Authorization": "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"],
                 "Content-Type": "application/json"},
        data=None if data is None else json.dumps(data).encode())
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404 and path == PRODUCT and method == "GET":
            return None
        raise RuntimeError(f"Play {method} HTTP {error.code}: " +
                           json.load(error).get("error", {}).get("message", "")[:250]) from None


def verify(record):
    if not record or record["productId"] != SKU or record["packageName"] != PACKAGE or LISTING not in record["listings"]:
        raise ValueError("Unexpected product. Refusing to change it.")
    option, = record["purchaseOptions"]
    us, = [x for x in option["regionalPricingAndAvailabilityConfigs"] if x["regionCode"] == "US"]
    if (option["purchaseOptionId"] != "buy" or not option["buyOption"].get("legacyCompatible")
            or option["buyOption"].get("multiQuantityEnabled") or us["price"] != PRICE or us["availability"] != "AVAILABLE"):
        raise ValueError("Expected a single permanent $1.99 buy option")
    return option.get("state")


def configure(api=call):
    current = api(PRODUCT)
    if current is None:
        prices = api("/pricing:convertRegionPrices", "POST", {"price":PRICE})
        regions = [{"regionCode": value["regionCode"], "price": value["price"], "availability":"AVAILABLE"}
                   for value in prices["convertedRegionPrices"].values()]
        other = prices["convertedOtherRegionsPrice"]
        record = {"packageName":PACKAGE, "productId":SKU, "listings":[LISTING], "purchaseOptions":[{
            "purchaseOptionId":"buy", "buyOption":{"legacyCompatible":True, "multiQuantityEnabled":False},
            "regionalPricingAndAvailabilityConfigs": regions,
            "newRegionsConfig":{"usdPrice":other["usdPrice"], "eurPrice":other["eurPrice"], "availability":"AVAILABLE"}
        }]}
        verify(record)
        params = urllib.parse.urlencode({"allowMissing":"true","updateMask":"listings,purchaseOptions",
                                         "regionsVersion.version":prices["regionVersion"]["version"]})
        current = api("/onetimeproducts/"+SKU+"?"+params, "PATCH", record)
    state = verify(current)
    if state == "DRAFT":
        api(PRODUCT + "/purchaseOptions:batchUpdateStates", "POST", {
            "requests":[{"activatePurchaseOptionRequest":{"packageName":PACKAGE,"productId":SKU,"purchaseOptionId":"buy"}}]})
    if verify(api(PRODUCT)) != "ACTIVE":
        raise RuntimeError("Play has not confirmed an active buy option")
    print("Star/Run remove_ads ACTIVE, one-time $1.99 US")


if __name__ == "__main__":
    configure()
