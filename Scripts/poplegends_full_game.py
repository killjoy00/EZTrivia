#!/usr/bin/env python3
"""Create the Pop Legends full game purchase in App Store Connect, or confirm it.

Draft only: nothing is sent to App Review. An existing price, wording or
availability is checked and never replaced. Google Play refuses to create a
product until a build with the billing permission is uploaded, so that side
belongs with the next Android build.
"""
import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import setup_starrun_iap as store
from ultttt_iap_price import normalize_shared_key

BUNDLE = "com.rsm.poplegends"
SKU = "com.rsm.poplegends.fullgame"
PRICE = "4.99"
BASE = "USA"
NAME = "Full Game"
DESCRIPTION = "Unlock three more worlds and Popocalypse."
NOTE = (
    "Full Game is a one-time, non-consumable purchase. Open Settings from the home screen, "
    "then choose Full game. Restore purchase is on the same screen. It unlocks Cinderforge, "
    "Storm Isles, Void Citadel and Popocalypse. Bloomwood, Frostpeak and the Daily Challenge are free."
)
SHOT = Path("store-assets/poplegends/full-game-review.png")
REQUEST = {
    "bundleID": BUNDLE, "productID": SKU, "type": "NON_CONSUMABLE", "priceUSD": PRICE,
    "baseTerritory": BASE, "ownerApproved": True, "mode": "draft_only",
}


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def api(method, path, body=None, params=None):
    return store.apple(method, path, body, params)


def optional(path):
    try:
        return api("GET", path)
    except SystemExit as error:
        if "HTTP 404" in str(error):
            return None
        raise


def link(kind, id):
    return {"data": {"type": kind, "id": id}}


def find_product(app):
    found = api("GET", f"/v1/apps/{app}/inAppPurchasesV2",
                params={"filter[productId]": SKU, "limit": 20})["data"]
    return next((p for p in found if p["attributes"].get("productId") == SKU), None)


def ensure_product(app):
    product = find_product(app)
    if product:
        print("Purchase already exists")
    else:
        api("POST", "/v2/inAppPurchases", {"data": {
            "type": "inAppPurchases",
            "attributes": {"name": NAME, "productId": SKU,
                           "inAppPurchaseType": "NON_CONSUMABLE", "reviewNote": NOTE},
            "relationships": {"app": link("apps", app)}}})
        product = find_product(app)
        print("Created the purchase")
    require(product, "Apple did not return the purchase")
    require(product["attributes"].get("inAppPurchaseType") == "NON_CONSUMABLE", "Wrong purchase type")
    return product["id"]


def ensure_wording(pid):
    versions = api("GET", f"/v2/inAppPurchases/{pid}/versions", params={"limit": 20})["data"]
    version = next((v for v in versions
                    if v["attributes"].get("state") == "PREPARE_FOR_SUBMISSION"), None)
    if not version:
        require(not versions, "The purchase has no editable draft; leaving it alone")
        version = api("POST", "/v1/inAppPurchaseVersions", {"data": {
            "type": "inAppPurchaseVersions",
            "relationships": {"inAppPurchase": link("inAppPurchases", pid)}}})["data"]
    path = f"/v1/inAppPurchaseVersions/{version['id']}/localizations"

    def english():
        return next((x["attributes"] for x in api("GET", path, params={"limit": 50})["data"]
                     if x["attributes"].get("locale") == "en-US"), None)

    if not english():
        api("POST", "/v2/inAppPurchaseLocalizations", {"data": {
            "type": "inAppPurchaseLocalizations",
            "attributes": {"locale": "en-US", "name": NAME, "description": DESCRIPTION},
            "relationships": {"version": link("inAppPurchaseVersions", version["id"])}}})
    text = english() or {}
    require((text.get("name"), text.get("description")) == (NAME, DESCRIPTION),
            "The saved wording is different; not replacing it")


def read_prices(pid):
    schedule = optional(f"/v2/inAppPurchases/{pid}/iapPriceSchedule")
    if not schedule or not schedule.get("data"):
        return []
    rows = api("GET", f"/v1/inAppPurchasePriceSchedules/{schedule['data']['id']}/manualPrices",
               params={"include": "inAppPurchasePricePoint,territory", "limit": 50})
    amounts = {x["id"]: str(x["attributes"].get("customerPrice"))
               for x in rows.get("included", []) if x["type"] == "inAppPurchasePricePoints"}

    def ref(row, name):
        return (row["relationships"].get(name, {}).get("data") or {}).get("id")

    return [(ref(row, "territory"), amounts.get(ref(row, "inAppPurchasePricePoint")))
            for row in rows["data"]]


