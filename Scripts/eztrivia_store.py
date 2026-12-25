#!/usr/bin/env python3
"""EZ Trivia's App Store version: look at it, send it to App Review, then release it.

The request file names one mode:
  inspect  reads and prints; changes nothing.
  submit   saves the approved listing, screenshots and build, then sends the version to review.
  release  makes the approved version public, then sets the approved Remove Ads price.

Keywords are not public on the App Store, so they come from the EZTRIVIA_KEYWORDS secret
and are never printed. Privacy answers, age rating, review contact and app availability
are left as they are.
"""
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import setup_starrun_iap as store
from ultttt_iap_price import normalize_shared_key

APP, BUNDLE, SKU = "6804526553", "com.rsm.eztrivia", "com.rsm.eztrivia.removeads"
REQUEST = Path(".github/eztrivia-ios-store.json")
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"}
BUSY = {"WAITING_FOR_REVIEW", "IN_REVIEW", "UNRESOLVED_ISSUES", "CANCELING", "COMPLETING"}
SENT = {"WAITING_FOR_REVIEW", "IN_REVIEW"}
LIMITS = {"name": 30, "subtitle": 30, "description": 4000, "whatsNew": 4000}
# App Store display type: the folder of captioned captures that fills it.
IMAGES = {"APP_IPHONE_67": "screenshots-pro-max", "APP_IPAD_PRO_3GEN_129": "screenshots-ipad-pro-13-inch"}
IMAGE_COUNT = 6


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def api(method, path, body=None, params=None):
    try:
        return store.apple(method, path, body, params)
    except json.JSONDecodeError:
        # Deletes and relationship changes succeed with an empty body.
        require(method != "GET", "Apple returned an unreadable answer for " + path)
        return {}


def get(path, **params):
    return api("GET", path, params=params or None)["data"]


def attr(item):
    return (item or {}).get("attributes", {})


def link(kind, ident):
    return {"data": {"type": kind, "id": ident}}


def change(kind, ident, values):
    """Save the values, then read them back."""
    path = f"/v1/{kind}/{ident}"
    if any(attr(get(path)).get(k) != v for k, v in values.items()):
        api("PATCH", path, {"data": {"type": kind, "id": ident, "attributes": values}})
    saved = attr(get(path))
    require(all(saved.get(k) == v for k, v in values.items()), f"Apple did not save {sorted(values)}")


def check_request(request):
    require(request["bundleID"] == BUNDLE and request["appStoreId"] == APP, "Wrong app")
    require(request["mode"] in ("inspect", "submit", "release"), "Unknown mode")
    if request["mode"] == "inspect":
        return request
    require(request["ownerApproved"] is True, "The owner has not approved this")
    require(re.fullmatch(r"\d+\.\d+\.\d+", request["version"]), "Name the version")
    require(re.fullmatch(r"\d+\.\d\d", request["removeAdsUSD"]), "Name the Remove Ads price")
    if request["mode"] == "submit":
        require(re.fullmatch(r"\d+", request["build"]), "Name the exact build")
        for key, limit in LIMITS.items():
            require(0 < len(request[key]) <= limit, "Text length: " + key)
    return request


def versions():
    require(attr(get(f"/v1/apps/{APP}")).get("bundleId") == BUNDLE, "Wrong Apple app")
    found = [v for v in get(f"/v1/apps/{APP}/appStoreVersions", limit=50) if attr(v).get("platform") == "IOS"]
    print("Versions:", [(attr(v)["versionString"], attr(v).get("appStoreState"), attr(v).get("releaseType"))
                        for v in found[:4]], flush=True)
    return found


def english(path):
    texts = get(path, limit=50)
    require([attr(t).get("locale") for t in texts] == ["en-US"], "Expected only en-US text")
    return texts[0]


def product():
    found = [p for p in get(f"/v1/apps/{APP}/inAppPurchasesV2", limit=50) if attr(p).get("productId") == SKU]
    require(len(found) == 1, "Remove Ads was not found")
    return found[0]


