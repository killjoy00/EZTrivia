#!/usr/bin/env python3
"""Read-only Apple record audit using EZTrivia's existing API credentials."""
from __future__ import annotations
import base64
import json
import os
import pathlib
import time
import jwt
import requests

BUNDLE = "com.killjoy00.ultttt"
REQUEST_PATH = pathlib.Path(".github/ultttt-release-request.json")
request = json.loads(REQUEST_PATH.read_text())
if request["bundleID"] != BUNDLE or request["repository"] != "killjoy00/Ultttt":
    raise SystemExit("Wrong app or source")
raw = os.environ["ASC_KEY_P8"].replace("\r", "").strip()
if "BEGIN PRIVATE KEY" not in raw:
    if "\\n" in raw:
        raw = raw.replace("\\n", "\n")
    else:
        try:
            decoded = base64.b64decode(raw).decode()
            if "BEGIN PRIVATE KEY" in decoded:
                raw = decoded
        except (ValueError, UnicodeDecodeError):
            pass
if "BEGIN PRIVATE KEY" not in raw:
    stripped = "".join(raw.split())
    raw = ("-----BEGIN PRIVATE KEY-----\n"
           + "\n".join(stripped[x:x+64] for x in range(0, len(stripped), 64))
           + "\n-----END PRIVATE KEY-----\n")

now = int(time.time())
token = jwt.encode(
    {"iss": os.environ["ASC_ISSUER_ID"], "iat": now, "exp": now + 600, "aud": "appstoreconnect-v1"},
    raw, algorithm="ES256", headers={"kid": os.environ["ASC_KEY_ID"]}
)
s = requests.Session()
s.headers["Authorization"] = "Bearer " + token
base = "https://api.appstoreconnect.apple.com/v1"

def api(path: str, params=None, required=False):
    try:
        res = s.get(base + path, params=params, timeout=30)
        if res.status_code != 200:
            message = "; ".join(
                (str(e.get("code", "")) + " " + str(e.get("title", "")))
                for e in res.json().get("errors", [])[:2]
            )
            if required:
                raise RuntimeError(f"{path}: HTTP {res.status_code} {message}")
            print(f"  {path}: inaccessible (HTTP {res.status_code})")
            return None
        return res.json().get("data")
    except (requests.RequestException, ValueError):
        if required:
            raise
        print(f"  {path}: unavailable")
        return None

apps = api("/apps", {"filter[bundleId]": BUNDLE, "limit": 5}, required=True) or []
if len(apps) != 1:
    raise SystemExit(f"Expected exactly 1 Apple app for {BUNDLE}, found {len(apps)}")
app = apps[0]
app_id = app["id"]
print("App record confirmed:", app["attributes"].get("name"), "(ID", app_id + ")")
print("Bundle ID:", app["attributes"].get("bundleId"))
infos = api(f"/apps/{app_id}/appInfos") or []
for info in infos[:2]:
    localizations = api(f"/appInfos/{info['id']}/appInfoLocalizations") or []
    for item in localizations:
        if item.get("attributes", {}).get("locale") == "en-US":
            attrs = item["attributes"]
            print("en-US listing name:", attrs.get("name"))
            print("subtitle:", attrs.get("subtitle"))
            print("privacy policy present:", bool(attrs.get("privacyPolicyUrl")))
versions = api(f"/apps/{app_id}/appStoreVersions", {"limit": 20}) or []
print("iOS versions:", [
    (v["attributes"].get("versionString"), v["attributes"].get("appStoreState"))
    for v in versions if v["attributes"].get("platform") == "IOS"
])
detail = api(f"/apps/{app_id}/gameCenterDetail")
print("Game Center detail:", "configured" if detail else "missing")
if detail:
    leaders = api(f"/gameCenterDetails/{detail['id']}/gameCenterLeaderboards") or []
    achievements = api(f"/gameCenterDetails/{detail['id']}/gameCenterAchievements") or []
    print("Leaderboards:", [x["attributes"].get("vendorIdentifier") for x in leaders])
    print("Achievements:", [x["attributes"].get("vendorIdentifier") for x in achievements])
items = api(f"/apps/{app_id}/inAppPurchasesV2", {"limit": 30}) or []
print("In-App Purchases:", [
    (x["attributes"].get("productId"), x["attributes"].get("state")) for x in items
])
bundles = api("/bundleIds", {"filter[identifier]": BUNDLE, "limit": 5}) or []
if bundles:
    caps = api(f"/bundleIds/{bundles[0]['id']}/bundleIdCapabilities") or []
    print("App ID capabilities:", [x["attributes"].get("capabilityType") for x in caps])