def ensure_price(pid):
    if not read_prices(pid):
        query = urllib.parse.urlencode({"filter[territory]": BASE, "limit": 200})
        page = api("GET", f"/v2/inAppPurchases/{pid}/pricePoints?{query}")
        point = next((x["id"] for x in page["data"]
                      if str(x["attributes"].get("customerPrice")) == PRICE), None)
        require(point, f"Apple lists no USD {PRICE} price; no price set")
        ref = "${full-game-usa}"
        api("POST", "/v1/inAppPurchasePriceSchedules", {
            "data": {"type": "inAppPurchasePriceSchedules", "relationships": {
                "inAppPurchase": link("inAppPurchases", pid),
                "baseTerritory": link("territories", BASE),
                "manualPrices": {"data": [{"type": "inAppPurchasePrices", "id": ref}]}}},
            "included": [{"id": ref, "type": "inAppPurchasePrices",
                          "attributes": {"startDate": None},
                          "relationships": {
                              "inAppPurchasePricePoint": link("inAppPurchasePricePoints", point),
                              "inAppPurchaseV2": link("inAppPurchases", pid)}}]})
    prices = read_prices(pid)
    require(prices == [(BASE, PRICE)], f"Unexpected saved price {prices}; not replacing it")


def ensure_availability(pid):
    path = f"/v2/inAppPurchases/{pid}/inAppPurchaseAvailability"
    current = optional(path)
    if not current or not current.get("data"):
        ids = sorted(x["id"] for x in api("GET", "/v1/territories", params={"limit": 200})["data"])
        require(len(ids) >= 150 and BASE in ids, "Apple did not list all its countries")
        api("POST", "/v1/inAppPurchaseAvailabilities", {"data": {
            "type": "inAppPurchaseAvailabilities",
            "attributes": {"availableInNewTerritories": True},
            "relationships": {
                "inAppPurchase": link("inAppPurchases", pid),
                "availableTerritories": {"data": [{"type": "territories", "id": x} for x in ids]}}}})
        current = optional(path)
    require(current and current.get("data"), "Apple did not save availability")
    rows = api("GET", f"/v1/inAppPurchaseAvailabilities/{current['data']['id']}/availableTerritories",
               params={"limit": 200})["data"]
    return len(rows)


def put(operation, data):
    url = operation["url"]
    require(urllib.parse.urlparse(url).scheme == "https", "Apple gave an unsafe upload address")
    part = data[operation["offset"]:operation["offset"] + operation["length"]]
    headers = {h["name"]: h["value"] for h in operation.get("requestHeaders", [])}
    with urllib.request.urlopen(urllib.request.Request(
            url, method=operation["method"], data=part, headers=headers), timeout=140):
        pass


def ensure_screenshot(pid):
    """Give App Review the purchase screen. A finished picture is never replaced."""
    path = f"/v2/inAppPurchases/{pid}/appStoreReviewScreenshot"

    def state():
        found = optional(path)
        shot = found and found.get("data")
        return shot and (shot["attributes"].get("assetDeliveryState") or {}).get("state")

    if state() == "COMPLETE":
        return
    require(state() is None, "An unfinished review screenshot is already there; not replacing it")
    data = SHOT.read_bytes()
    kind = "inAppPurchaseAppStoreReviewScreenshots"
    shot = api("POST", f"/v1/{kind}", {"data": {
        "type": kind, "attributes": {"fileName": SHOT.name, "fileSize": len(data)},
        "relationships": {"inAppPurchaseV2": link("inAppPurchases", pid)}}})["data"]
    for operation in shot["attributes"]["uploadOperations"]:
        put(operation, data)
    api("PATCH", f"/v1/{kind}/{shot['id']}", {"data": {
        "type": kind, "id": shot["id"],
        "attributes": {"uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})
    for _ in range(24):
        if state() == "COMPLETE":
            return
        require(state() != "FAILED", "Apple rejected the review screenshot")
        time.sleep(5)
    raise SystemExit("Apple is still processing the review screenshot; run this again later")


def main():
    require(json.loads(Path(".github/poplegends-full-game.json").read_text()) == REQUEST,
            "The request does not match the approved purchase")
    normalize_shared_key()
    apps = api("GET", "/v1/apps", params={"filter[bundleId]": BUNDLE, "limit": 5})["data"]
    apps = [a for a in apps if a["attributes"].get("bundleId") == BUNDLE]
    require(len(apps) == 1, "Pop Legends was not found")
    pid = ensure_product(apps[0]["id"])
    ensure_wording(pid)
    ensure_price(pid)
    countries = ensure_availability(pid)
    ensure_screenshot(pid)
    state = api("GET", f"/v2/inAppPurchases/{pid}")["data"]["attributes"].get("state")
    print(f"VERIFIED {SKU} Apple ID {pid}: USD {PRICE}, {countries} countries, state {state}")
    print("Not sent to App Review.")


if __name__ == "__main__":
    main()