def us_prices(ident):
    """The US prices Remove Ads has been given, as (start date, end date, price)."""
    schedule = get(f"/v2/inAppPurchases/{ident}/iapPriceSchedule")
    rows = api("GET", f"/v1/inAppPurchasePriceSchedules/{schedule['id']}/manualPrices",
               params={"include": "inAppPurchasePricePoint,territory", "limit": 200})
    points = {p["id"]: attr(p).get("customerPrice") for p in rows.get("included", [])
              if p["type"] == "inAppPurchasePricePoints"}
    territories, us = set(), []
    for row in rows["data"]:
        territory = row["relationships"]["territory"]["data"]["id"]
        territories.add(territory)
        if territory == "USA":
            price = points.get(row["relationships"]["inAppPurchasePricePoint"]["data"]["id"])
            us.append((attr(row).get("startDate"), attr(row).get("endDate"), price))
    return territories, us


def inspect():
    for version in versions()[:2]:
        text = english(f"/v1/appStoreVersions/{version['id']}/appStoreVersionLocalizations")
        print(attr(version)["versionString"], "keywords set:", bool(attr(text).get("keywords")),
              "| promotional text set:", bool(attr(text).get("promotionalText")))
        for group in get(f"/v1/appStoreVersionLocalizations/{text['id']}/appScreenshotSets", limit=50):
            shots = get(f"/v1/appScreenshotSets/{group['id']}/appScreenshots", limit=50)
            print("  ", attr(group).get("screenshotDisplayType"), len(shots))
    for info in get(f"/v1/apps/{APP}/appInfos", limit=20):
        text = english(f"/v1/appInfos/{info['id']}/appInfoLocalizations")
        print("App info:", attr(info).get("appStoreState") or attr(info).get("state"),
              attr(text).get("name"), "|", attr(text).get("subtitle"))
    remove_ads = product()
    print("Remove Ads:", attr(remove_ads).get("state"), "manual prices:", us_prices(remove_ads["id"]))
    print("INSPECT ONLY; nothing was changed.")


def images():
    """The captioned captures for each display type, checked before anything is sent."""
    root = Path(os.environ["SCREENSHOT_SOURCE"])
    found = {}
    for kind, folder in IMAGES.items():
        files = sorted((root / folder).glob("*.png"))
        require(len(files) == IMAGE_COUNT, f"Expected {IMAGE_COUNT} images in {folder}, found {len(files)}")
        found[kind] = files
    return found


def put(operation, data):
    headers = {h["name"]: h["value"] for h in operation.get("requestHeaders", [])}
    piece = data[operation["offset"]:operation["offset"] + operation["length"]]
    request = urllib.request.Request(operation["url"], data=piece, headers=headers, method=operation["method"])
    with urllib.request.urlopen(request, timeout=120) as response:
        response.read()


def replace_images(text, files_by_kind):
    """Upload the new images before removing the old ones, so a failure leaves the old set in place."""
    base = f"/v1/appStoreVersionLocalizations/{text}/appScreenshotSets"
    groups = {attr(g).get("screenshotDisplayType"): g["id"] for g in get(base, limit=50)}
    require(set(groups) <= set(IMAGES), f"Unexpected screenshot sizes: {sorted(set(groups) - set(IMAGES))}")
    for kind, files in files_by_kind.items():
        if kind not in groups:
            groups[kind] = api("POST", "/v1/appScreenshotSets", {"data": {"type": "appScreenshotSets",
                "attributes": {"screenshotDisplayType": kind},
                "relationships": {"appStoreVersionLocalization": link("appStoreVersionLocalizations", text)}}})["data"]["id"]
        shots = f"/v1/appScreenshotSets/{groups[kind]}/appScreenshots"
        digests = [hashlib.md5(f.read_bytes()).hexdigest() for f in files]
        old = get(shots, limit=50)
        if [attr(s).get("sourceFileChecksum") for s in old] == digests:
            print(kind, "already has these images", flush=True)
            continue
        # Apple allows ten, so make only as much room as the new set needs, from the end.
        room = 10 - len(files)
        for shot in old[room:]:
            api("DELETE", f"/v1/appScreenshots/{shot['id']}")
        added = []
        for file, digest in zip(files, digests):
            data = file.read_bytes()
            shot = api("POST", "/v1/appScreenshots", {"data": {"type": "appScreenshots",
                "attributes": {"fileName": file.name, "fileSize": len(data)},
                "relationships": {"appScreenshotSet": link("appScreenshotSets", groups[kind])}}})["data"]
            for operation in attr(shot)["uploadOperations"]:
                put(operation, data)
            api("PATCH", f"/v1/appScreenshots/{shot['id']}", {"data": {"type": "appScreenshots", "id": shot["id"],
                "attributes": {"uploaded": True, "sourceFileChecksum": digest}}})
            added.append(shot["id"])
        for _ in range(40):
            states = {s["id"]: (attr(s).get("assetDeliveryState") or {}).get("state") for s in get(shots, limit=50)}
            if all(states.get(i) == "COMPLETE" for i in added):
                break
            require("FAILED" not in [states.get(i) for i in added], f"Apple rejected an image for {kind}")
            time.sleep(5)
        else:
            raise SystemExit(f"Apple is still processing the {kind} images")
        for shot in old[:room]:
            api("DELETE", f"/v1/appScreenshots/{shot['id']}")
        api("PATCH", f"/v1/appScreenshotSets/{groups[kind]}/relationships/appScreenshots",
            {"data": [{"type": "appScreenshots", "id": i} for i in added]})
        require([s["id"] for s in get(shots, limit=50)] == added, f"The {kind} images are not in order")
        print("Replaced", len(old), "images with", len(added), "for", kind, flush=True)