builds = api("/builds", {"filter[app]": app_id, "sort": "-uploadedDate", "limit": 5}) or []
print("TestFlight builds:", [
    (x["attributes"].get("version"), x["attributes"].get("processingState")) for x in builds
])
# Inspect the existing Remove Ads product without touching prices or metadata.
# Run only on an explicit read-only request.
if request.get("mode") == "inspect" and request.get("inspectRemoveAds") is True:
    from datetime import date
    from decimal import Decimal, InvalidOperation

    def read_json(path, params=None):
        try:
            response = s.get("https://api.appstoreconnect.apple.com" + path,
                             params=params, timeout=30)
            if response.status_code != 200:
                print("Remove Ads audit: endpoint inaccessible (HTTP", response.status_code, ")")
                return None
            return response.json()
        except (requests.RequestException, ValueError):
            print("Remove Ads audit: endpoint unavailable")
            return None

    sku = "com.killjoy00.ultttt.remove_ads"
    matches = [p for p in items if p.get("attributes", {}).get("productId") == sku]
    if len(matches) != 1 or matches[0].get("attributes", {}).get("inAppPurchaseType") != "NON_CONSUMABLE":
        raise SystemExit("Cannot verify unique existing non-consumable Remove Ads; no changes.")
    pid = matches[0]["id"]
    product = read_json(f"/v2/inAppPurchases/{pid}", {
        "include": "inAppPurchaseLocalizations,versions",
        "fields[inAppPurchases]": "productId,inAppPurchaseType,state,inAppPurchaseLocalizations,versions"
    })
    result = {
        "sku": sku, "type": "NON_CONSUMABLE",
        "product_state": matches[0]["attributes"].get("state"),
        "localizations": None, "version_states": None, "usa_price_usd": None,
        "usa_available": None, "available_territory_count": None,
        "review_screenshot_state": None
    }
    if product:
        result["product_state"] = product.get("data", {}).get("attributes", {}).get("state") or result["product_state"]
        result["localizations"] = sorted({
            row.get("attributes", {}).get("locale", "")
            for row in product.get("included", [])
            if row.get("type") == "inAppPurchaseLocalizations"
        })
        result["version_states"] = [
            row.get("attributes", {}).get("state")
            for row in product.get("included", [])
            if row.get("type") == "inAppPurchaseVersions"
        ]
    schedule = read_json(f"/v2/inAppPurchases/{pid}/iapPriceSchedule")
    if schedule and schedule.get("data"):
        sid = schedule["data"]["id"]
        pricing = read_json(f"/v1/inAppPurchasePriceSchedules/{sid}/manualPrices", {
            "filter[territory]": "USA", "include": "inAppPurchasePricePoint,territory", "limit": 200
        })
        if pricing:
            points = {
                point["id"]: point.get("attributes", {}).get("customerPrice")
                for point in pricing.get("included", []) if point.get("type") == "inAppPurchasePricePoints"
            }
            today = date.today().isoformat()
            active = []
            for entry in pricing.get("data", []):
                attrs = entry.get("attributes", {})
                rel = entry.get("relationships", {})
                territory = (rel.get("territory", {}).get("data") or {}).get("id")
                point_id = (rel.get("inAppPurchasePricePoint", {}).get("data") or {}).get("id")
                if territory == "USA" and (not attrs.get("startDate") or attrs["startDate"] <= today) and (not attrs.get("endDate") or today < attrs["endDate"]):
                    active.append(points.get(point_id))
            if len(active) == 1 and active[0] is not None:
                try: result["usa_price_usd"] = format(Decimal(str(active[0])), ".2f")
                except InvalidOperation: pass
    availability = read_json(f"/v2/inAppPurchases/{pid}/inAppPurchaseAvailability")
    if availability and availability.get("data"):
        aid = availability["data"]["id"]
        territories = read_json(f"/v1/inAppPurchaseAvailabilities/{aid}/availableTerritories", {"limit": 200})
        if territories and not territories.get("links", {}).get("next"):
            codes = {entry["id"] for entry in territories.get("data", [])}
            result["usa_available"] = "USA" in codes
            result["available_territory_count"] = len(codes)
    screenshot = read_json(f"/v2/inAppPurchases/{pid}/appStoreReviewScreenshot")
    if screenshot and screenshot.get("data"):
        result["review_screenshot_state"] = screenshot["data"].get("attributes", {}).get("assetDeliveryState", {}).get("state")
    print("REMOVE_ADS_READ_ONLY_AUDIT", json.dumps(result, sort_keys=True))
    print("Null fields are unverified; neither this audit nor a configured price proves public availability.")
print("Read-only Apple preflight completed. No app data was changed.")
