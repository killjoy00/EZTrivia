#!/usr/bin/env python3
"""Set the Google Play price and app name wording of Ultimate Tic Tac Toe's Remove Ads purchase.

  plan   read the purchase and print what would change (saves nothing)
  apply  save it, then read it back
The purchase itself, its tax settings and the countries it is sold in stay as they are.
"""
import copy
import json
import os
import sys
from urllib.parse import quote

from ultttt_play_v13 import APP_ROOT, call, require

PRODUCT = "com.killjoy00.ultttt.remove_ads"
READ = f"{APP_ROOT}/oneTimeProducts/{PRODUCT}"  # Google spells these two differently.
SAVE = f"{APP_ROOT}/onetimeproducts/{PRODUCT}"
OLD = {"currencyCode": "USD", "units": "1", "nanos": 990000000}
NEW = {"currencyCode": "USD", "units": "2", "nanos": 990000000}


def amount(money):
    return int(money.get("units") or 0) + (money.get("nanos") or 0) / 1e9


def same(a, b):
    return a["currencyCode"] == b["currencyCode"] and amount(a) == amount(b)


def prices(product):
    """The one option people can buy, and its price in each country."""
    options = [o for o in product.get("purchaseOptions", []) if o.get("buyOption") is not None]
    require(product.get("productId") == PRODUCT and len(product["purchaseOptions"]) == len(options) == 1,
            "Expected one purchase option")
    require(options[0].get("state") == "ACTIVE", "Remove Ads is not active")
    return options[0], {r["regionCode"]: r for r in options[0]["regionalPricingAndAvailabilityConfigs"]}


def untouched(product):
    """Everything except prices, to prove nothing else changed."""
    result = copy.deepcopy(product)
    result.pop("regionsVersion", None)
    for option in result["purchaseOptions"]:
        option["regionalPricingAndAvailabilityConfigs"] = sorted(
            [r["regionCode"], r.get("availability")] for r in option["regionalPricingAndAvailabilityConfigs"])
        for key in ("usdPrice", "eurPrice"):
            option.get("newRegionsConfig", {}).pop(key, None)
    return result


def plan(before, converted):
    """Return the purchase options with new prices only."""
    _, current = prices(before)
    require(same(current["US"]["price"], OLD), "The US price is not the expected $1.99")
    offered = {r["regionCode"]: r["price"] for r in converted["convertedRegionPrices"].values()}
    offered["US"] = NEW
    missing = sorted(set(current) - set(offered))
    require(not missing, "Google gave no new price for: " + ", ".join(missing))
    print("Countries not on sale today, left alone:", sorted(set(offered) - set(current)) or "none")
    options = copy.deepcopy(before["purchaseOptions"])
    options[0].pop("state")  # Google sets this itself.
    for row in options[0]["regionalPricingAndAvailabilityConfigs"]:
        old, new = row["price"], offered[row["regionCode"]]
        print(row["regionCode"], old["currencyCode"], f"{amount(old):g}", "->", new["currencyCode"], f"{amount(new):g}")
        if old["currencyCode"] == new["currencyCode"]:
            require(1 < amount(new) / amount(old) < 2.2, "Unexpected price step in " + row["regionCode"])
        row["price"] = new
    if "newRegionsConfig" in options[0]:
        for key in ("usdPrice", "eurPrice"):
            options[0]["newRegionsConfig"][key] = converted["convertedOtherRegionsPrice"][key]
    return options


def rename(api, mode):
    """Write the app's name without slashes in the text buyers see."""
    before = api("GET", READ)
    prices(before)
    listings = copy.deepcopy(before["listings"])
    for listing in listings:
        for field in ("title", "description"):
            new = listing[field].replace("Tic/Tac/Toe", "Tic Tac Toe")
            print(listing["languageCode"], field + ":", listing[field], "" if new == listing[field] else "-> " + new)
            listing[field] = new
    if listings == before["listings"]:
        print("The purchase text needs no change.")
        return
    if mode == "plan":
        print("Plan only; nothing was saved.")
        return
    version = quote(before["regionsVersion"]["version"], safe="")
    api("PATCH", f"{SAVE}?updateMask=listings&regionsVersion.version={version}",
        {"packageName": before["packageName"], "productId": PRODUCT, "listings": listings})
    after = api("GET", READ)
    require(after["listings"] == listings, "The saved text differs")
    require({**after, "listings": 0} == {**before, "listings": 0}, "Something other than the text changed")
    print("VERIFIED the purchase text has no slashes")


def reprice(api, mode):
    before = api("GET", READ)
    if same(prices(before)[1]["US"]["price"], NEW):
        print("Already US $2.99; nothing to change.")
        return
    converted = api("POST", APP_ROOT + "/pricing:convertRegionPrices", {"price": NEW})
    options = plan(before, converted)
    if mode == "plan":
        print("Plan only; nothing was saved.")
        return
    version = quote(converted["regionVersion"]["version"], safe="")
    api("PATCH", f"{SAVE}?updateMask=purchaseOptions&regionsVersion.version={version}",
        {"packageName": before["packageName"], "productId": PRODUCT, "purchaseOptions": options})
    after = api("GET", READ)
    wanted = {r["regionCode"]: r["price"] for r in options[0]["regionalPricingAndAvailabilityConfigs"]}
    _, found = prices(after)
    require(all(same(found[code]["price"], price) for code, price in wanted.items()), "A saved price differs")
    require(untouched(after) == untouched(before), "Something other than prices changed")
    print(f"VERIFIED Remove Ads is US $2.99 and active, with prices saved for {len(found)} countries")


def run(api, mode):
    require(mode in ("plan", "apply"), "Choose plan or apply")
    reprice(api, mode)
    rename(api, mode)


if __name__ == "__main__":
    token = os.environ["PLAY_TOKEN"]
    run(lambda method, url, payload=None: call(token, method, url, payload), sys.argv[1])