def submit(request):
    keywords = os.environ.get("EZTRIVIA_KEYWORDS", "").strip()
    require(0 < len(keywords) <= 100, "Add the EZTRIVIA_KEYWORDS repository secret (100 characters or fewer)")
    files = images()
    found = versions()
    open_versions = [v for v in found if attr(v).get("appStoreState") in EDITABLE]
    waiting = [attr(v)["versionString"] for v in found
               if attr(v).get("appStoreState") in SENT | {"PENDING_DEVELOPER_RELEASE", "PENDING_APPLE_RELEASE"}]
    require(not waiting, f"Another version is already with Apple: {waiting}")
    require(len(open_versions) < 2, "More than one editable version")
    builds = [b for b in get("/v1/builds", **{"filter[app]": APP, "filter[version]": request["build"], "limit": 20})
              if attr(get(f"/v1/builds/{b['id']}/preReleaseVersion")).get("version") == request["version"]]
    require(len(builds) == 1 and attr(builds[0]).get("processingState") == "VALID" and not attr(builds[0]).get("expired"),
            "The build is not ready")
    submissions = get(f"/v1/apps/{APP}/reviewSubmissions", **{"filter[platform]": "IOS", "limit": 50})
    require(not [s for s in submissions if attr(s).get("state") in BUSY], "Apple already has a submission")
    unsent = [s for s in submissions if attr(s).get("state") == "READY_FOR_REVIEW"]
    require(len(unsent) < 2, "More than one unsent submission")

    # The owner releases it with the price change, so approval alone does not publish it.
    settings = {"versionString": request["version"], "releaseType": "MANUAL"}
    if open_versions:
        version = open_versions[0]["id"]
        change("appStoreVersions", version, settings)
    else:
        version = api("POST", "/v1/appStoreVersions", {"data": {"type": "appStoreVersions",
            "attributes": {"platform": "IOS", **settings}, "relationships": {"app": link("apps", APP)}}})["data"]["id"]
    text = english(f"/v1/appStoreVersions/{version}/appStoreVersionLocalizations")
    review = get(f"/v1/appStoreVersions/{version}/appStoreReviewDetail")
    require(review and all(attr(review).get(k) for k in ("contactFirstName", "contactLastName", "contactPhone", "contactEmail")),
            "The App Review contact details are incomplete")
    infos = [i for i in get(f"/v1/apps/{APP}/appInfos", limit=20)
             if (attr(i).get("appStoreState") or attr(i).get("state")) in EDITABLE]
    require(len(infos) == 1, "Expected one editable app info")
    info = english(f"/v1/appInfos/{infos[0]['id']}/appInfoLocalizations")

    change("appInfoLocalizations", info["id"], {k: request[k] for k in ("name", "subtitle")})
    change("appStoreVersionLocalizations", text["id"],
           {"description": request["description"], "whatsNew": request["whatsNew"], "keywords": keywords})
    replace_images(text["id"], files)
    where = f"/v1/appStoreVersions/{version}/relationships/build"
    if (get(where) or {}).get("id") != builds[0]["id"]:
        api("PATCH", where, link("builds", builds[0]["id"]))
    require((get(where) or {}).get("id") == builds[0]["id"], "The build was not attached")
    print("Saved the listing, images and build", request["build"], flush=True)

    sid = unsent[0]["id"] if unsent else api("POST", "/v1/reviewSubmissions", {"data": {"type": "reviewSubmissions",
        "attributes": {"platform": "IOS"}, "relationships": {"app": link("apps", APP)}}})["data"]["id"]
    if not contents(sid):
        api("POST", "/v1/reviewSubmissionItems", {"data": {"type": "reviewSubmissionItems", "relationships": {
            "reviewSubmission": link("reviewSubmissions", sid), "appStoreVersion": link("appStoreVersions", version)}}})
    require(contents(sid) == [version], "The submission must hold exactly this version; not sent")
    api("PATCH", f"/v1/reviewSubmissions/{sid}", {"data": {"type": "reviewSubmissions", "id": sid,
                                                           "attributes": {"submitted": True}}})
    for _ in range(12):
        state = attr(get(f"/v1/reviewSubmissions/{sid}")).get("state")
        if state in SENT:
            print(f"VERIFIED EZ Trivia {request['version']} ({request['build']}) submitted: {state}", flush=True)
            return
        time.sleep(5)
    raise SystemExit(f"Apple has not confirmed the submission; state {state}. Check before trying again.")


