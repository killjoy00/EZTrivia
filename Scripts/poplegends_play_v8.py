"""One-time Play internal testing release of Pop Legends code 8, then its purchase."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import urllib.parse
import zipfile

import poplegends_android as packaging
from pop_recover import inventory, open_edit, upload
from portfolio_play_status import collect, reader

PKG = "com.rsm.poplegends"
SOURCE = "584602d01998c7daf7ce1eb247e04c9b9388d701"
TREE = "fd50ec9aea8b25c39e0890fc1bdac91c78a4e818"
EXPECTED = {
    **packaging.EXPECTED,
    "source_sha": SOURCE, "reviewed_tree": TREE,
    "version_name": "0.30.0", "version_code": 8,
    "target": "internal", "track": "internal", "ads_removed": True, "full_game": True,
    "release_notes": ("Your progress is now saved with Google Play Games, so you can pick it up on another Android device. "
                      "Worlds 3 to 5 and Popocalypse are now part of the full game, a one-time purchase. "
                      "If you already play, you keep everything.")
}
RELEASE_NAME = "Pop Legends 0.30.0 (8)"
SIGNED = Path("signed-candidate/pop-legends-0.30.0.aab")
OUT = Path("poplegends-code8-play-receipt.json")
API = packaging.play_api
require = packaging.require
PRIOR = ["1", "2", "3", "6", "7"]

SKU = "com.rsm.poplegends.fullgame"
OPTION = "buy"
PRICE = {"currencyCode": "USD", "units": "4", "nanos": 990000000}
LISTING = {"languageCode": "en-US", "title": "Full Game",
           "description": "Unlock three more worlds and Popocalypse."}


def configure():
    # Bind the shared package checks to these exact constants, only in this process.
    packaging.request = lambda: EXPECTED.copy()


def verify(aab, manifest):
    packaging.verify(aab, manifest)
    with zipfile.ZipFile(aab) as z:
        html = z.read("base/assets/public/index.html")
        require(html.count(b'<meta name="pop-first-expedition" content="grove">') == 1, "Missing Grove default")
        data = z.read("base/assets/public/app.mjs")
        require(b"needsFullGame" in data and b"earlyPlayer" in data and
                z.read("base/assets/public/cloud-save.mjs"),
                "Compiled assets do not contain cloud saves and the full game")


def artifact():
    data = SIGNED.read_bytes()
    receipt = json.loads(SIGNED.with_name("build-receipt.json").read_text())
    digest = hashlib.sha256(data).hexdigest()
    require(all(receipt.get(k) == v for k, v in EXPECTED.items()) and
            receipt.get("sha256") == digest and receipt.get("bytes") == len(data) and
            receipt.get("signature_verified") is True, "Signed code 8 receipt mismatch")
    return data, digest


def snapshot(state, internal, expected_codes, digest=None):
    """Check every upload and release, and return the tracks this job must not change."""
    bundles, tracks, apks = state
    binaries = bundles.get("bundles", [])
    require(sorted(str(b["versionCode"]) for b in binaries) == expected_codes and not apks.get("apks"),
            "Unexpected uploaded binary inventory")
    if digest is not None:
        require(any(str(b["versionCode"]) == "8" and b.get("sha256") == digest for b in binaries),
                "Exact signed code 8 not present in Play")
    by_track = {t["track"]: t.get("releases", []) for t in tracks["tracks"]}
    require(len(by_track) == len(tracks["tracks"]), "Duplicate track names")
    rows = [(t, r.get("status"), r.get("versionCodes")) for t, releases in by_track.items() for r in releases]
    require(sorted(rows) == [internal, ("production", "completed", ["7"])],
            "Unexpected release state; refusing to overwrite")
    return {key: value for key, value in by_track.items() if key != "internal"}


def lifecycle(track):
    return collect(PKG, track, reader(os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]))


def ready():
    # Sending another change while Google reviews 0.29.0 could cancel that review.
    state = lifecycle("production")
    require(state == {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["7"]}]},
            "Production 0.29.0 (7) is not published yet: " + json.dumps(state))
    return state


def persist(result):
    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


def release(data, digest):
    result = {"package": PKG, "code": 8, "track": "internal", "source": SOURCE, "tree": TREE,
              "sha256": digest, "before": ready(), "commit_attempted": False, "committed": False,
              "verified_edit": False}
    persist(result)
    path = open_edit()
    attempting_commit = False
    try:
        untouched = snapshot(inventory(path), ("internal", "draft", ["3"]), PRIOR)
        uploaded = upload(path, data)
        require(str(uploaded.get("versionCode")) == "8" and uploaded.get("sha256") == digest,
                "Unexpected signed upload receipt")
        row = {"name": RELEASE_NAME, "versionCodes": ["8"], "status": "completed",
               "releaseNotes": [{"language": "en-US", "text": EXPECTED["release_notes"]}]}
        API("PUT", path + "/tracks/internal", json.dumps({"track": "internal", "releases": [row]}).encode())
        done = ("internal", "completed", ["8"])
        require(snapshot(inventory(path), done, PRIOR + ["8"], digest) == untouched,
                "Another track changed before commit")
        API("POST", path + ":validate", b"")
        attempting_commit = result["commit_attempted"] = True
        persist(result)
        API("POST", path + ":commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW", b"")
        result["committed"] = True
        persist(result)
    finally:
        if not attempting_commit:
            API("DELETE", path)
    check = open_edit()
    try:
        require(snapshot(inventory(check), done, PRIOR + ["8"], digest) == untouched,
                "Another track changed after commit")
        result["verified_edit"] = True
    finally:
        API("DELETE", check)
    result["after"] = {track: lifecycle(track) for track in ("internal", "production")}
    persist(result)


def read_product():
    try:
        return API("GET", "/oneTimeProducts/" + SKU)
    except RuntimeError as error:
        if "HTTP 404" in str(error):
            return None
        raise


def create_product():
    prices = API("POST", "/pricing:convertRegionPrices", json.dumps({"price": PRICE}).encode())
    other = prices["convertedOtherRegionsPrice"]
    body = {"packageName": PKG, "productId": SKU, "listings": [LISTING], "purchaseOptions": [{
        "purchaseOptionId": OPTION,
        "regionalPricingAndAvailabilityConfigs": [
            {"regionCode": r["regionCode"], "price": r["price"], "availability": "AVAILABLE"}
            for r in prices["convertedRegionPrices"].values()],
        "newRegionsConfig": {"usdPrice": other["usdPrice"], "eurPrice": other["eurPrice"],
                             "availability": "AVAILABLE"},
        "buyOption": {"legacyCompatible": True, "multiQuantityEnabled": False}}]}
    version = urllib.parse.quote(prices["regionVersion"]["version"], safe="")
    API("PATCH", f"/onetimeproducts/{SKU}?allowMissing=true&updateMask=listings%2CpurchaseOptions"
                 f"&regionsVersion.version={version}", json.dumps(body).encode())


def check_product(product):
    """An existing product must already match. It is never rewritten."""
    listing = next((x for x in product.get("listings", []) if x.get("languageCode") == "en-US"), {})
    require(all(listing.get(k) == v for k, v in LISTING.items()), "The saved wording is different; not replacing it")
    options = product.get("purchaseOptions", [])
    require(len(options) == 1 and options[0].get("purchaseOptionId") == OPTION and "buyOption" in options[0],
            "Unexpected purchase options")
    regions = options[0].get("regionalPricingAndAvailabilityConfigs", [])
    usa = next((r["price"] for r in regions if r.get("regionCode") == "US"), {})
    require((usa.get("currencyCode"), str(usa.get("units")), usa.get("nanos")) ==
            (PRICE["currencyCode"], PRICE["units"], PRICE["nanos"]), "Unexpected saved price; not replacing it")
    return options[0].get("state"), len(regions)


def product():
    saved = read_product()
    if not saved:
        # Google can take a moment to notice that the new build uses billing.
        for attempt in range(4):
            try:
                create_product()
                break
            except RuntimeError as error:
                if attempt == 3 or "HTTP 400" not in str(error):
                    raise
                time.sleep(60)
        saved = read_product()
    require(saved, "Google did not return the purchase")
    state, _ = check_product(saved)
    if state != "ACTIVE":
        API("POST", f"/oneTimeProducts/{SKU}/purchaseOptions:batchUpdateStates", json.dumps({"requests": [
            {"activatePurchaseOptionRequest": {"packageName": PKG, "productId": SKU,
                                               "purchaseOptionId": OPTION}}]}).encode())
    state, countries = check_product(read_product())
    require(state == "ACTIVE", "The purchase is not active")
    print(f"VERIFIED {SKU}: USD 4.99, {countries} countries, {state}", flush=True)


if __name__ == "__main__":
    configure()
    operation, *args = sys.argv[1:]
    if operation == "release":
        release(*artifact())
    else:
        {"approve": packaging.approve, "prepare": packaging.prepare, "verify": verify,
         "receipt": packaging.receipt, "ready": ready, "product": product}[operation](*args)