def contents(submission):
    """The version ids in a submission; anything else appears as its type."""
    rows = api("GET", f"/v1/reviewSubmissions/{submission}/items", params={"include": "appStoreVersion", "limit": 50})["data"]
    return [((r.get("relationships", {}).get("appStoreVersion") or {}).get("data") or {"id": "other item"})["id"] for r in rows]


def set_price(dollars):
    ident = product()["id"]
    territories, us = us_prices(ident)
    if [price for _, end, price in us if end is None] == [dollars]:
        print("Remove Ads is already", dollars, flush=True)
        return
    # A new schedule replaces the old one, so stop if another country has its own price.
    require(territories == {"USA"}, f"Prices are also set by hand in {sorted(territories - {'USA'})}; not changed")
    points = get(f"/v2/inAppPurchases/{ident}/pricePoints", **{"filter[territory]": "USA", "limit": 8000})
    match = [p["id"] for p in points if attr(p).get("customerPrice") == dollars]
    require(len(match) == 1, "Apple does not offer that US price")
    api("POST", "/v1/inAppPurchasePriceSchedules", {
        "data": {"type": "inAppPurchasePriceSchedules", "relationships": {
            "inAppPurchase": link("inAppPurchases", ident), "baseTerritory": link("territories", "USA"),
            "manualPrices": {"data": [{"type": "inAppPurchasePrices", "id": "${price}"}]}}},
        "included": [{"type": "inAppPurchasePrices", "id": "${price}", "attributes": {"startDate": None},
                      "relationships": {"inAppPurchaseV2": link("inAppPurchases", ident),
                                        "inAppPurchasePricePoint": link("inAppPurchasePricePoints", match[0])}}]})
    require([price for _, end, price in us_prices(ident)[1] if end is None] == [dollars], "Apple did not save the price")
    print("VERIFIED Remove Ads is", dollars, "USD", flush=True)


def release(request):
    version = [v for v in versions() if attr(v).get("versionString") == request["version"]]
    require(len(version) == 1, "That version does not exist")
    state = attr(version[0]).get("appStoreState")
    if state == "PENDING_DEVELOPER_RELEASE":
        api("POST", "/v1/appStoreVersionReleaseRequests", {"data": {"type": "appStoreVersionReleaseRequests",
            "relationships": {"appStoreVersion": link("appStoreVersions", version[0]["id"])}}})
        for _ in range(12):
            state = attr(get(f"/v1/appStoreVersions/{version[0]['id']}")).get("appStoreState")
            if state != "PENDING_DEVELOPER_RELEASE":
                break
            time.sleep(5)
    require(state in ("PROCESSING_FOR_APP_STORE", "READY_FOR_SALE"), f"Not released; state {state}")
    print("Release accepted:", state, flush=True)
    set_price(request["removeAdsUSD"])


if __name__ == "__main__":
    approved = check_request(json.loads(REQUEST.read_text()))
    if "--check" not in sys.argv:
        normalize_shared_key()
        {"inspect": lambda _: inspect(), "submit": submit, "release": release}[approved["mode"]](approved)
